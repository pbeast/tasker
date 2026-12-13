# Agent notes for the tasker repository

See [docs/development.md](docs/development.md) for setup, checks, and code layout.

## Pull requests and versions

- Every pull request that changes more than documentation needs exactly one of the labels `major`, `minor`, or
  `patch`. Add it when you open the pull request (`gh pr create --label minor`); ask the user which one if unclear.
- The Version bump workflow then pushes a `Bump version to X.Y.Z` commit to the branch. Run `git pull` before pushing
  again, and never edit the version by hand unless the workflow can't (pull requests from forks).
- CI fails until that commit arrives; that is expected for a minute after labelling.
- Merging creates the release `vX.Y.Z`. Documentation-only pull requests need no label and make no release.
