"""
app/notify/smtp_notifier.py — HTML analyst alert emails for company agent
"""
import smtplib, os, logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

logger = logging.getLogger("smtp_notifier")

SMTP_HOST       = os.getenv("SMTP_HOST",       "smtp.yourcompany.com")
SMTP_PORT       = int(os.getenv("SMTP_PORT",  "587"))
SMTP_USER       = os.getenv("SMTP_USER",       "spam-agent@yourcompany.com")
SMTP_PASSWORD   = os.getenv("SMTP_PASSWORD",   "changeme")   # never logged
SMTP_FROM       = os.getenv("SMTP_FROM",       SMTP_USER)
ALERT_RECIPIENT = os.getenv("ALERT_RECIPIENT", "security@yourcompany.com")


def send_alert(action, email_id, probability, explanation,
               subject="(unknown)", sender="(unknown)"):
    if not SMTP_HOST or SMTP_HOST == "smtp.yourcompany.com":
        logger.debug("SMTP not configured — skipping alert.")
        return
    try:
        color = "#c0392b" if action == "QUARANTINE" else "#e67e22"
        badge = "⛔ QUARANTINED" if action == "QUARANTINE" else "⚠️ UNDER REVIEW"
        html  = f"""<html><body style="font-family:Arial;background:#f4f4f4;padding:20px;">
          <div style="background:#fff;border-radius:8px;padding:24px;max-width:600px;
                      margin:auto;border-left:6px solid {color};">
            <h2 style="color:{color};margin-top:0;">{badge}</h2>
            <table style="width:100%;border-collapse:collapse;">
              <tr><td style="color:#666;width:140px;padding:6px 0;">ID</td><td style="font-family:monospace;">{email_id}</td></tr>
              <tr><td style="color:#666;padding:6px 0;">From</td><td>{sender}</td></tr>
              <tr><td style="color:#666;padding:6px 0;">Subject</td><td>{subject}</td></tr>
              <tr><td style="color:#666;padding:6px 0;">Spam prob.</td><td><strong>{probability*100:.1f}%</strong></td></tr>
              <tr><td style="color:#666;padding:6px 0;vertical-align:top;">Explanation</td><td>{explanation}</td></tr>
            </table>
          </div></body></html>"""
        msg = MIMEMultipart("alternative")
        msg["Subject"] = f"[SpamAgent] {action}: {subject}"
        msg["From"]    = SMTP_FROM
        msg["To"]      = ALERT_RECIPIENT
        msg.attach(MIMEText(html, "html"))
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as s:
            s.ehlo(); s.starttls(); s.login(SMTP_USER, SMTP_PASSWORD)
            s.sendmail(SMTP_FROM, [ALERT_RECIPIENT], msg.as_string())
        logger.info(f"Alert sent to {ALERT_RECIPIENT} for email_id={email_id}")
    except Exception as e:
        logger.error(f"SMTP alert failed: {e}")
