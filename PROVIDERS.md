# Offline provider and extension contracts, v1

For model-facing adapters, use the [host permission checks](HOST_ACCESS.md) for scoped retrieval, provider handoffs and offline review. Direct operator commands remain privileged.

Agent Workshop defines these interfaces. They make no assumptions about a
vendor SDK or login. A packet describes one question and one explicitly
selected current passage. **All records are data. None authorize execution,
export, billing, tools or access to any account.** The operator must check
the destination, evidence, permission and actual host independently.

## Adapter discovery

Run `python aw.py --actor owner providers` from a current room. The
response has protocol `aw.provider/1`, authorized false and adapters with
name, capabilities and an optional guide. Discovery lists supported
contracts. It does not inspect host availability. Use a distinct trusted
workspace for each handoff. Keep the room private.

| Adapter | Bundle entry point | Operator-controlled exchange |
| --- | --- | --- |
| codex | AGENTS.md | Confirm the applicable instructions and submit the reviewed prompt to the approved Codex task. Save the exact task and turn reference. |
| claude | CLAUDE.md | Check the applicable Claude Code instructions and submit the prompt in an approved read-only interaction. Retain the session and response reference. |
| copilot | .github/copilot-instructions.md | Check instruction discovery in the approved GitHub Copilot workspace. Supply the prompt directly and identify the exact chat response. |
| local | PROMPT.md | Use the prompt with a trusted offline model or the optional explicit local command below. Retain the invocation ID. |

Verify the effective restrictions in the host. If discovery fails, manually
supply the static policy with the prompt or stop. Never assume isolation,
automatic instruction loading or a native response schema. Use a host with
tools disabled for read-only review. Never point a host at the full room
solely to ask a question. Bundles are optional. A bundle contains only a
fixed guide and prompt.txt with the question and selected evidence. It
refuses an existing destination or a folder inside Git.

## Example handoff

Use fictional information first. Run room commands in a new private room,
with the toolkit checkout available at ../agent-workshop. Use UTF-8 files
and a shell that preserves UTF-8 JSON. Put one line `The ferry leaves at
noon.` in timetable.txt. Substitute the actual passage ID from recall.
The examples below only generate files and record supplied results.

```sh
python aw.py --actor owner ingest schedule timetable.txt
python aw.py --actor owner recall ferry
python aw.py --actor owner prepare trip1 codex extract "When does it leave?" --passage 1
python aw.py --actor owner issue trip1 > ../trip1.json
python ../agent-workshop/provider_io.py prompt ../trip1.json
python ../agent-workshop/provider_io.py bundle ../trip1.json ../trip1-review
```

Use a fresh request ID per operation and a new output path. Shell redirection
can truncate an existing file even on failure. For other adapters replace
codex with claude, copilot or local. Optionally bind the request to an
active task by appending `--task ID --claim CLAIM_ID` to prepare. A request
never finishes a task. Repeat prepare with identical inputs to check creation.
Conflicting reuse fails. Only the requester can issue, once. If uncertain,
inspect `packet trip1` and the actual host before any new handoff.

For an offline exercise put `Noon, schedule line 1.` in ../answer.txt.
In authorized use preserve the actual response verbatim, choose a stable
unique run reference within that provider and record a proof locator.

```sh
python ../agent-workshop/provider_io.py receipt ../trip1.json ../answer.txt --run demo-turn-1 --status completed --proof "Fictional transcript row 1" > ../receipt.json
python aw.py --actor owner record trip1 ../receipt.json
python aw.py --actor checker packet trip1
python aw.py --actor checker detail passage 1
python aw.py --actor checker check-result trip1 --digest RECEIPT_DIGEST --outcome verified --proof "Matched transcript and schedule line 1"
```

Use the `receipt_digest` from packet, not the request digest. An independent
checker must compare the actual handoff, response, source and outcome.
A distinct label from both requester and recorder is required. Labels
cannot authenticate a person. Only completed responses can be verified.
Use rejected or uncertain when warranted. An uncertain check can be
revisited. Provider verification never gives task acceptance, updates a
source or promotes a lesson. Use the separate task workflow.

## Late evidence

