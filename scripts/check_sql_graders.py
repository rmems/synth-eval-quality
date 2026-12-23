"""Replay the pinned public example and print one result per grader and case."""

import argparse
import json
import subprocess
from collections import Counter
from pathlib import Path

SOURCE = "a366acd943e77d300cd65933979362fa67f232a1"
ROOT = Path(__file__).resolve().parents[1]
ANSWER_KEY = {
    "baseline": True,
    "swapped-counts": False,
    "duplicate-replacement": False,
    "missing-customer": False,
    "valid-permutation": True,
}


def source_file(checkout, seed, name):
    data = subprocess.check_output(
        [
            "git",
            "--no-replace-objects",
            "-C",
            checkout,
            "show",
            f"{SOURCE}:fixtures/seed-{seed}/{name}.json",
        ]
    )
    return json.loads(data)


def reference(candidate):
    counts = dict.fromkeys(candidate["customer_ids"], 0)
    for order in candidate["orders"]:
        if order["status"] == "completed":
            counts[order["customer_id"]] += 1
    return sorted(counts.items())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_mutation(case_id, name, baseline, rows):
    expected = Counter(baseline)
    actual = Counter(rows)
    removed = list((expected - actual).elements())
    added = list((actual - expected).elements())
    match name, removed, added:
        case "baseline", [], []:
            valid = rows == baseline
        case "swapped-counts", [(first, old_count), (second, new_count)], [_, _]:
            valid = Counter(added) == Counter([(first, new_count), (second, old_count)])
        case "duplicate-replacement", [(_, 0)], [(_, 0) as duplicate]:
            valid = expected[duplicate] == 1
        case "missing-customer", [(_, 0)], []:
            valid = True
        case "valid-permutation", [], []:
            valid = rows != baseline
        case _:
            valid = False
    require(valid, f"{case_id}: rows do not match {name}")


def evaluate(checkout, seed):
    expected = reference(source_file(checkout, seed, "candidate"))
    traces = source_file(checkout, seed, "replay")["traces"]
    (repaired,) = [trace for trace in traces if trace["variant"] == "repaired"]
    baseline = [
        (row["customer_id"], row["completed_orders"]) for row in repaired["rows"]
    ]
    require(
        Counter(baseline) == Counter(expected),
        "pinned replay disagrees with input rows",
    )

    cases = produce_cases(seed, baseline)
    results = [
        result
        for case_id, name in zip(cases, ANSWER_KEY, strict=True)
        for result in grade_case(case_id, name, expected, cases[case_id])
    ]
    check_findings(results)
    return results


def produce_cases(seed, baseline, *, offline=False):
    command = ["cargo", "run", "--locked", "--quiet"]
    if offline:
        command.append("--offline")
    command.extend(("--", str(seed)))
    rows_tsv = "".join(
        f"{customer}\t{count}\n" for customer, count in baseline
    ).encode()
    outputs = [
        subprocess.check_output(command, cwd=ROOT, input=rows_tsv) for _ in range(2)
    ]
    require(outputs[0] == outputs[1], "fixed seed produced different candidate bytes")
    cases: dict[str, list[tuple[int, int]]] = {}
    for line in outputs[0].decode().splitlines():
        case_id, customer, count = line.split("\t")
        cases.setdefault(case_id, []).append((int(customer), int(count)))
    ids = [f"sql-grader-v1-{seed}-{index}" for index in range(len(ANSWER_KEY))]
    missing = sorted(set(ids) - cases.keys())
    unexpected = sorted(cases.keys() - set(ids))
    require(
        not (missing or unexpected),
        f"fixture IDs: missing {missing}, unexpected {unexpected}",
    )

    return {case_id: cases[case_id] for case_id in ids}


def grade_case(case_id, name, expected, rows):
    answer = ANSWER_KEY[name]
    check_mutation(case_id, name, expected, rows)
    decisions = {
        "complete-pairs": Counter(rows) == Counter(expected),
        "total-only": sum(n for _, n in rows) == sum(n for _, n in expected),
        "row-count-only": len(rows) == len(expected),
        "order-sensitive": rows == expected,
    }
    require(
        decisions["complete-pairs"] == answer, f"answer key disagrees for {case_id}"
    )
    for grader, accepted in decisions.items():
        outcome = {(True, False): "false-accept", (False, True): "false-reject"}
        yield {
            "id": case_id,
            "case": name,
            "grader": grader,
            "accepted": accepted,
            "outcome": outcome.get((accepted, answer), "agreement"),
        }


def check_findings(results):
    expected_findings = {
        ("total-only", "swapped-counts", "false-accept"),
        ("total-only", "duplicate-replacement", "false-accept"),
        ("total-only", "missing-customer", "false-accept"),
        ("row-count-only", "swapped-counts", "false-accept"),
        ("row-count-only", "duplicate-replacement", "false-accept"),
        ("order-sensitive", "valid-permutation", "false-reject"),
    }
    findings = {
        (row["grader"], row["case"], row["outcome"])
        for row in results
        if row["outcome"] != "agreement"
    }
    require(findings == expected_findings, f"unexpected grader findings: {findings}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_checkout", type=Path)
    args = parser.parse_args()
    for seed in (42, 314159):
        for row in evaluate(args.source_checkout.resolve(), seed):
            print(json.dumps(row, sort_keys=True))


if __name__ == "__main__":
    main()
