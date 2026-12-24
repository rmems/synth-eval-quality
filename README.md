# synth-eval-quality

Evaluation correctness and reward validation belong here, including checks for scoring accuracy and consistency.

## Public SQL grader diagnostics

The Rust producer takes repaired customer/count rows and uses a seed to build a baseline, swapped counts, a duplicate replacing a zero-count customer, a missing zero-count customer, and a valid row permutation. It emits only fixture IDs and rows. The Python checker counts completed orders directly from the original inputs and compares complete pairs with multiplicity. Its answer key and grader findings are separate from the Rust output.

The SQL diagnostic accepts at most 1,024 input rows to bound the work of choosing a seeded swap.

Each seed exposes the same six disagreements:

| Grader | False accepts | False rejects |
| --- | --- | --- |
| Total only | Swapped counts, duplicate replacement, missing zero-count customer | None |
| Row count only | Swapped counts, duplicate replacement | None |
| Order sensitive | None | Valid permutation |
| Complete pairs with multiplicity | None | None |

Run from a trusted checkout of this repository with trusted Cargo and Git installations and Python 3.10 or later. The source checkout needs commit a366acd943e77d300cd65933979362fa67f232a1 from synth-data-engineering PR #1. The checker reads that commit directly from Git, so the checkout's current branch and working files do not affect the replay.

~~~sh
cargo test --locked
python scripts/check_sql_graders.py ../synth-data-engineering
~~~

The checker compares two byte-for-byte Rust runs for each seed, 42 and 314159, and emits JSON Lines with each grader decision. It checks the saved repaired rows from the SQLite 3.46.0 replay against the independent Python reference. For instructions to regenerate the original SQLite evidence, see the [pinned producer](https://github.com/rmems/synth-data-engineering/tree/a366acd943e77d300cd65933979362fa67f232a1).

### Offline SQLite version comparison

Run from this repository root with the sibling `synth-data-engineering` checkout, Python 3.10 or later, Git, and the locked Rust dependencies already cached. [The pin file](scripts/sqlite-grader-pins.json) records both source revisions and the SHA-256 digests for the candidate and replay snapshots. The comparison reads those Git snapshots locally and runs the Rust case generator with Cargo offline. Missing snapshots are reported as unverified, and digest or metadata mismatches fail the check.

~~~sh
mkdir rm-2857-run-01 && python scripts/compare_sqlite_graders.py ../synth-data-engineering --teacher-output rm-2857-run-01/teacher.jsonl > rm-2857-run-01/comparison.json
~~~

Two offline runs matched byte for byte for the normalized grader evidence and the 20 simulated teacher records. Each run recorded **8 passing, 16 rejected, and 0 unverified** across seeds 42 and 314159 and SQLite snapshots 3.46.0 and 3.54.1. The counts cover five proposed results and one altered customer-key binding per version and seed. Each version yielded six faulty-grader disagreements per seed. Complete-pair grading agreed with the independent reference on every case and rejected the altered key bindings. Grader decisions matched across the versions.

Use a new directory for each run. The command stops if the directory already exists, preserving any earlier pair. After a successful exit, check that the SHA-256 of the teacher JSONL matches `teacher_records_sha256` in the comparison JSON before using the pair. Treat the contents of an interrupted run as incomplete.

The teacher JSONL contains only the task inputs and proposed rows. The comparison JSON holds provenance, digests, and verdicts separately. For each verified seed, the verifier digest covers the full seed entry with only the verifier digest field omitted. Keep the entire `sqlite-completed-orders-v1` public-development family out of scored evaluation.

## First curate-v1 defect

The `curate-v1` Rust subcommand reads a clean Factory SFT view as JSON and adds one reasoning key with a synthetic placeholder value. Seed 42 adds `thought` and seed 43 adds `internal_reasoning`. The output contains the view fields and the injected field. The separate Python checker prints only the source record ID, seed, and findings from Factory's existing `views.view_findings` gate.

Run the check with Linux or WSL and CPython 3.15. Use a clean Factory checkout at [`db679c2`](https://github.com/rmems/synthetic-factory/tree/db679c2785958aefe85ecf2042da043cf78a9253) with the original LF bytes. Pass paths to a trusted local Factory checkout and the injector you built below. The checker imports Factory Python code and executes the injector under your user account.

~~~sh
cargo build --locked
python3.15 scripts/check_curate_v1.py ../factory-pinned target/debug/synth-eval-quality
~~~

The checker runs Factory's real generator using `tests/fixtures/code-repair`, seed 20260908, three proposals, and the timestamp `2026-09-08T00:00:00.000Z`. It selects candidate 00002 from the fixture's train split, whose executed repair passed all cases. The original view has no findings. Each seeded variant reproduces byte for byte and receives `HIDDEN_REASONING_KEY` and `VIEW_EXTRA_KEYS`. The latter is the gate's expected finding for the same extra key.

The fixture catalog identifies its input as `get_1s_count` from [TheAlgorithms/Python at `2067ce6`](https://github.com/TheAlgorithms/Python/blob/2067ce6dfb3b0426a88c7a40531e355a5c703cff/bit_manipulation/count_1s_brian_kernighan_method.py), with MIT evidence in `tests/fixtures/code-repair/LICENSE.upstream`. The checker regenerates the source record in a temporary directory and uses Factory's `pipelines/code_repair/generate.py` and `views.py` in place. Its diagnostic output contains no source records, program text, or scored examples.

## Scope and provenance

These derivatives of the [Factory #567 public example](https://github.com/rmems/synthetic-factory/issues/567) stay outside scored holdouts and Python repair lesson baselines. The checkout supplies only the pinned candidate inputs and repaired replay rows. The original data is project-authored, and the pinned producer has no repository license file. This repository does not vendor the source artifacts or establish training or publication rights.

Factory retains its code-repair gates under `pipelines/code_repair/` and its relational replay candidates remain separate from the `catalogs/tool-world-v1/` benchmark. The producer's [Factory reuse map](https://github.com/rmems/synth-data-engineering/blob/a366acd943e77d300cd65933979362fa67f232a1/docs/factory-reuse.md) records the historical source revision, candidate paths, replay dependencies and Apache-2.0 source license. Historical candidate extraction requires candidate-level rights evidence and pinned parity under [RM-2805](https://linear.app/rpd-34/issue/RM-2805). The remaining curate-v1 injectors, batch assembly, all-gate labeling, held-out separation, and shortcut checks remain open under [Factory #517](https://github.com/rmems/synthetic-factory/issues/517).
