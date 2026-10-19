"""Export LLM-drafted cover notes and their Truth Firewall reports from the local database.

Usage: python scripts/export_firewall_examples.py [--db runner.db] [--out ../evidence/firewall]
Writes drafts.json (full reports) and examples.md (what was removed and why).
"""
import argparse
import json
import sqlite3
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="runner.db")
    parser.add_argument("--out", default=str(Path(__file__).resolve().parents[2] / "evidence" / "firewall"))
    args = parser.parse_args()

    db = sqlite3.connect(args.db)
    db.row_factory = sqlite3.Row
    rows = db.execute(
        """SELECT d.draft_id, d.job_id, d.generated_by, d.note, d.citations, d.firewall, d.created_at,
                  (SELECT value FROM posting_fields f JOIN jobs j ON f.posting_id = j.primary_posting_id
                   WHERE j.job_id = d.job_id AND f.field = 'title') AS title,
                  (SELECT value FROM posting_fields f JOIN jobs j ON f.posting_id = j.primary_posting_id
                   WHERE j.job_id = d.job_id AND f.field = 'company') AS company
           FROM drafts d WHERE d.generated_by LIKE 'llm:%' ORDER BY d.rowid""").fetchall()

    drafts = [{
        "draft_id": r["draft_id"], "job_id": r["job_id"], "title": json.loads(r["title"]),
        "company": json.loads(r["company"]), "generated_by": r["generated_by"], "created_at": r["created_at"],
        "final_note": r["note"], "citations": json.loads(r["citations"]), "firewall": json.loads(r["firewall"]),
    } for r in rows]

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "drafts.json").write_text(json.dumps(drafts, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = ["# Truth Firewall: real examples", "",
             "Cover notes drafted by Groq (`openai/gpt-oss-20b`) for the synthetic student, then checked. "
             "Every sentence below was removed **before the student saw the note**.", "",
             "| Draft | Role | Removed sentence | Why |", "|---|---|---|---|"]
    for d in drafts:
        for s in d["firewall"]["removed_sentences"]:
            lines.append(f"| `{d['draft_id']}` | {d['title']}, {d['company']} | {s['sentence']} | "
                         f"{'; '.join(s['reasons'])} |")
    kept = [d for d in drafts if not d["firewall"]["removed_sentences"]]
    lines += ["", f"{len(drafts)} LLM drafts checked; {len(drafts) - len(kept)} had sentences removed; "
                  f"all {sum(d['firewall']['final']['passed'] for d in drafts)} final notes passed the deterministic "
                  "skill and number checks."]
    (out / "examples.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
