"""Generate one verified Factory record and check a seeded SFT view defect."""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

FACTORY_REVISION = "db679c2785958aefe85ecf2042da043cf78a9253"
CATALOG_PATH = "tests/fixtures/code-repair"
RECORD_ID = "pfr-7d4f596598e144d5da999d58015279b84e3889dad99028b611407f4fee20adff-20260908-00002"


def verify_checkout(factory):
    git = ["git", "--no-replace-objects", "-c", "core.fsmonitor=false", "-C", factory]
    revision = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    dirty = subprocess.check_output([*git, "status", "--porcelain"])
    if revision != FACTORY_REVISION or dirty:
        raise ValueError(f"expected a clean Factory checkout at {FACTORY_REVISION}")


def check(factory, injector):
    verify_checkout(factory)
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(factory))
    from pipelines.code_repair import views, vocabulary

    record = generate_record(factory)

    clean = views.sft_row(record)
    clean_findings = views.view_findings(record, clean)
    if clean_findings:
        raise ValueError(f"clean view has Factory findings: {clean_findings}")
    yield {"record_id": RECORD_ID, "seed": None, "findings": clean_findings}

    for seed, key in [(42, "thought"), (43, "internal_reasoning")]:
        altered = reproduce_view(injector, clean, seed, key)
        findings = views.view_findings(record, altered)
        expected = [
            vocabulary.LEAK_VIEW_EXTRA_KEYS,
            vocabulary.LEAK_HIDDEN_REASONING_KEY,
        ]
        if sorted(findings) != sorted(expected):
            raise ValueError(
                f"seed {seed}: Factory returned {findings}, expected {expected}"
            )
        yield {"record_id": RECORD_ID, "seed": seed, "findings": findings}


def generate_record(factory):
    from pipelines.code_repair import generate, vocabulary
    from pipelines.oracle_grounded import distill_contract

    with tempfile.TemporaryDirectory(prefix="curate-v1-") as tmp:
        run = Path(tmp) / "run"
        request = generate.RunRequest(
            factory / CATALOG_PATH, run, 20260908, 3, "2026-09-08T00:00:00.000Z"
        )
        generate.run(request)
        records = distill_contract.read_jsonl(run / generate.CANDIDATES_FILENAME)
        (record,) = [record for _, record in records if record["id"] == RECORD_ID]
        result = record["result"]
        if (
            vocabulary.REASON_REPAIR_PASSES_ALL not in result["reason_codes"]
            or record["provenance"]["split_lineage"]["split"] != "train"
        ):
            raise ValueError(
                "expected a verified record from the fixture catalog's train split"
            )
        return record


def reproduce_view(injector, clean, seed, key):
    payload = json.dumps(clean).encode()
    command = [injector, "curate-v1", str(seed)]
    first, second = (subprocess.check_output(command, input=payload) for _ in range(2))
    if first != second:
        raise ValueError(f"seed {seed} produced different candidate bytes")
    altered = json.loads(first)
    if altered != {**clean, key: "synthetic placeholder"}:
        raise ValueError(f"seed {seed}: expected exactly one synthetic {key} field")
    return altered


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("factory_checkout", type=Path)
    parser.add_argument(
        "injector", type=Path, help="path to the compiled synth-eval-quality binary"
    )
    args = parser.parse_args()
    results = list(check(args.factory_checkout.resolve(), args.injector.resolve()))
    for row in results:
        print(json.dumps(row, sort_keys=True))


if __name__ == "__main__":
    main()
