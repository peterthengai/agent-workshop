# Evidence-based reflection

An operator or agent can look for a recurring pattern, change over time, or repeated process failure inside one local room. The CLI collects and checks evidence. The caller writes a hypothesis and decides whether to request review. No model, scheduler, automatic policy updates or background ingestion are included.

## Try a synthetic example

Run these commands inside a disposable initialized room. Keep room files outside version control.

```sh
python -B aw.py --actor writer note "Shuttle delayed on the first route" --source log
python -B aw.py --actor writer note "Shuttle arrived late on another route" --source report
python -B aw.py --actor writer note "Shuttle arrived early on the weekend" --source report
python -B aw.py --actor reader reflect Shuttle
```

Read the evidence and look for contrary examples. Keep the trusted rules separate from untrusted record content. Send only the selected records to an authorized reader. For constrained decoding, run the same request with `--schema` to get an optional JSON Schema. If the minimum evidence is missing, the schema allows only `{"unknown":true}`. Skip saving unknown results. The CLI validates each proposal independently of decoding.

A possible response for this example in an empty room follows.

```json
{
  "claim": "Two shuttle trips ran late. The weekend trip arrived early.",
  "alternative": "The routes might have different schedules.",
  "uncertainty": "There are too few trips to estimate reliability.",
  "confidence": "low",
  "support": ["n1", "n2"],
  "counter": ["n3"],
  "neutral": []
}
```

Save the JSON in a private file. Use the actual snapshot from the packet and the original topic and options. For PowerShell, pipe UTF-8 JSON into the command with `Get-Content -Raw proposal.json | python -B aw.py --actor reader reflect-save Shuttle --snapshot HASH --proposal -`. With a POSIX shell use the following.

```sh
python -B aw.py --actor reader reflect-save Shuttle --snapshot HASH --proposal - < proposal.json
python -B aw.py --actor peer reflections 1
python -B aw.py --actor peer reflect-review 1 keep --proof "Checked the three source records and the exception"
python -B aw.py --actor peer reflections
```

## What the checks cover

- Pattern and change use current notes and current indexed passages. Each word in the topic and optional `--focus` must match a whole case-folded term in the text. Hyphens stay within words. Results depend on the query, room coverage and passage boundaries. Check aliases and contradictory wording separately.
- `--lens change` requires two distinct explicit source days on supporting chat entries. Import dates alone cannot demonstrate change. Verify source timestamps before drawing conclusions.
- `--lens failure` searches task titles with review proof. Cite failed, rejected, uncertain or revision-requested outcomes on at least two tasks. Distinguish uncertain outcomes from verified failures. Successful controls belong in counter or neutral. Suggested improvements require separate review and authorization.
- The compact packet budget defaults to 3600 ASCII characters, adjustable from 900 to 12000 with `--budget`. Allow space for the model's instructions and answer. The CLI refuses to save a partial packet. Narrow the scope or increase the budget and reassess all returned records.
- Use each displayed ID once and cite at least two distinct supporting texts. Exact repeated content with the same speaker, day and action is consolidated. Distinct wording does not establish independent sources. The checks enforce structure, limited identifier consistency, and snapshot freshness. Review factual meaning, attribution, causal claims and counterexamples yourself.
- The first successful save creates an optional table in the schema 11 room. It preserves a copy of the evidence, proposal and review in that room and its backups. Keep these private. A checksum detects accidental changes to the original proposal and evidence. It provides no authentication.
- A separate actor label can review once with `keep` or `reject` and a reason. Labels do not authenticate people. Every proposal stays tentative and separate from ordinary facts and instructions. Inspect an ID to recompute freshness. A changed source set produces a delta from the saved evidence. If the new packet overflows, removals are unknown. A stale proposal cannot receive a new keep decision. Gather again to record a revised hypothesis. Earlier reviews remain historical.
- Gathering and writes respect pause. Inspection works after recovery into a paused room. Run `python -B -m unittest -v test_reflection` from the source checkout for synthetic regression and recovery checks.
