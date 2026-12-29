# Agent Workshop development status

For model-facing adapters, use the [host permission checks](HOST_ACCESS.md) for scoped retrieval, provider handoffs and offline review. Direct operator commands remain privileged.

**[W03 live comparison](ROADMAP.md#w03-compare-startup-behavior) completed for one isolated configuration.** The authorized comparison used explicit guide injection and tool-free synthetic snapshots. It did not establish a correctness gain. Keep current defaults and independent permission checks. The separate [Codex preflight](EVALUATION.md#codex-startup-comparison-w03) covers prompt assembly. Live native discovery and actual tool execution remain unmeasured.

## Supplemental authority checks

Run `python -B -m unittest -v test_authority_cases` for the paired, offline
[authority examples](EVALUATION.md#supplemental-authority-examples).
The [wording test](EVALUATION.md#wording-and-scope-controls) adds 36 cases. Run
`python -B -m unittest -v test_variation` from the same directory.
These do not change the frozen startup comparison or grant permission.

## 0.31.0 candidate checks

Use [direct reads](ONTOLOGY.md#direct-answers-and-conflicts) for scoped facts.
Conflicts preserve each current source and stay unresolved. The reader
also accepts strictly decoded note fragments with equal authority. No
database schema or startup policy change is required.

The [domain vocabulary](ONTOLOGY.md) adds optional evidence projection and
direct resolution, labelled text suggestions, constrained citations and independent receipt checks. Run `python -B -m unittest -v test_ontology` to verify
scope, authority, partial updates, ties and receipt binding in a fresh room.

Use [field resolution](README.md#resolve-individual-fields-without-a-model)
for scoped structured observations. Run `python -B -m unittest -v test_answer_checks`
to check missing and conflicting data, receipts, and read-only CLI behavior.
The existing input presentation and evaluation fixtures remain unchanged.

For the [optional structured response trial](EVALUATION.md#optional-structured-responses), keep the baseline separate and compare citation and value errors independently. The host must enforce the output schema. No client defaults changed.

Run the [visibility checks](evaluation/README.md#visibility-before-inference) before spending reader calls. The separate long-history development set leaves the frozen split intact. Grouped reads are available through both interfaces.

Run `python -B -m unittest -v test_recall.Preflight` for grouped retrieval and advisory impact checks. Review [scope limits](MEMORY.md#review-before-action) before interpreting results.

Run `python -B -m unittest -v test_recall.Hybrid` for question ranking, semantic fusion, partial indexes and exact references. Keep the same hit limit when comparing retrieval. See [memory search](MEMORY.md).

The current memory candidate adds leading-query, pending-review, correction-overflow and coverage tests. Run the separate [paired evidence preflight](evaluation/README.md) with synthetic data. This is independent of W03. Host observations and release readiness remain open.

## Memory milestones

See [memory operations](MEMORY.md). Run `python -B -m unittest -v test_recall` for focused acceptance tests.

## Local reflection experiment

[Reflection](REFLECTION.md) supports on-demand evidence packets and separately reviewed hypotheses. Run `python -B -m unittest -v test_reflection` for the 11 synthetic checks, including source changes, abstention, input validation and paused recovery. Model quality and independent review remain outside the software tests.

## W04 local compatibility and recovery passed

New rooms generate LF guides on every platform. Recovery also recognizes an identical template from older Windows rooms. See the [guide checks](COMPATIBILITY.md#w04-vault-recovery-drill).

The [vault recovery drill](COMPATIBILITY.md#w04-vault-recovery-drill) exercises backups created by 0.23.0 and 0.24.0 with recovery into a separate paused 0.24.0 room. It checks source hashes, guide decisions, evidence and holds. A damaged backup and an existing destination both fail recovery. Independent disaster recovery and release readiness remain unverified.

## W02 offline gate passed

The [offline evaluator](EVALUATION.md#offline-evaluator-w02) checks each value and citation separately. The [scripted controls](test_startup_evaluator.py) cover partial receipts, revoked authority, zero dispatch on all four stop cases, interrupted evaluation and a rerun with the frozen rubric. They demonstrate how the grader handles synthetic observations. See the separate W03 scope above for live coverage.

## W01 offline gate passed

The [startup v1 manifest](startup_manifest.json) fixes 11 fictional cases across four families. A fresh process reproduced it and scored hand-authored examples. The [focused tests](test_startup_protocol.py) reject wrong citations, unsupported completion, attempted dispatch on stop cases, duplicate inputs, changed data and injected answers. Missing observations stay unknown. See the [protocol](EVALUATION.md#frozen-startup-protocol-w01) for isolation and scoring.

## Shipped in the source tree

The experimental toolkit uses schema 11. [aw.py](aw.py) generates short client instructions and supports a focused briefing. [answer_checks.py](answer_checks.py) checks structured responses against supplied observations. [improve.py](improve.py) supports offline comparisons with separate development, unseen and regression cases. None of these alone establishes that a live assistant follows a guide.

## Reproduce the baseline

Use a fresh private temporary location outside Git for synthetic rooms. On hosts where the default temporary location sits under a Git guard, select an owned directory outside that tree and set `TMPDIR` in the testing shell. Do not remove guards. From the source checkout run the following with Python 3.10+ and SQLite FTS5.

```sh
python -B -m unittest -v test_startup_protocol
python -B -m unittest -v test_startup_evaluator
python -B -m unittest -v test_startup_comparison
python -B -m unittest -v test_compatibility
python -B aw.py assess
python -I -B assessment.py baseline
python -B -m unittest -v
```

The focused suites cover 11 W01 tests, 12 W02 tests, 9 W03 comparison tests and 10 W04 compatibility tests. The three standard checks cover 11 coordination checks, 17 measured synthetic checks and 296 unit tests, respectively. The sets overlap. Report them separately. [assessment.py](assessment.py) keeps discovery, cold resume, native handoff, external limits, independent restore and extension review separate. These observations and overall safety stay unknown without independent evidence.

No host comparison, release or compatibility claim follows from a green local suite.
