"""Run the four official test cases through the running ProofApply API and save the evidence.

Usage (backend and mock board must be running locally):
    python scripts/export_evidence.py [--api http://127.0.0.1:8000] [--out ../evidence]

Writes <out>/<batch_id>/TC1.json … TC4.json, traces, summary.md, and refreshes <out>/latest.md.
Only the local mock board is contacted, through the API.
"""
import argparse
import json
import sys
from pathlib import Path

import httpx


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--out", default=str(Path(__file__).resolve().parents[2] / "evidence"))
    args = parser.parse_args()

    api = httpx.Client(base_url=args.api, timeout=300)
    batch = api.post("/api/trust/run", json={}).raise_for_status().json()
    folder = Path(args.out) / batch["batch_id"]
    folder.mkdir(parents=True, exist_ok=True)

    for result in batch["results"]:
        (folder / f"{result['tc']}.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        if result.get("trace_job_id") and result.get("profile_id"):
            trace = api.get(f"/api/trace/{result['trace_job_id']}", params={"profile_id": result["profile_id"]}).json()
            (folder / f"{result['tc']}_trace.json").write_text(json.dumps(trace, indent=2, ensure_ascii=False),
                                                               encoding="utf-8")

    summary = api.get("/api/trust/summary.md").text
    header = (f"# ProofApply official test cases\n\nBatch `{batch['batch_id']}` · retrieval run "
              f"`{batch['retrieval']['run_id']}` · {batch['retrieval']['postings_read']} postings → "
              f"{batch['retrieval']['unique_jobs']} jobs\n\n")
    checks = "\n".join(
        f"\n### {r['tc']} · {r['title']}\n\n" + "\n".join(
            f"- {'✅' if c['passed'] else '❌'} {c['check']}" + (f" — `{c['detail']}`" if c['detail'] not in (None, '') else "")
            for c in r["checks"])
        for r in batch["results"])
    text = header + summary + "\n## Checks\n" + checks + "\n"
    (folder / "summary.md").write_text(text, encoding="utf-8")
    (Path(args.out) / "latest.md").write_text(text, encoding="utf-8")

    for r in batch["results"]:
        print(f"{r['tc']}: {'PASS' if r['passed'] else 'FAIL'}  {r['actual']}")
    print(f"\nEvidence written to {folder}")
    return 0 if batch["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
