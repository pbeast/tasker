# GitHub

tasker talks to GitHub through the [GitHub CLI](https://cli.github.com/) and its login; it has no tokens or settings
of its own. Nothing is linked, created, or closed automatically: every link is an explicit command.

## A task from an issue

```sh
tasker add task --from-issue example/storefront#132 --priority High
tasker add task --from-issue '#132'        # an issue of the current folder's repository
tasker add task --from-issue https://github.com/example/storefront/issues/132 --current --from T-7
```

The title comes from the issue; the body starts with the issue's URL followed by its text; a `bug` label makes it a
bug. The project is the one the issue's repository belongs to. When that repository is not attached to any project,
the command fails and suggests projects; with `-p PROJECT` it attaches the repository to that project. An issue that
is already tracked is reported with the item that tracks it.

## An issue from a task or an idea

```sh
tasker issue create T-12 --dry-run                  # show exactly what would be created
tasker issue create T-12 --label bug --yes          # create it and link it
tasker issue create T-30 --repo example/storefront  # a global idea needs --repo
```

The target repository is `--repo`, else the item's repository, else the project's only GitHub repository. The issue
body is the item's body, so check the preview first: item bodies can contain details that don't belong in a shared
repository.

## Link existing issues and pull requests

```sh
tasker link T-12 issue example/storefront#132
tasker link T-12 pr '#140'
tasker unlink T-12 issue '#132'
```

`#N` is an issue of the item's repository. `link` checks with GitHub that the issue or pull request exists, stores
its state, and prints its URL; it fails when GitHub cannot be reached. Linking an issue that another item already
tracks works and warns ("example/storefront#132 is also tracked by T-7."). `unlink` works offline and never changes
the issue. In the TUI, `i` → "Link an existing issue…" picks from the open issues of the repository (see
[TUI](tui.md)).

`tasker show` prints the GitHub URL of every linked issue and pull request, and `--json` adds a `url` field.

## Closing

Issues are usually closed by the pull requests that fix them: agents add `Fixes #N` to pull requests for tasks with
a linked issue. Closing an item also closes its linked issues that are still **open**:

- `tasker done T-12 --summary "…"` closes them as "completed", with the summary as a comment (no comment without a
  summary).
- `tasker cancel T-12 --reason "…"` closes them as "not planned", with the reason as a comment.

Both ask first and name the issues; `--yes` confirms (needed when there is no terminal, as for agents), and
`--keep-issues` leaves the issues open without asking GitHub. Issues are closed before the item, and already closed
issues are skipped, so a failed run can simply be repeated.

When GitHub cannot be reached, both commands fail and change nothing; pass `--keep-issues` to close the item anyway.
The TUI (`d`, `x`) asks instead whether to close the item without closing its issues. If you say yes, the issues are
linked to the project's backlog task **Close dangling issues** (created when there is no open one), the item gets an
`issues_left_open` history entry, and `tasker context` shows the dangling task like any other. Marking that task done
when GitHub is back closes the issues.

## Issue and pull request states

`tasker show` and `tasker context` show the state of linked issues and pull requests (open, closed, merged), fetched
with one GraphQL query per repository and cached for ten minutes. `--offline` uses the cached states without asking
GitHub. `tasker context` also lists hints such as "T-12: example/storefront#132 closed — mark done?" for open tasks
whose issues are all closed or whose pull request is merged. Nothing changes until you act on a hint.

## Repositories for new projects

```sh
tasker project new gift-wrap --from-idea T-3 --create-repo example/gift-wrap --clone
tasker project create-repo example/admin -p webshop --public --clone-dir ~/code/admin
```

`--create-repo` (or `project create-repo` for an existing project) creates the repository (private unless
`--public`), attaches it, and with `--clone`/`--clone-dir` clones it and creates the `docs/plans` and `.tasker`
links. If creating the repository fails after `project new` has created the project, retry with
`tasker project create-repo`.

## Several GitHub accounts

tasker uses the account that is active in `gh` (`gh auth status`). If you are logged in with several accounts on
github.com, switch with `gh auth switch -u <user>` before working with repositories that only one of them can see.
`tasker doctor` shows which account is active.
