# Company Spam Detection Agent

**Stack:** Python 3.11 · FastAPI · scikit-learn · PostgreSQL · Docker Compose  
**For:** Corporate mailboxes, internal servers, on-prem/private cloud

---

## Architecture
```mermaid
flowchart LR
  MailServer[Corporate IMAP\nor Webhook push] -->|poll/push| Watcher
  Watcher[imap_watcher.py] --> Parser[email_parser.py]
  Parser --> Features[features/extractors.py\nURL · Reply-To · Urgency]
  Features --> ML[ml/model.py\nLinearSVC + CalibratedCV]
  ML --> Policy{Threshold\n0.90 / 0.10}
  Policy -->|QUARANTINE| IMAPSpam[IMAP Quarantine folder]
  Policy -->|UNCERTAIN| IMAPReview[IMAP Review folder]
  Policy -->|DELIVER| Seen[Mark Seen]
  ML --> DB[(PostgreSQL\naudit_log\nfeedback_log\npolicy_rules)]
  ML --> SMTP[SMTP Alert\n→ security team]
  FastAPI[FastAPI :8000] --> ML & DB
  FastAPI --> Webhook[POST /webhook\nPostfix/Exchange push]
```

---

## Quick Start

```bash
cd spam_agent_company

# 1. Install deps (local dev)
python -m pip install -r requirements.txt

# 2. Copy & configure environment
copy .env.example .env
# Edit .env: set IMAP_*, SMTP_*, DATABASE_URL

# 3. Train initial model
python -m app.ml.train

# 4. Start API (local, SQLite-only mode for testing)
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

## Docker (Full Stack with Postgres)

```bash
copy .env.example .env
# Edit .env with your settings

docker compose up --build -d
docker compose logs -f
open http://localhost:8000
```

---

## Endpoints

| Method | URL | Description |
|---|---|---|
| `GET` | `/` | Dashboard UI |
| `GET` | `/health` | Model + DB status |
| `POST` | `/triage` | Classify raw email |
| `POST` | `/webhook` | Push from Postfix/Exchange |
| `POST` | `/ui/triage_file` | Upload .eml/.pdf/.txt |
| `POST` | `/feedback` | Submit label correction |
| `POST` | `/policy` | Add allowlist/blocklist rule |
| `GET` | `/audit/{email_id}` | Single audit record |
| `GET` | `/audit?limit=50` | Recent audit records |
| `GET` | `/report` | Action breakdown stats |

---

## IMAP Configuration

Works with any IMAP server. In `.env`:
```env
IMAP_HOST=mail.yourcompany.com   # or outlook.office365.com
IMAP_PORT=993
IMAP_USER=spam-filter@yourcompany.com
IMAP_PASSWORD=yourpassword
```

Start the watcher separately:
```bash
python -m app.imap_watcher
```

## Webhook Integration

### Postfix (milter style)
```bash
# In /etc/postfix/main.cf add:
# smtpd_milters = inet:spam-agent-host:8000
# Forward emails as HTTP POST to /webhook
curl -X POST http://your-server:8000/webhook \
  -H "Content-Type: text/plain" \
  --data-binary @email.eml
```

### Exchange transport rule
Set "Redirect to" → webhook URL via HubTransport custom connector.

---

## Seed Dataset & Training

```bash
# Download SpamAssassin public corpus
# https://spamassassin.apache.org/old/publiccorpus/
mkdir -p data/spam data/ham
tar -xjf 20030228_spam.tar.bz2     -C data/spam --strip-components=1
tar -xjf 20030228_easy_ham.tar.bz2 -C data/ham  --strip-components=1

python -m app.ml.train
# → model_registry/model_vYYYYMMDD_HHMMSS.pkl
```

---

## File Structure

```
spam_agent_company/
├── app/
│   ├── main.py                  # All FastAPI endpoints
│   ├── imap_watcher.py          # Generic IMAP polling loop
│   ├── notify/smtp_notifier.py  # HTML analyst email alerts
│   ├── features/extractors.py   # Risk indicators
│   ├── parsing/email_parser.py  # MIME/HTML + SHA-256 hash
│   ├── ml/model.py + train.py   # ML inference + retrain
│   ├── db/models.py + crud.py   # SQLAlchemy + Postgres CRUD
│   └── templates/index.html     # Dashboard
├── model_registry/
├── data/spam/ data/ham/
├── requirements.txt
├── .env.example
├── Dockerfile
├── docker-compose.yml
└── README.md
```
