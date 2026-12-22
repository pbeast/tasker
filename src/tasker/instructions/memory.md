# Memory

tasker is the project memory: what you and the user learn about a project, shared by every agent in every clone of
its repositories. `tasker context` prints the memories with priority Critical or High in full and an index of the
others; read the rest with `tasker memory show <id>` when it bears on the task.

## Use tasker, not your own memory

- Save what you learn about the project to tasker memory, not to your agent's built-in memory. Your own memory keeps
  only the user's personal preferences about how you work.
- The repository's `AGENTS.md` keeps only rules everyone working in the repository needs; everything else learned
  about the project, including about its code, goes to tasker memory.
- When the user asks you to remember something, change a memory, or forget one, do it here.

## What to save

- Facts, procedures, exceptions, decisions, instructions, environments (what is deployed where, how to reach
  databases and buckets), accepted findings, and current status.
- One subject per memory, with a short, self-contained title and a body a reader without this conversation
  understands. Point to files by path; project-wide files that belong to no item go to the project's folder in the
  data root.

Kinds (`--kind`):

- `instruction`: how an agent must work in this project. Follow instruction memories like the user's own
  instructions.
- `fact`: something true about the project (the default).
- `procedure`: the steps for doing something.
- `exception`: a case where the usual rule does not apply.
- `decision`: a choice that was made, and why.
- `reference`: where something is: a URL, a dashboard, a document.
- `status`: the current state of something; update it when the state changes.

Priority (`--priority`) is optional. Critical and High memories are printed in full at the start of every session:
give them only to what every session needs. Use Medium and Low, or none, for the rest.

## Saving and changing

1. Search first: `tasker memory search "<words>"`. When a memory covers the subject, change it instead of adding
   another: `tasker memory edit <id> [--title …] [--kind …] [--priority …|none] [--body-file -]`.
2. Otherwise add it: `tasker memory add "<title>" --kind <kind> [--priority <priority>] [--from <item id>]
   --body-file -` (the body on standard input). `--from` records the item it was learned from.
3. When you are confident, save or change memories without asking; then tell the user what you saved or changed
   (IDs and titles). When you are unsure whether something is worth keeping or is right, ask first.

- Deleting needs the user's confirmation: show the memories you would delete and wait, then run
  `tasker memory delete <id>… --yes`. A request from the user that names the memories ("forget M-12") is the
  confirmation. Two exceptions need none: an optimization, and the conversion instruction memories below.
- `tasker memory list` lists a project's memories; `tasker memory show <id>…` shows them in full;
  `tasker search "<words>"` finds items and memories together.

## Optimization

When `tasker context` says the project has many memories, suggest an optimization to the user once per session.
Never start one on your own; when the user asks for one or accepts the suggestion, run it without asking for any
confirmation:

1. Read every memory: `tasker memory list --full`.
2. Merge duplicates and overlapping memories, split memories that cover several subjects, rewrite unclear ones,
   fix titles, kinds, and priorities, and delete what is outdated or no longer true.
3. Report a summary: what you merged, split, changed, and deleted, with IDs.

## Converting context.md

Before project memory, each project had one `context.md` file. A project that still has one gets a Critical
instruction memory, "Ask the user whether to convert context.md into memories", with these steps:

1. Ask the user whether to convert now: this project only, or all projects that still have one
   (`tasker memory unconverted` lists them, with each project's conversion memory). On "not now", go on with the
   user's task; on "never", delete the conversion memory and leave the file.
2. For each project to convert, read its `context.md` (`tasker context -p <slug> --path` prints the path) and save
   one memory per subject (`tasker memory add "<title>" -p <slug> --kind <kind> --priority <priority>
   --body-file -`), never the whole file as one memory. Tell the user what you saved.
3. Delete each converted project's conversion memory with `tasker memory delete <id> --yes`; it needs no
   confirmation.
4. Ask the user once to confirm deleting the converted `context.md` files, then delete them.
