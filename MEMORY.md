# Local memory operations

## 0.25 • Automatic signals

Ordinary writes can flag note corrections, document revisions, possible conflicting scalar fields in notes shaped like {"ref":"R9","facts":{"gate":1}}, repeated uses of "prefer", similarly titled failures across tasks and completed goal work. The detector checks a bounded recent sample of 64 notes or events. These heuristics can miss changes or yield false positives. All operations use the current room and respect pause.

A startup with space reports review_pending. Inspect memory-review. A host can run memory-pick SESSION at most twice per actor and supplied session name. Close a signal using memory-close ID --proof REASON after checking its references in the originals. Reopening a host should resume reserved items from memory-review. The pending queue holds 64 signals and reports saturation. While saturated it skips new signals. No automatic model calls, promotion, spending or dispatch. Session labels are advisory and do not authenticate callers. Use reflect for a topic that merits examination.


## 0.26 • Hybrid search

memory-search QUERY uses current terms. Supply --provider NAME --vector JSON to fuse lexical and cosine ranks, preserving exact mixed identifiers. Use a unique provider label per embedding model and preprocessing version. A local adapter can read memory-missing NAME, embed its items and pass a map of item key to numeric array via memory-index NAME - on UTF-8 stdin. Repeat until empty. Cached vectors stay private in the room and its backups. Only hashes matching current content are eligible. The host controls the provider and all transfers. Missing vectors leave keyword search available. Coverage and excerpt flags matter. This implementation scans current text and targets small rooms.


## 0.27 • Dates and associations

memory-timeline TOPIC --as-of YYYY-MM-DD shows what was imported by the end of that UTC day, including historical matches and explicit successor IDs. Passage revisions point to documents (d), not equivalent passage lines. Use --event-through YYYY-MM-DD for a separate source-day cutoff. This excludes undated material. Inspect original evidence, especially for timestamps and edited documents.

memory-links "West Port=Westport" Ferry returns up to five examples per pair of controlled names found in the same current passage or note. An edge establishes only co-mention. No identities or relationships are inferred.
