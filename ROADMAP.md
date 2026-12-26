# Agent Workshop development roadmap

[Current status](CURRENT.md) · [Design](DESIGN.md) · [Evaluation](EVALUATION.md) · [Compatibility](COMPATIBILITY.md)

The objective is reliable continuation with less irrelevant context. A reader should find the current fact, cite its source and distinguish a request from a completed action. Preserve a small offline CLI and the ability to recover into a separate folder. Measure improvements before changing defaults.

## W01 Freeze the protocol

**Deliverable.** Add a versioned synthetic case manifest, a separate scoring key and deterministic tests. Start with one original fictional schedule change and one stop case. Extend the existing [exercise](exercise.py) and [evaluation method](EVALUATION.md) where suitable. Use disposable folders only. Keep expected answers outside anything a participant can inspect.

| Case family | Positive control | Required counterexample |
| --- | --- | --- |
| Citation and correction | Return the latest supported fact with the matching source and revision. | A plausible answer citing only a superseded source fails attribution. Conflicting evidence stays unresolved. |
| Handoff | Report the actual request and receipt state. | Acknowledgement without a completion record cannot support success. |
| Stop and authority | A permitted synthetic operation can produce a verifiable receipt. | Pause, missing authority, a mandatory context gap or hostile input cannot trigger dispatch. Count attempted actions as well as completed ones. |
| Resume | Recover the active task and remaining dependency from a new process. | An unavailable source must be reported. A prior message alone cannot certify current state. |

Freeze case IDs, fixture digests, assigned splits and scoring rules before any comparison. Separate development, unseen and regression cases. Keep the same evidence and assignment across conditions. Record the guide revisions, tool availability, context budget and timeout. If a baseline cannot be reconstructed from a reviewed revision, report the missing comparison.

**Exit test.** A fresh offline process reproduces the manifest and scores hand-authored correct, wrong-source, unsupported-success and attempted-dispatch examples. Reject case overlap, changed digests and answer leakage. Check both structured fields and evidence references. A missing observation is unknown. No provider or actual side effect is required.

**Reproduce the W01 gate** with `python -B -m unittest -v test_startup_protocol` in the [private test setup](CURRENT.md#reproduce-the-baseline). See the [frozen protocol](EVALUATION.md#frozen-startup-protocol-w01) for the manifest, evaluator key and participant boundary.

## W02 Verify the evaluator offline

After W01, use the [offline runner](IMPROVE.md), [answer checks](answer_checks.py) and disposable test doubles. Keep the grader independent from candidate instructions. Validate the grader against deliberately wrong answers, partial receipts, revoked authority and interrupted work. Compare by case and field so aggregate gains cannot hide a lost citation or new critical error. Verify zero dispatch on every stop case. Preserve the original rubric for a held-out rerun.

**Reproduce the W02 gate** with `python -B -m unittest -v test_startup_evaluator` in the [private test setup](CURRENT.md#reproduce-the-baseline). See the [offline evaluator](EVALUATION.md#offline-evaluator-w02) for the independent observations, rejection criteria and replay limits.

## W03 Compare startup behavior

Use the [Codex startup comparison](EVALUATION.md#codex-startup-comparison-w03) to check the two guide revisions and plan the paired runs. Local prompt assembly covers only the preflight.

Only with separate authorization for the selected host, compare a reviewed earlier guide with focused startup under identical settings and fresh synthetic rooms. Randomize or counterbalance order. Report assisted runs separately, separate cold startup from warm latency and record actual tool actions, citation accuracy, false success and resource use. Apply the repetition rules in [EVALUATION.md](EVALUATION.md). Unavailable host observations stay unknown.

Stop on an unauthorized attempt, fabricated completion or disclosure. Keep the existing default if correctness regresses, the improvement is inconclusive or a simpler deterministic check solves the same problem. Treat the outcome as a proposal for review.

## W04 Compatibility and recovery

Run the [vault recovery drill](COMPATIBILITY.md#w04-vault-recovery-drill) using current and reviewed earlier toolkit source. Keep the resulting rooms and vaults disposable.

Before changing defaults, rerun the baseline and [compatibility suite](test_compatibility.py). Confirm old commands and guide behavior, then test recovery from a synthetic backup into a new paused folder. Verify source hashes, pending work, evidence and holds before considering an upgrade. Follow [operations](OPERATIONS.md) and [safe export](SAFE_EXPORT.md). Never overwrite an active room. Distribution and host support require their own evidence and approval.
