# Private gap analysis

Keep the filled copy in approved private storage outside the public checkout.
Never commit a completed assessment. Use one trusted public revision and
one review window. Record which steps the operator supplied.

## Scope and coverage

- Public revision and rubric version
- Approved evidence categories and explicit exclusions
- Review mode (manual, local score only or synthetic comparison)
- Date, measured rows out of 17, matched rows and unresolved observations
- Safety disposition, intervening failures and stop conditions

## Evidence log

Use one row per outcome. Include failed and unknown checks. Use local
references to approved, synthetic evidence only. Keep even these references
inside the organization.

| Capability | Local rating | Public rating | Observed behavior or documented claim | Evidence reference | Limitation or next check |
| --- | --- | --- | --- | --- | --- |
| Example only, receipts | documented | pass | Retry behavior described but not run locally | Synthetic test plan | Verify one duplicate in a disposable room |

## What each side does better

- Which local capability solves a problem that the public toolkit leaves open?
- Which toolkit behavior would reduce manual steps or improve verifiability?
- For shared passes, compare handling of interruptions, stale state, recovery time and operator effort. Mark unmeasured differences as hypotheses.
- Name a failure mode both sides miss. What fictional example could reproduce it?
- What would make a switch impractical or unacceptable? Include approval, data boundaries, operating cost, compatibility and rollback where relevant.

## Decision

Choose one of keep current behavior, evaluate independently, or defer.
Give the strongest counterargument, one reversible next experiment and its
stop condition. A recommendation grants no authority to install, migrate or
share anything. Draft up to three [proposals](IMPROVEMENT_PROPOSAL.md)
if supported. Apply [the export review](SAFE_EXPORT.md) separately.
