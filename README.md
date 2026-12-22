# synth-eval-quality

Evaluation correctness and reward validation belong here, including checks for scoring accuracy and consistency.

## Public SQL grader diagnostics

The Rust producer takes repaired customer/count rows and uses a seed to build a baseline, swapped counts, a duplicate replacing a zero-count customer, a missing zero-count customer, and a valid row permutation. It emits only fixture IDs and rows. The Python checker counts completed orders directly from the original inputs and compares complete pairs with multiplicity. Its answer key and grader findings are separate from the Rust output.

Each seed exposes the same six disagreements:

| Grader | False accepts | False rejects |
| --- | --- | --- |
| Total only | Swapped counts, duplicate replacement, missing zero-count customer | None |
| Row count only | Swapped counts, duplicate replacement | None |
| Order sensitive | None | Valid permutation |
| Complete pairs with multiplicity | None | None |

Run from this repository with Cargo, Git, and Python 3.10 or later. The source checkout needs commit a366acd943e77d300cd65933979362fa67f232a1 from synth-data-engineering PR #1. The checker reads that commit directly from Git, so the checkout's current branch and working files do not affect the replay.

~~~sh
cargo test --locked
python scripts/check_sql_graders.py ../synth-data-engineering
~~~

The checker compares two byte-for-byte Rust runs for each seed, 42 and 314159, and emits JSON Lines with each grader decision. It checks the saved repaired rows from the SQLite 3.46.0 replay against the independent Python reference. For instructions to regenerate the original SQLite evidence, see the [pinned producer](https://github.com/rmems/synth-data-engineering/tree/a366acd943e77d300cd65933979362fa67f232a1).

## Scope and provenance

These derivatives of the [Factory #567 public example](https://github.com/rmems/synthetic-factory/issues/567) stay outside scored holdouts and Python repair lesson baselines. The checkout supplies only the pinned candidate inputs and repaired replay rows. The original data is project-authored, and the pinned producer has no repository license file. This repository does not vendor the source artifacts or establish training or publication rights.

Factory retains its code-repair gates under `pipelines/code_repair/` and its relational replay candidates remain separate from the `catalogs/tool-world-v1/` benchmark. The producer's [Factory reuse map](https://github.com/rmems/synth-data-engineering/blob/a366acd943e77d300cd65933979362fa67f232a1/docs/factory-reuse.md) records the historical source revision, candidate paths, replay dependencies and Apache-2.0 source license. Historical candidate extraction requires candidate-level rights evidence and pinned parity under [RM-2805](https://linear.app/rpd-34/issue/RM-2805). The original curate-v1 injector, gate labeling, batches, and leakage checks remain open under [Factory #517](https://github.com/rmems/synthetic-factory/issues/517).
