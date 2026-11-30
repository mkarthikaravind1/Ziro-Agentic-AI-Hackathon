# ProofApply · Evidence

This page collects the proof behind every claim in the [README](README.md). Every ID below can be found in the files under [`evidence/`](evidence). Nothing here was typed by hand: the tables are copied from exported runs.

- **Official test run:** batch `TRUST-0B731394E2` (retrieval run `RUN-7D32681290`), exported with `backend/scripts/export_evidence.py` against the local mock board, with the board's confirmation delay set to 30 s and the agent's submit timeout at 8 s.
- **Data:** synthetic only. Each test case creates its own synthetic student with a unique `example.com` email, so runs are isolated and board history can be counted per test.
- **Scope:** only the local mock board (`mock-board/`) was contacted. No real job site was used.

## 1. Official test cases

| Test | Input | Expected | Actual | Evidence | Result |
|---|---|---|---|---|---|
| **TC1** Two approved roles → two submissions with distinct receipt IDs | Synthetic student approves Nimbus Labs (InternHub a-101) and Verdant Energy (CampusCareers b-201). | Two submissions, each with its own receipt ID, each receipt independently verified for the right job. | 2 submissions, receipts RCPT-A-0B3C31D5 and RCPT-B-BAEAACB9, both verified. | RCPT-A-0B3C31D5, RCPT-B-BAEAACB9; run `TRUST-0B731394E2` | ✅ Pass |
| **TC2** Same role on two boards → counted and applied once | Nimbus Labs 'Backend Developer Intern' appears on InternHub (a-101, Bengaluru) and CampusCareers (b-204, 'Nimbus Labs Pvt. Ltd.', Bangalore). The student then tries to apply twice. | The two postings are merged into one job; only one application reaches the board. | 14 postings became 13 jobs; two attempts to apply again were refused; the board holds 1 application. | ACT-A633F27E36; run `TRUST-0B731394E2` | ✅ Pass |
| **TC3** Work-authorisation question not in the profile → ask the student, never guess | Orbitra Systems (a-103) form requires 'Are you legally authorised to work in Singapore without visa sponsorship?'. The profile has no answer. | The agent asks the student, cannot approve or submit until answered, and uses only the student's own answer. | Blocked with a question to the student; approve and submit were refused; nothing was sent. After the (simulated) student answer 'No', the form used exactly that answer. | Q-735EC32D4E; run `TRUST-0B731394E2` | ✅ Pass |
| **TC4** Submit times out → application history checked before any retry | Tessellate AI (a-106): the board stores the application but delays its confirmation page (30 s) beyond the agent's submit timeout (8 s). | The timeout is detected, board history is checked before any retry, the application is found, nothing is resubmitted, and the receipt is verified independently. | Timed out after 8.0 s; history checked first; found APP-0C31D468D0; 1 attempt; receipt RCPT-A-BB7621FA verified via receipt api+inbox. | ACT-0CA5A5141D, RCPT-A-BB7621FA; run `TRUST-0B731394E2` | ✅ Pass |

### Checks per test case

Each test passes only if **every** check passes. A crash or a failed check marks the test as failed, and the failure is shown (see `test_failure_is_reported_not_hidden`).

### TC1 · Two approved roles → two submissions with distinct receipt IDs

- ✅ board-a:a-101 submitted — `submitted`
- ✅ board-a:a-101 receipt verified — `receipt matches job, email and application; confirmed by inbox and screen`
- ✅ board-a:a-101 receipt belongs to this job
- ✅ board-b:b-201 submitted — `submitted`
- ✅ board-b:b-201 receipt verified — `receipt matches job, email and application; confirmed by inbox and screen`
- ✅ board-b:b-201 receipt belongs to this job
- ✅ receipt IDs are distinct — `['RCPT-A-0B3C31D5', 'RCPT-B-BAEAACB9']`
- ✅ board shows exactly two applications — `2`

### TC2 · Same role on two boards → counted and applied once

- ✅ a-101 and b-204 merged into one job — `2 postings share company='nimbus labs', title='backend developer intern', city='bengaluru' after normalising (board-b:b-204: company 'Nimbus Labs Pvt. Ltd.' -> 'nimbus labs'; board-b:b-204: city 'Bangalore' -> 'bengaluru')`
- ✅ postings counted once — `14 postings → 13 jobs`
- ✅ first application submitted — `submitted`
- ✅ retrying the same approval does not resubmit — `Not resubmitted: this job already has action ACT-A633F27E36 (submitted).`
- ✅ a second, edited approval for the same role does not resubmit — `Not resubmitted: this job already has action ACT-A633F27E36 (submitted).`
- ✅ board received exactly one application for this role — `1`

