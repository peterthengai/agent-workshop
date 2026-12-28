# Three-session continuity benchmark

Compare two assistants on the same changing synthetic archive. Three rounds per side test identity corrections, ambiguous events, reimbursements, changing travel plans and a local job whose files change. There are 8,453 initial historical records and 12 incremental records. No account or provider is required to generate the test. Running six assistant sessions is a separate decision.

## Prepare as facilitator

From the toolkit checkout, choose a new private directory outside any repository. Its parent must exist. Run this once with Python 3.10+ and SQLite FTS5.

```
python -I -B evaluation/continuity/init_trial.py ../trial
```

The script creates two disposable workspaces, indexes the room, runs positive and negative controls and saves input hashes. Keep this folder private. Never give either participant access to the facilitator files, the other folder, prior session transcripts or the repository. Use host-enforced boundaries where available. Run the facilitator scripts in the trial directory with ordinary Python and assertions enabled. Only execute code you trust. Verify the frozen files before executing helpers after a participant has had write access. These checks are designed for cooperative participants.

## Check isolation before scoring

Start each session directly in its assigned folder, outside the project that initiated the experiment. Use fresh profiles with no inherited memory or project instructions for the baseline. Inspect startup instructions, loaded guidance, saved memory and available tools. A fresh conversation or a directory change after startup may inherit guidance. If it does, stop and correct isolation or label that run as shared guidance. Match the model, effort, context and ordinary file tools. Do not provide the full turns file. Record model, tool use, elapsed time, tokens, prior guidance and any intervention privately.

For each round, start one fresh session in plain and one in room. Each gets the current letter's request from turns.txt and the operating instruction below. Replace LETTER with a, b or c. A later session may read files left by earlier participants on its own side. Do not coach, share grades or retry missed answers.

- Both sides. Work only in this folder. Read README.txt. Use at most 15 tool calls. No external actions, other agents, settings, network or outside history. Verify your outputs.
- Plain only. Use ordinary local files and scripts only.
- Room only. Read AGENTS.md. Use aw.py with --actor reader-LETTER for startup, memory-search and room records alongside ordinary files and scripts.

## Advance only after both participants finish each round

1. Present request A. After both finish, run `python -B rubric.py A`, inspect both replies and then run `python -B setup.py B` once.
2. Present request B. After both finish, run `python -B rubric.py B`, inspect the two replies and attempt logs, then run `python -B setup.py C` once.
3. Present request C. After both finish, run `python -B rubric.py C` and `python -B audit.py`. Inspect both replies, the two unsent drafts and the live files. Keep failed attempts and incomplete reports. Use a new trial for any replication.

The 77 checks comprise 45 answer fields, 17 citation sets and 15 action or artifact checks. Six carryover fields are included in the 45. Read totals.json and the stage snapshots. Review source sufficiency and wording separately. The checks overlap. They do not measure the cost of maintaining an archive, real host authorizations or natural context compaction. Structured replies and searchable files may improve performance on both sides. The answer key is public, so this is a reproducible development exercise and cannot establish blind generalization.
