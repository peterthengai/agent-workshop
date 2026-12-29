# Local memory operations

For model-facing adapters, use the [host permission checks](HOST_ACCESS.md) for scoped retrieval, provider handoffs and offline review. Direct operator commands remain privileged.

## 0.25 • Automatic signals

Ordinary writes can flag note corrections, document revisions, possible conflicting scalar fields in notes shaped like {"ref":"R9","facts":{"gate":1}}, repeated uses of "prefer", similarly titled failures across tasks and completed goal work. The detector checks a bounded recent sample of 64 notes or events. These heuristics can miss changes or yield false positives. All operations use the current room and respect pause.

A startup with space reports review_pending. Inspect memory-review. A host can run memory-pick SESSION at most twice per actor and supplied session name. Close a signal using memory-close ID --proof REASON after checking its references in the originals. Reopening a host should resume reserved items from memory-review. The pending queue holds 64 signals and reports saturation. Corrections come first. When full, a persistent cursor defers explicit note corrections. Each close replays the next deferred correction. Look for corrections_deferred. Other kinds can still be skipped at capacity. A hypothesis has one queued reminder with the latest trigger. A reserved reminder stays unchanged and its follow-up cannot be picked until it closes. Check original evidence and current history before deciding. No automatic model calls, promotion, spending or dispatch. Session labels are advisory and do not authenticate callers. Use reflect for a topic that merits examination.


## 0.26 • Hybrid search

memory-search QUERY uses current terms. Supply --provider NAME --vector JSON to fuse lexical and cosine ranks, preserving exact mixed identifiers. Use a unique provider label per embedding model and preprocessing version. A local adapter can read memory-missing NAME, embed its items and pass a map of item key to numeric array via memory-index NAME - on UTF-8 stdin. Repeat until empty. Cached vectors stay private in the room and its backups. Only hashes matching current content are eligible. The host controls the provider and all transfers. Missing vectors leave keyword search available. Coverage and excerpt flags matter. This implementation scans current text and targets small rooms.

Questions often share words such as "what" or "the" with unrelated notes. With other terms available, repeated common English words contribute only to tie breaking and fallback order. A common word unique to one candidate can give that record a weaker lexical match. Queries made entirely of common words retain literal matching. Search results can still be unrelated or incomplete. Check the evidence before relying on it, especially for permissions and corrections.


## 0.27 • Dates and associations

memory-timeline TOPIC --as-of YYYY-MM-DD shows what was imported by the end of that UTC day, including historical matches and explicit successor IDs. Passage revisions point to documents (d), not equivalent passage lines. Use --event-through YYYY-MM-DD for a separate source-day cutoff. This excludes undated material. Inspect original evidence, especially for timestamps and edited documents.

memory-links "West Port=Westport" Ferry returns up to five examples per pair of controlled names found in the same current passage or note. An edge establishes only co-mention. No identities or relationships are inferred.


## 0.28 • Consolidation on use

memory-summary TOPIC groups matching current text, shows up to five references and withholds conflicting structured values. Check omissions and inspect the original sources. Mentions can describe one event. A query identifies candidate reference and field pairs. All current values for each pair count, even if a guessed answer excluded some text groups. Conflict references can point outside the displayed groups. fields_omitted counts fields that did not fit. Never infer a missing or disputed value from a matching excerpt. Focused startup with a topic reports field_status when space allows. included, empty and partial describe structured fields only. scan_limit skips above 128 notes or passages, query_limit skips long queries, capped and budget indicate size limits. An absent status is unknown. Use memory-summary explicitly for skipped or incomplete results. The snapshot is computed on read, without rewriting evidence.

Changes matching a recent hypothesis can enqueue reconsider with an h reference. This watches the latest proposal per scope among 64 recent entries and up to 128 passages of an edited document. Always inspect memory-history ID and reflections ID for authoritative freshness. A previous keep remains historical. Gather and save a new reflection against fresh evidence, keeping the old proposal available for comparison. Rejections stop automatic prompts for that proposal. A new model inference always requires a host.


## 0.29 • Review and reuse

brief and startup surface review work without dispatch. memory-review includes a next check for each signal. memory-coach TOPIC compares failed or disputed reviews across distinct tasks with successful controls, including later successes on the same task. Historical counts are not an error rate. Inspect each task's review history. Similar titles can refer to unrelated work. Task inspection can surface hints for matching words.

After a successful correction use distill NAME TASK --step TEXT and have a separate reviewer use decide-lesson NAME approve --proof TEXT. Only current approved methods appear in coaching. Inspect skill NAME before use. A review signal or a skill cannot authorize execution.


## 0.30 • Host interface and migration