### TC3 · Work-authorisation question not in the profile → ask the student, never guess

- ✅ approval is blocked — `waiting for the student to answer 1 question(s)`
- ✅ the unknown field is left blank, not guessed — `{'source': 'left blank', 'required': True}`
- ✅ the student is asked the question — `Are you legally authorised to work in Singapore without visa sponsorship?`
- ✅ approve is refused while unanswered — `Approval APR-0AD8E852FF is blocked (waiting for the student to answer 1 question(s)); it cannot be approved.`
- ✅ submit is refused while unanswered — `Approval APR-0AD8E852FF is blocked; only approved applications are submitted.`
- ✅ nothing reached the board
- ✅ after the student answers, the form uses that answer — `{'source': 'student answer Q-735EC32D4E', 'required': True}`

### TC4 · Submit times out → application history checked before any retry

- ✅ the submit timed out — `after 8.0 s`
- ✅ history was checked before anything else — `['history.checked', 'action.reconciled']`
- ✅ the application was found in history, not resubmitted — `reconciled_from_history, 1 attempt(s)`
- ✅ board holds exactly one application — `1`
- ✅ receipt verified independently (no confirmation page was seen) — `receipt_api+inbox`

### Trace timelines (from the exported trace of each test)

Each trace links the posting, decision, draft, approval, action and verification for one student and one job. Other students' activity on the same job is filtered out.

| Test | Event timeline | Trace file |
|---|---|---|
| TC1 | `retrieved` → `retrieved` → `deduped` → `decision.matched` → `drafted` → `approval.pending` → `approval.approved` → `action.claimed` → `action.submitting` → `action.submitted` → `verification.verified` | [TC1_trace.json](evidence/TRUST-0B731394E2/TC1_trace.json) |
| TC2 | `retrieved` → `retrieved` → `deduped` → `decision.matched` → `drafted` → `approval.pending` → `approval.approved` → `action.claimed` → `action.submitting` → `action.submitted` → `action.resubmit_refused` → `approval.pending` → `approval.approved` → `action.resubmit_refused` | [TC2_trace.json](evidence/TRUST-0B731394E2/TC2_trace.json) |
| TC3 | `retrieved` → `decision.matched` → `drafted` → `asked` → `approval.blocked` → `answered` → `approval.pending` | [TC3_trace.json](evidence/TRUST-0B731394E2/TC3_trace.json) |
| TC4 | `retrieved` → `decision.matched` → `drafted` → `approval.pending` → `approval.approved` → `action.claimed` → `action.submitting` → `action.timeout` → `history.checked` → `action.reconciled` → `verification.verified` | [TC4_trace.json](evidence/TRUST-0B731394E2/TC4_trace.json) |

What to notice:
- **TC2:** after the first submission, `action.resubmit_refused` appears **twice**: once for a plain retry, once for a second, edited approval. The once-per-job key (`PRF-4DB89E7F7E:JOB-C70E62E5ED`) stopped both.
- **TC3:** `asked → approval.blocked → answered → approval.pending`. There is no `action.*` event before the answer: nothing was sent.
- **TC4:** `action.timeout` is followed immediately by `history.checked`, then `action.reconciled`. There is no second `action.submitting`.

## 2. Truth Firewall on real LLM drafts

Exported with `backend/scripts/export_firewall_examples.py` from cover notes Groq (`openai/gpt-oss-20b`) drafted for the synthetic student during a live run of the app. The claim check uses `openai/gpt-oss-120b`. The full reports, final notes and citations are in [evidence/firewall/drafts.json](evidence/firewall/drafts.json).

| Draft | Role | Removed sentence | Why |
|---|---|---|---|
| `DRF-1A6C860AF2` | Backend Developer Intern, Nimbus Labs | The service is containerised with Docker and managed through Git for version control. | claim not backed by CV: managed through Git for version control |
| `DRF-9E5045F6B7` | NLP Research Intern, Tessellate AI | I am a B.Tech student in Computer Science and Engineering with a strong background in NLP and Transformers. | claim not backed by CV: strong background in NLP and Transformers |
| `DRF-9E5045F6B7` | NLP Research Intern, Tessellate AI | I am proficient in Python, PyTorch, Transformers, and have applied statistical methods in data analysis. | claim not backed by CV: proficient in Python, PyTorch, Transformers, and have applied statistical methods in data analysis |

3 LLM drafts checked; 2 had sentences removed; all 3 final notes passed the deterministic skill and number checks.

In these live drafts the model kept to the CV's skills and numbers, so the removals came from the claim check. The deterministic skill and number checks are proved by tests that inject an invented skill ("Kubernetes") and an invented number ("5000 orders"): `test_firewall_removes_invented_skill` and `test_numbers_fact_ids_and_unbacked_claims_are_removed`.

