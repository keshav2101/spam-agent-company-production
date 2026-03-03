"""
app/main.py — FastAPI for company on-prem spam agent
Endpoints: /triage /feedback /audit /health /webhook /policy /report
"""
import uuid, logging, os
from fastapi import FastAPI, Depends, HTTPException, BackgroundTasks, Request, UploadFile, File
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
import io, json as _json
import PyPDF2

import app.db.models as _models
from app.db.session  import get_db, engine
from app.db.crud     import (create_audit, get_audit_by_email_id, create_feedback,
                              list_recent_audits, add_policy_rule, get_policy_for_sender)
from app.models.schemas import (TriageRequest, TriageResponse, FeedbackRequest,
                                 FeedbackResponse, AuditRecord, HealthResponse, PolicyRequest)
from app.parsing.email_parser  import parse_raw_email
from app.features.extractors   import extract_indicators, indicators_to_features
from app.ml.model              import classifier
from app.notify.smtp_notifier  import send_alert

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("company_main")

_models.Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Company Spam Detection Agent",
    description="On-prem email triage agent for corporate mailboxes. Postgres + Docker.",
    version="2.0.0",
)
templates = Jinja2Templates(directory="app/templates")

QUARANTINE_THRESH = float(os.getenv("QUARANTINE_THRESHOLD", "0.90"))
DELIVER_THRESH    = float(os.getenv("DELIVER_THRESHOLD",    "0.10"))


def _make_explanation(prob, action, features):
    f = ", ".join(features) if features else "no notable signals"
    if action == "QUARANTINE": return f"High spam score ({prob*100:.1f}%). Signals: {f}."
    if action == "DELIVER":    return f"Low spam score ({prob*100:.1f}%). Message appears safe."
    return f"Uncertain ({prob*100:.1f}%). Signals: {f}. Route for review."


def _run_triage(email_raw: str, background_tasks: BackgroundTasks, db: Session) -> TriageResponse:
    parsed     = parse_raw_email(email_raw)
    indicators = extract_indicators(parsed)
    features   = indicators_to_features(indicators)
    email_id   = str(uuid.uuid4())

    # Policy override check
    policy = get_policy_for_sender(db, parsed.get("sender", ""))
    if policy:
        if policy.policy == "allowlist":
            action, prob, ver = "DELIVER", 0.0, "policy-allowlist"
        else:
            action, prob, ver = "QUARANTINE", 1.0, "policy-blocklist"
        explanation = f"Sender {parsed.get('sender')} is on the {policy.policy}."
    elif not classifier.is_loaded:
        return TriageResponse(action="MODEL_NOT_LOADED", email_id=email_id,
                              spam_probability=0.5, explanation="No model loaded.",
                              indicators=indicators, model_version="none", features=features)
    else:
        result = classifier.predict(parsed["body_text"] + " " + parsed["subject"])
        prob, ver = result["spam_probability"], result["model_version"]
        if prob >= QUARANTINE_THRESH:   action = "QUARANTINE"
        elif prob <= DELIVER_THRESH:    action = "DELIVER"
        else:                           action = "UNCERTAIN"
        explanation = _make_explanation(prob, action, features)

    background_tasks.add_task(
        create_audit, db, email_id, parsed.get("message_id"), parsed.get("sender"),
        parsed.get("subject"), prob, action, ver, indicators, explanation,
        parsed.get("header_hash"), parsed.get("body_hash"), parsed.get("body_text"),
    )
    if action in ("QUARANTINE", "UNCERTAIN"):
        background_tasks.add_task(
            send_alert, action, email_id, prob, explanation,
            parsed.get("subject", ""), parsed.get("sender", ""),
        )

    return TriageResponse(action=action, email_id=email_id, spam_probability=prob,
                          explanation=explanation, indicators=indicators,
                          model_version=ver, features=features)


@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

