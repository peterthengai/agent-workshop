# Managed work in Agent Workshop 0.20

Use the room's own aw.py with Python 3.10+ and a local SQLite database. Keep a verified backup before updating the runtime. All participants must use the same version. Schema 11 gains optional tables on first use. Older clients do not enforce these controls. A rollback needs the matching prior code and prior verified database in a separate destination. Preserve later work for reconciliation.

These are cooperative checks between trusted local participants. Actor labels are self-declared. Filesystem permissions, independent review and provider limits remain essential. No command here starts a model, calls a paid endpoint or installs a background service.

## Claim files and check handoffs

From a room directory, create a task, claim one or more paths and check for drift immediately before editing.

~~~text
python -B aw.py --actor writer add "Update a section"
python -B aw.py --actor writer claim 1 --repo ../project --file docs/intro.md --git
python -B aw.py --actor writer file-check 1 --repo ../project --expect BASELINE_DIGEST
python -B aw.py --actor writer file-check 1 --repo ../project
python -B aw.py --actor writer finish 1 --repo ../project --fingerprint REVIEWED_DIGEST --evidence "Reviewed diff and passed documentation checks"
python -B aw.py --actor reader files --task 1
~~~

Use actual IDs and digests. Review the worktree diff and staged changes before supplying the current fingerprint. A mismatch blocks completion. A transfer carries the original baseline forward. Release and interruption invalidate the active lease. Retain the current claim ID for tasks that require it. Generic --resource labels remain exact and independent.

Use --git only with a trusted checkout and Git binary. It compares HEAD and selected index entries alongside regular file hashes and modes. Omit it for local folders. Paths are relative, case folded conservatively, and checked for ancestor overlap and existing file identities in this room. Links, nested Git metadata and Windows reparse points are refused. Claims cover at most 64 paths, 4096 entries and 128 MiB. The comparison cannot identify who made an edit, lock out external editors, prevent a write race or follow a link created after inspection.

## Capture selected work

~~~text
python -B aw.py --actor writer session-open shift --include tasks notes messages
python -B aw.py --actor writer session-close shift
python -B aw.py --actor writer session-resume shift
~~~

Between open and close, successful supported actions automatically record references. Tasks are the default. Capture covers add, claim, finish, release, revoke, verify, review, revalidate, note, send and ack. Resume reads the newest 100 events and resolves current owners, stages, replacement note IDs and acknowledgments. Native chats, file bodies, message bodies, credentials and claim tokens are outside capture. Titles and IDs may still be private. A stop or restore ends capture. Use a fresh name for the next session.

## Propose a local skill

~~~text
python -B aw.py --actor writer distill docs-check 1 --step "Review changes against current requirements"
python -B aw.py --actor reviewer lessons
python -B aw.py --actor reviewer decide-lesson docs-check approve --proof "Repeated on a second fixture"
python -B aw.py --actor writer skill docs-check
~~~

A deterministic draft uses the current successful submission, prerequisites, cited notes, steps and evidence. Inspect the underlying records before approving. A different reviewer can approve or reject once. Invalidation or a new submission blocks reuse. Output is untrusted local Markdown in JSON. It may contain private text. No instruction is installed or executed.

## Bound a run tree

An explicit first pool makes future provider issue calls require an active managed ticket in the entire room. Ordinary reserve is then unavailable. There is no automatic reset. Test in a disposable room before adopting. Choose costs in millionths of a consistent currency and use conservative positive upper bounds. Never dispatch when costs are unknown.

~~~text
python -B aw.py --actor lead register coordinator manual
python -B aw.py --actor worker register assistant manual
python -B aw.py --actor lead limits --slots 4 --tokens 10000 --micros 1000000
python -B aw.py --actor lead pool batch --tokens 8000 --micros 800000 --parallel 2 --runs 4 --depth 1 --retries 1 --seconds 600
python -B aw.py --actor lead admit batch root --tokens 2000 --micros 200000
python -B aw.py --actor worker admit batch child --parent root --tokens 1000 --micros 100000
python -B aw.py --actor worker issue PREPARED_PACKET_ID --ticket child
python -B aw.py --actor worker settle child --tokens 750 --micros 80000
python -B aw.py --actor lead settle root --tokens 1500 --micros 150000
python -B aw.py --actor lead pools
~~~

Prepare the packet separately using [provider instructions](PROVIDERS.md). Each issue consumes one ticket once. A ticket does not confer permission. Record provider results separately and settle with actual usage only after checking evidence. Unreported usage remains reserved. Settle leaves first. A declared retry uses a new ticket with --retry OLD_TICKET and the same parent. Fresh sibling jobs count toward the absolute run cap even if mislabeled. One initial root per pool. Closed reservations still count. An overrun increases room commitments and blocks the affected pool.

Use halt-pool NAME as its owner to stop further admissions and issues. A room stop or recovery invalidates prior pools even after restart. Deadlines are checked at admission and issue using the host clock. No background cancellation occurs. Stop in-flight work at its provider. Other clients, direct API calls, external concurrency, actual billing, false reports and new budgets created by trusted operators are outside these controls.

## Inspect one room

~~~text
python -B aw.py --actor lead dashboard
python -B aw.py --actor lead dashboard --html > overview.html
~~~

Use a new private output path. This filterable static snapshot has no server or network dependency. Regenerate to refresh. Values come only from local records. Empty reports do not establish zero provider spend. Protect snapshots like the database.