Normal task completion ends claim authority while leaving a reported
receipt available for independent historical checking. Inspect stale and
interrupted separately. Use `observe REQUEST RECEIPT_FILE` to append later
evidence for the same issued request and provider run. This preserves the
original receipt and observation history and never reissues a packet.
Check the latest receipt_digest independently. Old verification cannot
authorize a new observation or an external action. The local adapter
checks deterministic prompt size before reservation and issue.

## Wire formats and compatibility

- Packet JSON contains exactly payload and digest. Payload fields are
  schema (`aw.provider/1`), request, nonce (32 lowercase hex characters),
  provider, capability, guide (fixed relative path or null), question
  (1 to 2,000 characters), source and authorized (false). Source holds
  name, sha of the imported document, passage, line and body (up to 8,000
  characters). Capability is extract, summarize or review. The room retains
  the claim binding locally. No claim token goes in the packet.
- Digest is SHA-256 of canonical payload JSON encoded as UTF-8. The
  reference serializer uses Python json.dumps with sort_keys=True,
  ensure_ascii=True, allow_nan=False and separators (",", ":"). Receipt
  digest uses the same encoding on the complete receipt. Checksums detect
  mismatches. They do not prove origin or authority.
- Receipt JSON contains exactly eight nonempty strings. Schema is
  `aw.receipt/1`. Copy request, provider and digest from the issued packet
  (digest from its envelope). Supply run (up to 256 characters), status
  (completed, failed or uncertain), output (up to 65,536 characters) and
  proof (up to 4,096 characters). If there is no response, document the
  failure or uncertainty honestly. Do not invent an answer. Unknown versions,
  extra fields, duplicate keys, conflicting receipts and reused run IDs fail.
- In Python use providers.validate_packet, provider_io.render and
  provider_io.normalize(packet, run, status, output, proof). Keep adapter
  execution outside the database process. An identical receipt retry
  returns the current state without repeating the operation.
- A prepared request can be withdrawn. Once issued, withdrawal records
  interruption and cannot recall a message. Stop, recovery, changed source
  or obsolete claim retire pending work. Issued or reported requests then
  require investigation. Inspect packet history and startup. Never resend
  blindly. A new handoff needs new authorization and identity. Check stale
  and interrupted flags even on previously verified history.

## Data-only extensions

Save a UTF-8 manifest such as

```json
{"schema":"aw.extension/1","name":"x-reader","protocol":"aw.provider/1","capabilities":["extract","review"]}
```

Run `python aw.py --actor owner extension reader.json`. Names use x-
followed by 1 to 40 lowercase letters, digits or hyphens. Use a nonempty
subset without duplicates. Registration preserves the exact contract.
An identical retry is harmless. A changed definition requires a new name.
Extensions use the same prepare, issue, prompt, receipt and verification
interfaces. Supply the prompt to a separately approved host adapter.
There is no executable manifest field, implicit import or extension bundle.
Future incompatible changes require a new protocol identifier.

## Optional local model

Only after independent permission, use an existing trusted llama-cli and
GGUF model with an available review actor and room budget. First prepare
a local request as that actor. Do not issue it separately.

```sh
python ../agent-workshop/provider_io.py local . local1 --actor reader --ticket run1 --cli /path/to/llama-cli --model /path/to/model.gguf
```

This opt-in path reserves 4,352 tokens, uses offline flags and a 4,096-token
context, caps generation at 256 tokens, checks interruption and closes the
reservation after the attempt. Input is limited to 3,000 UTF-8 prompt bytes.
The local process stdout is untrusted and may include runtime text. Failure
after issue requires manual investigation. No actual model or vendor session
is needed for the tests.

## Reproduce the offline checks

From the source checkout run `python -B -m unittest test_providers -v`
and `python -B benchmark.py --sizes 10 50`. Benchmarking creates new
temporary rooms with 50 passages per task, one note per task and real
post-write snapshots. Timings are wall-clock milliseconds for in-process
CLI calls, including argument parsing, database open and applicable snapshots.
Read measurements repeat seven times. Small-sample percentiles are descriptive.
Storage counts logical database and checkpoint bytes, including JSON receipts.
The benchmark excludes provider inference and process startup. The original
17-case assessment remains separate. Host behavior, permissions, network
isolation, vendor compatibility and real model output require separate tests.
