-- Retrieval ---------------------------------------------------------------

CREATE TABLE IF NOT EXISTS runs (
    run_id      TEXT PRIMARY KEY,
    kind        TEXT NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('running', 'completed', 'failed')),
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    summary     TEXT
);

CREATE TABLE IF NOT EXISTS postings (
    posting_id    TEXT PRIMARY KEY,              -- "<source>:<external id>", stable across runs
    source        TEXT NOT NULL,
    external_id   TEXT NOT NULL,
    url           TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    retrieved_at  TEXT NOT NULL,
    run_id        TEXT NOT NULL REFERENCES runs(run_id),
    fetch_status  TEXT NOT NULL CHECK (fetch_status IN ('ok', 'error')),
    fetch_error   TEXT
);

-- One row per extracted value, each with its own provenance.
CREATE TABLE IF NOT EXISTS posting_fields (
    posting_id   TEXT NOT NULL REFERENCES postings(posting_id),
    field        TEXT NOT NULL,
    value        TEXT,                           -- JSON
    status       TEXT NOT NULL CHECK (status IN ('ok', 'missing', 'conflict')),
    method       TEXT NOT NULL,                  -- jsonld | html | jsonld+html
    source_url   TEXT NOT NULL,
    retrieved_at TEXT NOT NULL,
    run_id       TEXT NOT NULL REFERENCES runs(run_id),
    note         TEXT,
    PRIMARY KEY (posting_id, field)
);

