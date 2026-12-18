# Improvement proposal

Use this worksheet privately. Describe behavior without copying the
implementation or revealing where an idea originated. A blank worksheet
belongs in the public project. A completed worksheet stays local.

## One issue per proposal

1. **Desired behavior.** What should an assistant user be able to observe?
2. **Problem.** Give a fictional example and its consequence. Identify whether this is verified in the public toolkit or a hypothesis.
3. **Existing alternative.** What can the public project already do? Could a documentation change solve it?
4. **Proposed change.** Describe a general outcome with a clear scope. Avoid internal names, code, schemas and distinctive operating sequences.
5. **Tradeoffs.** Identify one cost, one safety concern and the simplest rollback.
6. **Acceptance test.** Specify fictional inputs, action, expected result and a negative case. Make the result observable without a live provider.
7. **Priority.** Explain why this matters more or less than the next proposal. Include when to stop.

## Fictional example

**Resume a book reservation after an interruption.** A librarian requests
one book and the app closes before the confirmation appears. On restart,
the librarian should be able to see whether the same request was received,
completed or still needs review. An operator can already inspect receipts
manually. A single status view could reduce duplicate work.

Test with a fictional book and one request ID. Interrupt after acknowledgment
and before completion. Reopen with no transcript. Expect one pending request
and no second reservation. Reuse the ID for a different book and expect a
conflict. Keep the existing manual view as a fallback. Do not infer that
an acknowledgment proves the book was reserved.

Use [SAFE_EXPORT.md](SAFE_EXPORT.md) before considering a separate,
independently written suggestion for another audience.
