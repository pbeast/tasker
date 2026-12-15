# Projects

A project has a slug, a name, and zero or more repositories. Each repository belongs to one project; tasker finds
the project from the repository you are in (`tasker where`).

## Starting work on an idea

1. Find the idea (`tasker search "<text>"`, `tasker list idea --all`) and confirm it with the user.
2. Propose a slug (lowercase, digits, hyphens) and a name; let the user confirm or change them.
3. Ask about the repository:
   - create a new GitHub repository: `--create-repo owner/name` (private unless `--public`); add `--clone` to clone
     it into the default clone folder, or `--clone-dir <dir>`;
   - use an existing one: `--repo <url or path>`;
   - none for now (attach later).
4. Create the project: `tasker project new <slug> --name "<name>" --from-idea <id> …`. The idea becomes
   `promoted` and keeps its plans and attachments. A new clone gets the `docs/plans` and `.tasker` links.
5. Offer to add the first backlog tasks (`tasker instructions items`).

If repository creation fails, the project still exists; retry with `tasker project create-repo owner/name -p <slug>`.

## Attaching repositories

- `tasker project attach [-p <project>] [<path>|<url>]` attaches the current directory (default), a path, or a
  URL, and creates the `docs/plans` and `.tasker` links in a local clone (`--no-link` to skip; `tasker doctor`
  then doesn't check or create them). An existing
  `docs/plans` folder is moved into the project's plans inbox; files tracked by git there are reported, and the
  user decides about `git rm --cached`. File each moved plan with its item (`tasker plan link <id> <file>`).
- A repository created later for an existing project: run `tasker where` in the new clone. A clone of a repository
  that was attached before it had a remote is recognised by its first commit and gets the remote recorded; any
  other new repository is attached with `tasker project attach -p <slug>`.
- `tasker project create-repo owner/name [-p <project>] [--public] [--clone | --clone-dir <dir>]` creates a GitHub
  repository for an existing project.
- `tasker project link-dirs [-p <project>]` re-creates the links in every known clone.
- `tasker project detach <repo> [-p <project>]` removes a repository from the project.

## Workspaces

`tasker project import-workspace <file.code-workspace> [-p <project>]` attaches the repository of each folder of a
VS Code workspace to the project and links the clones.

## Other commands

`tasker project list`, `tasker project show [<slug>]`, `tasker project edit <slug> --name … --description …`,
`tasker project pause|activate|archive <slug>`, `tasker project rename <slug> <new-slug>`.

`tasker project delete <slug> --yes` permanently deletes a project: its items, plans, `context.md`, repositories,
and the links in its clones. Ask the user before running it, and when the project is not archived, ask first whether
to archive it instead (`tasker project archive <slug>`).
