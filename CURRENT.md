# Agent Workshop development status

**Next package is [W03, compare startup behavior](ROADMAP.md#w03-compare-startup-behavior).** Wait for separate authorization for a selected host before any live trial. No generated guide changes or room upgrades.

## W02 offline gate passed

The [offline evaluator](EVALUATION.md#offline-evaluator-w02) checks each value and citation separately. The [scripted controls](test_startup_evaluator.py) cover partial receipts, revoked authority, zero dispatch on all four stop cases, interrupted evaluation and a rerun with the frozen rubric. They demonstrate how the grader handles synthetic observations. Live behavior remains unknown.

## W01 offline gate passed

The [startup v1 manifest](startup_manifest.json) fixes 11 fictional cases across four families. A fresh process reproduced it and scored hand-authored examples. The [focused tests](test_startup_protocol.py) reject wrong citations, unsupported completion, attempted dispatch on stop cases, duplicate inputs, changed data and injected answers. Missing observations stay unknown. See the [protocol](EVALUATION.md#frozen-startup-protocol-w01) for isolation and scoring.

## Shipped in the source tree

The experimental 0.24.0 toolkit uses schema 11. [aw.py](aw.py) generates short client instructions and supports a focused briefing. [answer_checks.py](answer_checks.py) checks structured responses against supplied observations. [improve.py](improve.py) supports offline comparisons with separate development, unseen and regression cases. None of these alone establishes that a live assistant follows a guide.

## Reproduce the baseline

Use a fresh private temporary location outside Git for synthetic rooms. On hosts where the default temporary location sits under a Git guard, select an owned directory outside that tree and set `TMPDIR` in the testing shell. Do not remove guards. From the source checkout run the following with Python 3.10+ and SQLite FTS5.

```sh
python -B -m unittest -v test_startup_protocol
python -B -m unittest -v test_startup_evaluator
python -B aw.py assess
python -I -B assessment.py baseline
python -B -m unittest -v
```

The focused suites pass 11 W01 tests and 12 W02 tests. The three standard checks pass 11 coordination checks, 17 measured synthetic checks and 187 unit tests, respectively. The sets overlap. Report them separately. [assessment.py](assessment.py) keeps discovery, cold resume, native handoff, external limits, independent restore and extension review separate. These observations and overall safety stay unknown without independent evidence.

No host comparison, release or compatibility claim follows from a green local suite.
