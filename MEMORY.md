# Local memory operations

## 0.25 • Automatic signals

Ordinary writes can flag note corrections, document revisions, possible conflicting scalar fields in notes shaped like {"ref":"R9","facts":{"gate":1}}, repeated uses of "prefer", similarly titled failures across tasks and completed goal work. The detector checks a bounded recent sample of 64 notes or events. These heuristics can miss changes or yield false positives. All operations use the current room and respect pause.

A startup with space reports review_pending. Inspect memory-review. A host can run memory-pick SESSION at most twice per actor and supplied session name. Close a signal using memory-close ID --proof REASON after checking its references in the originals. Reopening a host should resume reserved items from memory-review. The pending queue holds 64 signals and reports saturation. While saturated it skips new signals. No automatic model calls, promotion, spending or dispatch. Session labels are advisory and do not authenticate callers. Use reflect for a topic that merits examination.


## 0.26 • Hybrid search

memory-search QUERY uses current terms. Supply --provider NAME --vector JSON to fuse lexical and cosine ranks, preserving exact mixed identifiers. Use a unique provider label per embedding model and preprocessing version. A local adapter can read memory-missing NAME, embed its items and pass a map of item key to numeric array via memory-index NAME - on UTF-8 stdin. Repeat until empty. Cached vectors stay private in the room and its backups. Only hashes matching current content are eligible. The host controls the provider and all transfers. Missing vectors leave keyword search available. Coverage and excerpt flags matter. This implementation scans current text and targets small rooms.


## 0.27 • Dates and associations

memory-timeline TOPIC --as-of YYYY-MM-DD shows what was imported by the end of that UTC day, including historical matches and explicit successor IDs. Passage revisions point to documents (d), not equivalent passage lines. Use --event-through YYYY-MM-DD for a separate source-day cutoff. This excludes undated material. Inspect original evidence, especially for timestamps and edited documents.

memory-links "West Port=Westport" Ferry returns up to five examples per pair of controlled names found in the same current passage or note. An edge establishes only co-mention. No identities or relationships are inferred.


## 0.28 • Consolidation on use

memory-summary TOPIC groups matching current text, shows up to five references and withholds conflicting structured values. Check omissions and inspect the original sources. Mentions can describe one event. Focused startup adds matching structured fields when space allows. The snapshot is computed on read, without rewriting evidence.

Changes matching a recent hypothesis can enqueue reconsider with an h reference. This watches the latest proposal per scope among 64 recent entries and up to 128 passages of an edited document. Always inspect memory-history ID and reflections ID for authoritative freshness. A previous keep remains historical. Gather and save a new reflection against fresh evidence, keeping the old proposal available for comparison. Rejections stop automatic prompts for that proposal. A new model inference always requires a host.


## 0.29 • Review and reuse

brief and startup surface review work without dispatch. memory-review includes a next check for each signal. memory-coach TOPIC compares failed or disputed reviews across distinct tasks with successful controls, including later successes on the same task. Historical counts are not an error rate. Inspect each task's review history. Similar titles can refer to unrelated work. Task inspection can surface hints for matching words.

After a successful correction use distill NAME TASK --step TEXT and have a separate reviewer use decide-lesson NAME approve --proof TEXT. Only current approved methods appear in coaching. Inspect skill NAME before use. A review signal or a skill cannot authorize execution.
