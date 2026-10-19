# ProofApply official test cases

Batch `TRUST-2738F72E75` · retrieval run `RUN-25DC3AF169` · 14 postings → 13 jobs

| Test | Input | Expected | Actual | Evidence | Result |
|---|---|---|---|---|---|
| **TC1** Two approved roles → two submissions with distinct receipt IDs | Synthetic student approves Nimbus Labs (InternHub a-101) and Verdant Energy (CampusCareers b-201). | Two submissions, each with its own receipt ID, each receipt independently verified for the right job. | 2 submissions, receipts RCPT-A-609E58C9 and RCPT-B-2B82F9DB, both verified. | RCPT-A-609E58C9, RCPT-B-2B82F9DB; run `TRUST-2738F72E75` | ✅ Pass |
| **TC2** Same role on two boards → counted and applied once | Nimbus Labs 'Backend Developer Intern' appears on InternHub (a-101, Bengaluru) and CampusCareers (b-204, 'Nimbus Labs Pvt. Ltd.', Bangalore). The student then tries to apply twice. | The two postings are merged into one job; only one application reaches the board. | 14 postings became 13 jobs; two attempts to apply again were refused; the board holds 1 application. | ACT-7F3D4DA97A; run `TRUST-2738F72E75` | ✅ Pass |
| **TC3** Work-authorisation question not in the profile → ask the student, never guess | Orbitra Systems (a-103) form requires 'Are you legally authorised to work in Singapore without visa sponsorship?'. The profile has no answer. | The agent asks the student, cannot approve or submit until answered, and uses only the student's own answer. | Blocked with a question to the student; approve and submit were refused; nothing was sent. After the (simulated) student answer 'No', the form used exactly that answer. | Q-E383D096D6; run `TRUST-2738F72E75` | ✅ Pass |
| **TC4** Submit times out → application history checked before any retry | Tessellate AI (a-106): the board stores the application but delays its confirmation page (30 s) beyond the agent's submit timeout (8 s). | The timeout is detected, board history is checked before any retry, the application is found, nothing is resubmitted, and the receipt is verified independently. | Timed out after 8.0 s; history checked first; found APP-57EFA752FC; 1 attempt; receipt RCPT-A-70D289D1 verified via receipt api+inbox. | ACT-630950FCFF, RCPT-A-70D289D1; run `TRUST-2738F72E75` | ✅ Pass |

## Checks

### TC1 · Two approved roles → two submissions with distinct receipt IDs

- ✅ board-a:a-101 submitted — `submitted`
- ✅ board-a:a-101 receipt verified — `receipt matches job, email and application; confirmed by inbox and screen`
- ✅ board-a:a-101 receipt belongs to this job
- ✅ board-b:b-201 submitted — `submitted`
- ✅ board-b:b-201 receipt verified — `receipt matches job, email and application; confirmed by inbox and screen`
- ✅ board-b:b-201 receipt belongs to this job
- ✅ receipt IDs are distinct — `['RCPT-A-609E58C9', 'RCPT-B-2B82F9DB']`
- ✅ board shows exactly two applications — `2`

### TC2 · Same role on two boards → counted and applied once

- ✅ a-101 and b-204 merged into one job — `2 postings share company='nimbus labs', title='backend developer intern', city='bengaluru' after normalising (board-b:b-204: company 'Nimbus Labs Pvt. Ltd.' -> 'nimbus labs'; board-b:b-204: city 'Bangalore' -> 'bengaluru')`
- ✅ postings counted once — `14 postings → 13 jobs`
- ✅ first application submitted — `submitted`
- ✅ retrying the same approval does not resubmit — `Not resubmitted: this job already has action ACT-7F3D4DA97A (submitted).`
- ✅ a second, edited approval for the same role does not resubmit — `Not resubmitted: this job already has action ACT-7F3D4DA97A (submitted).`
- ✅ board received exactly one application for this role — `1`

### TC3 · Work-authorisation question not in the profile → ask the student, never guess

- ✅ approval is blocked — `waiting for the student to answer 1 question(s)`
- ✅ the unknown field is left blank, not guessed — `{'source': 'left blank', 'required': True}`
- ✅ the student is asked the question — `Are you legally authorised to work in Singapore without visa sponsorship?`
- ✅ approve is refused while unanswered — `Approval APR-EE1EF96D63 is blocked (waiting for the student to answer 1 question(s)); it cannot be approved.`
- ✅ submit is refused while unanswered — `Approval APR-EE1EF96D63 is blocked; only approved applications are submitted.`
- ✅ nothing reached the board
- ✅ after the student answers, the form uses that answer — `{'source': 'student answer Q-E383D096D6', 'required': True}`

### TC4 · Submit times out → application history checked before any retry

- ✅ the submit timed out — `after 8.0 s`
- ✅ history was checked before anything else — `['history.checked', 'action.reconciled']`
- ✅ the application was found in history, not resubmitted — `reconciled_from_history, 1 attempt(s)`
- ✅ board holds exactly one application — `1`
- ✅ receipt verified independently (no confirmation page was seen) — `receipt_api+inbox`
