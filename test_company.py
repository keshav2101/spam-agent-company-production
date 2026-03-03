"""
test_company.py — Full endpoint verification for company spam agent
Run: python test_company.py  (server must be on :8001)
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
import httpx

BASE = "http://127.0.0.1:8001"
SEP  = "=" * 55

SPAM_RAW = """From: winner@lottery-scam.xyz
Reply-To: collect@fraud.top
Subject: !!! YOU WON 10000 USD !!! CLAIM NOW
Content-Type: text/plain

CONGRATULATIONS! You won! Click http://bit.ly/winprize immediately!
This expires in 5 minutes. Verify your bank account NOW. http://192.168.1.1/claim"""

HAM_RAW = """From: alice@mycompany.com
Subject: Q4 Budget Review Meeting Notes
Content-Type: text/plain

Hi team, please find the meeting notes from the Q4 budget review.
Key decisions: increase RnD by 8%, defer office renovation to Q1. Alice"""

BLOCKED_RAW = "From: info@fraud.top\nSubject: Hello\n\nNormal text here"

def ok(b): return "[PASS]" if b else "[FAIL]"


# 1. Health
print(SEP); print("TEST 1: GET /health")
d = httpx.get(f"{BASE}/health").json()
print(f"  status={d['status']}  model={d['model_loaded']}  ver={d['model_version']}  db={d['db']}")
print(f"  {ok(d['model_loaded'] and d['db'] == 'ok')}")

# 2. Triage SPAM
print(SEP); print("TEST 2: POST /triage  (SPAM email)")
d = httpx.post(f"{BASE}/triage", json={"email_raw": SPAM_RAW}).json()
spam_id = d.get("email_id")
print(f"  action={d['action']}  prob={d['spam_probability']:.4f}  model={d['model_version']}")
print(f"  indicators:  reply_to_mismatch={d['indicators'].get('reply_to_mismatch')}  urgency={d['indicators'].get('urgency_score')}  shortener={d['indicators'].get('url_shortener_detected')}")
print(f"  {ok(d['action'] == 'QUARANTINE')}")

# 3. Triage HAM
print(SEP); print("TEST 3: POST /triage  (HAM email)")
d = httpx.post(f"{BASE}/triage", json={"email_raw": HAM_RAW}).json()
print(f"  action={d['action']}  prob={d['spam_probability']:.4f}")
print(f"  {ok(d['action'] in ('DELIVER', 'UNCERTAIN'))}")

# 4. Policy blocklist
print(SEP); print("TEST 4: POST /policy  (blocklist fraud.top)")
r = httpx.post(f"{BASE}/policy", json={"target": "fraud.top", "policy": "blocklist", "created_by": "admin"})
print(f"  status={r.status_code}  {r.json()}")
print(f"  {ok(r.status_code == 200)}")

# 5. Blocked sender bypasses ML
print(SEP); print("TEST 5: POST /triage  (blocklisted domain — should force QUARANTINE via policy)")
d = httpx.post(f"{BASE}/triage", json={"email_raw": BLOCKED_RAW}).json()
print(f"  action={d['action']}  model={d['model_version']}")
print(f"  {ok(d['action'] == 'QUARANTINE')}")

# 6. Webhook
print(SEP); print("TEST 6: POST /webhook  (raw email push)")
r = httpx.post(f"{BASE}/webhook", content=SPAM_RAW.encode(), headers={"content-type": "text/plain"})
d = r.json()
print(f"  action={d['action']}  prob={d['spam_probability']:.4f}")
print(f"  {ok(d['action'] == 'QUARANTINE')}")

# 7. Feedback
print(SEP); print("TEST 7: POST /feedback")
r = httpx.post(f"{BASE}/feedback", json={"email_id": spam_id, "corrected_label": "HAM", "reason": "test"})
d = r.json()
print(f"  status={r.status_code}  {d.get('status','')}")
print(f"  {ok(r.status_code == 200)}")

# 8. Audit
print(SEP); print("TEST 8: GET /audit/{email_id}")
d = httpx.get(f"{BASE}/audit/{spam_id}").json()
print(f"  action={d.get('action')}  body_hash={str(d.get('body_hash','?'))[:20]}...")
print(f"  {ok(d.get('action') is not None)}")

# 9. Report
print(SEP); print("TEST 9: GET /report  (action breakdown)")
d = httpx.get(f"{BASE}/report").json()
print(f"  {d}")
print(f"  {ok('QUARANTINE' in d.get('actions', {}))}")

print(SEP); print("ALL TESTS DONE")