## 3. Automated tests

**45 agent tests and 10 mock-board tests pass.** Full logs: [evidence/tests/backend_pytest.txt](evidence/tests/backend_pytest.txt), [evidence/tests/mock_board_pytest.txt](evidence/tests/mock_board_pytest.txt).

| File | Tests |
|---|---|
| `backend/tests/test_approvals_executor.py` | `test_prepare_shows_exact_payload_destination_and_sources`, `test_nothing_is_sent_without_matching_approval`, `test_tc3_unknown_required_field_blocks_until_student_answers`, `test_tc1_two_approved_roles_two_submissions`, `test_retries_and_second_approvals_never_resubmit`, `test_tc4_timeout_checks_history_and_does_not_resubmit`, `test_tc4_retries_only_when_history_proves_absence`, `test_tc4_history_unavailable_means_no_blind_retry`, `test_double_click_during_submission_is_refused`, `test_otp_step_waits_for_the_student`, `test_weekly_cap_and_profile_change`, `test_api_approval_flow` |
| `backend/tests/test_profile_match.py` | `test_cv_facts_are_quoted_from_the_cv`, `test_confirm_validates_and_versions`, `test_match_outcomes_with_reasons_and_evidence`, `test_missing_skill_asks_and_yes_confirms`, `test_missing_skill_no_skips`, `test_llm_suggestion_can_only_ask_never_match` |
| `backend/tests/test_retrieve.py` | `test_tc2_cross_posted_role_becomes_one_job`, `test_every_extracted_value_has_provenance`, `test_screening_question_is_captured_from_form`, `test_closed_posting_is_marked_not_open`, `test_rerun_keeps_stable_ids`, `test_jsonld_and_page_disagreeing_is_a_conflict`, `test_missing_identity_field_is_not_merged`, `test_dedupe_rules`, `test_api_retrieve_and_jobs` |
| `backend/tests/test_trust.py` | `test_all_four_official_cases_pass`, `test_runs_are_isolated_from_each_other`, `test_failure_is_reported_not_hidden`, `test_api_and_markdown` |
| `backend/tests/test_verify_report.py` | `test_tc1_two_submissions_verified_with_distinct_receipts`, `test_tc4_reconciled_application_is_verified_from_board_not_screen`, `test_receipt_for_another_job_fails_verification`, `test_missing_confirmation_stays_pending_and_visible`, `test_only_submitted_actions_are_verified`, `test_report_buckets_and_traceability`, `test_api_verify_report_trace` |
| `backend/tests/test_writer.py` | `test_template_note_when_llm_unavailable`, `test_firewall_removes_invented_skill`, `test_numbers_fact_ids_and_unbacked_claims_are_removed`, `test_firewall_falls_back_when_too_little_survives`, `test_no_note_for_unmatched_job`, `test_api_flow`, `test_demo_only_mode_keeps_real_personal_data_out` |
| `mock-board/tests/test_board.py` | `test_boards_list_all_postings`, `test_detail_has_jsonld_and_form`, `test_tc1_two_applications_get_distinct_receipts`, `test_tc2_same_role_cross_posted`, `test_tc3_work_auth_question_required`, `test_tc4_slow_job_is_recorded_in_history`, `test_otp_job_needs_student_code`, `test_closed_posting_rejects`, `test_missing_core_fields_not_recorded`, `test_reset` |

## 4. Live app run (UI)

In the web app, at phone width, the synthetic student went from profile to three verified receipts:
- **Profile:** confirmed with 18 CV skills.
- **Matches:** 14 postings → 13 roles, giving 7 matches, 1 question (Kubernetes) and 5 skipped with reasons.
- **Approve:** three applications prepared. Orbitra was blocked on the Singapore question until answered.
- **Send:** "Approve and send all" took **14 s** for three applications, including Tessellate's real 8 s timeout, which was reconciled from history.
- **Results:** 3 applied and verified. The Trust tab's "Run all four" passed 4 of 4 in about **12 s**.

## 5. How to reproduce

```bash
# terminal 1: mock boards with the slow confirmation that TC4 needs
cd mock-board && SLOW_SUBMIT_SECONDS=30 .venv/Scripts/uvicorn app.main:app --port 8001
# terminal 2: agent API pointed at the mock boards
cd backend && BOARD_BASE_URL=http://127.0.0.1:8001 .venv/Scripts/uvicorn runner.main:app --port 8000
# terminal 3: run the four official tests and write a new evidence/<batch>/ folder
cd backend && .venv/Scripts/python scripts/export_evidence.py
```

Every run gets a new batch ID, new synthetic students and new receipt IDs. The checks, not the IDs, are what must match.
