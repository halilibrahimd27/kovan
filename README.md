<p align="center"><img src="cockpit/docs/icon.png" width="96" alt=""></p>

<h1 align="center">kovan</h1>

<p align="center">
  <b>A software company of coding agents on your own machine.</b><br>
  Crews of Claude Code and Codex roles build your goals milestone by milestone — you watch them in a 3D office.
</p>

<p align="center">
  <a href="https://github.com/halilibrahimd27/kovan/actions/workflows/cockpit.yml"><img src="https://github.com/halilibrahimd27/kovan/actions/workflows/cockpit.yml/badge.svg?branch=main" alt="cockpit"></a>
  <a href="https://github.com/halilibrahimd27/kovan/actions/workflows/verify.yml"><img src="https://github.com/halilibrahimd27/kovan/actions/workflows/verify.yml/badge.svg?branch=main" alt="verify"></a>
  <img src="https://img.shields.io/badge/python-3.9%2B-blue" alt="Python 3.9+">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT">
</p>

![The office: every crew is a team at its desks; a tour job goes from the boss's request to the pull request](cockpit/docs/office.gif)

*Kovan* is Turkish for beehive. It turns [Claude Code](https://claude.com/claude-code) — and, role by role,
[Codex](https://github.com/openai/codex) — into a small software company that runs on your machine. You are the
boss. **Kovan** is the general manager. Every **crew** is a team with its own departments (planner, developers,
tester, reviewer, security, DevOps), and you watch them work in a 3D **office** or sit in on their meeting in the
**boardroom**. One Python package, no dependencies, nothing leaves `127.0.0.1`.

## What it does

- **Runs a company, not a chat.** Give a job; the Planner splits it into milestones for you to approve; the right
  department builds each one; kovan runs your tests, the Reviewer reads the real diff, gates such as the Security
  auditor can block it, and what passes becomes a commit — on its own branch with your CI and a pull request at the
  end if you want. You are asked only when a human should decide.
- **Departments that share the work.** Start from a template (feature, secure feature, bug fix, security audit,
  **product**) or seat your own roles: frontend and backend developers, a Tester, a DevOps engineer, a Security
  auditor, a Documenter. The Planner names each milestone's owner and its size.
- **Each role on the CLI and model you choose.** A role runs on **Claude Code or Codex**, with its own model and
  effort: the Developer on Claude Code with `opus`, the Security auditor on Codex with `gpt-6.2-astra`, in the same
  crew.
- **Skills kovan picks, a skill market and environment plugins.** Roles get skills (`SKILL.md` folders, the format
  Claude Code uses) and read one only when the task needs it. kovan picks them itself: from the goal, the milestone and
  the project's files it gives each role the ones its work needs (TDD and systematic debugging for the Developer,
  Django or Spring Boot or React skills when the project uses them…) out of a list it has read, and installs them.
  The market holds 2,265 skills from 31 of the most-starred open-source collections (Superpowers, Anthropic, gstack,
  Trail of Bits, Google, Microsoft, OpenAI, Sentry…) to browse and add more: read one, install it from its source at
  a pinned commit, give it to a role. Every install is scanned first for hidden text, prompt
  injection and scripts that fetch and run code. Plugins for Docker, GitHub, GitLab, Jenkins and Sentry are found in
  the project and bring the commands a role may run without asking, the ones that always ask you, and the skills that
  go with them.
- **A company archive.** kovan writes down every goal, decision and lesson (*why a milestone was sent back*) per
  project, from what already happened, so it costs no tokens. The next plan starts from the lessons.
- **Budgets and accounts.** Give a goal a budget of weekly-limit points and each department a share; Finance
  pauses the crew before a department goes over and closes the books when the goal is done. Crews also pause
  before your 5-hour or weekly limit runs out and work only in the hours you allow.
- **Token-lean by design.** Fresh sessions per milestone, a cheap scout that writes the Developer's brief and takes
  its searches (a long run of the Developer's own searches goes to the scout), only the tools a role needs, a
  structured hand-off instead of re-exploring, and a count of where every resent token went.
- **Every session on one page.** Live status, what each session is doing and what they tell each other. Continue
  any session in the browser — even one you closed in VS Code — with streaming replies, question cards, tool calls
  and diffs. English and Turkish.
- **Runs for days, if you want it to.** This repository also holds the **swarm engine** (formerly
  ai-dev-swarm): a 24/7 autonomous swarm on CrewAI, Postgres and Docker that ideates, builds and ships
  projects on its own. The cockpit can sit in on its boardroom too. → [Swarm engine guide](docs/swarm.md)

| | |
|---|---|
| ![The office: every crew a team at its desks](cockpit/docs/screenshots/office.png) | ![A product crew: departments, milestones with owners and sizes](cockpit/docs/screenshots/product-crew.png) |
| **The office** — who works, who waits for you | **A product crew** — departments, owners, sizes, gates |
| ![Crew settings: CLI, model, effort, skills and share per role; environment plugins](cockpit/docs/screenshots/settings.png) | ![The boardroom: the crew's meeting with arcs for who spoke to whom](cockpit/docs/screenshots/boardroom.png) |
| **Per-role CLI, model, skills, budget share** and plugins | **The boardroom** — hand-offs, checks, verdicts |
| ![Picking one of the Ideator's ideas](cockpit/docs/screenshots/ideas.png) | ![Driving a session from the browser](cockpit/docs/screenshots/chat.png) |
| **Ideas mode** — scored ideas, pick one | **Driving a session** from the browser |
| ![A crew's milestones with their pipeline](cockpit/docs/screenshots/crew.png) | ![The skill market, in Turkish: security skills from the most-starred collections](cockpit/docs/screenshots/skills.png) |
| **A crew's page** — evidence, review coverage, CI | **The skill market** — here in Turkish |

## Quickstart

```bash
pipx install "git+https://github.com/halilibrahimd27/kovan#subdirectory=cockpit"

kovan --demo                      # try it on made-up data first; nothing real is touched
cd ~/code/my-project && kovan     # opens http://127.0.0.1:8787
```

No pipx? `git clone https://github.com/halilibrahimd27/kovan && cd kovan/cockpit && python3 -m kovan` works too.

## Prerequisites

| | Cockpit | Swarm engine (optional) |
|---|---|---|
| Runs on | macOS or Linux with Python 3.9+ | Docker 24+ with Compose v2.20+, 4 GB of free RAM |
| Needs | Claude Code, installed and logged in; Codex only for roles you put on it (`codex login` once) | An Anthropic API key (a GitHub token and a Telegram bot are optional) |

## First run

1. Start `kovan` in a project folder. Its Claude Code sessions appear on the left, grouped by where they run.
   Click one to read it. To drive it from kovan, close its tab in VS Code and press **Continue in kovan**.
2. Open **Crews → New crew** (or **Give a job** in the office). Describe the goal (or choose *Suggest ideas*),
   pick an empty folder or a clean git repository, choose a template — *Product crew* seats frontend and backend
   developers, a Tester and a DevOps engineer — and give a check command such as `python3 -m pytest -q`. kovan
   ticks the plugins it finds in the folder.
3. The Planner goes first. Approve its plan in the **Boardroom** or on the boss's desk in the **Office** and watch
   the crew work. Every accepted milestone is a commit in that folder.
4. Under **Settings → Edit** on the crew page, give each role its CLI (Claude Code or Codex), model, effort, skills
   and share of the budget.

Not sure yet? Press **Tour** in the office: a made-up job runs from your request to the pull request.

## How a crew works

```mermaid
flowchart LR
    G[Goal<br>+ archive lessons] --> P[Planner<br>milestones, owners, sizes]
    P -->|you approve| S[Scout<br>brief] --> D[Owner's department<br>frontend · backend · developer]
    D --> T[Tester] --> C{your check<br>command}
    C -->|fails| D
    C -->|passes| R[Reviewer<br>reads the diff]
    R -->|changes| D
    R -->|approves| A{gates<br>e.g. Security auditor}
    A -->|blocking finding| D
    A -->|clear| K[commit → CI]
    K -->|red| D
    K -->|green| RP[archive + Planner replans] --> S
```

![The boardroom replayed: hand-offs, the check, the Reviewer, the Security auditor and the CI](cockpit/docs/boardroom.gif)

Every role is a real Claude Code session (or Codex thread) you can open and talk to. Routine permission prompts — editing files
in the workspace, running tests, read-only git — are answered by a narrow policy; anything else (deleting
files, network access, installing packages, paths outside the folder) waits for you. Secret-looking files
are never committed, and the crew pauses before your 5-hour usage limit runs out.
Details: [cockpit/README.md](cockpit/README.md) · [cockpit/SECURITY.md](cockpit/SECURITY.md#crews).

## Configuration

Defaults live in `~/.config/kovan/config.json`:

```json
{
  "dirs": ["~/code/shop-api", "~/code/infra"],
  "notes": ["~/code/shop-api/JOURNAL.md"],
  "permission_mode": "default",
  "lang": "en",
  "swarm": "http://127.0.0.1:8080"
}
```

`dirs` are the folders whose sessions you see (new folders are added when you start a session in them),
`notes` are Markdown files for the Notes tab, `lang` is `en` or `tr`, and `swarm` connects the swarm
engine's boardroom. Add `notify` to hear on your phone when a crew needs you. The simplest option is
`"notify": {"claude": true}`, a push from the Claude app with nothing else to set up. You can also use a
Slack/Mattermost webhook, or a Telegram bot whose buttons approve plans and retry blocked work
([setup](cockpit/README.md#notifications-on-your-phone)). All options: [cockpit/README.md](cockpit/README.md#usage). The swarm engine is configured
through `.env` — see [its configuration](docs/swarm.md#configuration).

## Operating

```bash
kovan --stop        # stop the web server; sessions keep running and come back when kovan starts again
kovan --stop-all    # also release kovan's sessions
kovan --window      # open in a window of its own (scripts/make-macos-app.sh builds a Dock app)
```

In the page: `⌘K` searches every session and note, `Esc` stops the current reply, the TR/EN button switches
the language. The swarm engine starts with `docker compose up -d` and has its own web panel at
http://127.0.0.1:8080 — see [operating the swarm](docs/swarm.md#operating).

## Getting your keys

The cockpit needs no keys: it uses your Claude Code login. Notifications can go through Claude as well;
a webhook URL or a Telegram bot token you create is optional. The swarm engine needs an Anthropic API key, and
optionally a GitHub token (to publish projects) and a Telegram bot (to steer it from your phone) — see
[getting your keys](docs/swarm.md#getting-your-keys).

## Troubleshooting

| Symptom | What to do |
|---|---|
| No **Continue in kovan** button | The session is still open in VS Code or a terminal. Close it there first. |
| A crew card says *needs your OK* | A role asked for something outside the policy. Open that role's session and answer, or start the crew with the *Trusted* policy. |
| A crew is *blocked* | A milestone failed too often or the Planner needs a decision. Retry with a hint, skip the milestone, or stop. |
| Port 8787 is taken | `kovan --port 8790` (or `"port"` in the config). |
| The swarm room shows an error | Check that the swarm engine is up (`docker compose ps`). If it has `AIDEVSWARM_API_TOKEN`, set the same value as `KOVAN_SWARM_TOKEN`. |

More for the swarm engine: [troubleshooting](docs/swarm.md#troubleshooting).

## Comparison

| | Runs locally | Your own CLI logins | Departments and a model per role | Tests gate every step | You approve the plan | Budgets | Watch the agents work |
|---|---|---|---|---|---|---|---|
| **kovan crews** | ✅ | ✅ Claude Code and Codex | ✅ | ✅ your check command, gates and real CI | ✅ (also from Telegram) | ✅ per goal and department | ✅ office + boardroom |
| **Swarm engine** | ✅ (Docker) | — (API key) | fixed roles | ✅ lint, types, tests | ✅ optional | — | ✅ web panel + boardroom |
| Plain Claude Code | ✅ | ✅ | — | manual | — | — | — |
| Hosted coding agents | — | — | varies | varies | varies | varies | partly |

## Repository

```
cockpit/          kovan: the control room, crews, the office and the boardroom (Python standard library, no build step)
src/aidevswarm/   the swarm engine (CrewAI, Claude Agent SDK, FastAPI, Postgres + pgvector, Redis)
frontend/         the swarm engine's web panel
docs/             the swarm engine guide and architecture decision records
```

Development: `cd cockpit && python -m unittest discover -s tests` for the cockpit;
`uv sync --extra dev && make verify` for the swarm engine (lint, strict types, security scans, dependency
audit, ≥ 85 % coverage, property tests, complexity and layering checks).

## Security

kovan drives agents that can run commands, so it listens on `127.0.0.1` only, requires an Origin check and a
per-start token for every change, masks likely secrets in tool output and keeps message content out of its
logs. Read [cockpit/SECURITY.md](cockpit/SECURITY.md), the swarm engine's [THREAT_MODEL.md](THREAT_MODEL.md),
and [SECURITY.md](SECURITY.md) to report a vulnerability.

## License

[MIT](LICENSE). Claude and Claude Code are trademarks of Anthropic, PBC; kovan is an independent project.
