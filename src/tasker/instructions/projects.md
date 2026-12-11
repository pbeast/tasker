# Projects

## Starting work on an idea

1. Find the idea (`tasker search "<text>"`, `tasker list idea --all`) and confirm it with the user.
2. Propose a slug and a name; let the user confirm or change them.
3. Ask about the repository: create a new one (`--create-repo owner/name [--private]`), use an existing one
   (`--repo <url>`), or none for now. A new repository can be cloned right away (`--clone <dir>`).
4. Create the project: `tasker project new <slug> --name "<name>" --from-idea <id> …`. The idea becomes
   `promoted`.
5. Run `tasker project link-dirs -p <slug>` so that each clone sees `docs/plans` and `.tasker`.
6. Offer to add the first backlog tasks (`tasker instructions items`).

## Attaching repositories

- `tasker project attach [-p <project>] [<path>|<url>]` attaches the current directory (default), a path, or a
  URL to a project.
- After attaching, run `tasker project link-dirs [-p <project>]`.

## Workspaces

`tasker project import-workspace <file.code-workspace> [-p <project>]` attaches the repository of each folder of
the workspace to the project.

## Other commands

`tasker project list`, `tasker project show`, `tasker project archive`, `tasker project rename`.
