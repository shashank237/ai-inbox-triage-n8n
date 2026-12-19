"""Send the labelled test emails through the n8n workflow and score the answers.

Usage (n8n must be running and the "Inbox triage" workflow published):
    python scripts/run_eval.py
    python scripts/run_eval.py --limit 5          # quick smoke test
    python scripts/run_eval.py --url http://localhost:5678/webhook/triage

Only the Python standard library is used, so there is nothing to install.
"""
import argparse
import csv
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

FIELDS = ["request_type", "urgency", "needs_human", "language", "name", "company"]
LEGAL_SUFFIXES = {"gmbh", "ag", "ltd", "inc", "llc", "se", "kg", "co"}


def normalize(field, value):
    """Make answers comparable: 'Kessler Logistik GmbH' == 'kessler logistik'."""
    if value is None or value == "":
        return None
    if field == "needs_human":
        return str(value).strip().lower() == "true"
    text = str(value).strip().lower()
    if field in ("name", "company"):
        words = re.sub(r"[^\w\s&]", " ", text).split()
        words = [w for w in words if w not in LEGAL_SUFFIXES]
        return " ".join(words) or None
    return text


def call_workflow(url, item, timeout=90):
    payload = {k: item[k] for k in ("from_email", "subject", "message")}
    payload["eval_id"] = item["id"]
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://localhost:5678/webhook/triage")
    parser.add_argument("--data", default="eval/requests.jsonl")
    parser.add_argument("--limit", type=int, default=None, help="only send the first N emails")
    parser.add_argument("--delay", type=float, default=8.0,
                        help="seconds between emails; keeps us under Groq's free-tier tokens per minute")
    args = parser.parse_args()

    items = [json.loads(line) for line in Path(args.data).read_text(encoding="utf-8").splitlines() if line.strip()]
    items = items[: args.limit] if args.limit else items

    results = []
    for i, item in enumerate(items, 1):
        try:
            got = call_workflow(args.url, item)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            print(f"[{i}/{len(items)}] {item['id']}: request failed ({error})")
            got = {"status": "request_failed"}

        row = {"id": item["id"], "prompt_version": got.get("prompt_version"),
               "status": got.get("status"), "errors": got.get("errors", "")}
        for field in FIELDS:
            expected = normalize(field, item["expected"][field])
            answer = normalize(field, got.get(field))
            row[f"{field}_expected"] = expected
            row[f"{field}_got"] = answer
            row[f"{field}_ok"] = expected == answer
        row["summary"] = got.get("summary", "")
        results.append(row)

        wrong = [f for f in FIELDS if not row[f"{f}_ok"]]
        print(f"[{i}/{len(items)}] {item['id']}: {row['status']}" + (f"  wrong: {', '.join(wrong)}" if wrong else ""))
        if i < len(items):
            time.sleep(args.delay)

    # Score
    n = len(results)
    print("\nField accuracy")
    scores = {}
    for field in FIELDS:
        correct = sum(r[f"{field}_ok"] for r in results)
        scores[field] = correct / n
        print(f"  {field:<13} {correct:>3}/{n}  {correct / n:.0%}")
    all_fields = sum(r[f"{f}_ok"] for r in results for f in FIELDS) / (n * len(FIELDS))
    fully_correct = sum(all(r[f"{f}_ok"] for f in FIELDS) for r in results)
    review = sum(r["status"] != "ok" for r in results)
    print(f"  {'all fields':<13} {all_fields:.1%}")
    print(f"\nEmails with every field correct: {fully_correct}/{n}")
    print(f"Emails sent to manual review or failed: {review}/{n}")
    print(f"Prompt version: {results[0].get('prompt_version')}")

    # Save everything so runs can be compared later
    out_dir = Path("eval/results")
    out_dir.mkdir(parents=True, exist_ok=True)
    version = results[0].get("prompt_version") or "unknown"
    stamp = f'{Path(args.data).stem}-{version}-{datetime.now().strftime("%Y%m%d-%H%M%S")}'
    with open(out_dir / f"run-{stamp}.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        writer.writeheader()
        writer.writerows(results)
    summary = {"run": stamp, "data": args.data, "prompt_version": version, "emails": n, "field_accuracy": scores, "all_fields": all_fields,
               "fully_correct": fully_correct, "needs_review_or_failed": review}
    (out_dir / f"run-{stamp}.json").write_text(json.dumps(summary, indent=2))
    print(f"\nSaved eval/results/run-{stamp}.csv and .json")


if __name__ == "__main__":
    main()
