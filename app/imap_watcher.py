"""
app/imap_watcher.py — Generic IMAP watcher for company spam agent
Supports any IMAP provider (not Gmail-specific).
Sends SMTP analyst alerts on QUARANTINE/UNCERTAIN.
"""
import imaplib, logging, os, time, uuid
from dotenv import load_dotenv
load_dotenv()

from app.parsing.email_parser  import parse_raw_email
from app.features.extractors   import extract_indicators, indicators_to_features
from app.ml.model              import classifier
from app.db.session            import SessionLocal
from app.db.crud               import create_audit
from app.notify.smtp_notifier  import send_alert

logger = logging.getLogger("company_imap")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

IMAP_HOST    = os.getenv("IMAP_HOST",     "imap.yourcompany.com")
IMAP_PORT    = int(os.getenv("IMAP_PORT", "993"))
IMAP_USER    = os.getenv("IMAP_USER",     "")
IMAP_PASS    = os.getenv("IMAP_PASSWORD", "")
IMAP_INBOX   = os.getenv("IMAP_INBOX",   "INBOX")
LABEL_SPAM   = os.getenv("IMAP_SPAM_FOLDER",   "Quarantine")
LABEL_REVIEW = os.getenv("IMAP_REVIEW_FOLDER",  "Review")
POLL_SECS    = int(os.getenv("POLL_SECONDS", "30"))
Q_THRESH     = float(os.getenv("QUARANTINE_THRESHOLD", "0.90"))
D_THRESH     = float(os.getenv("DELIVER_THRESHOLD",    "0.10"))


def _connect():
    m = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT)
    m.login(IMAP_USER, IMAP_PASS)
    logger.info(f"IMAP connected as {IMAP_USER}")
    return m


def _ensure_folder(m, folder):
    typ, _ = m.select(folder)
    if typ != "OK":
        m.create(folder); logger.info(f"Created IMAP folder: {folder}")


def _move(m, uid, folder):
    m.uid("COPY", uid, folder)
    m.uid("STORE", uid, "+FLAGS", "\\Deleted")
    m.expunge()


def process_unseen(m):
    m.select(IMAP_INBOX)
    _, uids_data = m.uid("SEARCH", None, "UNSEEN")
    uid_list = uids_data[0].split()
    if not uid_list: return
    logger.info(f"{len(uid_list)} new message(s)")
    for uid in uid_list:
        try:
            _, data = m.uid("FETCH", uid, "(RFC822)")
            raw      = data[0][1].decode("utf-8", errors="ignore")
            parsed   = parse_raw_email(raw)
            indics   = extract_indicators(parsed)
            features = indicators_to_features(indics)
            email_id = str(uuid.uuid4())

            if not classifier.is_loaded:
                logger.error("MODEL_NOT_LOADED — skipping label action")
                continue

            res   = classifier.predict(parsed["body_text"] + " " + parsed["subject"])
            prob  = res["spam_probability"]
            ver   = res["model_version"]

            if prob >= Q_THRESH:     action = "QUARANTINE"
            elif prob <= D_THRESH:   action = "DELIVER"
            else:                    action = "UNCERTAIN"

            explanation = (f"p={prob:.2f} action={action} signals={','.join(features) or 'none'}")
            logger.info(f"  [{email_id[:8]}] {action} p={prob:.2f} from={parsed.get('sender','?')[:40]}")

            db = SessionLocal()
            try:
                create_audit(db, email_id, parsed.get("message_id"), parsed.get("sender"),
                             parsed.get("subject"), prob, action, ver, indics, explanation,
                             parsed.get("header_hash"), parsed.get("body_hash"), parsed.get("body_text"))
            finally:
                db.close()

            if action in ("QUARANTINE", "UNCERTAIN"):
                send_alert(action, email_id, prob, explanation,
                           parsed.get("subject",""), parsed.get("sender",""))

            if action == "QUARANTINE":    _move(m, uid, LABEL_SPAM)
            elif action == "UNCERTAIN":   _move(m, uid, LABEL_REVIEW)
            else:                         m.uid("STORE", uid, "+FLAGS", "\\Seen")

        except Exception as e:
            logger.error(f"Failed UID {uid}: {e}")


def run_watcher():
    if not IMAP_USER:
        logger.error("IMAP_USER not set — watcher disabled."); return
    logger.info(f"Company IMAP watcher starting — poll every {POLL_SECS}s")
    backoff = 30
    while True:
        try:
            m = _connect()
            _ensure_folder(m, LABEL_SPAM); _ensure_folder(m, LABEL_REVIEW)
            backoff = 30
            while True:
                process_unseen(m); time.sleep(POLL_SECS)
        except imaplib.IMAP4.abort:
            logger.warning("IMAP aborted — reconnecting…")
        except Exception as e:
            logger.error(f"IMAP error: {e}. Retry in {backoff}s"); time.sleep(backoff)
            backoff = min(backoff * 2, 300)


if __name__ == "__main__":
    run_watcher()
