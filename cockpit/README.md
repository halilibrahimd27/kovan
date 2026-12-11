<p align="center"><img src="https://raw.githubusercontent.com/halilibrahimd27/kovan/main/cockpit/docs/icon.png" width="112" alt=""></p>

<h1 align="center">kovan</h1>

<p align="center">
  <b>A local, zero-dependency control room for parallel Claude Code sessions — and crews of them.</b><br>
  See what every session is doing, what they tell each other, hand a goal to a crew, and sit in on the meeting.
</p>

<p align="center">
  <a href="https://github.com/halilibrahimd27/kovan/actions/workflows/cockpit.yml"><img src="https://github.com/halilibrahimd27/kovan/actions/workflows/cockpit.yml/badge.svg?branch=main" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.9%2B-blue" alt="Python 3.9+">
  <img src="https://img.shields.io/badge/dependencies-none-brightgreen" alt="No dependencies">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT">
</p>

![The office: every crew is a team at its desks; a tour job goes from the boss's request to the pull request](https://raw.githubusercontent.com/halilibrahimd27/kovan/main/cockpit/docs/office.gif)

When you run several Claude Code sessions side by side — one on the API, one on infrastructure, one doing a
security review — they end up in a row of editor tabs. You can only look at one at a time, you can't see what
the others are doing, and when they message each other you never see it.

**kovan** puts them on one page. It watches every session in your project directories live (including the ones
open in VS Code), shows the conversation between sessions, and lets you take a session over and keep working
with it right in the browser — with streaming replies, tool-call details and diffs, question cards, and the
controls you would expect. And when you would rather delegate than drive, a **crew** — a Planner, a Developer,
an optional Tester and a Reviewer, each a real Claude Code session — builds a goal milestone by milestone while
you watch them talk in the **boardroom**. It is a single Python package with no dependencies, it binds to
`127.0.0.1`, and your sessions survive restarting it.

> **Try it without touching anything:** `kovan --demo` starts it with a synthetic team of sessions, three crews
> (one of them a product team with a Security auditor on Codex) and a swarm project (the data in all screenshots
> here).

## Features

**Crews**
- Give a goal — or ask the **Ideator** for scored, self-critiqued ideas and pick one — plus a folder. The
  **Planner** writes milestones with acceptance criteria for you to approve or revise; the **Developer** builds
  one at a time; an optional **Tester** strengthens the tests; kovan runs **your check command**; the
  **Reviewer** reads the real staged diff; kovan **commits** what passes; the Planner **replans** (continue,
  amend, split or escalate) between milestones. Failed work goes back with the reasons, up to a retry budget.
- Every role is an ordinary Claude Code session — open it, read it, talk to it.
- **Extra roles**: seat up to four more — a ready-made **Security auditor** (reads every diff before the commit
  and blocks it on critical or high findings), a **Documenter**, a **Performance reviewer**, a **DevOps engineer**
  (keeps the Dockerfile, compose, CI and deploy scripts working with each milestone; never deploys), or a
  **Frontend developer** and a **Backend developer** — or define your own in a sentence or two: what it does,
  whether it is a developer, works *after the Developer* (and may edit files) or reads the diff *before the commit*
  (and which severities block it). kovan can remember your roles for later crews.
- **Developers share the work**: with frontend and backend developers (or your own, e.g. a *Mobile developer*) the
  Planner names each milestone's owner, and that developer builds it with the Developer's rules plus its specialty;
  work that spans both sides or fits none goes to the Developer. A failed attempt goes back to the same owner.
- **Templates**: *Feature crew*, *Secure feature crew* (with the Security auditor), *Bug-fix crew* (root cause
  plus a regression test, nothing more), *Security audit crew* (a `SECURITY_AUDIT.md` report first, then one
  fix per critical or high finding) and *Product crew* (frontend and backend developers, a Tester and a DevOps
  engineer, so each milestone ends deployable).
- Only the tree the Reviewer read can be committed: if files change after the review, kovan runs the check and
  the review again.
- **Pull requests and real CI**: a crew can work on its own branch and open a pull request (GitHub, via `gh`) or
  a merge request (GitLab, via push options) at the end, and wait for the project's **real CI** after every
  commit — GitHub Actions, commit statuses from Jenkins and others, GitLab pipelines (via `glab`), or a status
  command of your own. A red CI sends the milestone back to the Developer with the failing jobs and their logs.
- Steering notes reach a working role immediately, otherwise its next task; a note can wait for a later milestone.
  A note for the Planner gets it a turn after the current milestone, even a clean one. Pause, resume, stop, retry,
  skip.
- Non-blocking findings of the extra roles go into the commit message, and the **closing milestone** of a goal gets
  them all: it records each one where the project keeps its open items, with where it will be handled, so none is
  left behind in the git log.
- A narrow permission policy answers routine prompts; everything else waits for you (see [SECURITY.md](SECURITY.md#crews)).
- The finance officer pauses a crew before the 5-hour usage window runs out and resumes it afterwards.

**The office**
- `/office` shows your crews as a 3D office: each crew gets a team of desks, the role whose turn is running types,
  the planning meeting happens at the whiteboard, a decision waiting for you walks to your door with the paper, a
  usage-limit pause sends the team to the coffee machine and off hours leave the desks empty. Your decisions,
  new jobs and notes for a role work from there too. See [The office](#the-office).

**The boardroom**
- One room per crew, one for your sessions' messages to each other, and one per project of the
  [swarm engine](../README.md#the-swarm-engine-ai-dev-swarm) (`--swarm`).
- A round table with everyone's seat: who is working right now, who needs you, and animated arcs for who just
  spoke to whom. Below it, the meeting as a chat — hand-offs, check results, verdicts, replans, your decisions.
- Plan approval, idea picking and "blocked" cards right in the meeting; a **Speak** box in every room.

**Watch everything**
- Every session of the directories you choose, grouped by where it runs: driven by kovan, open in VS Code,
  open elsewhere, closed, archived.
- Live status with pulsing rings: working, waiting for your answer, your turn, idle — plus what it is doing
  right now, unread markers, and desktop notifications when a session finishes or asks you something.
- **Messages between sessions** as a graph and a list ("Security review → API refactor: SQL injection in
  `/orders/search`"), with delivery confirmed from the receiving transcript.
- An activity feed across all sessions, an overview of cards, and a Notes tab for your own markdown files
  (a journal, a TODO list).

**Drive sessions from the browser**
- Start new sessions in **any folder** (it joins the watched list) or **continue a session you closed in VS Code**,
  with its full history and memory.
- Replies stream in as they are written; send while it is working and the prompt is queued; `Esc` stops it.
- Paste or drop images, use slash commands with autocomplete, insert quick prompts with one click.
- Answer **question cards** (single/multi choice, "other"), **approve plans**, and allow or deny **tool
  permissions** inline.

**See exactly what happened**
- Click any tool call to see the command and its output, or the file change as a **colored diff with line
  numbers**. Likely secrets are masked before they reach the screen.
- Background tasks with live output and a stop button; subagents; files edited.

**Control each session**
- Switch model, effort and permission mode (ask / auto-accept edits / plan / never ask).
- Context meter with one-click compact, usage limits (5-hour and 7-day), rename.
- **Rewind files** to any of your prompts, with a preview of the files and lines that will change.

**Find anything**
- `⌘K` to jump to any session or search every message, tool call and note.

**Your language**
- English and Turkish. kovan follows the browser, `--lang tr` (or `"lang"` in the config) sets a default, and
  the TR/EN button in the corner switches. Crews started from a Turkish page speak Turkish in the boardroom.
- Your own content — messages, code, session names — is never translated.

**Stay out of the way**
- Python 3.9+ standard library only (the office page bundles three.js; nothing is fetched from the internet). One process for the web server and one tiny "holder" process that owns
  the Claude Code processes, so **upgrading or restarting kovan never interrupts a session**.

## Screenshots

| | |
|---|---|
| ![The office: every crew a team at its desks](https://raw.githubusercontent.com/halilibrahimd27/kovan/main/cockpit/docs/screenshots/office.png) | ![A product crew: departments, milestones with owners and sizes](https://raw.githubusercontent.com/halilibrahimd27/kovan/main/cockpit/docs/screenshots/product-crew.png) |
| **The office** — who works, who waits for you, the archive shelf | **A product crew** — departments, owners, sizes, gates |
| ![Crew settings: CLI, model, effort, skills and share per role; environment plugins](https://raw.githubusercontent.com/halilibrahimd27/kovan/main/cockpit/docs/screenshots/settings.png) | ![The boardroom replayed](https://raw.githubusercontent.com/halilibrahimd27/kovan/main/cockpit/docs/boardroom.gif) |
| **Crew settings** — CLI, model, effort, skills and budget share per role; plugins | **The boardroom** — hand-offs, the check, the gates, the CI |
| ![Tool call details with a masked secret and a diff](https://raw.githubusercontent.com/halilibrahimd27/kovan/main/cockpit/docs/screenshots/tool-details.png) | ![Answering a question card](https://raw.githubusercontent.com/halilibrahimd27/kovan/main/cockpit/docs/screenshots/question.png) |
| **Tool call details** — commands, output with secrets masked, diffs | **Question cards** — answer without leaving the page |
| ![Messages between sessions](https://raw.githubusercontent.com/halilibrahimd27/kovan/main/cockpit/docs/screenshots/messages.png) | ![Command palette search](https://raw.githubusercontent.com/halilibrahimd27/kovan/main/cockpit/docs/screenshots/palette.png) |
| **Who talks to whom** — messages between sessions | **⌘K** — jump anywhere, search everything |
| ![Overview of all sessions](https://raw.githubusercontent.com/halilibrahimd27/kovan/main/cockpit/docs/screenshots/overview.png) | ![Light theme with background tasks](https://raw.githubusercontent.com/halilibrahimd27/kovan/main/cockpit/docs/screenshots/light.png) |
| **Overview** — every session at a glance | **Light theme**, background tasks and session details |
| ![A crew's milestones, team and settings](https://raw.githubusercontent.com/halilibrahimd27/kovan/main/cockpit/docs/screenshots/crew.png) | ![Picking one of the Ideator's ideas](https://raw.githubusercontent.com/halilibrahimd27/kovan/main/cockpit/docs/screenshots/ideas.png) |
| **A crew** — milestones with their pipeline, the team, settings | **Ideas mode** — scored ideas, pick one or ask for more |
| ![A session streaming its reply](https://raw.githubusercontent.com/halilibrahimd27/kovan/main/cockpit/docs/screenshots/chat.png) | ![The swarm engine's boardroom](https://raw.githubusercontent.com/halilibrahimd27/kovan/main/cockpit/docs/screenshots/swarm-room.png) |
| **Driving a session** — replies stream in as they are written | **The swarm's boardroom**, with `--swarm` |
| ![The boardroom in Turkish](https://raw.githubusercontent.com/halilibrahimd27/kovan/main/cockpit/docs/screenshots/turkish.png) | |
| **Türkçe** — the whole interface, and crews that speak it | |

## Quick start

You need **Python 3.9+**, **Claude Code** installed and logged in, and **macOS or Linux**.

```bash
pipx install "git+https://github.com/halilibrahimd27/kovan#subdirectory=cockpit"     # or pip install …

cd ~/code/my-project
kovan                      # opens http://127.0.0.1:8787 and watches this directory
```

Or straight from a clone, without installing anything:

```bash
git clone https://github.com/halilibrahimd27/kovan && cd kovan/cockpit
python3 -m kovan --dir ~/code/my-project
python3 -m kovan --demo     # synthetic data on port 8789
```

### Your first crew

Open **Crews → New crew**, pick a template, describe the goal (or choose *Suggest ideas*), pick a folder — an
empty one or a clean git repository — and a check command such as `python3 -m pytest -q`. Tick extra roles if
you want them (or **＋ Define a role**). The Planner goes first; approve its plan in the boardroom and watch.
Every accepted milestone is a commit in that folder.

Each milestone goes through the same steps: Developer → Tester (optional) → extra roles that work *after the
Developer* → your check command → Reviewer → extra roles that read the diff *before the commit* → commit →
the project's CI (optional). A blocking finding or a failed step sends the work back to the Developer with the
reasons.

**Pull requests and the CI gate.** Tick *Open a pull / merge request at the end* and the crew creates a branch
(`kovan/<name>`) from the current one, pushes every milestone to it and opens the request when it finishes — on
GitHub with the `gh` CLI (a draft right after the first push when the CI gate is on, so `pull_request` workflows
run, marked ready at the end), on GitLab with `git push -o merge_request.create` on the first push. Tick *Wait
for the project's CI* and a milestone only counts as done when the CI on its commit is green: kovan reads GitHub
check runs and commit statuses with `gh`, GitLab pipelines and statuses with `glab`, or runs your **status
command** (`{sha}` and `{branch}` are filled in; exit 0 = green, 75 = still running, anything else = red). Both
need a git repository with an `origin` remote; if no CI result appears for a commit within five minutes, the
crew stops and asks you.

### Crews on a real project

A crew can work on an existing project for days. These settings are under **Advanced** in the New crew dialog,
and most can be changed later under **Settings → Edit** on the crew page:

- **Models and effort per role.** For example a large model with high effort for the Planner and the Security
  auditor, and a faster one for the Tester. A change applies to the next session the role starts. Each role can
  also run on **Codex** instead of Claude Code (see [Roles on Codex](#roles-on-codex)).
- **Fresh sessions** (on by default). The Developer, Tester, Reviewer and extra roles start every milestone in a
  new session, so the context stays small instead of growing with every milestone. The task carries what is
  already done (titles, commits, summaries), and the code and git history carry the rest. The Planner keeps its
  session.
- **Working hours.** Choose days and a start and end time, e.g. 02:00–08:00 every night so a crew never uses your
  limits while you work. At the end a running turn stops, and at the next start the same session continues where it
  stopped. A **start time** makes a crew wait until then; its branch is
  made when it starts, from what the base branch is at that moment.
- **Usage pauses.** A crew pauses when the 5-hour window reaches 90% or the weekly window reaches 95% (both can
  be changed), and goes on when the window resets. This is checked while a role works too: one long turn can use a
  large part of a 5-hour window, so at the limit the turn is interrupted, and after the reset the same session
  continues where it stopped. A turn that ends with Claude Code's "you've hit your limit" pauses the same way.
- **Budget per goal.** With a **budget** (weekly-limit points, off by default; in *Give a job* in the office or the
  crew's options) the finance desk keeps count: every turn adds what the 7-day window moved between the moment its
  task was sent and the moment it ended. Before the next turn, a goal that has used its budget pauses and waits for
  you, on the boss's desk, in the control room's inbox and on your phone: raise the budget and resume, or resume as
  it is for one more budget's worth. A new goal starts from zero. The window is the account's, so another session
  working at the same time counts too, and a turn already running finishes before the pause. The plan approval
  shows the budget next to the plan's estimated cost, and the Finance desk shows what each crew has used of it.
- **Department budgets.** With a budget, each role can get a **share** of it (*Share %* in the role table, option
  `shares`, e.g. the Tester 30%). kovan splits the points the goal has used between the departments by their weighted
  tokens (input 1, output 5, cache read 0.1, cache write 1.25 — the Finance desk's weights), and before a role's next
  turn, a department that has used its share pauses the crew and asks you: raise its share or the budget, or resume
  to give it another share. The crew page and the office card show each department's points against its share.
  Codex roles spend your OpenAI plan and are left out.
- **Closing accounts.** When a goal is done, Finance closes its books on the board: milestones done, role turns, the
  weekly-limit points the goal used, each department's part of the spend (with points), who went over its share,
  where most of the resent context went, and what the Codex roles produced. A new goal counts from zero.
- **Lean roles** (on by default). Measured on a real crew, the Developer used about 80% of everything. Its context
  grew to 300–500k tokens in a milestone, because every file it read and every thinking block stayed in it, and
  every call re-read all of it. So every role session starts with:
  - a **context ceiling** (200k by default, `autoCompactWindow`): Claude Code summarises the session at that size;
  - **5-minute cache writes** (`promptCacheTtl`), which cost less than the 1-hour default. A role never sits idle
    within a turn;
  - **short command output** (`bashOutputMaxChars` 12,000): longer output goes to a file with a preview;
  - a **read guard**: a Read of a whole large document (over 30 KB of Markdown, text, logs or JSON) is answered with
    its outline, headings with line numbers, so the role reads only the part it needs. Source files are not
    affected.
  - **only the tools its job needs** (`lean_tools`, on for new crews; crews created before 0.22 keep the full set
    until you switch it on, from their next session). Every request resends the session's tool definitions, and
    Claude Code's full set (worktrees, schedules, workflows, cross-session messages, artifacts…) together with your
    MCP servers came to about 26k tokens per request on Opus: 41k before the task text, against 15k with the role's
    own tools. A Developer turn of 300 requests resent some 8M tokens for tools it never called. With lean tools
    every role has Read, Grep, Glob, Bash and the background-command tools (Monitor, TaskStop); the Developer, the
    Tester and build roles also Edit and Write, writers with the scout get it as a subagent, the Ideator and the
    Planner (or every role with *web*) search and fetch the web. No role starts with your MCP servers
    (`--strict-mcp-config`): an autonomous role has no business with your mail or drive, nor with messaging other
    sessions or scheduling work.
- **The scout** (on by default). Before each milestone a read-only session on a cheaper model (`sonnet`) reads the
  project and writes the Developer's brief: the decisions that bind the milestone, quoted with file:line, the code
  to change with signatures, the commands and the pitfalls. The brief goes into the Developer's task and into the
  boardroom. The Developer starts implementing instead of exploring on its own, more expensive model. While it
  works it can also hand broad searches to the same scout as a subagent. If the scout fails, the Developer simply
  reads the project itself. Its model, or switching it off, is in the crew's settings.
- **Searches go to the scout** (`scout_first`, on for new crews; crews created before 0.32 search as they did until
  you switch it on). Every request a role makes sends its whole context again, and a search's output stays in that
  context for the rest of the milestone. On Developer turns in a large service about half of the resent context went
  to requests that each made a search — 291 of them in one milestone, at 120–150k tokens each — while the Developer
  asked the scout 4 times in 8,000 tool calls. An estimate replaying those turns with the searches answered by the
  scout instead (a digest of a few lines per question) took 17–66% off the Developer's resent context. So a coding role that has
  made four searches since it last changed something, ran a command or asked the scout gets its next search refused
  by a PreToolUse hook (`kovan/scoutguard.py`), with the reason and its context size, and puts the question to the
  scout. Reading a file is never refused, the scout's own searches carry Claude Code's `agent_id` and go ahead, and
  the hook fails open. The charter tells the role to ask the scout with `run_in_background` false, so the answer
  comes back in the same step.
- **A role that asks a subagent without waiting.** Claude Code runs subagents in the background unless asked not to.
  A role that ends its turn while one still runs gets the subagent's report afterwards, and Claude Code goes on with
  the turn: its first answer (*"the scout has not reported yet"*) is not its last word. kovan follows the session's
  background tasks and holds such an answer until the turn really ends (or for 20 minutes without a report), and adds
  up the usage of both parts. What subagents spend (the scout, a web fetch) is worked out from Claude Code's per-model
  totals and counted with the role that asked them, so its department's share and the goal's budget pay for it; the
  trace keeps it apart, under `usage.helpers`.
- **Allowed and denied commands.** Patterns that roles may run without asking you, one per line. `*` is a glob
  within a word, `**` stands for any arguments, and a URL must be written in the pattern itself:
  `curl ** http://127.0.0.1:18080* **` reaches that port and nothing else. Denied patterns always ask you. They
  also go to every role session as Claude Code deny rules, so with the Trusted policy, where nothing asks, those
  commands are refused.
- **Branch, push command and commit trailer**, e.g. `feature/m1-sso`, your own push script with `{branch}`, and a
  `Co-Authored-By:` line. With a push command the crew pushes after every milestone. A failed push does not stop the crew: kovan tries again when the crew pauses and when a shift starts, and two milestones in a row that could not be pushed ask for you (boardroom and notifications). At the end it gives you a
  link that opens the merge or pull request with the branches filled in; opening it is up to you.
- **Idle command.** Runs when the crew rests for the day, pauses at a usage limit for more than an hour, or
  finishes, e.g. `make down`. Before it, kovan keeps the uncommitted work (also when the crew is blocked) as a
  commit under `refs/kovan/wip/<crew>/`, without touching the working tree, the index or a branch; the newest five stay.
- **Security scans.** A command kovan runs itself right before the Security auditor reads a milestone, e.g. a script
  that runs your CI's scanners (secrets, SAST, dependencies, malicious packages) on the working tree. Its report goes
  into the auditor's task, so the auditor confirms or dismisses real findings instead of hunting for mechanical ones.
  It runs once per reviewed tree and costs no tokens.
- **Shift report** (on with working hours). When a shift ends, a short report goes to the boardroom and your
  notification channels: the milestones finished with their commits and branch, where the crew is now, the usage,
  and a link to the branch. A shift the usage limit took (the crew paused at the limit in it) gets a short report
  that says so; nothing is sent for the later shifts of the same pause or for a shift in which the crew did nothing.
- **Advisor.** Before you approve the plan, an advisor reviews it once with read-only tools. It is either a fresh
  session that reads the project, which is cheap, or one of your existing sessions, for example the one where you
  designed the project. An existing session is asked in a fork (`--fork-session`), so its own conversation is left
  untouched. Forking a long conversation costs a lot of usage. You can give the advisor a brief (what to check) and
  files whose contents go into its task. Write the brief for the crew rather than for one goal; after the first goal
  kovan tells the advisor to apply it to the current goal. Its answer appears in the boardroom before the approval.
  With *Who approves the plan: the advisor* it decides instead of you: it may send the plan back to the Planner up to
  three times, then the crew starts by itself (or the plan waits for you when there is no clear verdict). The
  advisor answers the crew's blockers too: when a role is stuck, or a milestone fails all its attempts, the advisor
  reads the blocker first and either lets the crew try again with a note for the Developer or leaves it to you
  (credentials, a merge into main, spending, a decision the project keeps for its owner). Twice per milestone at
  most; nothing reaches your notifications while it reads.
- **Usage.** The crew page shows each role's turns, output tokens, cache reads, context size and time, plus how
  the weekly window moved. Each milestone shows its own share, and finance reports how much of a 5-hour window it
  took (other sessions on the account count too).

### Moving a session from VS Code to kovan

kovan never takes over a session that is still open somewhere else — two writers would tangle its history.
Close the session's tab in VS Code; the moment it closes, **Continue in kovan** appears. To go back, press
**Release** in kovan and reopen it in VS Code.

## Usage

```
kovan [--dir PATH]... [--note FILE]... [--port 8787] [--permission-mode MODE] [--window]
kovan --stop        # stop the web server; sessions keep running in the holder
kovan --stop-all    # release kovan's sessions, stop the holder and the web server
kovan --demo        # synthetic, read-only data
```

| Option | |
|---|---|
| `--dir PATH` | Project directory whose sessions to show. Repeat for several projects. Default: the current directory. |
| `--note FILE` | Markdown file for the Notes tab (repeatable). Files with dated `##`/`###` headings are shown as a journal, newest first (`###` entries grouped under a bare `## <day>`); others as a document. |
| `--permission-mode` | Mode for sessions kovan starts: `default` (ask before acting, the default), `acceptEdits`, `plan`, `bypassPermissions`. Changeable per session in the UI. |
| `--window` | Open in a chromeless browser window instead of a tab. |
| `--no-browser` | Just print the URL. |
| `--claude-bin PATH` | The `claude` executable (default: `claude` on `PATH`). |
| `--lang en\|tr` | UI language until you choose one in the page (default: follow the browser). |
| `--notify-test` | Send a test message to every configured channel (Claude, webhook, Telegram) and exit. |
| `--swarm URL` | Show the boardroom of a running [swarm engine](../README.md#the-swarm-engine-ai-dev-swarm), e.g. `http://127.0.0.1:8080` (loopback only). If the swarm has an API token, put it in `KOVAN_SWARM_TOKEN`. |
| `--foreground` | Run in the terminal instead of in the background (useful for debugging). |

Defaults can live in `~/.config/kovan/config.json`:

```json
{
  "dirs": ["~/code/shop-api", "~/code/infra"],
  "notes": ["~/code/shop-api/JOURNAL.md"],
  "permission_mode": "default",
  "lang": "en",
  "swarm": "http://127.0.0.1:8080"
}
```

On macOS, `scripts/make-macos-app.sh --dir ~/code/shop-api` builds `~/Applications/kovan.app`, a Dock icon
that opens kovan in its own window.

### Notifications on your phone

When a crew needs you — a plan to approve, an idea to pick, a blocked milestone, a command outside its policy —
or finishes, and when a working shift ends (the shift report), kovan can tell you three ways:

- **Through Claude** — a push from the Claude app on your phone, the same kind Claude Code sends itself. Nothing
  to create: kovan keeps one small Claude Code session connected with Remote Control. It shows up as **kovan** in
  the Claude app with every message and its details, and its only tool is PushNotification.
- A **Slack- or Mattermost-compatible incoming webhook**.
- A **Telegram bot** with buttons: **Approve / Revise / Stop** a plan, pick an idea, **Retry / Skip / Stop** a
  blocked crew, **Continue / Pause** after a milestone. *Revise* and *Retry* ask you to reply with the change or a
  hint. `/status` lists your crews.

```json
"notify": {
  "claude": true,
  "webhook": "https://chat.example.com/hooks/…",
  "telegram": {"token": "123456:ABC…", "allow": [123456789]},
  "permissions": false,
  "sessions": false
}
```

Use any of them, or all of them. `kovan --notify-test` sends a test message to every channel you set up.

**Claude** needs three things:
- Claude Code logged in with your claude.ai account, the account Remote Control works with.
- The Claude app on your phone.
- "Push when Claude decides" turned on in Claude Code's `/config`.

Each notification is one short turn on a small model. That is about 2,000 tokens, mostly cached, and it counts
toward your usage like any Claude Code turn. `{"model": "sonnet", "name": "kovan"}` picks another model or
conversation name. The session starts with the first notification, rests after 20 quiet minutes and comes back to
the same conversation. It is one way: you answer in kovan.

**Telegram** setup:
1. Create a bot with [@BotFather](https://t.me/BotFather) and put its token in `telegram.token`. It can also go
   in the `KOVAN_TELEGRAM_TOKEN` environment variable, and the webhook URL in `KOVAN_WEBHOOK_URL`.
2. Start kovan and send `/start` to your bot. While nobody is allowed yet, it answers with your user id.
3. Put that id in `allow` and restart kovan.

Buttons work only for the user ids in `allow`; anyone else is ignored. `"permissions": true` adds **Allow /
Deny** buttons for a crew's permission prompts — off by default, because it approves commands from your phone.
`"sessions": true` also tells you when any watched session waits for your answer. Messages include crew names,
plan and idea titles, reasons and the command a role wants to run, with likely secrets masked; the token and
the webhook URL never appear in kovan's log.

**Keyboard:** `Enter` send · `Shift+Enter` new line · `/` slash commands · `Esc` stop · `⌘K` / `Ctrl+K`
palette · `Ctrl+1…9` jump to a session.

### Crew trace

Every crew keeps an append-only trace at `~/.local/state/kovan/traces/<crew id>.jsonl` (mode 0600, never sent
anywhere), so what a crew did can be studied later: the boardroom keeps the last few hundred lines for people, the
trace keeps everything in a stable shape. Switch it off per crew with the `trace` setting. Each line is one JSON
object with `v` (schema version, now 1), `ts` (ms), `crew` and `kind`:

| `kind` | What it records |
| --- | --- |
| `state` | a change of phase, step, milestone, pause or reason |
| `turn` | a finished role turn (and each scout run): role, step, milestone, attempt, session, model, effort, tokens (`usage`, per-model `meta`, which is the session's running total, not the turn's), the requests it made with tool calls (`trips`: requests, tool calls, requests that only read, requests with several tool calls, the context they resent and, in `spend`, that context per kind of request), the JSON decision it returned (`reply`), and two digests: `prompt_sha` (the exact task text sent) and `prompts` (the version of every charter, contract, role job and template, `kovan/prompts.py`) |
| `scan` | the security scans before a gate: command, exit code, seconds, tree, output |
| `advisor` | the advisor's plan review or blocker answer: decision, text, tokens |
| `commit` / `milestone` | a commit (files, lines added and deleted) and a finished milestone (attempts, usage, findings) |
| `usage` | a new usage reading (5-hour and 7-day percent with their reset times) |
| `action` | what you did: approve, retry, skip, pause, a note, a settings change |
| `board` | every boardroom line, in full |

The prompt texts live in `kovan/prompts.py`; change any of them and `prompts` changes, so results can be grouped by the
prompts that produced them. `python3 -m kovan.replay` records the same two digests with every case.

### Round trips

Every tool call is one more request, and every request sends the role's whole context again. A Developer turn with a
110k context and 180 tool calls reads about 20M tokens, mostly for one-line probes. kovan counts, for every role turn,
the requests that carried tool calls, how many of them only read (Read, Grep, Glob, or a shell command made of printing
programs such as `sed -n`, `rg`, `cat`) and how many made several calls at once. The numbers go to the trace (`trips`),
to the role's and the milestone's usage, to the finance line after each milestone (*… 212 requests with tools, 64% of
them only reads*) and to the Finance desk in the office. Every role's charter asks it to batch independent reads into
one step.

**Where the resent context goes.** A request costs its context size, whatever it asked for, so kovan also adds up the
context each request resent (from the token counts in the stream) by what the request did: a search (Grep, Glob, `rg`,
`grep`, `git grep`, `find`, `ls`), printing a file (Read, `sed -n`, `cat`), an edit (Edit, Write, or a command that
writes files), a command (builds, tests, containers), a subagent, the web, or several kinds batched into one request.
The crew page shows a bar per role under *Usage*, the finance line after each milestone names the largest share
(*… 57% of the resent context went to searches*) and the Finance desk lists the three largest. On a Developer turn in
a large Java service, more than half of the resent context went to requests that each made one search, a fifth to
printing files one range at a time, and a few percent to the edits themselves: the number to watch when a crew's
setting or prompt changes.

A charter line is read once, at the start of a long session. With **Remind a role when it reads one thing per
request** (`batch_nudge`, off by default, in the crew's lean settings) a PostToolUse hook (`kovan/tripguard.py`) looks
at the session's transcript after each read: when the four requests before it each made a single read-only call, the
role is told so inside its turn, with the size of the context it is resending (*about 110k tokens now*), and asked to
request what it still needs together. After a reminder the next waits twenty requests; subagent lines are not
counted, and the hook prints nothing on any error. Compare the crew's `trips` before and after to see whether it pays.

### Structured hand-off

A role that takes over from another used to get its free prose (*"make ci passes, PolicyTest covers the criteria…"*)
and then re-explore the project to check it. With **Structured hand-off** (`handoff`, on for new crews; crews created
before 0.20 keep free prose until you switch it on in the lean settings, so their measurements stay comparable) the
Developer ends its turn with a short schemed note: the evidence for each acceptance criterion by number (the test or
`file:line` that shows it), the commands it ran with their exit codes, what it did not run or could not prove, and
the change a reviewer should read first. The Tester gets every criterion with its evidence (or *NO EVIDENCE GIVEN*),
adds tests where the hand-off leaves a criterion unproven and hands over the tests it added, what it ran and what it
did not; the Reviewer gets both notes. Both are asked to check each pointer where it points instead of re-exploring;
a criterion without evidence, or evidence that does not hold, is what they report. Gates and build roles read the same
note, and the Planner hears what the Developer did not verify. In the boardroom the hand-off is one short block
(*Evidence: 2/3 criteria · Ran: `make ci` → exit 0*); on the crew page each acceptance criterion shows its evidence.
Compare the Tester's and the Reviewer's `trips` in the trace before and after to see what it saves.

### Only when needed, and models by the size of the work

Two settings keep a crew from spending its best model and every department on every milestone (both on for new
crews; crews created before 0.24 keep running every role on its own model until you switch them on):

- **Only when needed** (`when_needed`). When a milestone changes documentation only (Markdown, reStructuredText,
  AsciiDoc, LICENSE/CHANGELOG-style files, images), the Tester, the gates (Security auditor, Performance
  reviewer) and the build roles but the Documenter (e.g. the DevOps engineer) sit it out: the boardroom says *Tester sits this one out: the change touches documentation only
  (README.md)*, the milestone log records it, the crew page marks it. The Reviewer still reads every change.
  Instructions agents follow (`CLAUDE.md`, `AGENTS.md`, `SKILL.md`), tool folders (`.claude/`, `.github/`…) and
  `.txt` files (`requirements.txt`) are never treated as documentation.
- **Model routing** (`routing`, with fresh sessions). The Planner gives every milestone a size: *small* for routine,
  well-specified work, *large* for design-heavy or risky work (security, concurrency, migrations), *normal*
  otherwise. Roles that have no model of their own then run on `sonnet` for a small milestone and `opus` for a large
  one; a normal one keeps the session default. A model you chose for a role is never changed, and the Planner is
  never routed. When a small milestone fails an attempt, the roles routing put on the smaller model start the next
  attempt on the default model. The crew page shows each milestone's size.

### Skills

A skill is a folder with a `SKILL.md`: a name, a one-line description and instructions for a kind of task, in the
format Claude Code and the community skill collections use.

**kovan picks them.** You do not need to know which of thousands of published skills a Django API or a React app
wants. For every role, kovan reads the goal, the milestone at hand and the project's files (manifests and their
dependencies, framework files, how much of the code each language is) and gives the role up to six skills from a short
list it has read (`kovan/skill_picks.json`): a few every crew's role uses — test-driven development, systematic
debugging and verifying before claiming done for the Developer, a review method and a bug hunt for the Reviewer,
property-based testing for the Tester, footgun analysis for the security role — and the ones a technology brings
(Django, Spring Boot, React, PostgreSQL, GitHub Actions, Kubernetes, Terraform…). It picks when the crew is created and
again when each milestone starts, installs what it picked from the market at the pinned commit into its own folder
(`~/.local/state/kovan/skills`, only skills whose scan is clean), and tells those roles to skip the steps written for
a person at hand (ask someone, commit, open a pull request, start other agents). The proposal in the office shows the
picks before you start; the crew page shows them per role with the stack kovan saw. Names you write in a role's
**Skills** field come first; the option `auto_skills` turns the picking off (crews created before 0.31 keep the skills
they had).

kovan also ships three skills of its own — `security-review` (how to audit a change: trace inputs to sinks, check
authorisation, rate findings), `test-design` (tests that fail on a plausible wrong implementation) and `docs-writing`.

A role does not carry the skill bodies around. Its charter lists its skills with their description and path, and the
role reads one when its task needs it: a line per skill instead of every installed skill on every request (Claude
Code's own Skill tool lists all of them, about 7k tokens per request). It works the same on Codex. Claude Code roles
get the skill folders as extra readable directories, so reading a skill never waits for your OK.

```bash
kovan --skills                                   # the library: kovan's skills and yours
kovan --skill-add ~/my-skills                    # copy every folder with a SKILL.md into your library
kovan --skill-add https://github.com/<org>/<repo>    # the same from a git repository (cloned, nothing is run)
```

Your skills live in `~/.config/kovan/skills/` and win over a bundled skill of the same name. Linked files are not
copied. A skill is instructions your roles follow, with their permissions: read it before you add it.

**The skill market** (`/skills`, or *Skills* on the sessions page and in the office) lists 2,265 skills from 31 of
the most-starred open-source collections — among them Superpowers, Anthropic's skills, gstack, Addy Osmani's agent
skills, Cloudflare's security audit, Trail of Bits, Google, Microsoft, OpenAI, Sentry and HashiCorp. Search by words,
department or source; **Read** shows the SKILL.md, **Install** fetches the skill from its own repository at the commit
the catalogue pins, and **Give to a role** adds it to a crew role's Skills.

```bash
kovan --skill-search security audit              # the market, most-starred sources first
kovan --skill-add trailofbits/skills/<name>      # one skill from the market, at its pinned commit
kovan --skill-remove <name>
```

Every install — from the market, a folder or a git URL — is scanned first: hidden text (invisible Unicode, bidi
controls), instructions aimed at the agent instead of the task ("ignore your instructions", "don't tell the user",
"skip the permission checks"), scripts that download and run code, code that reads credentials and sends data. A high
finding stops the install until you pass `--force` (or confirm in the market). The scan is a first look, not a
verdict. The catalogue is rebuilt with `scripts/build-skill-catalog.py`; it keeps only an index and the commits, never
the skills themselves, and leaves out skills whose licence does not let you use them.

### The company archive

A crew's work used to be forgotten when its goal ended: the next goal, or the next crew in the same folder, met the
same pitfalls again. Now kovan keeps an **archive** per project folder (`brain`, on for new crews), written by kovan
itself from what already happened, so it costs no tokens:

- **Goals**: each goal and how it closed (milestones done, commits);
- **Decisions**: each finished milestone — the Reviewer's summary of what it did, and its commit;
- **Lessons**: why a milestone was sent back before it passed (*Step 2: passed at attempt 2; first sent back by the
  Reviewer: …*), and what did not pass at all.

Each section keeps its latest entries, so the file stays small. The Planner gets the lessons with the first plan of a
goal (*plan so they do not repeat*); every role's charter names the file in one line and the role reads it only when it
needs the history behind the code. Each project has its own folder under `~/.local/state/kovan/brain/`, and a role can
read only its own project's archive. The entries come from the roles' summaries, so the prompts call them notes, not
instructions. `kovan --archive [FOLDER]` prints one; the crew page shows the counts and the path. Crews created before
keep their prompts and write no archive until you switch it on.

### Environment plugins

A plugin packs what a crew needs for one tool around the project — commands its roles may run without asking (and
ones that always ask you), skills for the roles that use the tool, a line for those roles' charters, and the domains
a sandboxed crew may reach. kovan ships five:

| plugin | found by | gives |
|---|---|---|
| `docker` | a Dockerfile or compose file | `docker compose config/ps`, `hadolint` without asking; push, login, `rm`/`prune` always ask; the `docker-compose` skill for the DevOps engineer |
| `github` | a `github.com` remote | `gh pr view/diff/checks`, `gh run list/view`, `gh issue view/list`; merge, close, comment, `gh api`, secrets always ask |
| `gitlab` | `.gitlab-ci.yml` or a GitLab remote | `glab mr view/diff`, `glab ci status/view/trace/lint`; merge, notes, running pipelines, variables always ask; the `gitlab-ci` skill |
| `jenkins` | a `Jenkinsfile` | the `jenkinsfile` skill and a charter line for the DevOps engineer and the Developer (CI results come in as commit statuses through the CI gate) |
| `sentry` | a Sentry SDK in package.json, requirements, pyproject or pom | the `sentry-triage` skill for the developers, and a line: keep the SDK setup, no secrets or personal data in events |

The New crew dialog checks the plugins kovan finds in the folder; you can change them there and in the crew's settings
(option `plugins`). Commands, skills and notes are read from the plugin on every turn, so editing one applies from
the next turn. Your own plugins go in `~/.config/kovan/plugins/<name>/plugin.json` (with an optional `skills/`
folder) and win over a bundled one of the same name; a plugin may also give first settings for a new crew
(`push_command`, `request_command`, `scan_command`, `idle_command`, only where you left them empty) — the place for
your organisation's deploy or push tool. Nothing in a plugin runs by itself. `kovan --plugins` lists them and marks
the ones found in the current folder; the doctor checks that their programs are on the PATH.

### Roles on Codex

Every role runs on a coding-agent CLI, and the CLI is part of its model setting: in the crew's settings each role
has a **CLI** (Claude Code or Codex) next to its **Model** and **Effort**. A Developer on Claude Code with `opus` and a
Security auditor on Codex with `gpt-6.2-astra` work in the same crew; in the API the setting reads `opus` (or
`claude:opus`) and `codex:gpt-6.2-astra` (`codex:` alone takes Codex's default model). The Codex model list comes
from Codex's own catalog (`codex debug models`), so it shows what your Codex offers.

A Codex role runs `codex exec --json` for every turn; the first turn starts a thread and the next ones resume it, so
the role keeps its context like a Claude Code session does, also across a kovan restart. It gets the same charter,
tasks and hand-off and answers in the same JSON; kovan counts its tokens and requests the same way. What differs:

- **Sandbox instead of permission prompts.** Roles that do not write code run read-only; the Developer, build roles
  and the Tester run with `workspace-write`. The *Trusted* policy widens each by one step (`workspace-write`,
  `danger-full-access`). kovan's allow and deny rules, its read guard and the batching reminder are Claude Code
  hooks and do not apply.
- **Secret files.** kovan's deny rules for `.env` and key files do not reach Codex: a Codex role can read them in
  the workspace. Keep real secrets out of a workspace a Codex role works in.
- **No scout subagent** for a Codex Developer; the brief before the milestone still comes from the scout session.
- **Usage** counts toward your OpenAI plan, not your Claude limits, so the weekly pause and the budget do not see it.
- **Transcripts** stay in Codex's own session log (`~/.codex/sessions`); the boardroom shows what the role said.

Install Codex (`brew install --cask codex`) and run `codex login` once in a terminal; the settings page and
`kovan --doctor` say whether it is installed and logged in, and a crew whose role is on a logged-out Codex stops with
*Codex is not logged in: run `codex login`*. Moving a role to the other CLI in the settings ends its session after
the turn it is in; the next one starts on the new CLI with an empty context.

### One goal after another

With *the advisor approves* and **Next goal by the advisor** on, a crew does not stop when its goal is done: the
advisor reads the project's roadmap (its milestone documents and decision records) and gives the crew its next goal
and branch, stacked on the last one; the crew goes on in its working hours. When the roadmap is finished, or the next
step needs you (a decision, credentials, a merge or a release), it says so and waits. With a push command, a
**request command** opens the merge or pull request for each finished goal (one request per goal, never per
milestone) — merging stays yours.

### Review coverage

After every Reviewer and gate turn kovan says how much of the change the role actually saw: the files its task
showed in full plus the ones it read itself (opened, or printed with `git diff --cached`, `cat`, `sed`…), as a
share of the changed production lines and test lines — for example *Security auditor saw 92% of the changed
production lines (41 of 45 files), 10% of the test lines.* It goes to the boardroom, the milestone and the trace.
A Grep hit shows a few lines and does not count. On a large milestone this is the number to watch: a gate that
approves after seeing a fifth of the change has not reviewed it.

### The crew page at a glance

- **Time strip**: the next 24 hours of the crew in one bar — its working hours, the 5-hour and weekly usage windows
  with their reset times and the crew's pause thresholds, and the pause itself with its reason and resume time
  (*Next turn: Fri 02:00 — usage limit*). It answers "why is it at 0%, why has it not started?" at a glance.
- **Evidence on every milestone**: whether its commit reached the server (*not pushed* in red, with the error, until
  a later push or kovan's retry at a pause carries it), what share of the changed production lines each reviewer saw,
  the findings of every gate, and on the closing milestone the number of non-blocking findings it carries. When
  commits live only in the local branch, a red banner says so.
- **Waiting notes**: every note no role has received yet, with who gets it and when (the next task of its role, once
  its milestone is current, in a Planner turn after the milestone, or never — its milestone left the plan). A note
  can be withdrawn before it is delivered (`POST /api/crew/note/cancel`, behind the same token and Origin checks).
- **Needs you**: one inbox at the top of the Crews tab across all crews — plan approvals, blocked crews, permission
  prompts, push alerts and finished crews — each saying who decides (you, or the advisor while it reads) and linking
  to where you act.
- In the boardroom, a long meeting (more than 150 entries) opens on its decisions; the filter is kept per room. The
  table collapses into a strip of seats and back, and on a phone (640 px wide or less) a single readable column shows
  where the crew is, the latest words and every seat.

### The office

*Office* in the top bar (or `http://127.0.0.1:8787/office`) shows the same crews as a small company in 3D. You are
the boss; **Kovan** is the general manager; every crew is a team at its own desks, with the Planner, Developer,
Reviewer, the Tester and the extra roles it has. DevOps, Finance and Accounting sit at shared desks.

What you see is the crew's real state, refreshed from the live event stream:

| The crew | In the office |
|---|---|
| planning or ideating | the team walks to a meeting room; the Planner writes the milestones on the whiteboard |
| a Developer turn | the Developer types, code scrolls on the screen |
| Tester, check command | the tester's screen runs the tests |
| Reviewer or a gate role | the role walks to the Developer's desk and reads the diff |
| commit, CI, pull request | DevOps runs the pipeline screen |
| a plan, a milestone, an idea choice or a blocker waits for you | the Planner brings the paper to Kovan, Kovan stands at your door with it, and a card with the real buttons appears |
| paused for the 5-hour or weekly limit | the team has coffee in the kitchen |
| the goal used its budget | Finance brings the paper to Kovan; the card offers one more budget |
| outside working hours, or not started yet | empty desks |
| paused by you | everyone at the desk, screens off |
| done | the Planner reports, confetti |

Boardroom lines appear as speech bubbles on the speaker and in the collapsible *Office news*. Click anyone for
their model, task, tokens and turns; type a note there and it reaches that role like a steering note. *Give a job*
starts a new crew (name, goal, folder, template) or gives a finished crew its next goal; the detailed options stay
in the control room. The light follows your clock, from morning sun to the lamps at night.

As you type the goal, the general manager proposes the crew: a template picked from the goal's words (*fix*, *hata*
→ bug fix; *audit*, *denetim* → security audit; *login*, *yetki*, *ödeme* → secure feature; otherwise a feature crew),
the roles it brings and what a typical plan of that template costs. When the Planner's plan waits for your approval,
the decision card prices that plan: *6 milestones ≈ 2.0 five-hour windows, about 18% of the week (from 7 finished
milestones of this crew)*. Prices come from the milestones crews have finished, their share of a five-hour window and
the points they moved the weekly window, as medians; a crew's own milestones decide once it has three, before that
every crew's do. The windows are the account's, so other sessions running at the same time count too: read the price
as a rough upper bound, and the basis tells you how much history it stands on. The control room shows the same line
under the plan, and `/api/crew/suggest?goal=` answers with the proposal.

**Archive** (the button, or the ARCHIVE sign on the floor) is what the company knows, per crew: its current and
earlier goals, the milestones with their commits and five-hour shares, the decisions (yours, the Planner's replans,
the reviewers' verdicts, the advisor's advice, blockers, notes) and the shift reports, newest first, with a search
box. It reads the boardroom kovan already keeps; nothing new is stored.

Names are yours to change: click a name on a card to rename that person, and ⚙ sets your own name, your character's
hair and the cat's name (she is called Mır Mır until you decide otherwise). A character's name and look come from one
choice, so a woman gets a woman's name and a man a man's; type a name kovan knows, such as Fatma or Mehmet, and the
character changes to match. Names stay in the browser. *Tour* plays a short made-up crew
through the same rules when you want to see it without spending usage.

The office uses [three.js](https://threejs.org) (MIT), bundled in `kovan/static/vendor/` and served from kovan
itself: the page loads nothing from the internet.

### Replaying a gate

`python3 -m kovan.replay CASES.jsonl --out RESULTS.jsonl` runs a crew's gate (the security auditor by default) on
prepared changes, for experiments: for each case (`repo` + `base` + `head`, or a `patch` onto `base`) it builds the
task the gate gets in a crew (charter, milestone, the staged and masked diff, optionally your `--scan` command's
output, the block rules) and runs one reviewer turn in a fresh read-only session in a throwaway worktree, then
records the verdict, the findings, whether it would block, and the tokens. `--model`, `--effort`, `--lang` and
`--repeat N` set the configuration; `--dry` only writes the tasks. The repository is never touched. Unlike a crew's
gate role, the replayed reviewer has only Read, Grep and Glob.

### Checking the setup

`kovan --doctor` looks at what kovan and its crews need and exits non-zero when something is wrong. It checks the
`claude` binary, the state folder and its permissions, the holder socket, the PATH, and for every crew that is not
finished: the workspace exists and is a git repository, the crew's branch exists, and every program its commands
start (check, push, request, scan, idle and CI status commands, and `gh`/`glab` when the crew needs them) can be
found. For scripts it also checks the interpreter on the `#!` line. It is read-only: it starts, changes and sends
nothing, and the server does not have to run. Secrets in the commands are masked in the report. When the
background server is running, the doctor also checks the commands against the PATH the server logged at start,
because a server started from a poor environment is the usual reason pushes fail.

Crews run the same command check themselves, without running anything, when they start, once after kovan
starts, whenever they resume from a pause (a new shift, the end of a usage pause, *Resume*) and when you change a
command. They check only the commands they actually run: a CI status command without the CI gate is skipped.
A program that cannot be found gets one *attention* line in the boardroom and one notification per problem. The
crew goes on either way. A helper script can still call a program that is missing; when a push command exits with
127 (the shell's "command not found"), the push error says so.

**One PATH for every launcher.** A terminal, the macOS app, launchd and `env -i` all give kovan a different
environment. At start kovan keeps the PATH it was given, leaves out relative and empty entries, and appends the
folders it lacks from your login shell's PATH and from `/opt/homebrew/bin`, `/opt/homebrew/sbin`,
`/usr/local/bin` and `~/.local/bin`. Only folders that exist are appended. The server logs the resulting PATH and
what it added, and check, push, scan and idle commands and the sessions kovan starts all use that PATH.

### Sandboxed roles

A new crew can run its roles' shell commands in Claude Code's sandbox. The option is off by default, and it can
only be set when the crew is created; crews created before it behave as they always did. Set `"sandbox": true`
in the crew's options (`POST /api/crew/new`), and list in `"egress"` the domains its commands may reach, for
example `["pypi.org", "*.pythonhosted.org"]`. The New crew form does not show the option yet. Every role session
then starts with these Claude Code settings:

- **Writes.** Bash commands can write in the session's working directory, which is the crew's folder, and not in
  the rest of your files.
- **Network.** Hosts that are not in `egress` are refused (`strictAllowlist`); they are not asked about.
- **No way out.** A command cannot leave the sandbox (`allowUnsandboxedCommands: false`). If the sandbox cannot
  start, the role does not start either (`failIfUnavailable`). On Linux the sandbox needs `bwrap` (bubblewrap)
  and `socat`, and the doctor checks for both.
- **Policy.** Every command still goes through the crew's policy (`autoAllowBashIfSandboxed: false`).

The sandbox covers shell commands only. File tools are still bound by the policy: with **Safe** they stay inside
the folder, but with **Trusted** they can write anywhere. Web tools are bound by the crew's *web* setting. The
commands kovan runs itself (check, push, scan, idle, CI status) run outside the sandbox.

## How it works

```mermaid
flowchart LR
    B[Browser UI] -- "HTTP + Server-Sent Events<br>127.0.0.1 only" --> S[kovan server]
    S -- reads --> F["~/.claude/sessions/*.json<br>~/.claude/projects/&lt;dir&gt;/*.jsonl"]
    S -- "Unix socket (0600)" --> H[kovan holder]
    H -- "stdin / stdout<br>stream-json" --> C1[claude]
    H --> C2[claude]
    V[VS Code / terminal sessions] -. write .-> F
```

- **Watching.** Claude Code records live sessions in `~/.claude/sessions/<pid>.json` and every conversation as
  a JSONL transcript. kovan reads only the bytes appended since its last look, turns them into a timeline, and
  pushes changes to the browser within about a second. Tool results are never loaded into memory; kovan only
  remembers where they are in the file and reads one when you expand it.
- **Driving.** Sessions you start or continue in kovan run `claude` in **stream-json mode** — the same mode the
  official IDE integrations and the Agent SDK use — with `--resume` for existing sessions. Prompts go in on
  stdin, streamed events come out on stdout, and questions and permission prompts arrive as control requests
  that kovan turns into cards.
- **Crews.** A small orchestrator loop inside the server drives each crew's role sessions through the same
  stream-json channel: it sends a role its task (with the role's charter on the first turn), waits for the
  turn's result, reads the JSON object the role ends its reply with, and decides the next step. Crews are
  plain JSON files in `~/.local/state/kovan/crews/`, so they survive restarts like the sessions do; each crew's
  boardroom is appended to its own `<id>.board.jsonl` beside it (the views keep the last 800 lines). The phases a
  crew moves through and the rules its state keeps are a table in `crew.py` (`PHASE_MOVES`, `check_invariants`).
- **Holder.** Those `claude` processes belong to a tiny separate process (`kovan.holder`) rather than the web
  server. When the server restarts, it reconnects and the holder replays the current turn — including any
  question that is still waiting for you — so nothing is lost.

## Security

kovan drives an agent that can run commands, so it treats your browser as hostile and your machine as private.
In short: it listens on `127.0.0.1` only, rejects foreign `Host` headers (DNS rebinding) and cross-site reads,
requires an `Origin` check plus a per-start secret token for every state-changing request, renders everything
escaped under a strict Content-Security-Policy (the office page also allows kovan's own bundled script files), masks likely secrets in tool output, keeps message content out
of its log, and starts sessions in "ask before acting" mode. See [SECURITY.md](SECURITY.md) for the full threat
model and how to report a vulnerability.

## Compatibility and caveats

- **Unofficial.** kovan is not made by or affiliated with Anthropic. It relies on Claude Code's stream-json
  interface and also reads local files whose format is not documented (`~/.claude/sessions`, transcripts,
  messages between sessions). A Claude Code update can change those; kovan was developed against Claude Code
  2.1.3xx.
- **Platforms.** macOS and Linux. Windows is not supported (Unix sockets, paths).
- **One writer per session.** kovan refuses to continue a session that is open elsewhere and warns if it gets
  opened elsewhere while kovan drives it.
- **Rewind** restores local files only; it cannot undo changes a session made on other machines.
- Sessions kovan drives use your normal Claude Code settings, hooks, MCP servers and account.
- **Codex roles** rely on `codex exec --json`, which is documented but young; kovan was developed against Codex CLI
  0.175. See [Roles on Codex](#roles-on-codex) for what a Codex role does not get.

## Development

```bash
python -m unittest discover -s tests -v           # synthetic data and fake role sessions; no Claude Code needed
python -m unittest tests.test_crew_sim -v         # days of simulated crews on a fake clock, invariants every tick
python3 -m kovan --demo --no-browser                 # then:
node scripts/take-screenshots.mjs                   # regenerates docs/screenshots (Node 22+, Chrome)
node scripts/make-gif.mjs                           # regenerates docs/boardroom.gif (also needs ffmpeg)
node scripts/make-office-gif.mjs                    # regenerates docs/office.gif: the office tour (also needs ffmpeg)
```

```
kovan/server.py         transcript reader, store, session driver, HTTP API, CLI
kovan/crew.py           crews: role charters, extra roles and templates, the plan → build → check → review loop
kovan/ci.py             pull / merge requests and the CI gate (gh, glab, git push options, a status command)
kovan/notify.py         notifications: Claude push (Remote Control), webhook, Telegram buttons
kovan/swarm.py          client for the swarm engine's API (the boardroom's swarm rooms)
kovan/holder.py         the process that owns claude subprocesses
kovan/demo.py           synthetic sessions for --demo and the tests
kovan/static/index.html the whole UI (no build step, no external assets)
```

The UI is served from disk on every request, so you can edit `index.html` and reload. Issues and pull
requests are welcome — please keep the zero-dependency rule.

**Releasing.** Bump `kovan/__init__.py` and the changelog, tag `vX.Y.Z`, and publish a GitHub release. The
*Publish to PyPI* workflow (`.github/workflows/publish.yml`, run by hand) builds the sdist and wheel, checks them
and uploads them with PyPI trusted publishing — no token in the repository. It needs a one-time setup on PyPI: a
trusted publisher for the project `kovan`, repository `halilibrahimd27/kovan`, workflow `publish.yml`,
environment `pypi`.

## License

[MIT](LICENSE). Claude and Claude Code are trademarks of Anthropic, PBC; kovan is an independent project.
