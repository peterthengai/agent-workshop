# Design and limitations

## Boundary

One folder represents one installation. A new installation starts with no
tasks, notes or messages. The initializer refuses existing paths and paths
inside Git worktrees. It copies one Python file and generates instruction files
from a common template. Updating the source checkout leaves existing copies
unchanged. There is no automatic updater or schema migration in this release.

The CLI locates work.sqlite3 beside its own script. Operational commands refuse
to create a missing database. Use `python aw.py --version` to identify a copy.
Times are SQLite UTC timestamps. Writes use transactions with a bounded wait
for a local writer. Avoid network filesystems and synchronized folders.

## Contracts

**Tasks.** A task can depend on one earlier task. This ordering prevents
cycles. A single conditional update awards a claim only while the prerequisite
is complete and the task has no owner. Release requires the owner's label.
Completion requires a nonempty evidence description. A crashed actor can resume
under the same label. No timeout silently transfers ownership.

**Notes.** A correction references an earlier note and preserves its text.
Only the latest revision appears in default searches. A note can have at most
one direct successor. SQLite FTS5 matches all search words in the body, returns
up to 20 results in relevance order, and includes source and author. Search
does not establish the truth of the results. Inspect competing sources manually.

**Handoffs.** Sender and request ID identify one message. An identical retry
returns the existing receipt. Reusing the key for different content or another
recipient fails. An acknowledgment clears the recipient's unread entry without
erasing history. The sender sees the latest 20 receipts. Nobody is awakened
by a message. Explicitly check the inbox at the beginning of each session.

**Failures.** Commands write JSON on success. Treat every nonzero process exit
as a failure. Inspect state before retrying an uncertain write. Only message
sends and acknowledgments are designed for automatic replay. Inputs are data.
The CLI never executes stored text.

## Next engineering milestones

1. Versioned backup, isolated restore and migration tests, including interrupted
   writes and checks for stale search results.
2. Verify instruction discovery and handoff behavior in real clients using
   the same synthetic exercise and record unsupported capabilities.
3. Before adding automation, introduce approval records, a global concurrency
   cap, bounded retries, usage accounting and a fail-closed spending limit.
   This version has no control over model costs or external execution.
4. Add optional local retrieval and model adapters only where measurement
   shows an improvement over the baseline.

Keep code delivery separate from instance data. Do not merge a working
directory back into the distribution. Review every public change independently.
