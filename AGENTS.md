# Agent notes for the tasker repository

See [docs/development.md](docs/development.md) for setup, checks, and code layout.

## Pull requests and versions

- Every pull request into `master` that changes more than documentation needs exactly one of the labels `major`,
  `minor`, or `patch`. Add it when you open the pull request (`gh pr create --label minor`); ask the user which one
  if unclear.
- Work that spans several tasks and ships as one release goes through an umbrella branch: each task's pull request
  targets the umbrella and needs no label; the umbrella's pull request into `master` takes the label.
- The Version bump workflow then pushes a `Bump version to X.Y.Z` commit to the branch. Run `git pull` before pushing
  again, and never edit the version by hand unless the workflow can't (pull requests from forks).
- The `version` status is pending until that commit arrives, usually within a minute of labelling. Don't merge while it
  is pending, also not with `--admin`: `test` can already be green on the commit before the bump.
- Merging creates the release `vX.Y.Z`. Documentation-only pull requests need no label and make no release.
