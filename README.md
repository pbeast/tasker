<p align="center">
  <img src="docs/images/banner.svg" alt="tasker: tasks, ideas, plans and project memory, shared by you and your coding agents" width="100%">
</p>

<h3 align="center">Your projects. Your context. Every AI agent.</h3>

<p align="center">
  A central registry of tasks, ideas, plans, and project memory,<br>
  shared by you and your coding agents across all your repositories.
</p>

<p align="center">
  <a href="https://github.com/pbeast/tasker/releases"><img src="https://img.shields.io/github/v/release/pbeast/tasker?color=0178d4&label=release" alt="Latest release"></a>
  <img src="https://img.shields.io/badge/python-3.12%2B-0178d4?logo=python&logoColor=white" alt="Python 3.12 or later">
  <img src="https://img.shields.io/badge/install-uv-ffa62b" alt="Install with uv">
  <img src="https://img.shields.io/badge/agents-Codex%20%C2%B7%20Claude%20Code%20%C2%B7%20Copilot%20CLI%20%C2%B7%20OpenCode-5a5a5a" alt="Works with Codex, Claude Code, Copilot CLI, and OpenCode">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-28c840" alt="MIT license"></a>
</p>

<p align="center">
  <a href="#how-it-works">How it works</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#working-with-an-agent">Examples</a> ·
  <a href="docs/agents.md">Coding agents</a> ·
  <a href="docs/tui.md">Terminal UI</a> ·
  <a href="#documentation">Docs</a>
</p>

---

Coding agents plan a lot: they keep backlogs, write design documents and implementation plans, and need to know
things about a project that aren't in its code. Without a shared place for that, it ends up in `TODO.md` files,
`docs/plans` folders that get committed by accident, or nowhere at all, and the next session starts from zero.

**tasker is one registry on your machine, outside git, that you and your agents share.** Agents use it through a CLI
that `tasker install` teaches them; you use the same CLI or a terminal UI.

<p align="center">
  <img src="docs/images/tui.svg" alt="The tasker terminal UI: a project's current tasks, backlog, and ideas on the left, and the selected task's details, links, and plans on the right" width="100%">
</p>

## Why tasker

<table>
  <tr>
    <td width="50%" valign="top">
      <h4>Context that outlives the session</h4>
      An agent starts with <code>tasker context</code>: the project's memory, the current task, the backlog, open
      ideas, and plans waiting to be filed. It picks up where the last session stopped.
    </td>
    <td width="50%" valign="top">
      <h4>One backlog across repositories</h4>
      A project spans any number of repositories, and tasker knows the project from the folder you are in. Ideas
      can stay global until they find a home.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h4>Plans and knowledge outside git</h4>
      Plans, design documents, and attachments live in tasker's data folder; what agents learn about a project is kept
      as searchable project memory. Every clone
      gets a <code>docs/plans</code> link to them that git ignores.
    </td>
    <td width="50%" valign="top">
      <h4>The same workflow in every agent</h4>
      <code>tasker install</code> gives Codex, Claude Code, Copilot CLI, and OpenCode the same skill and
      instructions. Switch agents mid-task without losing track.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h4>Built for people and agents together</h4>
      Agents record tasks, ideas, and discoveries as they work; you triage in the terminal UI, which refreshes live
      while agents change things in other tabs.
    </td>
    <td width="50%" valign="top">
      <h4>Your data, on your machine</h4>
      A local SQLite database and a folder of files. No account, no server. Keep the folder in OneDrive, Dropbox, or
      iCloud Drive and restore everything on a new laptop.
    </td>
  </tr>
</table>

## How it works

```mermaid
flowchart LR
    you(["You"])
    agents["Coding agents<br/>Codex · Claude Code<br/>Copilot CLI · OpenCode"]
    cli["tasker CLI and TUI"]
    subgraph registry ["tasker registry (outside git)"]
        db[("Tasks, ideas, projects<br/>~/.tasker/tasker.db")]
        root["Data folder<br/>plans · attachments · snapshots"]
    end
    subgraph repos ["Your repositories"]
        r1["storefront/<br/>docs/plans → data folder"]
        r2["orders/<br/>docs/plans → data folder"]
    end

    you -- "asks" --> agents
    you -- "browses, triages" --> cli
    agents -- "tasker context, add, start, done" --> cli
    cli --> db
    cli --> root
    r1 -. "attached to project" .-> registry
    r2 -. "attached to project" .-> registry
```

- **Projects** group repositories. Run tasker in any attached clone and it knows the project.
- **Items** are tasks and ideas with stable IDs (`T-12`), a status, a priority, and history. They can link to GitHub
  issues and pull requests.
- **Plans** are files in the data folder. Each clone sees its project's plans through a `docs/plans` link that git
  ignores, so they never land in a commit.
- **Project memory** keeps what agents learn about a project (facts, procedures, exceptions, decisions,
  instructions) as small searchable records; every session starts with the important ones.
- **Snapshots** of the database are written to the data folder after every change.

[Concepts](docs/concepts.md) covers the model in detail.

## Working with an agent

You talk to your agent as usual. After `tasker install`, it knows to keep tasker up to date. The conversations
below are illustrative; each step maps to a real tasker command.

**Resume previous work**

