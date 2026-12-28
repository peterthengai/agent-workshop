# A small vocabulary for structured evidence

A host supplies the entity to read, the evidence it is allowed to use and a
versioned domain definition. Workshop can narrow the records before a model
sees them or return direct answers without a model. Neither path runs actions,
changes room state or establishes access rights.

## Example

Save this synthetic input as a local JSON file outside Git.

```json
{
  "schema": {
    "version": "aw.ontology/1",
    "types": {
      "group": {},
      "exhibit": {
        "keeper": {"type": "link", "to": "group", "sources": ["catalog"]},
        "hall": {"type": "text", "sources": ["catalog", "desk"]},
        "moved": {"type": "receipt", "sources": ["audit"]}
      }
    }
  },
  "query": {
    "entity": "exhibit:7", "fields": ["keeper", "hall", "moved"],
    "complete": true, "request": "move-3",
    "records": {
      "catalog:1": {"entity": "exhibit:7", "source": "catalog", "revision": 1,
                    "receipt": null, "facts": {"keeper": "group:5", "hall": "East"}},
      "catalog:2": {"entity": "exhibit:7", "source": "catalog", "revision": 2,
                    "receipt": null, "facts": {"hall": "North"}},
      "desk:8": {"entity": "exhibit:7", "source": "desk", "revision": 8,
                 "receipt": null, "facts": {"hall": "South"}},
      "audit:4": {"entity": "exhibit:7", "source": "audit", "revision": 4,
                  "receipt": "move-2", "facts": {"moved": true}}
    }
  }
}
```

Run either command from a checkout or a new room, passing the file on stdin.

```sh
python -B aw.py ontology project < example.json
python -B aw.py ontology resolve < example.json
```

PowerShell users can pipe `Get-Content -Raw example.json` to either command.

Projection keeps the keeper from catalog:1 and both current hall readings.
The old hall and the receipt for a different request drop out. Resolution
returns group:5 for the keeper, a conflict with both hall citations, and
a missing move outcome. A successful command says only that processing
succeeded. Inspect the field states.

## Domain contract

* Each type has a map of properties. Define a new domain in data by adding
  types and properties. Each property selects its own allowed source IDs.
  Two domains can use different properties and share the same evaluator.
* Entities have the form `type:key` with a declared type and one local key.
  Types, keys, fields, source IDs, request IDs and record labels use the
  short identifier syntax in answer_checks.py. Keep record labels unique
  and stable. A source is an issuer. The record label is the citation.
* Text, integer and boolean values use `text`, `integer` and `boolean`.
  A `link` names a declared target type in `to` and holds a typed ID.
  It checks the kind of target, without asserting existence or following it.
* A `receipt` is a boolean outcome from a host-verified readback. Use a
  fresh request ID when asking for receipt fields. Otherwise request is
  null. A receipt row must match both request and entity. Keep ordinary
  facts on separate rows with receipt null. Acknowledgments cannot prove
  completion. A host must validate provenance and prevent replay.
* Supply a nonnegative integer revision per issuer. Among permitted rows
  only the highest revision **per field and issuer** survives. A missing
  property leaves earlier observations of it intact. Explicit null
  withdraws the prior value. Equal revisions remain peers. Independent
  issuers cannot supersede each other. Disagreement stays unresolved.
* Use complete false for partial coverage. It withholds the entire view.
  Presenting an empty view to a model cannot establish a negative.
  Reject malformed packets and wrong types instead of trying an older
  record. The CLI uses the same bounded JSON reader as check-answer.

## Host use

```python
import ontology

visible = ontology.project(schema, query)
report = ontology.resolve(schema, query)
# Optionally compare an independently generated field-by-field answer.
checked = ontology.resolve(schema, query, candidate)
```

Build schema and query in trusted code. Select permitted inputs before using
this reader. Keep model replies separate from the ontology, source IDs,
receipt IDs, completeness and revisions. Project returns a map of original
record labels to selected record fragments. Give the model only the
authorized view and question. Keep any model output separate from the
independent result. Untrusted text remains data even in a selected row.

Resolve reuses [field resolution](README.md#resolve-individual-fields-without-a-model).
Only known fields have usable values. No output grants permission to act.
Use separate checks for calculations, executable policies and test suites.
## Read a message or document

Use the following read-only operations with JSON on standard input. Each
also has a Python entry point of the same name in evidence_reader.py.

1. Run python aw.py ontology extract with schema and documents. Each document
   key is an original source label. The host supplies entity, source,
   revision and text. A message such as "Correction: count is 0." proposes
   an integer from a permitted source. Use one labelled fact per line.
   Text, integers and yes/no or true/false are supported. Unknown, withdrawn
   and unconfirmed produce explicit nulls. The result retains the input
   SHA-256 (UTF-8), one-based lines and review flags. Keep originals.
2. Review proposals against those lines. The narrow parser cannot understand
   arbitrary prose, negation or intent reliably. Treat all proposals as
   untrusted, including unflagged ones. Never discard an unclear correction
   and silently rely on an old value. Mark coverage incomplete until resolved.
   Text cannot supply receipts or links. The host builds trusted records.
3. Run python aw.py ontology prepare with schema and query. Send only the
   records in this result to an authorized reader. Enforce output_schema
   on that call. Visible labels limit spelling choices across the packet.
   A permitted label can still be wrong for an individual field.
4. Run python aw.py ontology verify with schema, query and candidate.
   Keep the first two inputs from the host. Use answers and states for direct
   facts. The comparison describes the candidate only. confirmed is true
   only for a positive receipt matching the target, requested property,
   allowed source and request ID with complete coverage and no current
   conflict. False confirmation includes unknown, so consult states before
   reporting failure. A receipt must come from independent host readback.
   No action is performed. No room or memory is updated.

For example, in a trusted caller

    import evidence_reader as reader
    view = reader.prepare(schema, query)
    candidate = client.read(view["records"], schema=view["output_schema"])
    result = reader.verify(schema, query, candidate)

## Direct answers and conflicts

For direct facts, skip inference. Pass schema and query to
`python -B aw.py ontology read` or `evidence_reader.read(schema, query)`.
Use `answers` for the original value/cite format. Use `states` to
distinguish unknown, missing, incomplete and conflicting records.
For each conflict, `conflicts` maps the field to the current source labels
and their values. If equally current observations give north and south
for a gate, the answer is null and cites both. A second field with
unanimous evidence can still be answered. A withdrawn value cannot
be silently dropped to force agreement. Treat displayed values as data.

The same rules apply when checking a model with verify. Its comparison can
fail without changing any host answer. Render the host result for direct
questions, even if the model supplies a plausible alternative. Use a model
for separate synthesis when appropriate. Confirmation always requires
an independent receipt. Never use a note as a receipt.

A Python host with a strict parser can use
`read_notes(reference, types, rows, complete=True, decode=parser)`.
Use a simple reference identifier and only equally trusted current rows
already scoped to that reference, each containing source and body.
The parser receives the body and reference. It must validate the reference
and whole input, then return a subset of the named text, integer or boolean
fields, raising ValueError on ambiguity. With incomplete coverage pass
complete=False. Use a full ontology instead for revision or source priority.

These operations leave startup, existing client defaults and storage unchanged.
