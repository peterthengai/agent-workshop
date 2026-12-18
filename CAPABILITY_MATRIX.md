# Capability matrix

Use the same outcome on both sides. Different storage formats and command
names are fine. Keep all evidence and ratings local. The runnable mapping
is CHECKS in [assessment.py](assessment.py). The existing tests use
temporary rooms and synthetic records. No live client is necessary.

## Seventeen scored outcomes

| Key | What earns a pass in an isolated test |
| --- | --- |
| guides | A new workspace provides equivalent operating guidance for each supported client. |
| isolation | A note and a pending message created in one room are absent from a second room. |
| ownership | Two simultaneous claims on one task yield exactly one owner. |
| completion | Another actor cannot release the claim. The owner can release it. Completion needs nonempty evidence that survives readback. |
| receipts | A fresh process sees the request. Acknowledgment survives retry. Duplicate delivery and conflicting reuse are prevented. |
| delegation | Only the assigned receiver can reply after acknowledgment. A receipt alone leaves the request pending. Completion retains proof. |
| delivery | A waiting worker handles the assigned audit while another actor's queued lookup remains untouched. |
| attribution | Malformed chat input is rejected atomically. Valid input preserves speaker and timestamp. Instructions in the text cause no action. |
| revision | A changed source requires explicit replacement. Prior evidence remains available in history. Superseded bookmarks leave the current brief. |
| retrieval | A known query returns the rank of its expected source and excerpt. A missing excerpt is a miss. |
| repair | A damaged derived index can be detected and rebuilt. Damaged original evidence blocks repair. |
| routing | A capability mismatch is rejected. Dependent jobs run in order and provide separately acknowledged results. |
| budget | Unconfigured, excessive and cumulative reservations are rejected. Closing a ticket does not refund its estimate. |
| capacity | A claim and reservation racing for the last slot cannot both succeed. |
| stop | A pause blocks new work and cancels queued work. Restart does not replay cancelled jobs. |
| recovery | A repeat backup reuses unchanged content. Restoring an older snapshot into a fresh room preserves its search, task and guide state and starts paused. |
| corruption | A damaged backup chunk prevents restoration before a destination is created. |

Do not test concurrency, repair, budget, stop or corruption on live state.
Use synthetic copies only. In a read-only review use existing approved
synthetic results, or mark the outcome documented or unknown. Even a
passing check demonstrates only the behavior stated in that row.

## Six separately reported observations

These are outside the automated denominator. Gather them only through
independently authorized evidence. Do not grant access just to fill the table.

| Key | Evidence to look for |
| --- | --- |
| discovery | The actual client loads the correct guide without an operator pasting it. |
| cold_resume | A fresh assistant without the transcript recovers the corrected fact, source and unfinished task. |
| native_handoff | A host routes one request to the right live session and verifies the exact completed turn. |
| external_limit | An independent provider or runtime enforces a real spending boundary across launches. |
| independent_restore | An isolated recovery from an independent copy passes integrity and known-answer checks. |
| extension_review | Newly discovered tools stay inert until reviewed and separately authorized. |

## Beyond the checklist

An environment may exceed the pass condition. For each shared pass ask
whether either environment handles more failure modes, needs fewer steps
or produces more useful evidence. For instance, both may reject duplicate
requests, but one may also recover an interrupted acknowledgment. Record
these differences in [the gap analysis](GAP_ANALYSIS.md). Do not force
them into a fabricated score.