```text
you    › What was I working on?

agent  › In Web shop you have one current task:
           T-34  Checkout fails when the cart has a gift card   bug · Critical · issue #132
         There's a plan for it from your last session, and the project memory says
         staging is on host X. Three more tasks are in the backlog. Continue with T-34?
```

**Catch an idea without losing focus**

```text
you    › Side thought: gift wrapping could be a paid add-on one day.

agent  › Saved it as idea T-21 in Web shop. Back to the checkout bug.
```

**Plan outside the repository**

```text
you    › Let's do T-21.

agent  › Started T-21 and named this session "T-21 Gift wrapping as an add-on".
         A few questions before I write the plan: …
         …
         The plan is saved to T-21 as "Gift wrapping design". It's in your tasker
         folder, so git never sees it, and the next session will find it.
```

**Record what turns up along the way**

```text
agent  › While fixing this I noticed totals round wrong for multi-currency carts.
         That's a separate change, so I added T-35 to the backlog, marked as found
         while working on T-34.
```

**Remember what the project teaches**

```text
agent  › The payment tests only pass with the sandbox keys loaded. I saved that to
         the project memory as M-8 "Payment tests need sandbox keys" (procedure),
         so the next session knows.

you    › Staging moved to host Y. And forget the note about the old VPN.

agent  › Updated M-3 "Staging host" to host Y. Delete M-5 "Staging needs the VPN"?

you    › Yes.

agent  › Deleted M-5.
```

**Connect GitHub issues and pull requests**

```text
you    › Turn issue #150 into a task, high priority.

agent  › Created T-36 from #150 "Search ignores SKU", priority High, linked to the issue.

you    › The fix is merged. Close it out.

agent  › Marked T-36 done: "Search matches SKUs exactly". Issue #150 was closed
         as completed.
```

Under the hood these are `tasker context`, `tasker add idea`, `tasker start` and `tasker plan`,
`tasker add task --from T-34`, `tasker memory add`, `edit` and `delete`, `tasker add task --from-issue #150`, and
`tasker done --summary`. See [Coding agents](docs/agents.md), [Project memory](docs/concepts.md#project-memory), and
[GitHub](docs/github.md).

## Quick start

**Prerequisites:** Python 3.12 or later and [uv](https://docs.astral.sh/uv/). For GitHub features, the
[GitHub CLI](https://cli.github.com/) logged in with `gh auth login`.

**1. Install tasker**

```sh
uv tool install git+https://github.com/pbeast/tasker.git
tasker --version
```

**2. Choose a data folder** for plans, attachments, and database snapshots. A synced folder works well.

```sh
mkdir -p ~/tasker-data && cd ~/tasker-data
tasker init
```

**3. Connect your coding agents.** This installs the `tasker` skill and a two-line instruction for every agent it
finds; name agents to limit it (`tasker install claude codex`).

```sh
tasker install
```

**4. Create a project**

```sh
tasker project new webshop --name "Web shop"
```

**5. Attach a repository**

```sh
cd ~/code/storefront
tasker project attach -p webshop
```

**6. Add your first task, and look at it**

```sh
tasker add task "Checkout fails when the cart has a gift card" --type bug --severity Critical --priority High
tasker context
tasker tui
```

From then on, an agent started in `~/code/storefront` reads the project memory and records its work in tasker
instead of in repository files. `tasker doctor` checks the setup at any time.

<details>
<summary><b>Or let your agent do steps 4 to 6</b></summary>
<br>

After `tasker install`, open your agent in the repository and ask:

```text
you    › Let's track the work on this repo in tasker.

agent  › This repository isn't in a tasker project yet. I can attach it to an existing
         project, create a new one, or keep to global ideas for now. You have no
         projects so far, so I suggest a new one: slug "webshop", name "Web shop". OK?

you    › Yes.

agent  › Created project webshop and attached ~/code/storefront to it.

you    › Checkout fails when the cart has a gift card. Also, gift wrapping could be
         an add-on someday.

agent  › What severity and priority should the checkout bug get?

you    › Critical, high.

agent  › Added T-1 "Checkout fails when the cart has a gift card" (bug, Critical, High)
         to the backlog, and idea T-2 "Gift wrapping as an add-on". Run `tasker tui`
         to see them.
```

</details>

<details>
<summary><b>Moving to a new machine</b></summary>
<br>

Let the sync client download the data folder, install tasker, then:

```sh
cd ~/tasker-data
tasker init --restore
tasker install
tasker doctor --fix
```

[Getting started](docs/getting-started.md#moving-to-a-new-machine) has the full steps.

</details>

## Documentation

| Guide | What's inside |
|---|---|
| [Getting started](docs/getting-started.md) | Installation, the data folder, agents, projects and repositories |
| [Concepts](docs/concepts.md) | Tasks and ideas, statuses, projects, plans, project memory, storage |
| [Coding agents](docs/agents.md) | What `tasker install` changes and how agents use tasker |
| [GitHub](docs/github.md) | Issues, pull requests, and repositories |
| [Terminal UI](docs/tui.md) | Layout, keys, icons, and colours |
| [Configuration](docs/configuration.md) | Settings, environment variables, files, and `tasker doctor` |
| [CLI reference](docs/cli.md) | Every command and option |
| [Development](docs/development.md) | Code layout, tests, and conventions |

## License

tasker is released under the [MIT License](LICENSE).
