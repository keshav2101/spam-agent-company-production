"""
app/db/models.py — SQLAlchemy ORM models for company spam agent (Postgres)
"""
import uuid
from datetime import datetime
from sqlalchemy import Column, String, Float, DateTime, Text, Boolean, JSON

from .session import Base


def _uuid():
    return str(uuid.uuid4())


class AuditLog(Base):
    __tablename__ = "audit_log"

    id               = Column(String, primary_key=True, default=_uuid)
    email_id         = Column(String, unique=True, index=True)
    message_id       = Column(String, index=True, nullable=True)
    sender           = Column(String, nullable=True)
    subject          = Column(String, nullable=True)
    timestamp        = Column(DateTime, default=datetime.utcnow)
    spam_probability = Column(Float)
    action           = Column(String)
    model_version    = Column(String)
    indicators       = Column(JSON, nullable=True)
    explanation      = Column(Text)
    header_hash      = Column(String, nullable=True)
    body_hash        = Column(String, nullable=True)
    body_text        = Column(Text, nullable=True)


class FeedbackLog(Base):
    __tablename__ = "feedback_log"

    id               = Column(String, primary_key=True, default=_uuid)
    email_id         = Column(String, index=True)
    corrected_label  = Column(String)
    reason           = Column(Text, nullable=True)
    user_id          = Column(String, nullable=True)
    timestamp        = Column(DateTime, default=datetime.utcnow)


class RetrainQueue(Base):
    __tablename__ = "retrain_queue"

    id                = Column(String, primary_key=True, default=_uuid)
    email_id          = Column(String, index=True)
    label             = Column(String)
    body_text         = Column(Text)
    source            = Column(String)
    used_in_training  = Column(Boolean, default=False)
    timestamp         = Column(DateTime, default=datetime.utcnow)


class PolicyRule(Base):
    """Allowlist / blocklist entries for senders and domains."""
    __tablename__ = "policy_rules"

    id         = Column(String, primary_key=True, default=_uuid)
    target     = Column(String, index=True)     # email or domain
    policy     = Column(String)                  # allowlist | blocklist
    created_by = Column(String, nullable=True)
    timestamp  = Column(DateTime, default=datetime.utcnow)