@app.get("/health", response_model=HealthResponse)
def health(db: Session = Depends(get_db)):
    try:
        db.execute(_models.AuditLog.__table__.select().limit(1)); db_ok = "ok"
    except Exception: db_ok = "error"
    return HealthResponse(status="ok", model_loaded=classifier.is_loaded,
                          model_version=classifier.version if classifier.is_loaded else None, db=db_ok)

@app.post("/triage", response_model=TriageResponse)
def triage(req: TriageRequest, bg: BackgroundTasks, db: Session = Depends(get_db)):
    return _run_triage(req.email_raw, bg, db)

@app.post("/webhook")
async def webhook(request: Request, bg: BackgroundTasks, db: Session = Depends(get_db)):
    """Push from Postfix/Exchange/SendGrid Inbound Parse."""
    ct = request.headers.get("content-type", "")
    if "application/json" in ct:
        body = await request.json(); raw = body.get("email_raw", "")
    else:
        raw = (await request.body()).decode("utf-8", errors="ignore")
    if not raw.strip():
        raise HTTPException(400, "Empty email payload.")
    return _run_triage(raw, bg, db)

@app.post("/ui/triage_file", response_model=TriageResponse)
async def triage_file(file: UploadFile = File(...), bg: BackgroundTasks = BackgroundTasks(),
                      db: Session = Depends(get_db)):
    content  = await file.read()
    filename = file.filename.lower()
    try:
        if filename.endswith(".pdf"):
            raw = "\n".join(p.extract_text() or "" for p in PyPDF2.PdfReader(io.BytesIO(content)).pages)
        elif filename.endswith(".json"):
            raw = _json.dumps(_json.loads(content.decode("utf-8")), indent=2)
        else:
            raw = content.decode("utf-8", errors="ignore")
    except Exception as e:
        raise HTTPException(400, f"Parse error: {e}")
    if not raw.strip():
        raise HTTPException(400, "File is empty.")
    return _run_triage(raw, bg, db)

@app.post("/feedback", response_model=FeedbackResponse)
def feedback(req: FeedbackRequest, db: Session = Depends(get_db)):
    if not get_audit_by_email_id(db, req.email_id):
        raise HTTPException(404, f"email_id {req.email_id} not found.")
    create_feedback(db, req.email_id, req.corrected_label.upper(), req.reason, req.user_id)
    return FeedbackResponse(status="feedback logged and queued for retraining", email_id=req.email_id)

@app.get("/audit/{email_id}", response_model=AuditRecord)
def get_audit(email_id: str, db: Session = Depends(get_db)):
    r = get_audit_by_email_id(db, email_id)
    if not r: raise HTTPException(404, "Not found.")
    return AuditRecord(email_id=r.email_id, message_id=r.message_id, sender=r.sender,
                        subject=r.subject, timestamp=r.timestamp.isoformat(),
                        spam_probability=r.spam_probability, action=r.action,
                        model_version=r.model_version, indicators=r.indicators,
                        explanation=r.explanation, header_hash=r.header_hash, body_hash=r.body_hash)

@app.get("/audit", response_model=list[AuditRecord])
def list_audit(limit: int = 50, db: Session = Depends(get_db)):
    return [AuditRecord(email_id=r.email_id, message_id=r.message_id, sender=r.sender,
                        subject=r.subject, timestamp=r.timestamp.isoformat(),
                        spam_probability=r.spam_probability, action=r.action,
                        model_version=r.model_version, indicators=r.indicators,
                        explanation=r.explanation, header_hash=r.header_hash, body_hash=r.body_hash)
            for r in list_recent_audits(db, limit)]

@app.post("/policy")
def set_policy(req: PolicyRequest, db: Session = Depends(get_db)):
    add_policy_rule(db, req.target, req.policy, req.created_by)
    return {"status": f"{req.policy} applied for {req.target}"}

@app.get("/report")
def report(db: Session = Depends(get_db)):
    from sqlalchemy import func
    stats = db.query(_models.AuditLog.action, func.count()).group_by(_models.AuditLog.action).all()
    return {"actions": {a: c for a, c in stats}}
