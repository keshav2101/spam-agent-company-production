"""
app/db/crud.py — All database operations for company spam agent
"""
import os
from typing import Optional
from sqlalchemy.orm import Session
from .models import AuditLog, FeedbackLog, RetrainQueue, PolicyRule

STORE_BODY = os.getenv("STORE_BODY_TEXT", "false").lower() == "true"


def create_audit(db, email_id, message_id, sender, subject,
                 spam_probability, action, model_version,
                 indicators, explanation, header_hash, body_hash, body_text=None):
    record = AuditLog(
        email_id=email_id, message_id=message_id, sender=sender, subject=subject,
        spam_probability=spam_probability, action=action, model_version=model_version,
        indicators=indicators, explanation=explanation,
        header_hash=header_hash, body_hash=body_hash,
        body_text=body_text if STORE_BODY else None,
    )
    db.add(record); db.commit(); db.refresh(record)
    return record


def get_audit_by_email_id(db: Session, email_id: str) -> Optional[AuditLog]:
    return db.query(AuditLog).filter(AuditLog.email_id == email_id).first()


def list_recent_audits(db: Session, limit: int = 50):
    return db.query(AuditLog).order_by(AuditLog.timestamp.desc()).limit(limit).all()


def create_feedback(db, email_id, corrected_label, reason, user_id):
    record = FeedbackLog(email_id=email_id, corrected_label=corrected_label,
                         reason=reason, user_id=user_id)
    db.add(record); db.commit(); db.refresh(record)
    audit = db.query(AuditLog).filter(AuditLog.email_id == email_id).first()
    if audit and audit.body_text:
        enqueue_retrain(db, email_id, corrected_label, audit.body_text, "feedback")
    return record


def enqueue_retrain(db, email_id, label, body_text, source="feedback"):
    record = RetrainQueue(email_id=email_id, label=label, body_text=body_text,
                          source=source, used_in_training=False)
    db.add(record); db.commit(); db.refresh(record)
    return record


def get_untrained_samples(db: Session):
    return db.query(RetrainQueue).filter(RetrainQueue.used_in_training == False).all()


def mark_samples_trained(db: Session, ids: list):
    db.query(RetrainQueue).filter(RetrainQueue.id.in_(ids)).update(
        {"used_in_training": True}, synchronize_session=False)
    db.commit()


def add_policy_rule(db, target, policy, created_by=None):
    rule = PolicyRule(target=target, policy=policy, created_by=created_by)
    db.add(rule); db.commit(); db.refresh(rule)
    return rule


def get_policy_for_sender(db: Session, sender: str):
    domain = sender.split("@")[-1] if "@" in sender else sender
    return (db.query(PolicyRule)
              .filter(PolicyRule.target.in_([sender, domain]))
              .first())
