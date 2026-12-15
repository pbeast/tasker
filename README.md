<p align="center">
  <img src="docs/images/banner.svg" alt="tasker: tasks, ideas, plans and project context, shared by you and your coding agents" width="100%">
</p>

<p align="center">
  <a href="https://github.com/pbeast/tasker/releases"><img src="https://img.shields.io/github/v/release/pbeast/tasker?color=0178d4&label=release" alt="Latest release"></a>
  <img src="https://img.shields.io/badge/python-3.12%2B-0178d4?logo=python&logoColor=white" alt="Python 3.12 or later">
  <img src="https://img.shields.io/badge/install-uv-ffa62b" alt="Install with uv">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-28c840" alt="MIT license"></a>
</p>

<p align="center">
  <b>A central registry of tasks, ideas, plans, and project context,<br>
  shared by you and your coding agents across all your repositories.</b>
</p>

<p align="center">
  <a href="#-install">Install</a> ·
  <a href="#-quick-start">Quick start</a> ·
  <a href="#-documentation">Documentation</a> ·
  <a href="docs/agents.md">Coding agents</a> ·
  <a href="docs/tui.md">Terminal UI</a>
</p>

<p align="center">
  <img src="docs/images/tui.svg" alt="The tasker terminal UI" width="100%">
</p>

## 🧭 Why tasker

Coding agents do a lot of planning: they keep a backlog, write design documents and implementation plans, and need
to know things about a project that aren't in its code. Today that ends up in `TODO.md` files and `docs/plans`
folders. tasker is **one registry on your machine, outside git**, that you and your agents share through a CLI and a
terminal UI.

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>🗂️ Scattered across repositories?</h3>
      One registry of projects, each with any number of repositories. Ideas can be global until they find a home.
      tasker knows the project from the folder you are in.
    </td>
    <td width="50%" valign="top">
      <h3>😬 Committed by accident?</h3>
      Plans, design documents, and each project's <code>context.md</code> live in tasker's data folder. Every clone
      gets a <code>docs/plans</code> link to them that git ignores.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>🎲 Different every session?</h3>
      <code>tasker install</code> teaches Codex, Claude Code, Copilot CLI, and opencode the same workflow. Items keep
      their ID (<code>T-12</code>) and history wherever they move.
    </td>
    <td width="50%" valign="top">
      <h3>💻 Stuck on one machine?</h3>
      A snapshot after every change. Put the data folder in OneDrive, Dropbox, or iCloud Drive, and pick up where
      you left off on a new laptop.
    </td>
  </tr>
</table>

## 🎬 What it looks like

You talk to your agent as usual. After `tasker install`, it knows to keep tasker up to date.

### ☀️ Picking up where you left off

```text
you    › What was I working on?

agent  › In Web shop you have one current task:
           T-34  Checkout fails when the cart has a gift card   bug · Critical · issue #132
         There's a plan for it from your last session, and the project notes say
         staging is on host X. Three more tasks are in the backlog. Continue with T-34?
```

### 💡 Catching an idea without losing focus

```text
you    › Side thought: gift wrapping could be a paid add-on one day.

agent  › Saved it as idea T-21 in Web shop. Back to the checkout bug.
```

### 🧠 Planning outside the repository

```text
you    › Let's do T-21.

agent  › Started T-21 and named this tab "T-21 Gift wrapping as an add-on".
         A few questions before I write the plan: …
         …
         The plan is saved to T-21 as "Gift wrapping design". It's in your tasker
         folder, so git never sees it, and the next session will find it.
```

### 🔎 Work found along the way

```text
agent  › While fixing this I noticed totals round wrong for multi-currency carts.
         That's a separate change, so I added T-35 to the backlog, marked as found
         while working on T-34.
```

### 🐙 GitHub issues, both ways

```text
you    › Turn issue #150 into a task, high priority.

agent  › Created T-36 from #150 "Search ignores SKU", priority High, linked to the issue.

you    › The fix is merged. Close it out.

agent  › Marked T-36 done: "Search matches SKUs exactly". Issue #150 was closed
         as completed.
```

### 🖥️ And a terminal UI for you

`tasker tui` is for browsing, triage, and editing, and refreshes live while agents change things in other tabs.
Moving to a new laptop? Point `tasker init --restore` at your synced data folder and everything comes back.

## 📦 Install

tasker needs Python 3.12 or later and [uv](https://docs.astral.sh/uv/). GitHub features need the
[GitHub CLI](https://cli.github.com/) (`gh`).

```sh
uv tool install git+https://github.com/pbeast/tasker.git
```

## 🚀 Quick start

```sh
# 1. Choose the folder that holds tasker's data (plans, context, backups); a synced folder works well.
mkdir -p ~/tasker-data && cd ~/tasker-data
tasker init

# 2. Connect your coding agents.
tasker install

# 3. Create a project and attach a repository.
tasker project new webshop --name "Web shop"
cd ~/code/storefront
tasker project attach -p webshop

# 4. Add work and look at it.
tasker add task "Checkout fails when the cart has a gift card" --type bug --severity Critical --priority High
tasker add idea "Gift wrapping as an add-on"
tasker context
tasker tui
```

From then on, an agent started in `~/code/storefront` reads the project context and records its work in tasker
instead of in repository files.

### 🤖 Or let your agent do steps 3 and 4

After `tasker install`, open your agent in the repository and just ask:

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

## 📚 Documentation

| | Guide | What's inside |
|---|---|---|
| 🏁 | [Getting started](docs/getting-started.md) | Installation, the data folder, agents, projects and repositories |
| 🧩 | [Concepts](docs/concepts.md) | Tasks and ideas, statuses, projects, plans, context, storage |
| 🤖 | [Coding agents](docs/agents.md) | What `tasker install` changes and how agents use tasker |
| 🐙 | [GitHub](docs/github.md) | Issues, pull requests, and repositories |
| 🖥️ | [Terminal UI](docs/tui.md) | Layout, keys, icons, and colours |
| ⚙️ | [Configuration](docs/configuration.md) | Settings, environment variables, files, and `tasker doctor` |
| 📖 | [CLI reference](docs/cli.md) | Every command and option |
| 🛠️ | [Development](docs/development.md) | Code layout, tests, and conventions |

## 📄 License

[MIT](LICENSE)
