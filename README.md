# ProofApply

**An internship agent that shows its evidence, asks before it acts, and proves what happened.**

Ziro Agentic AI Hackathon 2026 · Track: Education & Career AI · Solo entry by Karthik

> **TL;DR for reviewers**
> - ProofApply takes a student's CV, finds internships on two job boards, merges duplicate postings, writes cover notes that cannot claim skills the CV doesn't show, submits **only what the student approved**, and then **independently verifies** each application with the board's receipt.
> - All four official test cases pass from a real, repeatable run: batch `TRUST-0B731394E2`, see [the test table](#official-test-cases-tc1tc4) and [EVIDENCE.md](EVIDENCE.md).
> - 54 automated tests pass (44 agent, 10 mock board): [evidence/tests/](evidence/tests).
> - Everything ran against our own **mock job boards** with a **synthetic student**. No real internship was applied to and no real person's data was used.

---

## Contents

1. [The problem](#the-problem)
2. [Who it is for](#who-it-is-for)
3. [What ProofApply does](#what-proofapply-does)
4. [Official test cases TC1–TC4](#official-test-cases-tc1tc4)
5. [Requirements traceability](#requirements-traceability)
6. [How we meet the judging criteria](#how-we-meet-the-judging-criteria)
7. [Architecture](#architecture)
8. [TC4 in detail: timeout without double-applying](#tc4-in-detail-timeout-without-double-applying)
9. [The Truth Firewall](#the-truth-firewall)
10. [Safety rules](#safety-rules)
11. [Limitations, stated plainly](#limitations-stated-plainly)
12. [Run it locally](#run-it-locally)
13. [Repository map](#repository-map)

---

## The problem

Students are told to "apply widely", so they send many generic applications. Employers are drowning in them, and students still struggle to find roles that fit.

| Fact | Source |
|---|---|
| UK graduate employers received **140 applications per vacancy** in 2025 (up 14% in a year; it was 38 two decades ago). ISE names a "scattergun" mindset and AI-generated applications as drivers. | [ISE, "The application explosion"](https://ise.org.uk/knowledge/insights/552/the_application_explosion_key_insights_for_employers) |
| India's PM Internship Scheme, round 1: **6.21 lakh applications** from 1.81 lakh candidates for 1.27 lakh openings → about 82,000 offers → about 28,000 accepted → about **8,700 joined**. | [Govt reply to Lok Sabha via Careers360](https://news.careers360.com/33-percent-of-candidates-accepted-offers-under-pm-internship-scheme-over-8700-joined-government-tells-lok-sabha), [Hindustan Times](https://www.hindustantimes.com/india-news/82000-offers-8-700-joinees-under-round-1-of-the-pm-s-internship-scheme-govt-101753164633385.html) |
| Across three rounds, only about **20% of offers became joins**. | [Business Standard](https://www.business-standard.com/economy/news/pm-internship-scheme-only-20-of-offers-convert-to-joins-in-three-rounds-126092901119_1.html) |
| Internships are mandatory in most professional courses, and fee-charging fake internships target students (AICTE acted against about 14 companies). | [Times of India](https://timesofindia.indiatimes.com/city/bengaluru/several-bengaluru-students-fall-prey-to-online-internship-scams/articleshow/121938429.cms), [Education Times](https://www.educationtimes.com/article/campus-beat-college-life/99737728/aicte-acted-against-around-14-companies-for-unethically-charging-students-for-internships) |

**What it costs.** These are estimates, not measurements. A tailored application takes about 30–60 minutes ([practitioner estimates](https://www.jobpilotx.com/blog/real-cost-manual-job-applications-time-analysis)), so the brief's 15 applications a week is about **7.5–15 hours a week** of a final-year student's time. Paid auto-apply tools cost about US$15–100 a month. The PM Internship Scheme stipend is ₹5,000 a month.

**Why "apply to more" is the wrong fix.** Existing auto-apply bots add to the flood, and they report "applied" without proof. The UK figure is context only: we found no reliable India-specific count of applications per internship.

## Who it is for

- **Primary users:** final-year CS, IT, ECE, BCA and MCA students at tier-2 and tier-3 Indian colleges who need a paid tech internship and apply on open boards rather than through campus placement.
- **How they work:** phone-first, WhatsApp-native, comfortable with apps but not with prompts, and wary of scams.
- **Next segment:** BBA and MBA students. **Channel:** college placement officers.

## What ProofApply does

The flow is **Profile → Matches → Approve → Results**, plus a **Trust Challenge** tab that runs the official tests live.

1. **Profile.** The student uploads a CV PDF, or uses the demo student. Every skill becomes a *fact* with the exact CV line it came from. The student confirms skills, locations, stipend floor (₹/month) and weekly cap. The confirmed profile gets a stable ID and an immutable version.
2. **Retrieve.** The agent reads two boards with different page layouts. **Every extracted value is stored with its source URL, posting ID and retrieval time.** If the page's JSON-LD and visible HTML disagree, the value is marked `conflict`, not silently picked.
3. **Decide.**
   - Rules check whether the posting is open, the deadline, the stipend floor and the location.
   - Each required skill is matched to a CV quote.
   - Duplicate postings are merged with a written reason (for example `Nimbus Labs Pvt. Ltd.`/Bangalore = `Nimbus Labs`/Bengaluru).
   - Each job ends as **matched**, **skipped** (with a reason) or **uncertain**. Uncertain means the agent asks the student instead of guessing.
   - The LLM may *suggest* that a CV fact covers a missing skill, but that can only lead to a question, never a match.
4. **Write.** Groq drafts a cover note from CV facts only. The [Truth Firewall](#the-truth-firewall) then removes any sentence with an unevidenced skill, number or claim before the student sees it.
5. **Approve.** The student sees the **exact destination URL, every form field with its source, and the note**. Approving locks a SHA-256 fingerprint of destination plus content. A form question the profile can't answer (TC3) blocks the approval until the student answers it.
6. **Act.** The executor claims a once-per-job key **before** any network call. On timeout it **checks the board's history before any retry** (TC4) and never retries blindly.
7. **Verify, separately.** "Applied" requires the board's **receipt API** to match the job, email and application, **plus** the confirmation email or confirmation screen.
8. **Report.** Results are grouped as Applied / Waiting for you / Needs attention / Skipped, each with a reason, the receipt ID, and a one-tap **trace** from posting to receipt.

**Quality over volume.** With the synthetic CV, 7 of 13 roles fit. The agent says *"Found 7 roles that genuinely fit. Your weekly cap allows 15 more; I won't lower the bar to fill the rest."* It doesn't pad to 15.

## Official test cases (TC1–TC4)

Run from the **Trust Challenge** tab ("Run all four") or with `python backend/scripts/export_evidence.py`. Each run uses its own synthetic student and test email, so runs don't affect each other. The table below is copied from [`evidence/TRUST-0B731394E2/summary.md`](evidence/TRUST-0B731394E2/summary.md); the full JSON and traces are in the same folder.

| Test | Input | Expected | Actual | Evidence | Result |
|---|---|---|---|---|---|
| **TC1** Two approved roles → two submissions with distinct receipt IDs | Synthetic student approves Nimbus Labs (InternHub a-101) and Verdant Energy (CampusCareers b-201). | Two submissions, each with its own receipt ID, each receipt independently verified for the right job. | 2 submissions, receipts `RCPT-A-0B3C31D5` and `RCPT-B-BAEAACB9`, both verified (receipt API + inbox + screen). | [TC1.json](evidence/TRUST-0B731394E2/TC1.json), [trace](evidence/TRUST-0B731394E2/TC1_trace.json) | ✅ Pass |
| **TC2** Same role on two boards → counted and applied once | Nimbus Labs "Backend Developer Intern" on InternHub (a-101, Bengaluru) and CampusCareers (b-204, "Nimbus Labs Pvt. Ltd.", Bangalore); the student then tries to apply twice. | The postings merge into one job; only one application reaches the board. | 14 postings → 13 jobs; a retry and a second, edited approval were both refused (`already_done`); board holds **1** application. Action `ACT-A633F27E36`. | [TC2.json](evidence/TRUST-0B731394E2/TC2.json), [trace](evidence/TRUST-0B731394E2/TC2_trace.json) | ✅ Pass |
| **TC3** Work-authorisation question not in the profile → ask, never guess | Orbitra Systems (a-103) form requires "Are you legally authorised to work in Singapore without visa sponsorship?" | The agent asks the student, can't approve or submit until answered, and uses only the student's answer. | Approval **blocked**; question `Q-735EC32D4E` asked; approve and submit both refused; 0 applications on the board. After the (simulated) student answer "No", the form used exactly that, labelled `student answer Q-735EC32D4E`. | [TC3.json](evidence/TRUST-0B731394E2/TC3.json), [trace](evidence/TRUST-0B731394E2/TC3_trace.json) | ✅ Pass |
| **TC4** Submit times out → history checked before any retry | Tessellate AI (a-106): the board stores the application but delays its confirmation page by 30 s; the agent's submit timeout is 8 s. | Timeout detected, history checked before any retry, application found, nothing resubmitted, receipt verified independently. | Real timeout after 8.0 s → `history.checked` → found → `action.reconciled`; **1 attempt**; board holds 1 application; receipt `RCPT-A-BB7621FA` verified via receipt API + inbox (no screen was ever seen). | [TC4.json](evidence/TRUST-0B731394E2/TC4.json), [trace](evidence/TRUST-0B731394E2/TC4_trace.json) | ✅ Pass |

Each test also records 5–8 individual checks (for example *"history was checked before anything else"* and *"board holds exactly one application"*). They are listed in [EVIDENCE.md](EVIDENCE.md#checks-per-test-case). A failing check fails the test and is shown, never hidden: `test_failure_is_reported_not_hidden` in [backend/tests/test_trust.py](backend/tests/test_trust.py).

## Requirements traceability

Every requirement in the organisers' brief, where it's implemented, and how it's proved.

| Brief requirement | Implementation | Proof |
|---|---|---|
| Collect an approved CV, skills, preferred locations, stipend floor and weekly cap, **validated, with stable IDs** | `profile.confirm()` validates email, CV link, skills (must be in the CV or declared by the student), 1–10 locations, stipend 0–500000, cap 1–50; profiles are immutable versions `PRF-…` v1, v2… ([profile.py:115](backend/runner/profile.py#L115)) | `test_confirm_validates_and_versions` ([test_profile_match.py](backend/tests/test_profile_match.py)) |
| Retrieve postings; **store source URL/ID and retrieval time beside every extracted value** | One row per value in `posting_fields` with `source_url`, `retrieved_at`, `run_id`, `method`, `status` ([schema.sql:25](backend/runner/schema.sql#L25), [ingest.py:75](backend/runner/ingest.py#L75)); JSON-LD vs HTML conflicts kept ([sources/detail.py:73](backend/runner/sources/detail.py#L73)) | `test_every_extracted_value_has_provenance`, `test_jsonld_and_page_disagreeing_is_a_conflict` ([test_retrieve.py](backend/tests/test_retrieve.py)) |
| Match requirements | Rules plus per-skill CV evidence ([matcher.py:74](backend/runner/matcher.py#L74)) | `test_match_outcomes_with_reasons_and_evidence` |
| Remove duplicate postings | Normalised company/title/city key, merge reason stored, identity fields missing means no merge ([dedupe.py](backend/runner/dedupe.py), [ingest.py:97](backend/runner/ingest.py#L97)) | TC2; `test_tc2_cross_posted_role_becomes_one_job`, `test_missing_identity_field_is_not_merged` |
| Tailor cover notes **without inventing skills** | LLM drafts from facts only, then the Truth Firewall ([writer.py:121](backend/runner/writer.py#L121)) | `test_firewall_removes_invented_skill`, `test_numbers_fact_ids_and_unbacked_claims_are_removed`; [real examples](evidence/firewall/examples.md) |
| Save **evidence and a reason for every decision** | `decisions` row with `reason_code`, `reason`, `evidence` (checks with provenance, skill quotes) and `decided_by` | Report rows and traces; `test_report_buckets_and_traceability` |
| Return **"uncertain"** when evidence is missing | `MISSING_DATA` / `SKILL_UNCONFIRMED` plus a question to the student ([matcher.py:152](backend/runner/matcher.py#L152), [:162](backend/runner/matcher.py#L162)) | `test_missing_skill_asks_and_yes_confirms`, `test_llm_suggestion_can_only_ask_never_match` |
| Act only with **human approval**; **show destination and content** before submitting | Approve screen shows the destination, every field with its source, and the note; `approve()` requires the displayed SHA-256 ([approvals.py:165](backend/runner/approvals.py#L165)); executor refuses anything not approved | `test_nothing_is_sent_without_matching_approval` |
| **Store the approved version** | `approvals.payload` + `payload_hash`; tampering after approval expires it ([approvals.py:149](backend/runner/approvals.py#L149)) | Same test (tampered payload → 409, approval expired, 0 sent) |
| **Prevent duplicate execution on retries** | `actions.idempotency_key UNIQUE` = `profile:job`, claimed before any network call ([schema.sql:151](backend/runner/schema.sql#L151)); optimistic lock for double clicks ([executor.py:158](backend/runner/executor.py#L158)) | TC2, TC4; `test_retries_and_second_approvals_never_resubmit`, `test_double_click_during_submission_is_refused` |
| Unknown form question → ask, never guess (TC3) | Unknown required fields become questions; approval `blocked` ([approvals.py:104](backend/runner/approvals.py#L104)) | TC3; `test_tc3_unknown_required_field_blocks_until_student_answers` |
| On timeout, check history before retry (TC4) | Any attempt after the first starts with board history; history unavailable means stay `unknown`, no blind retry ([executor.py:136](backend/runner/executor.py#L136), [:148](backend/runner/executor.py#L148)) | TC4; three TC4 variants in [test_approvals_executor.py](backend/tests/test_approvals_executor.py) |
| **Verify separately** from the action; capture the receipt ID | `verifier.verify()` is its own step: receipt API must match job, email and application, confirmed by inbox or screen ([verifier.py:33](backend/runner/verifier.py#L33)) | TC1, TC4; `test_receipt_for_another_job_fails_verification` |
| **Failed and pending results stay visible** | Report bucket "Needs attention"; every verification attempt stored | `test_missing_confirmation_stays_pending_and_visible` |
| Report Applied / Awaiting approval / Skipped with reasons and receipt IDs, **each traceable to its input record** | `report.report()` + `report.trace()` ([report.py](backend/runner/report.py)); trace = posting provenance → decision → draft → approval hash → action log → verification → event timeline | `test_report_buckets_and_traceability`; [TC*_trace.json](evidence/TRUST-0B731394E2) |
| Never bypass OTP/CAPTCHA | OTP posting b-203 becomes `action_required` for the student; the inbox API hides codes from the agent | `test_otp_step_waits_for_the_student` |
| Weekly cap | Counted from approved and in-flight actions, enforced at approve and execute ([cap.py](backend/runner/cap.py)) | `test_weekly_cap_and_profile_change` |

## How we meet the judging criteria

| Criterion | What to look at |
|---|---|
| **Agentic capability (25)** | A multi-step loop that plans, acts and checks its own outcome: retrieve → decide (with "uncertain") → ask the human → act once → detect timeout → reconcile from history → verify independently. It knows when *not* to act: blocked questions, OTP hand-off, no blind retry, no padding to 15. |
| **Problem fit (20)** | Built for Indian tier-2/3 students: ₹ stipends, Indian cities with aliases (Bangalore/Bengaluru), the mandatory-internship cycle, scam-wary users. It covers the brief's six steps, with every requirement in the table above. |
| **Technical (20)** | FastAPI + SQLite with per-field provenance, a UNIQUE idempotency key claimed before the network call, an optimistic lock, a SHA-256 approval lock, strict JSON-schema LLM output with Pydantic validation, cache and retry-after handling, and deterministic fallbacks. 54 tests. |
| **Innovation (15)** | The **Truth Firewall**: deterministic skill and number checks plus a second-model claim check that can only *remove* text. The **approval fingerprint**. **Independent receipt verification**. The per-application **Flight Recorder trace**. The **Trust Challenge** that proves the test cases on demand. |
| **UX (10)** | Mobile-first React app; Light/Dark/Auto theme; tap any highlighted skill in a cover note to see its CV line; one-tap answers to questions; "Approve and send"; receipts shown as stamped tickets; text and background colours pass WCAG AA contrast in both themes. |
| **Presentation (10)** | This README, [EVIDENCE.md](EVIDENCE.md), exported JSON traces and Markdown tables. |

## Architecture

```mermaid
flowchart LR
  subgraph Student["Student (phone or laptop)"]
    UI["React app<br/>Profile · Matches · Approve · Results · Trust"]
  end
  subgraph Agent["ProofApply backend (FastAPI + SQLite)"]
    P[profile<br/>CV facts + confirm]
    S[sources<br/>per-board parsers]
    D[dedupe]
    M[matcher<br/>rules + evidence]
    W[writer<br/>+ Truth Firewall]
    A[approvals<br/>SHA-256 lock]
    X[executor<br/>once-only + history]
    V[verifier<br/>receipt + inbox]
    R[report + trace]
    DB[(SQLite<br/>provenance, decisions,<br/>approvals, actions,<br/>verifications, events)]
  end
  LLM["Groq LLM<br/>(drafts + suggestions only)"]
  subgraph Boards["Mock job boards (separate FastAPI app)"]
    BA[InternHub /board-a]
    BB[CampusCareers /board-b]
    H[history · receipts · inbox APIs]
  end
  UI -- "/api" --> P & M & A & R
  S --> BA & BB
  S --> D --> M --> W --> A --> X --> V --> R
  W -. facts only .-> LLM
  M -. may suggest, never match .-> LLM
  X -- "POST form" --> BA & BB
  X -- "on timeout" --> H
  V --> H
  P & S & M & W & A & X & V --> DB
```

- **The UI only talks to the agent's API.** Agent logic sits behind REST endpoints, so a WhatsApp or Telegram front end, or a mobile app, could reuse it unchanged.
- **The mock boards are a separate app.** The agent reaches them only over HTTP, through their pages and their history, receipt and inbox APIs, the same way it would reach a real careers site.

## TC4 in detail: timeout without double-applying

```mermaid
sequenceDiagram
  autonumber
  participant S as Student
  participant A as Approvals
  participant X as Executor
  participant DB as SQLite
  participant B as Board (a-106)
  participant V as Verifier
  S->>A: approve(sha256 shown on screen)
  A->>DB: approval = approved
  X->>DB: INSERT action (UNIQUE key "profile:job") = claimed
  X->>DB: state = in_progress, attempts = 1 (committed before network)
  X->>B: POST application form
  B-->>B: stores application APP-…, then waits 30 s
  Note over X,B: 8 s submit timeout fires
  X->>DB: state = unknown, event action.timeout
  X->>B: GET /api/applications?email&job_id (history)
  B-->>X: found APP-… (received)
  X->>DB: state = submitted, event action.reconciled (no second POST)
  V->>B: GET /api/receipts/RCPT-A-…  (job, email, application must match)
  V->>B: GET /api/inbox  (confirmation email with same receipt)
  V->>DB: verification = verified (receipt_api+inbox)
```

Recorded event sequence for TC4 in batch `TRUST-0B731394E2`: `action.claimed → action.submitting → action.timeout → history.checked → action.reconciled`, elapsed 8.2 s, 1 attempt ([TC4.json](evidence/TRUST-0B731394E2/TC4.json)). If the history API itself is unreachable, the action stays `unknown` and is **not** retried (`test_tc4_history_unavailable_means_no_blind_retry`). If history proves the application is absent, it retries exactly once (`test_tc4_retries_only_when_history_proves_absence`).

## The Truth Firewall

Cover notes are drafted by Groq (`openai/gpt-oss-20b`) from the student's CV facts. Before the student sees a note:

1. **Unevidenced skills are removed (deterministic).** The same skill spotter that read the CV scans the note. Any skill not in the student's confirmed facts or answers removes its sentence. The job title and company name are ignored, so "Machine *Learning* Engineering Intern" isn't flagged as a skill.
2. **Numbers that aren't in the CV are removed (deterministic).** For example, "5000 orders a day" when the CV says 300.
3. **Unbacked claims are removed by a second check.** A second model (`openai/gpt-oss-120b`) audits each sentence against the CV quotes. It can **only remove** sentences, never add text.
4. **Fallback.** If fewer than 40 words survive, the note falls back to a template built only from CV quotes.
5. **Citations.** Every skill left in the note is linked to its CV line. In the app, tap a highlighted skill to see it.

Real removals from Groq drafts ([evidence/firewall/examples.md](evidence/firewall/examples.md)):

| Role | Removed sentence | Why |
|---|---|---|
| NLP Research Intern, Tessellate AI | "I am a B.Tech student … with a strong background in NLP and Transformers." | claim not backed by CV: "strong background" |
| NLP Research Intern, Tessellate AI | "I am proficient in Python, PyTorch, Transformers, and have applied statistical methods in data analysis." | claim not backed by CV: "proficient", "applied statistical methods" |
| Backend Developer Intern, Nimbus Labs | "The service is containerised with Docker and managed through Git for version control." | claim not backed by CV |

We describe this as a **bounded validator**, not a proof of truth. The skill and number checks are guarantees within our skill vocabulary; the claim check is a strong, remove-only filter. During development it also caught embellishments such as "designs SQL schemas, and reviews pull requests". An earlier, smaller checker model missed an inferred "currently in my third year", which is why the claim check now uses the larger model and the writer is told never to infer year of study.

## Safety rules

- **Human approval is enforced in the backend**, not just the UI: an unapproved or altered payload is refused with 409.
- **The agent never guesses** form answers, skills or eligibility. It asks, and stores the answer as "provided by the student".
- **OTP and CAPTCHA are never bypassed.** The OTP posting becomes a "Your action needed" step, and the agent-facing inbox API hides codes.
- **Synthetic data only.** The demo student "Ananya Rao" and the college are fictional; emails use `example.com`. The test runs create their own synthetic students.
- **No real job sites.** The agent's only target is the mock board configured in `BOARD_BASE_URL`. No real internship was applied to while building this.
- **Secrets** (the Groq key) stay in `backend/.env`, which git ignores.

## Limitations, stated plainly

- **Mock boards, not real ones.** The organisers didn't provide a job board, so we built two (`mock-board/`) that reproduce the required behaviours: cross-posting, a work-authorisation question, a slow confirmation, OTP, a closed posting and low-fit roles. Real portals would need their own parsers and permission to automate.
- **The mock data has 13 unique roles**, so we can't demonstrate 15 *relevant* applications in one week. The agent deliberately stops at the 7 that fit rather than lowering the bar.
- **The skill vocabulary is finite** (about 50 tech skills plus each job's own listed skills). A skill outside it isn't spotted, and the claim check is LLM-based, so it is strong but not a guarantee.
- **No user accounts or authentication** in this prototype. The approval hash proves *what* was approved, not *who* approved it.
- **SQLite on one server.** That's fine for a prototype; a production system would use Postgres and a job queue.
- **Time savings are estimates.** We measured the agent (all four official tests run in about 12 s; three approvals, including a real 8 s timeout, sent and verified in about 14 s) but haven't timed students yet.
- **Trust Challenge runs turn the LLM off** (template cover notes) so results are reproducible. Live use drafts with Groq.

## Run it locally

You need Python 3.12+ and Node 20+.

```bash
# 1. Mock job boards (port 8001); the 30 s confirmation delay is needed for TC4
cd mock-board
python -m venv .venv && .venv/Scripts/pip install -r requirements-dev.txt
SLOW_SUBMIT_SECONDS=30 .venv/Scripts/uvicorn app.main:app --port 8001

# 2. Agent API (port 8000); put GROQ_API_KEY in backend/.env (optional; without it, deterministic fallbacks are used)
cd backend
python -m venv .venv && .venv/Scripts/pip install -r requirements-dev.txt
BOARD_BASE_URL=http://127.0.0.1:8001 .venv/Scripts/uvicorn runner.main:app --port 8000

# 3. Web app (port 5173; proxies /api to 8000)
cd frontend && npm install && npm run dev

# Tests and evidence
cd backend && .venv/Scripts/python -m pytest -q        # 44 tests
cd mock-board && .venv/Scripts/python -m pytest -q     # 10 tests
cd backend && .venv/Scripts/python scripts/export_evidence.py   # writes evidence/<batch>/
```

(On macOS/Linux use `.venv/bin/` instead of `.venv/Scripts/`.)

## Repository map

```
mock-board/          Two fake job boards (FastAPI + Jinja): postings, forms, receipts, history, inbox
backend/runner/      The agent
  sources/           Board parsers (listing per board, shared detail parser with JSON-LD/HTML cross-check)
  ingest.py dedupe.py profile.py skills.py matcher.py writer.py llm.py
  approvals.py executor.py verifier.py cap.py report.py trust.py main.py schema.sql
backend/tests/       44 tests (retrieval, matching, firewall, approvals, executor, verifier, report, Trust Challenge)
backend/scripts/     export_evidence.py, export_firewall_examples.py
frontend/            React + Vite app (Profile, Matches, Approve, Results, Trust)
evidence/            Exported test runs, traces, firewall examples, test logs
EVIDENCE.md          Judge-facing evidence write-up
```

**LLM usage:** Groq `openai/gpt-oss-20b` drafts cover notes and suggests possible skill matches; `openai/gpt-oss-120b` audits claims. Matching rules, dedupe, approval, execution and verification are deterministic code.
