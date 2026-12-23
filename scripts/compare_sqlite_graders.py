"""Compare grader decisions over pinned, local SQLite replay snapshots."""

import argparse
import hashlib
import json
import os
import subprocess
from collections import Counter
from pathlib import Path

from check_sql_graders import ANSWER_KEY, check_findings, grade_case, produce_cases
from check_sql_graders import reference, require

FAMILY = "sqlite-completed-orders-v1"
SPLIT = "public-development"
SEEDS = (42, 314159)
PINS = Path(__file__).with_name("sqlite-grader-pins.json")
SOURCE = "https://github.com/rmems/synth-data-engineering"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")


def git(checkout, *args):
    return subprocess.run(
        ["git", "--no-replace-objects", "-C", checkout, *args],
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1"},
        capture_output=True,
        check=False,
    )


def load_snapshot(checkout, revision, version, seed, name, sha256):
    path = f"fixtures/seed-{seed}/{name}.json"
    result = git(checkout, "show", f"{revision}:{path}")
    if result.returncode:
        return None
    require(digest(result.stdout) == sha256, f"{revision}:{path} digest mismatch")
    snapshot = json.loads(result.stdout)
    for key, expected in (
        ("format", f"sqlite-repair-{name}/1"),
        ("lineage", FAMILY),
        ("seed", seed),
        ("sqlite_version", version),
    ):
        require(snapshot[key] == expected, f"{revision}:{path} {key} mismatch")
    return snapshot


def grade_seed(candidate, replay, seed, teacher):
    require(candidate["split"] == SPLIT, "candidate split mismatch")
    traces = {
        trace["variant"]: [
            (row["customer_id"], row["completed_orders"]) for row in trace["rows"]
        ]
        for trace in replay["traces"]
    }
    expected = reference(candidate)
    baseline = traces["repaired"]
    require(Counter(baseline) == Counter(expected), "repaired snapshot differs from reference")
    task = {key: candidate[key] for key in ("task", "customer_ids", "orders")}
    cases = produce_cases(seed, baseline, offline=True)
    decisions = []
    proposals = []
    for (case_id, rows), name in zip(cases.items(), ANSWER_KEY, strict=True):
        record = {"task": task, "proposed_rows": rows}
        proposals.append({
            "id": case_id,
            "teacher_line": len(teacher) + 1,
            "proposal_sha256": digest(json_bytes(record)),
        })
        teacher.append(record)
        decisions.extend(grade_case(case_id, name, expected, rows))
    check_findings(decisions)

    # Check the producer's shifted SQL join independently of the Rust swap.
    shifted = traces["misattributed"]
    complete_pairs = Counter(shifted) == Counter(expected)
    total_only = sum(count for _, count in shifted) == sum(count for _, count in expected)
    require(total_only and not complete_pairs, "altered customer key binding was not detected")

    seed_evidence = {
        "status": "verified",
        "task_input_sha256": digest(json_bytes(task)),
        "proposals": proposals,
        "decisions": decisions,
        "altered_key_binding": {
            "variant": "misattributed",
            "rows_sha256": digest(json_bytes(shifted)),
            "complete_pairs_accepted": complete_pairs,
            "total_only_accepted": total_only,
            "reason": "completed order counts are bound to the wrong customer IDs",
        },
    }
    seed_evidence["verifier_sha256"] = digest(json_bytes(seed_evidence))
    return seed_evidence


def compare(checkout):
    pins = json.loads(PINS.read_bytes())
    report = {
        "family": FAMILY,
        "split": SPLIT,
        "response_origin": "simulated",
        "scored_holdout_eligible": False,
        "evidence": "checked-in SQLite snapshots, regraded offline",
        "baselines": {},
        "counts": {"passing": 0, "rejected": 0, "unverified": 0},
    }
    teacher = []
    snapshots = {}
    for version, pin in pins.items():
        revision = pin["revision"]
        local = git(checkout, "rev-parse", "--verify", f"{revision}^{{commit}}")
        available = local.returncode == 0
        require(not available or local.stdout.decode().strip() == revision, "revision mismatch")
        results = {}
        report["baselines"][version] = {
            "source_revision": revision,
            "rights_reference": f"{SOURCE}/blob/{revision}/README.md#provenance-and-scope",
            "rights_status": "project-authored; training and publication rights unestablished",
            "seeds": results,
        }
        for seed in SEEDS:
            key = str(seed)
            hashes = pin["seeds"][key]
            loaded = {
                name: load_snapshot(checkout, revision, version, seed, name, sha256)
                for name, sha256 in hashes.items()
            } if available else {}
            if not available or any(item is None for item in loaded.values()):
                missing = [name for name, item in loaded.items() if item is None]
                reason = (
                    f"pinned snapshot unavailable: {', '.join(missing)}"
                    if available else "pinned revision unavailable locally"
                )
                results[key] = {"status": "unverified", "reason": reason, "snapshot_sha256": hashes}
                report["counts"]["unverified"] += len(ANSWER_KEY) + 1
                continue
            results[key] = grade_seed(loaded["candidate"], loaded["replay"], seed, teacher)
            results[key]["snapshot_sha256"] = hashes
            snapshots[version, seed] = {
                name: {field: value for field, value in snapshot.items() if field != "sqlite_version"}
                for name, snapshot in loaded.items()
            }
            for decision in results[key]["decisions"]:
                if decision["grader"] == "complete-pairs":
                    count = "passing" if decision["accepted"] else "rejected"
                    report["counts"][count] += 1
            report["counts"]["rejected"] += 1

    historical, current = pins
    differences = {}
    for seed in SEEDS:
        old = report["baselines"][historical]["seeds"][str(seed)]
        new = report["baselines"][current]["seeds"][str(seed)]
        if old["status"] != "verified" or new["status"] != "verified":
            differences[str(seed)] = {"status": "unverified"}
            continue
        differences[str(seed)] = {
            "status": "verified",
            "snapshot_equal_excluding_sqlite_version": (
                snapshots[historical, seed] == snapshots[current, seed]
            ),
            "changed_decisions": [
                {"historical": before, "current": after}
                for before, after in zip(old["decisions"], new["decisions"], strict=True)
                if before != after
            ],
        }
    report["comparison"] = differences
    report["recommendation"] = (
        "Complete pairs with multiplicity agreed with the reference on verified public fixtures. "
        "Total-only, row-count-only and order-sensitive grading produced errors. "
        "Scored evaluation requires separate evidence."
        if teacher else "No reward recommendation can be verified without the pinned snapshots."
    )
    teacher_bytes = b"".join(map(json_bytes, teacher))
    report["teacher_records_sha256"] = digest(teacher_bytes)
    return report, teacher_bytes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_checkout", type=Path)
    parser.add_argument("--teacher-output", type=Path, help="write task and proposal JSON Lines")
    args = parser.parse_args()
    report, teacher = compare(args.source_checkout.resolve())
    if args.teacher_output:
        args.teacher_output.write_bytes(teacher)
    print(json_bytes(report).decode("ascii"), end="")


if __name__ == "__main__":
    main()
