# Mock internship boards

The organisers did not provide a hosted job board, so we built this one. It is a separate FastAPI app that the Internship Application Runner agent scrapes and submits to. All postings and applicants are synthetic.

It serves two boards that use **different page layouts**, so the agent needs one parser per source:

| Board | Listing | Detail | Submit |
|---|---|---|---|
| InternHub (A) | `/board-a` (cards) | `/board-a/jobs/{id}` | `POST /board-a/jobs/{id}/apply` |
| CampusCareers (B) | `/board-b` (table) | `/board-b/postings/{id}` | `POST /board-b/postings/{id}/submit` |

Every detail page also carries schema.org `JobPosting` JSON-LD.

## Scenarios built into the data

| Posting | Purpose | Board behaviour |
|---|---|---|
| any two open jobs | **TC1** | Each submission returns an "Application received" page with a unique receipt ID (`RCPT-A-…` / `RCPT-B-…`) and sends a confirmation email |
| `a-101` and `b-204` | **TC2** | The same Nimbus Labs backend role is posted on both boards. The company is written as "Nimbus Labs" on A and "Nimbus Labs Pvt. Ltd." on B, and the city as "Bengaluru" on A and "Bangalore" on B |
| `a-103` | **TC3** | The form has a required question, "Are you legally authorised to work in Singapore without visa sponsorship?". If it is missing, the board returns 422 and records nothing |
| `a-106` | **TC4** | The application is stored straight away, but the confirmation page waits `SLOW_SUBMIT_SECONDS` (default 30) before it loads. A client with a shorter timeout sees a timeout even though the application went through. `/api/applications` shows the truth |
| `b-203` | Manual step | After submit the board asks for an email OTP (202, `pending_verification`). The code is shown only on the human `/mail` page. `/api/inbox` hides it, so the agent has to hand this step to the student |
| `a-108` | Missing skill | Requires Kubernetes, which the demo CV doesn't have. The agent should ask the student, not assume |
| `b-205` | Closed | The deadline has passed. Submitting returns 410 |
| `a-105` | Skip | The stipend is ₹8,000, below a typical stipend floor |
| `a-107`, `b-202` | Skip | The required skills don't fit a software CV |

## Agent-facing API

- `GET /api/applications?email=…[&job_id=…]` returns the application history. The executor checks it before any retry.
- `GET /api/receipts/{receipt_id}` looks up a single receipt. The verifier uses it.
- `GET /api/inbox?email=…` returns the confirmation emails, with OTP codes redacted.
- `POST /api/admin/reset` clears all applications between test runs. If `MOCK_BOARD_ADMIN_TOKEN` is set, it needs the `X-Admin-Token` header.
- `GET /health`

There are also two human pages: `/applications?email=…` (history) and `/mail?email=…` (mailbox).

## Run

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\uvicorn app.main:app --port 8001 --reload
.venv\Scripts\python -m pytest -q
```

Configuration lives in environment variables; see `.env.example`. Docker uses `Dockerfile`, which binds to `$PORT`, so it runs on Render and Railway as is.