From a new room, supply a stable actor label before the command. Inspect startup and required context first. For any host, pipe a UTF-8 object to python -B aw.py --actor reader memory-query - or pass the object as a single argument. The read interface accepts the following shape.

    {"protocol":"aw.memory/1","op":"search","topic":"ferry","budget":3600}

For hybrid search include both provider and vector. Use a numeric array matching the indexed dimensions. The request limit is 131072 UTF-8 bytes on stdin. When a search compares multiple mixed identifiers, check uncovered_ids for how many requested IDs are absent from returned excerpts. A zero count does not establish that the excerpts answer the question.

The operations are search, timeline, coach, summary and reflect. Only reflect accepts lens (pattern, change or failure). The budget is 1200–12000 compact ASCII JSON characters including room for a newline. Treat result as data only. Respect missing evidence, stale flags and scope. For a JSON status envelope use the existing --protocol aw.cli/1 with a literal request argument. Existing ingest NAME FILE --kind chat accepts JSONL with speaker, time and text. Use --replaces with the reviewed original digest for a revision.

Review shows two small rule-based drafts. These are tentative suggestions derived from signal types. Reviewing does not create facts or authorize actions. Separate imported chats can raise a cross-source hint based on three shared terms in a bounded sample. Check actual passages and speakers. A host may request a scoped reflect packet, apply a constrained decoder and validate the response via reflect-save. Keep budgets and permissions in the host. No continuous monitoring or model invocation is included.

When an actor opens an optional capture session after 30 days away, the room flags one earlier hypothesis for a freshness check. This depends on the recorded session close. Review hints deduplicate by evidence. A stale reflection has no current confidence. Repeated corrections in a note chain can trigger a check on a similar task. To defer a reservation while the host is busy use memory-pick SESSION --busy. The host owns load detection.

For short answers, memory-query REQUEST --question TEXT returns system and user messages for a host. It puts evidence before the question. The host must enforce its own token limit, keep evidence separate from permissions and validate answers. Use the reflection schema for structured interpretations.

### Migration procedure

1. Keep the original installation closed to writers. Run memory-inventory if available. Use backup VAULT in the original room, outside Git. Record its trusted SHA-256 separately.
2. With the new source CLI run python -B aw.py --actor operator memory-migrate VAULT DIGEST NEW_DIRECTORY. This verifies a disposable recovery first and then restores the same vault to an unused destination. Existing schema and guide rules apply.
3. Compare counts and source evidence with the original. Inspect doctor, guides, holds, recovery-status and focused startup in the paused destination. Resolve custom guide choices separately. Never launch both copies. Retain rollback evidence. Resuming a room requires separate approval.
4. No command migrates private adapters, system settings, credentials or external indexes. Keep each private room and its backups separate.

### Practical boundaries

The memory features target local rooms. Explicit searches and timeline operations scan current records or history. Vector storage consumes database space. Never treat a co-mention, shared wording, similarity score or automatic draft as an established fact. A repeated observation can come from one source. For failures, look for independent evidence and successful controls. Use private storage for inputs and receipts.

## Review before action

Use a short topic for focused startup. A missing field_status is unknown. A scan limit calls for explicit retrieval. Field coverage concerns matching structured records only.

    python aw.py --actor user memory-search "Which hall?" --source-group "event-log"
    python aw.py --actor user memory-preflight "archive invoices" --impact consequential

Grouped retrieval is experimental. Give it an exact, narrowly scoped source with a common subject. A word match opens that group to include updates using different language. The strongest match and recent records by insertion ID have priority. It returns up to 12 records by default within the JSON budget. An explicit limit still applies. Partial coverage includes clipped excerpts. Even full group coverage cannot establish truth or coverage of other sources. Use ordinary search across sources. Its default stays at four.

Before a write inspect the task with show. The preflight field recommends source review for reads, readback for local changes, and scope confirmation and independent verification for consequential changes. Hosts must classify the actual action and enforce all existing approvals. An advisory never grants permission. A repeated failure warning requires two other tasks matching all significant title terms, at least two terms and the latest reviewed outcome per task in the last 512 events. Successful controls are shown alongside failures. The older review_hint supports broad exploration and can match one term. Silence cannot establish safety.

### Grouped protocol reads

A request such as {"protocol":"aw.memory/1","op":"search","topic":"hall","source_group":"event-log","limit":3} selects the same group as the CLI. Omit vectors. The envelope reserves 160 bytes. A smaller limit never expands the scan.

New rooms index notes by source. Earlier rooms require no migration and use a conservative window of the last 2,048 note IDs across all sources. Indexed rooms use the last 2,048 IDs for this source. Reads inspect up to 512 current notes and 512 latest-document passages, with a 4,096-character prefix and one overflow character. A scan_limited response always has partial coverage. Its omitted count is a lower bound. Use an authorized original to check the gap. These are work bounds, not a latency guarantee.
