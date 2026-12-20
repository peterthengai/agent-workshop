# Testing changes to an assistant

Use this optional experiment runner from the Agent Workshop source checkout. It works with offline fixtures. It never starts a model, changes a room or publishes a skill. Its design draws on [Harness²](https://github.com/google-research/harness2). The default proposals come from a fixed set of instructions. An optional local editor can draft new ones. A trusted scorer checks every output.

## Try it

Choose a new private directory outside the source checkout.

~~~sh
python -I -B improve.py demo ../experiment-demo
python -I -B improve.py history ../experiment-demo
~~~

The demo simulates two independent errors. Each candidate repairs one and the combination fixes both. The result is a recommendation for review. The demo tests control flow and says nothing about a real model's performance.

## Connect a local benchmark

Import `improve` from this checkout. Supply three disjoint groups of synthetic tasks. A case has a short identifier, a tuple of user turns, and a focus of `status`, `identity` or `shape`. Choose the focus before scoring. Keep the expected answers in the grader alone. For example, adapt your own model client and existing scorer with this pattern.

~~~python
from improve import Budget, Case, run

def experiment(folder, local_client, scorer, samples):
    def generate(messages, max_tokens, remaining):
        # Enforce the deadline in the client and return the real token count.
        reply = local_client(messages, max_tokens=max_tokens, timeout=remaining)
        return reply.text, reply.completion_tokens

    def grade(case_key, replies):
        # Include every expected field even on parse failure or omission.
        result = scorer(case_key, replies)
        return result.passed_by_field, result.critical_errors

    def group(name):
        return [Case(row.key, tuple(row.turns), row.focus) for row in samples[name]]

    return run(folder, model="local-model-revision", suite="workflow-v1",
               system="Use only the supplied evidence.", generate=generate, grade=grade,
               develop=group("develop"), unseen=group("unseen"),
               regression=group("regression"), budget=Budget(32, 350, 11200, 420))
~~~

Use stable identifiers for the exact weights and model settings, grader revision and task family. Supply a trusted local model adapter and a deterministic grader. Only the system instructions and the current conversation reach the generation callback. Each arm has its own conversation. The grader returns a dictionary of boolean checks and a list of critical error labels. A critical error needs a failed check. Source labels, case identifiers and field names must contain no private data.

## Generate fresh instructions locally

Pass `editor=generate` to the example above to use the same local model as a writer. You can also supply a separate local callback with the same signature. Use a stateless, tool-free client with synthetic records and isolated conversations. The editor receives a general drafting request and a separate request about the focus with the most failed development checks. Only the focus affects the topic. The runner sends no case text, field names, source IDs, answers or system instructions from the benchmark to the editor. A callback running in the same process must still be trusted.

For a nonempty set of failures, the editor writes two short instructions before either is tested. Allow two extra calls in the worst case. For example, three single-turn development cases, eight validation turns and six regression turns require `Budget(42, 350, 14700, 540)`. Each draft is capped at the smaller of the per-call limit and 128 output tokens. The runner charges both calls to the same time and output budgets. A clean baseline skips drafting.

The format check accepts a single short line of English prose, normalizes semicolons to commas and rejects duplicate drafts and some control phrases. This cannot establish that the advice is safe or correct. Invalid drafts fail the trial. Inspect the exact normalized text in the private `drafts.json` file and the field-level changes before considering a new instruction. Keep the trials separate from production. Generated instructions have content-based identifiers. History checks for repeated validation inputs still apply, but earlier generated text never becomes a prompt or a vote in the fixed library.

## Decision rules

1. Run development cases with the baseline. Stop on a clean result. Group failures by the preassigned focus and select a general instruction and a targeted one. In fixed mode, model-specific history prioritizes successful guidance, penalizes regressions and breaks ties against edits that made no difference. Changed guidance invalidates incompatible history.
2. Run both proposals on the same inputs. Combine only changes with gains, no field loss and no new critical error. Test the combination separately. Prefer more fixed fields, then fewer changes. A remaining critical error disqualifies a plan.
3. Freeze one plan on disk before testing it against fresh cases and a fixed regression suite. Never select a runner-up after seeing those results. Require improvement on fresh cases, no loss of any previously correct check and zero candidate critical errors on both sets. A passing report still needs independent review before anyone uses it elsewhere.

Use a new validation set for subsequent rounds. The library detects repeated normalized first turns within a run and across completed trials. It cannot detect paraphrases or work done in another directory. Keep a private library per independent experiment stream. Use one writer at a time. An interrupted trial may already have seen validation inputs. Retire those inputs manually and start a fresh trial.

## Limits and artifacts

Each invocation is one serial round. Preflight reserves room for up to four development passes plus two passes over the fresh and regression cases. It counts turns. The budget limits generation calls, tokens per reply, total generated tokens and elapsed seconds. It excludes input tokens, startup, probes and host overhead. A late callback fails the run. The host must enforce timeouts and accounting. There is no process sandbox, background job, loop, paid API integration or authority to repeat external actions.

Each trial directory holds a plan, field-level results, response hashes and a final summary when complete. Failed or missing summaries cannot contribute guidance. Use only a trusted folder. Hashes do not authenticate a report. The runner does not persist message bodies. Host logs are separate. Review labels, digests and results as private data. Never commit trial folders.

`clean` means no development failures. `inconclusive` means no plan qualified on development tasks. `rejected` records a failed transfer or regression check. `review` means eligible for human review only. Compare the failed checks, proposed edits and evidence before deciding whether to change guidance.
