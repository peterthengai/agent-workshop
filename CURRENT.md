# Agent Workshop development status

**Next package: W01, freeze a synthetic startup comparison.** Write the cases and scoring rules first. Do not start a live trial, change generated guides or alter a room. See the [roadmap](ROADMAP.md#w01-freeze-the-protocol), [focused startup](CONTINUITY.md#focused-startup) and [evaluation protocol](EVALUATION.md).

## Shipped in the source tree

The experimental 0.24.0 toolkit uses schema 11. [aw.py](aw.py) generates short client instructions and supports a focused briefing. [answer_checks.py](answer_checks.py) checks structured responses against supplied observations. [improve.py](improve.py) supports offline comparisons with separate development, unseen and regression cases. None of these alone establishes that a live assistant follows a guide.

## Reproduce the baseline

Use a fresh private temporary location outside Git for synthetic rooms. On hosts where the default temporary location sits under a Git guard, select an owned directory outside that tree and set `TMPDIR` in the testing shell. Do not remove guards. From the source checkout run the following with Python 3.10+ and SQLite FTS5.

```sh
python -B aw.py assess
python -I -B assessment.py baseline
python -B -m unittest -v
```

At the 0.24.0 baseline these cover 11 coordination checks, 17 measured synthetic checks and 164 unit tests. The sets overlap. Report them separately. [assessment.py](assessment.py) keeps discovery, cold resume, native handoff, external limits, independent restore and extension review separate. These observations and overall safety stay unknown without independent evidence.

Continue to W02 only after the W01 checks pass. No host comparison, release or compatibility claim follows from a green local suite.
