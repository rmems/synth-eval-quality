"""Compare grader decisions over pinned, local SQLite replay snapshots."""

import argparse
import hashlib
import json
import os
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from check_sql_graders import ANSWER_KEY, check_findings, grade_case, produce_cases
from check_sql_graders import reference, require

HISTORICAL = "3.46.0"
CURRENT = "3.54.1"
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


@dataclass(frozen=True)
class PinnedBaseline:
    checkout: Path
    revision: str
    version: str

    def available(self):
        result = git(self.checkout, "rev-parse", "--verify", f"{self.revision}^{{commit}}")
        if result.returncode:
            return False
        require(result.stdout.decode().strip() == self.revision, "revision mismatch")
        return True

    def load(self, seed, name, sha256):
        path = f"fixtures/seed-{seed}/{name}.json"
        result = git(self.checkout, "show", f"{self.revision}:{path}")
        if result.returncode:
            return None
        require(digest(result.stdout) == sha256, f"{self.revision}:{path} digest mismatch")
        snapshot = json.loads(result.stdout)
        for key, expected in (
            ("format", f"sqlite-repair-{name}/1"),
            ("lineage", FAMILY),
            ("seed", seed),
            ("sqlite_version", self.version),
        ):
            require(snapshot[key] == expected, f"{self.revision}:{path} {key} mismatch")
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

    # Check the producer's shifted SQL join independently of the Rust swap.
    shifted = traces["misattributed"]
    complete_pairs = Counter(shifted) == Counter(expected)
    total_only = sum(count for _, count in shifted) == sum(count for _, count in expected)

    return {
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


def unavailable(hashes, reason):
    return {"status": "unverified", "reason": reason, "snapshot_sha256": hashes}, None


def replay_seed(source, seed, hashes, teacher):
    loaded = {name: source.load(seed, name, sha256) for name, sha256 in hashes.items()}
    missing = [name for name, snapshot in loaded.items() if snapshot is None]
    if missing:
        return unavailable(hashes, f"pinned snapshot unavailable: {', '.join(missing)}")
    result = grade_seed(loaded["candidate"], loaded["replay"], seed, teacher)
    if source.version == HISTORICAL:
        check_findings(result["decisions"])
        binding = result["altered_key_binding"]
        require(
            binding["total_only_accepted"] and not binding["complete_pairs_accepted"],
            "historical altered customer key binding was not detected",
        )
    result["snapshot_sha256"] = hashes
    result["verifier_sha256"] = digest(json_bytes(result))
    for snapshot in loaded.values():
        del snapshot["sqlite_version"]
    return result, loaded


def replay_baseline(source, seed_pins, teacher):
    results, snapshots = {}, {}
    available = source.available()
    for seed in SEEDS:
        key = str(seed)
        hashes = seed_pins[key]
        if available:
            results[key], snapshots[seed] = replay_seed(source, seed, hashes, teacher)
        else:
            results[key], snapshots[seed] = unavailable(hashes, "pinned revision unavailable locally")
    revision = source.revision
    return {
        "source_revision": revision,
        "rights_reference": f"{SOURCE}/blob/{revision}/README.md#provenance-and-scope",
        "rights_status": "project-authored; training and publication rights unestablished",
        "seeds": results,
    }, snapshots


def seed_counts(result):
    if result["status"] == "unverified":
        return {"unverified": len(ANSWER_KEY) + 1}
    decisions = [
        row["accepted"] for row in result["decisions"] if row["grader"] == "complete-pairs"
    ]
    decisions.append(result["altered_key_binding"]["complete_pairs_accepted"])
    passing = sum(decisions)
    return {"passing": passing, "rejected": len(decisions) - passing}


def tally(baselines):
    counts = Counter(passing=0, rejected=0, unverified=0)
    for baseline in baselines.values():
        for result in baseline["seeds"].values():
            counts.update(seed_counts(result))
    return dict(counts)


def comparable_decisions(result):
    binding = result["altered_key_binding"]
    altered = [
        {"case": binding["variant"], "grader": grader, "accepted": binding[key]}
        for grader, key in (
            ("complete-pairs", "complete_pairs_accepted"),
            ("total-only", "total_only_accepted"),
        )
    ]
    return result["decisions"] + altered


def compare_seed(historical, current, snapshots_equal):
    if historical["status"] != "verified" or current["status"] != "verified":
        return {"status": "unverified"}
    return {
        "status": "verified",
        "snapshot_equal_excluding_sqlite_version": snapshots_equal,
        "changed_decisions": [
            {"historical": before, "current": after}
            for before, after in zip(comparable_decisions(historical), comparable_decisions(current), strict=True)
            if before != after
        ],
    }


def complete_pairs_failed(result):
    if result["status"] != "verified":
        return False
    decisions = result["decisions"]
    return result["altered_key_binding"]["complete_pairs_accepted"] or any(
        row["grader"] == "complete-pairs" and row["outcome"] != "agreement" for row in decisions
    )


def recommendation(baselines, teacher):
    if not teacher:
        return "No reward recommendation can be verified without the pinned snapshots."
    current = baselines[CURRENT]["seeds"].values()
    if any(complete_pairs_failed(result) for result in current):
        return "Complete pairs with multiplicity disagreed with the reference on current fixtures."
    verified = sum(result["status"] == "verified" for result in current)
    if verified == 0:
        return "Only historical fixtures were verified. The current reward remains unverified."
    if verified < len(SEEDS):
        return "Current fixture verification is incomplete. The current reward remains unverified."
    return (
        "Complete pairs with multiplicity agreed with the reference on verified public fixtures. "
        "Total-only, row-count-only and order-sensitive grading produced errors. "
        "Scored evaluation requires separate evidence."
    )


def compare(checkout):
    pins = json.loads(PINS.read_bytes())
    teacher, baselines, snapshots = [], {}, {}
    for version, pin in pins.items():
        source = PinnedBaseline(checkout, pin["revision"], version)
        baselines[version], snapshots[version] = replay_baseline(source, pin["seeds"], teacher)
    differences = {
        str(seed): compare_seed(
            baselines[HISTORICAL]["seeds"][str(seed)],
            baselines[CURRENT]["seeds"][str(seed)],
            snapshots[HISTORICAL][seed] == snapshots[CURRENT][seed],
        )
        for seed in SEEDS
    }
    teacher_bytes = b"".join(map(json_bytes, teacher))
    report = {
        "family": FAMILY,
        "split": SPLIT,
        "response_origin": "simulated",
        "scored_holdout_eligible": False,
        "evidence": "checked-in SQLite snapshots, regraded offline",
        "baselines": baselines,
        "counts": tally(baselines),
        "comparison": differences,
        "recommendation": recommendation(baselines, teacher),
        "teacher_records_sha256": digest(teacher_bytes),
    }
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