CREATE TABLE IF NOT EXISTS jobs (
    job_id             TEXT PRIMARY KEY,         -- derived from canonical_key, stable across runs
    canonical_key      TEXT NOT NULL UNIQUE,
    normalised         TEXT NOT NULL,            -- JSON {company, title, city}
    primary_posting_id TEXT NOT NULL REFERENCES postings(posting_id),
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dedupe_links (
    posting_id TEXT PRIMARY KEY REFERENCES postings(posting_id),
    job_id     TEXT NOT NULL REFERENCES jobs(job_id),
    role       TEXT NOT NULL CHECK (role IN ('primary', 'duplicate')),
    reason     TEXT NOT NULL,
    run_id     TEXT NOT NULL REFERENCES runs(run_id)
);

-- Profile -----------------------------------------------------------------

CREATE TABLE IF NOT EXISTS profiles (
    profile_id   TEXT NOT NULL,
    version      INTEGER NOT NULL,
    data         TEXT NOT NULL,                  -- JSON: contact, skills, locations, stipend floor, weekly cap
    cv_facts     TEXT NOT NULL,                  -- JSON: [{fact_id, kind, value, quote}]
    confirmed_at TEXT,
    created_at   TEXT NOT NULL,
    PRIMARY KEY (profile_id, version)
);

-- Facts the student supplied when the agent asked (e.g. work authorisation).
CREATE TABLE IF NOT EXISTS profile_answers (
    profile_id   TEXT NOT NULL,
    question_key TEXT NOT NULL,
    answer       TEXT NOT NULL,
    question_id  TEXT NOT NULL,
    answered_at  TEXT NOT NULL,
    PRIMARY KEY (profile_id, question_key)
);

-- Decisions and questions -------------------------------------------------

CREATE TABLE IF NOT EXISTS decisions (
    decision_id     TEXT PRIMARY KEY,
    profile_id      TEXT NOT NULL,
    profile_version INTEGER NOT NULL,
    job_id          TEXT NOT NULL REFERENCES jobs(job_id),
    run_id          TEXT NOT NULL REFERENCES runs(run_id),
    outcome         TEXT NOT NULL CHECK (outcome IN ('matched', 'skipped', 'uncertain')),
    reason_code     TEXT NOT NULL,
    reason          TEXT NOT NULL,
    evidence        TEXT NOT NULL,               -- JSON
    decided_by      TEXT NOT NULL,               -- rules | llm:<model> | fallback
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS questions (
    question_id  TEXT PRIMARY KEY,
    profile_id   TEXT NOT NULL,
    job_id       TEXT NOT NULL REFERENCES jobs(job_id),
    question_key TEXT NOT NULL,
    label        TEXT NOT NULL,
    options      TEXT,                           -- JSON
    status       TEXT NOT NULL CHECK (status IN ('open', 'answered', 'dismissed')),
    answer       TEXT,
    created_at   TEXT NOT NULL,
    answered_at  TEXT
);

CREATE TABLE IF NOT EXISTS drafts (
    draft_id        TEXT PRIMARY KEY,
    profile_id      TEXT NOT NULL,
    profile_version INTEGER NOT NULL,
    job_id          TEXT NOT NULL REFERENCES jobs(job_id),
    decision_id     TEXT NOT NULL REFERENCES decisions(decision_id),
    note            TEXT NOT NULL,
    citations       TEXT NOT NULL,               -- JSON: [{skill, fact_id, quote, source}]
    firewall        TEXT NOT NULL,               -- JSON: Truth Firewall report
    generated_by    TEXT NOT NULL,               -- llm:<model> | template
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS llm_cache (
    cache_key  TEXT PRIMARY KEY,
    task       TEXT NOT NULL,
    model      TEXT NOT NULL,
    response   TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- Approval, action, verification -----------------------------------------

CREATE TABLE IF NOT EXISTS approvals (
    approval_id     TEXT PRIMARY KEY,
    profile_id      TEXT NOT NULL,
    profile_version INTEGER NOT NULL,
    job_id          TEXT NOT NULL REFERENCES jobs(job_id),
    posting_id      TEXT NOT NULL REFERENCES postings(posting_id),
    draft_id        TEXT REFERENCES drafts(draft_id),
    destination     TEXT NOT NULL,
    method          TEXT NOT NULL,
    payload         TEXT NOT NULL,               -- JSON: exact form fields to be submitted
    payload_hash    TEXT NOT NULL,               -- sha256 of destination + method + payload
    field_sources   TEXT NOT NULL,               -- JSON: where each submitted value came from
    blocked_on      TEXT,                        -- JSON: open question ids
    status          TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'rejected', 'expired', 'blocked')),
    status_reason   TEXT,
    created_at      TEXT NOT NULL,
    decided_at      TEXT
);

-- One application per profile and job, ever: idempotency_key = "<profile_id>:<job_id>".
CREATE TABLE IF NOT EXISTS actions (
    action_id            TEXT PRIMARY KEY,
    idempotency_key      TEXT NOT NULL UNIQUE,
    profile_id           TEXT NOT NULL,
    approval_id          TEXT NOT NULL REFERENCES approvals(approval_id),
    job_id               TEXT NOT NULL REFERENCES jobs(job_id),
    payload_hash         TEXT NOT NULL,
    state                TEXT NOT NULL CHECK (state IN
                         ('claimed', 'in_progress', 'unknown', 'submitted', 'failed', 'action_required')),
    attempts             INTEGER NOT NULL DEFAULT 0,
    board_application_id TEXT,
    last_error           TEXT,
    detail               TEXT,                   -- JSON: observed responses and history checks
    created_at           TEXT NOT NULL,
    updated_at           TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS verifications (
    verification_id TEXT PRIMARY KEY,
    action_id       TEXT NOT NULL REFERENCES actions(action_id),
    state           TEXT NOT NULL CHECK (state IN ('pending', 'verified', 'failed')),
    receipt_id      TEXT,
    method          TEXT,                        -- receipt_api | inbox | history
    evidence        TEXT,                        -- JSON
    checked_at      TEXT NOT NULL
);

-- Trust Challenge runs of the official test cases ---------------------------

CREATE TABLE IF NOT EXISTS test_runs (
    test_run_id TEXT PRIMARY KEY,
    batch_id    TEXT NOT NULL,
    tc          TEXT NOT NULL,
    passed      INTEGER NOT NULL,
    result      TEXT NOT NULL,                   -- JSON: input, expected, actual, checks, evidence
    started_at  TEXT NOT NULL,
    duration_ms INTEGER NOT NULL
);

-- Append-only trace ---------------------------------------------------------

CREATE TABLE IF NOT EXISTS events (
    event_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id    TEXT,
    entity    TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    kind      TEXT NOT NULL,
    detail    TEXT,
    at        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_events_entity ON events(entity, entity_id);
