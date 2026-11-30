# Case study: ProofApply

An agent that applies to internships on a student's behalf, built so that every claim it makes can be checked.

## The problem
Students are told to apply widely; employers are flooded with generic applications; auto-apply tools add to the
flood and report "applied" without proof. The brief (Ziro Agentic AI Hackathon 2026, Education & Career AI) asked
for an agent that collects a profile, retrieves postings, decides, acts only with approval, verifies the result and
reports it. I started it for that hackathon and finished it as a portfolio project.

## Decisions that shaped it
| Decision | Why |
|---|---|
| Rules decide; the LLM only drafts and suggests | A model's suggestion can raise a question for the student, but can never turn a job into a match or approve anything |
| Approval locks a SHA-256 of destination plus content | "Approved" means exactly what was shown; any change expires it |
| A once-per-job key is written before any network call | Retries, double clicks and crashes find the existing action |
| On timeout, read the board's history before retrying | A timeout does not mean the application failed |
| Verification is a separate step | The submit response is not trusted as proof |
| A mock board instead of real job sites | Safe and repeatable: slow confirmations, OTP and cross-postings can be produced on demand |

## What went wrong, and what changed
- **The model embellished.** Early drafts said things the CV never did ("designs SQL schemas, reviews pull
  requests", "third year"). Checking skill names was not enough, so I added a number check and a second,
  remove-only claim check.
- **That check is still not perfect.** A later draft described a finished project as "currently working on". The
  validator is a strong filter, not a guarantee, which is why the student reads and approves every note.
- **A job's trace showed other students' events.** Jobs are shared between profiles; the timeline is now filtered
  to one student.
- **The demo expired.** Mock postings had fixed deadlines, so six weeks later nothing matched and 33 of 45 tests
  failed. Posting dates now move with the current date.

## Results
- The four official test cases pass from a repeatable run, with exported evidence ([EVIDENCE.md](../EVIDENCE.md)).
- 55 automated tests (45 agent, 10 mock board).
- A mobile-first web app with light and dark themes.

## What I would do next
Real user testing with students (time saved is still an estimate), authentication, Postgres with a job queue, a
parser for one real careers site with permission, and a chat front end on the same API.
