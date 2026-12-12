# Changelog

## 0.32.1 — 2026-12-12

**Helpers counted from where a resumed session left off**
- 0.32.0 counts the tokens of a role's helpers (subagents, and Claude Code's automatic summaries of a long context)
  as the growth of Claude Code's per-model totals beyond the main thread's own usage. A role session that kovan
  resumes (`--resume`) does not start those totals at zero: Claude Code writes them in a `cost-state` line of the
  transcript when its process ends and counts on from the last one. kovan started from zero, so the first answer
  after a resume showed the session's earlier totals as helpers, and the role's row grew by them (a planner resumed
  for the next milestone gained 5.3M cache reads that were not that turn's). kovan now starts a resumed session from
  the last `cost-state` in its transcript; if Claude Code did not restore it, the totals come in lower and kovan
  counts from zero, as for a new process.
- Measured on the first night with the in-turn reminder to batch reads: after a reminder the Developer made a
  request with several calls within three requests in 12 of 22 cases (5 of 41 at the same points the night before,
  without reminders); the effect lasts a few requests. Requests per tool call fell by about a tenth.

## 0.32.0 — 2026-12-11

**Searches go to the scout**
- **Where the tokens went:** on Developer turns in a large service about half of the resent context went to requests
  that each made a search (291 in one milestone, each resending 120–150k tokens, each leaving its output in the
  context), while the Developer asked its scout 4 times in 8,000 tool calls. Estimated by replaying those turns with
  the searches answered by the scout, they would have resent 17–66% less on the Developer's model. Reads of files
  another role had already read were only 8.5% of what was read, so per-file summaries were left out.
- **`scout_first`** (on for new crews; crews created before keep searching themselves): after four searches since it
  last changed something, ran a command or asked the scout, a coding role's next search is refused by a PreToolUse
  hook (`kovan/scoutguard.py`) with the reason and its context size, and goes to the scout as one question. Reading a
  file is never refused; the scout's own searches go ahead; the hook fails open. The role's charter says why and
  asks for the scout with `run_in_background` false. In the settings: *Searches go to the scout*.
- **An answer given while a subagent still runs is held:** Claude Code runs subagents in the background unless asked
  not to, and a role that ends its turn before the report comes gets it afterwards in a turn of its own — its first
  answer was taken as final before. kovan now follows the session's background tasks, takes the answer once the turn
  really ends (or after 20 minutes without a report) and adds up both parts' usage. This applies to every crew.
- **Subagents' tokens are counted:** what a role's subagents use (the scout it asked, a web fetch) is worked out from
  Claude Code's per-model totals and added to the role, its department's share and the goal's budget; the trace
  keeps it under `usage.helpers`.

## 0.31.1 — 2026-12-11

- **Turning `auto_skills` on for a running crew keeps its picks:** the picks were made but saved only with the crew's
  next change, so a restart in between lost them until the next milestone started. They are now saved with the
  settings change, and kovan picks again for its working crews when it starts.
- **Tests:** the ones that read the skill library use a state folder of their own, so the skills kovan installed for
  your crews do not change their results.

## 0.31.0 — 2026-12-11

**kovan picks the skills**
- **No skill shopping:** a crew's roles get the skills their work needs without you choosing them. kovan reads the
  goal, the milestone at hand and the project's files — manifests and their dependencies (`package.json`,
  `requirements.txt`, `pom.xml`, `go.mod`…), framework files (`manage.py`, `angular.json`, `Chart.yaml`, `*.tf`,
  `.github/workflows/`) and how much of the code each language is — and gives each role up to six skills from a short
  list (`kovan/skill_picks.json`): a few every crew's role uses (test-driven development, systematic debugging and
  verifying before claiming done for the Developer; a five-axis review and a bug hunt for the Reviewer; property-based
  testing for the Tester; footgun analysis for the security role…) and the ones a technology brings (Django, FastAPI,
  Flask, Spring Boot, NestJS, Laravel, Rails, Go, Rust, C#, Kotlin, Swift, modern C++, React, Vue, Angular, Next.js,
  PostgreSQL, Redis, Supabase, Cloudflare Workers, GitHub Actions hardening, Kubernetes, Helm, Terraform, pytest, Jest
  and Vitest, Playwright, Cypress). The goal's own words count too, in English and Turkish ("Spring Boot ile …
  veritabanına yazar").
- **Read before listed:** every one of the 58 market skills on the list was read in full at the catalogue's pinned
  commit. Left out: skills built around asking a person, driving git branches and pull requests, starting waves of
  subagents, an MCP server, a vendor account or a browser; one that adds a vendor's tracking label to product code;
  outdated ones. Where two cover the same technology, the better one is listed.
- **When needed:** kovan picks when a crew is created and again when a milestone starts, so a project that starts
  empty gets its stack's skills once the first milestones bring it, and a polyglot repository's skills follow its main
  language unless the goal or the milestone names another. A role a crew lacks hands its skills to another: with no
  Frontend or Backend the Developer takes theirs, with no security role the Reviewer looks at security.
- **Installed by itself:** picked skills install from their source at the pinned commit (one shallow fetch per
  repository) into kovan's own folder (`~/.local/state/kovan/skills`; your library stays yours and wins on a name
  clash), and only when their scan is clean or informational. All 58 install in about half a minute; a role that
  starts before an install finished lists the skill from its next session.
- **Written for a person at hand:** a role that got skills from kovan is told to skip the steps that assume one —
  asking someone, committing, branching, pushing, opening a pull request, starting other agents, installing tools,
  touching a live environment, editing the agents' instruction files. A picked skill's description is cut to a
  sentence, so six of them cost a few hundred tokens per request.
- **Where you see it:** the general manager's proposal in the office lists the skills each role would get (with the
  folder named, from the project's own files); the crew page shows each role's skills, the ones kovan picked marked,
  and the stack it saw; the skill market marks them *picked by kovan*. Names you write for a role come first. The
  option `auto_skills` (on for new crews; crews created before keep exactly the skills they had) turns it off.
- **Catalogue:** Cloudflare's security audit pointed at a trimmed benchmark copy; it now installs the real skill
  (`bench/` folders are skipped).

## 0.30.0 — 2026-12-11

**The skill market**
- **`/skills`:** 2,265 skills from 31 of the most-starred open-source skill collections — Superpowers, Anthropic,
  gstack, Addy Osmani's agent skills, Cloudflare's security audit, Trail of Bits, Google, Microsoft, OpenAI, Sentry,
  HashiCorp, Hugging Face and more — searchable by words, department (security, testing, review, DevOps, front end,
  back end, docs, planning, development) and source, with each source's stars and licence. **Read** shows a skill's
  SKILL.md before you install it; **Install** puts it in your library; **Give to a role** adds it to a role of a crew
  (the Skills setting) without opening the crew. Linked from the sessions page, the crew settings and the office.
- **Pinned, from the source:** the catalogue (`kovan/skill_catalog.json`, built by `scripts/build-skill-catalog.py`)
  keeps an index only — name, description, path, licence, department — and the commit it was read at. A skill
  installs from its own repository at that commit (a shallow fetch of its folder), so what you read is what you get,
  and the folder records where it came from (`.kovan-source.json`: repository, commit, licence, scan). Left out of the
  catalogue: skills without a licence that lets you use them, link-only lists, and a second copy of a name another
  source already publishes.
- **Scanned before every install** (`kovan/skillscan.py`), from the market, a folder or a git URL: hidden text (Unicode
  tag characters, bidi controls, runs of zero-width characters), instructions aimed at the agent rather than the task
  (drop your instructions, hide this from the user, skip the permission checks), scripts that download and run code or
  decode and run hidden data, credentials read by code that also sends data. A high finding stops the install until
  you force it; the rest are shown as worth a read. It is a heuristic, not a verdict: read a skill before you add it.
- **CLI:** `kovan --skill-search [WORDS]`, `kovan --skill-add <owner/repo/name | name | folder | git URL> [--force]`,
  `kovan --skill-remove NAME`. Published skills with a YAML block description (`description: >`) are read correctly,
  and a name like `Code Review` becomes `code-review`.

## 0.29.1 — 2026-12-10

- **Fewer needless questions in the Safe policy:** a `sed` that only prints, deletes or substitutes on its output
  (`grep -n 'def ' x.py | sed 's/(self)://' | sort`) now runs without asking, alone or in a pipeline; before, only
  `sed -n 10,40p` did. `-i`, `-f`, the `w`, `r` and `e` commands and the `w`/`e` flags still ask (they write files,
  read other files or run programs), and a sed script is no longer mistaken for an absolute path (`sed '/^$/d' x`).
  Seen on real crews: Reviewers waited for the boss on read-only pipelines like this.
- **README:** the office tour as the opening GIF (`scripts/make-office-gif.mjs`), fresh screenshots of every page,
  and new ones of the office, a product crew and the crew settings (CLI, model, skills and budget share per role,
  plugins). `kovan --demo` gains that product crew — departments, a Security auditor on Codex, department shares,
  plugins and an archive — and shows Codex as ready without asking this machine's `codex`.
- The office's usage pill reads *5h 42% · week 61%* in English (it put the percent sign first, the Turkish way).

## 0.29.0 — 2026-12-10

**Environment plugins**
- A plugin packs one tool around the project: commands the roles may run without asking and ones that always ask
  you, skills for the roles that use the tool, charter lines, sandbox domains, first settings for a new crew. Bundled:
  `docker`, `github`, `gitlab`, `jenkins`, `sentry` (with the `docker-compose`, `gitlab-ci`, `jenkinsfile` and
  `sentry-triage` skills). Yours go in `~/.config/kovan/plugins/<name>/plugin.json` and win over a bundled one.
- **New crew option `plugins`.** The New crew dialog checks the plugins kovan finds in the folder (a Dockerfile, a
  `.gitlab-ci.yml`, a Jenkinsfile, a Sentry SDK in the dependencies, a GitHub or GitLab remote); a plugin's deny
  beats any allow, and is a deny rule for Trusted crews. Read from the plugin on every turn.
- `kovan --plugins`, `GET /api/plugins?dir=`; the doctor checks a crew's plugins and their programs. Plugin skills
  join the skill library (`plugin:<name>`). Crews without plugins send the same prompts.

## 0.28.0 — 2026-12-10

**The company archive (second brain v1)**
- **New crew option `brain`** (on for new crews): kovan keeps an archive per project folder — goals and how they
  closed, decisions (each finished milestone: the Reviewer's summary and the commit), lessons (why work was sent back
  before it passed, what did not pass). Written by kovan from what already happened: no tokens.
- The Planner gets the newest lessons with the first plan of a goal; every role's charter names the archive in one
  line and the role reads it when it needs the history. One folder per project (`~/.local/state/kovan/brain/<key>/`,
  0700/0600); Claude Code roles get read access to their own project's folder only.
- `kovan --archive [FOLDER]` prints a project's archive; the crew page shows its counts and path; a toggle in the
  settings. Crews created before keep their prompts and write nothing.
- With fresh sessions, a new goal now starts the working roles in new sessions too: before, the last milestone's
  sessions carried the old goal's transcript (and a charter from before the archive changed) into the new goal.
  Verified on a real crew: the Developer of the next goal reads the archive.

## 0.27.0 — 2026-12-10

**Department budgets and closing accounts**
- **Department shares** (new crew option `shares`, role → percent; works with a goal budget): kovan splits the
  weekly-limit points the goal has used between the departments by their weighted tokens. Before a role's next turn,
  a department over its share pauses the crew (*department budget reached*) and asks you — raise its share or the
  budget, or resume to give it another share. The crew page (*Share %* column, budget line), the control room's inbox
  and the office's boss's desk show each department's points against its share. Codex roles are left out.
- **Closing accounts**: when a goal is done, Finance writes one line on the board — milestones, role turns, the points
  of the weekly limit, each department's part (≈ points), who went over its share, the largest share of the resent
  context, what Codex roles produced. Kept in the crew as `accounts`. A new goal counts the departments from zero.
- Build roles but the Documenter (e.g. the DevOps engineer) now sit out a documentation-only milestone too, with
  *Only when needed*. Verified on a real product crew: backend → frontend → README, the Tester and the DevOps engineer
  sat out the README milestone, the Tester read its `test-design` skill.
- Crews created before keep their prompts; without a budget and shares nothing pauses.

## 0.26.0 — 2026-12-10

**New departments**
- **Frontend and backend developers** (new ready-made roles of a new kind, *developer*): the Planner names each
  milestone's owner (`owner`), and that developer builds it with the Developer's charter plus its specialty; a
  milestone without a known owner goes to the Developer, a failed attempt back to its owner. Your own roles can be
  developers too (e.g. a Mobile developer).
- **DevOps engineer** (works after the developers): keeps the Dockerfile, compose files, CI configuration, deploy
  scripts and the example environment file in step with each milestone and verifies them when the tools are there;
  it never deploys or touches real environments.
- **Product crew** template: frontend and backend developers, a Tester and a DevOps engineer. The general manager
  proposes it for goals like a web app, a full-stack product, a dashboard or something to deploy.
- The office seats the developers at the Developer's desk; boardroom lines name who builds a milestone
  (*Milestone 1/3: Orders API — Backend developer*). Crews without developers plan with the same prompt as before.

## 0.25.0 — 2026-12-10

**Skills**
- A skill library: kovan ships `security-review`, `test-design` and `docs-writing`; yours live in
  `~/.config/kovan/skills/` (`kovan --skills`, `kovan --skill-add <folder|git URL>`; links are not copied, nothing is
  run). Skills use the `SKILL.md` format of Claude Code and the community collections.
- **New crew option `skills`** (role → skill names): a new crew gives the Tester, the Security auditor and the
  Documenter the bundled skill for their job; every role has a Skills field in the settings.
- A role's charter lists its skills with description and path, and the role reads one when its task needs it — a line
  per skill instead of Claude Code's whole skill listing (measured: +7k tokens per request with the Skill tool). Claude
  Code roles get the skill folders through `--add-dir`; Codex roles read them the same way.
- The doctor counts the library. Crews created before have no skills and send the same prompts.

## 0.24.0 — 2026-12-10

**Only when needed, and models by the size of the work**
- **New crew option `when_needed`** (on for new crews; off for crews created before): when a milestone changes
  documentation only, the Tester and the gates sit it out (boardroom line, milestone log, a mark on the crew page).
  Agent instruction files (`CLAUDE.md`, `AGENTS.md`, `SKILL.md`), tool folders and `.txt` files never count as
  documentation.
- **New crew option `routing`** (same rule): the Planner sizes every milestone (small / normal / large); roles
  without a model of their own run small milestones on `sonnet` and large ones on `opus`. Models you set and the
  Planner are never routed; a small milestone that fails an attempt goes on at the default model.
- Crews created before keep byte for byte the same prompts, the Planner's too.

## 0.23.0 — 2026-12-10

**Roles on Codex**
- A role's model setting now names its CLI too: Claude Code (`opus`, `claude:opus`) or OpenAI's Codex
  (`codex:gpt-6.2-astra`, `codex:` for Codex's default). The crew settings have a CLI column next to Model and
  Effort; the Codex model list comes from Codex's own catalog (`codex debug models`).
- A Codex role runs `codex exec --json` per turn and resumes its thread on the next one (also after a kovan
  restart). It gets the same charter, tasks, hand-off and JSON contract; its tokens, requests and resent context are
  counted like a Claude Code role's. kovan's effort maps to Codex's reasoning effort (a model without *max* gets the
  nearest level below).
- Codex's sandbox stands in for permission prompts: read-only for roles that do not write code, `workspace-write`
  for writers and the Tester, one step wider with the Trusted policy. kovan's deny rules and hooks do not reach
  Codex; see the README for the caveats.
- A role moved to the other CLI starts a new session after its current turn. A logged-out or missing Codex stops
  the crew with the fix (`codex login`); the settings page and `kovan --doctor` show Codex's state.
- New `GET /api/providers`: the CLIs, their versions, the Codex login state and model catalog.
- Crews whose roles all stay on Claude Code send byte for byte the same prompts as before.

## 0.22.0 — 2026-12-10

**Lean tools**
- **New crew option `lean_tools`** (on for new crews; crews created before keep the full tool set until you switch
  it on, from their next session). Each role session starts with only the tools its job needs and none of your MCP
  servers (`--tools`, `--strict-mcp-config`). Measured on Opus: 41k tokens before the task text with Claude Code's
  full set and the account's MCP servers, 15k with the Developer's own tools, about 26k fewer on every request.
  Roles also lose tools they never needed and should not have: cross-session messages, schedules, workflows,
  artifacts, your connectors.
- The scout's own sessions skip the MCP servers too when the option is on.

## 0.21.0 — 2026-12-10

**Where the tokens go**
- Every request a role makes resends its whole context. kovan now adds up that resent context per kind of request:
  searches, printing files, edits, commands, subagents, the web, batched requests (token counts from the stream; no
  transcript, no prompt change). It goes to the trace (`trips.context`, `trips.spend`), the role's and the milestone's
  usage (`resent`, `spend`), the finance line after each milestone (the largest share), a bar per role on the crew
  page and the three largest kinds on the Finance desk in the office.

## 0.20.0 — 2026-12-10

**Structured hand-off**
- **New crew option `handoff`** (on for new crews; crews created before keep free prose until you switch it on, so a
  running crew's prompts stay byte for byte the same). The Developer hands over evidence per acceptance criterion
  (by number), the commands it ran with exit codes, what it did not verify and where to look first; the Tester hands
  over the tests it added, what it ran and what it did not. The Tester and the Reviewer get each criterion with its
  evidence or *NO EVIDENCE GIVEN* and are asked to check the pointers instead of re-exploring; gates, build roles
  and the Planner read the same note.
- The boardroom shows the hand-off in one short block (*Evidence: 2/3 criteria*, the commands, what was not
  verified); the crew page shows the evidence under each acceptance criterion.
- Before, the Reviewer never saw the Tester's report; with the hand-off it does.

## 0.19.0 — 2026-12-10

**Office: the archive opens**
- The *Archive* button (and the ARCHIVE sign on the floor) opens what the company knows, per crew: current and
  earlier goals, the milestones with commits and five-hour shares, the decisions (yours, replans, verdicts, advice,
  blockers, notes) and the shift reports, newest first, with a search box. It reads the boardroom kovan already
  keeps; nothing new is stored.

## 0.18.0 — 2026-12-10

**Finance keeps a budget per goal**
- **New crew option `budget`** (weekly-limit points; off by default). Every turn adds what the 7-day window moved
  between sending its task and its end (all of the new window when it reset in between). Before the next turn, a goal
  that has used its budget pauses and waits for you: raise the budget and resume, or resume for one more budget's worth.
  A new goal starts from zero. The pause keeps the state rules (no kind, no resume time, reason `budget reached`).
- **It reaches you everywhere:** a decision card on the boss's desk (Finance carries the paper to Kovan in the office),
  an inbox item in the control room, and a phone/webhook message with *Resume* and *Stop*. The shift report says
  "paused at its budget".
- **Set it where you give the job:** *Give a job* in the office and the crew options in the control room. The plan
  approval shows the budget next to the plan's estimated cost; the Finance desk and the project summary show what the
  goal has used of it. Crew summaries carry `budget` (`limit`, `spent`, `goal`, `reached`).

## 0.17.0 — 2026-12-10

**The general manager proposes the crew and prices the plan**
- **Give a job → a proposal.** As you type the goal in the office, Kovan proposes a crew template from the goal's words
  (bug fix, security audit, secure feature, or a feature crew), names the roles it brings and prices a typical plan of
  that template. The proposal picks the template in the dialog until you choose one yourself.
- **The plan comes with a price.** The plan approval card in the office and the plan in the control room show what the
  remaining milestones are likely to cost, e.g. *6 milestones ≈ 2.0 five-hour windows, about 18% of the week (from 7
  finished milestones of this crew)*. Prices are medians of finished milestones (their `five_used` share of a
  five-hour window and the weekly points they moved); a crew's own history decides once it has three milestones.
  Crew summaries carry it as `estimate`; `/api/crew/suggest?goal=&lang=` returns the proposal.
- The demo's finished milestones carry five-hour shares, so the demo shows prices.

## 0.16.0 — 2026-12-10

**Token economy: a batching reminder inside the turn**
- **New crew option `batch_nudge`** (off by default; control room → lean settings). A PostToolUse hook
  (`kovan/tripguard.py`) reads the tail of the role's transcript after every read. When the four requests before it
  each made one read-only call, the role is told so inside its turn, with the size of the context every request
  resends, and asked to request the rest together. The next reminder waits twenty requests; the reminder itself sits
  in the transcript, so the hook keeps no state. It ignores subagent lines and the request still being written, and
  prints nothing on any error.
- Checked with Claude Code: in a chain of single reads the reminder arrived after the fifth read, and the model sent
  its next reads in one message. Replayed over a real Developer session (324 requests, 233 of them a single read, 70%
  of those in runs of five or more) it would have fired 12 times, about 70 tokens each; the hook takes about 25 ms.
- Off by default so the night that measures the 0.15.0 charter line stays clean; the crew's `trips` before and after
  show whether the reminder pays.

## 0.15.1 — 2026-12-10

**Office: names match the people**
- A character's name and look now come from one choice. Women get women's names and hair (long, bun, ponytail, bob,
  with lips and lashes that read from the office camera), men get men's names and hair (short, curly, very short,
  bearded). Before, names were drawn without looking at the character.
- A name you type decides the look when kovan knows it (any case, Turkish and English first names); other names keep
  the character as it is.
- ⚙ has a new setting for your own character's hair; kovan does not guess it from your name.
- Employee names start over once. The old version kept the names it drew together with the names you typed, so both
  are reset; your own name and the cat's stay.

## 0.15.0 — 2026-12-10

**Token economy: round trips**
- **kovan counts the requests of every role turn.** Each tool call is one more request that sends the role's whole
  context again; over 14 Developer turns of a real crew the Developer made about 200 requests per turn, 69% of them only reads and
  94% with a single tool call, at a median context of 110k tokens. Sessions now count the requests that carried tool
  calls (grouped by message id from the stream, no transcript needed), how many only read and how many made several
  calls at once. The numbers go to the trace (`trips`), to each role's and milestone's usage, and to the finance line
  after a milestone.
- **The Finance and Accounting desks in the office show it**: each crew's largest spender with its weighted share,
  requests per turn, the read share and the parallel share, and a note when reads go one at a time.
- **The economy note asks every role to batch independent reads** into one step: parallel tool calls in one message,
  or one shell command with several parts. A small pilot (four read-only runs) showed no change, because the model
  already batched there; the real crews' numbers will show whether it changes the one-at-a-time pattern.
- The trace's per-model `meta` is the session's running total, not the turn's; the README says so.

## 0.14.0 — 2026-12-10

**The office**
- **`/office`: the crews as a 3D office.** You are the boss, Kovan is the general manager, and every crew is a team
  at its own desks. The scene follows each crew's real state: the planning meeting at the whiteboard of a meeting
  room, the Developer typing, reviewers and gate roles walking to the Developer's desk, DevOps on the pipeline
  during commit and CI, the paper walking from the Planner to Kovan to your door when a decision waits, coffee in
  the kitchen at a usage-limit pause, empty desks outside working hours, confetti when a goal is done.
- Decisions work from the office: approve or send back a plan, continue after a milestone, pick an idea, answer a
  blocked crew, resume. *Give a job* starts a crew or gives a finished one its next goal. A note typed on a
  person's card reaches that role.
- Boardroom lines become speech bubbles and *Office news*. Cards show each role's model, task, tokens and turns.
- The office grows with the number of crews (two teams per column), has a boss's office, an archive, a small and a
  large meeting room, shared DevOps, Finance and Accounting desks, a lounge and a kitchen, and its light follows
  your clock.
- Every name can be changed: yours, each employee's, and the cat's (Mır Mır). Names are kept in the browser.
- *Tour* plays a made-up crew through the same rules, without spending usage.
- three.js r170 (MIT) is bundled under `kovan/static/vendor/` and served by kovan. The office page gets its own
  Content-Security-Policy that adds `'self'` for scripts; only the bundled files are served, with a JavaScript
  content type. The control room keeps its policy.

**Engineering**
- Crew summaries carry `turn`: the role and step of the running turn.

## 0.13.0 — 2026-12-10

**Engineering**
- **Crew state rules, checked by simulation.** The crew's phases, steps and pause kinds now follow a written table
  with an invariant checker (`check_invariants`). Simulated crews run for days on a fake clock: night shifts,
  usage walls, a weekly pause, restarts, notes left while paused, failed pushes, and 200 seeded random runs. Every
  test drive checks the invariants on every tick. The simulations found ten bugs, all now fixed:
  - a pause or stop during a background step (commit, CI, advance) was undone when the step finished;
  - a role could be sent a task while the crew was paused;
  - a Planner note left during the last milestone was never delivered (it now gets a Planner turn);
  - a stopped crew kept its pause;
  - an advisor reading of a plan or a blocker was lost on restart;
  - a waiting crew lost its reason after pause and resume;
  - retry after a Planner escalation redid the finished milestone, and skip marked it skipped;
  - actions (next goal, rename, retry feedback, more ideas) were lost on an immediate restart;
  - a deleted crew came back with a later save.
- **The boardroom gets its own file.** Each crew's boardroom is an append-only `<id>.board.jsonl` next to its
  state. Crew files are written atomically with mode 0600, and existing crews move over on their first save.
- **`kovan --doctor`.** A read-only check of the claude binary, the state folder, the holder socket, the PATH and
  every crew's workspace, branch and command programs, including the PATH the running server uses. It exits
  non-zero on problems.
- **Crews check their commands.** At start, after a restart, at every resume and on the next goal, kovan looks up
  (never runs) the programs a crew's commands start. A missing one gets one attention line and one notification.
- **One PATH for every launcher.** A terminal, the macOS app, launchd and `env -i` all end up with the same PATH:
  relative entries are dropped, and the login shell's entries and the usual tool folders are added. kovan logs it.
  A push command that exits 127 says a program was not found.
- **The goal's push carries waiting commits.** A successful push when a goal finishes now clears the count of
  unpushed milestones, so no retry follows it.
- **crew.py split.** The Turkish board text is now in `crew_text.py`, the role prompts in `prompts.py`, and the
  auto-allow permission policy in `policy.py`. crew re-exports every name.

**Research**
- **Prompt versions in the trace.** `prompts.PROMPT_VERSION` is a digest of every charter, contract, role job and
  template. Each role turn in the crew trace and each replay record carries it, with the digest of the exact task
  text (`prompt_sha`).

**Security**
- **Optional role sandbox.** New crews can run their roles' shell commands in Claude Code's sandbox (`sandbox`,
  `egress` domains; off by default). It is offered in the New crew form.
- **Crew threat model.** SECURITY.md gains a crew threat model.

**Design**
- **Time strip.** The crew page shows the next 24 hours: working hours, the 5-hour and weekly windows with their
  resets, and why and until when the crew pauses.
- **Milestone badges.** Each milestone card shows whether its commit was pushed (red when not), how much each
  reviewer saw, and the carried findings.
- **Waiting notes.** Notes still waiting are listed with when each goes out, and can be withdrawn.
- **"Needs you" inbox.** The Crews tab gains one inbox across crews that says who decides.
- **Boardroom.** Long meetings open on their decisions. The table can collapse into a strip, and phones get a
  single-column view.

## 0.12.2 — 2026-12-07

- **Unpushed commits are pushed again.** A failed push leaves the commit in the local branch and the crew goes on,
  but the next try used to come only with the next milestone, hours later. kovan now retries when the crew pauses
  and when a shift starts, and says on the board when the waiting commits reach the server.
- **Two failed pushes in a row ask for you.** After the second milestone in a row that could not be pushed, kovan
  puts a line that needs you on the board and sends one notification. (A crew's commits had stayed on one computer
  for 22 hours while every milestone note said "push failed".)

## 0.12.1 — 2026-12-06

- **The closing milestone carries the non-blocking findings.** Findings the extra roles let through were kept only
  in commit messages, where no later milestone planned them. The last milestone of a goal now gets every one of
  them in its Developer and Reviewer tasks and records each where the project keeps its open items (or a short
  `FOLLOW-UPS.md`), with where it will be handled.
- **A note for the Planner is no longer lost on clean milestones.** A clean milestone skips the Planner's replan,
  so a note left for the Planner waited forever. Such a note now gives the Planner a replan turn.
- **The advisor's brief outlives its first goal.** After the first goal the advisor is told that the brief may name
  an earlier goal's milestones and to apply its intent to the current goal (an advisor had found the first goal's
  criteria in its brief while reviewing the second goal's plan).

## 0.12.0 — 2026-12-05

- **The advisor starts the next goal** (`auto_next`, with *the advisor approves*). When a goal is done, the advisor
  reads the project's own roadmap and picks the next goal and its branch (stacked on the last one); the crew goes on
  in its working hours. It leaves the goal to you when the roadmap is finished or the next step needs the owner (a
  decision, credentials, a merge or release). Asked once per finished goal.
- **Request command** (`request_command`, with a push command): kovan opens the merge/pull request itself — once,
  when the goal is done, never per milestone. `{branch}` `{base}` `{title}` are filled in (the title is the crew's
  name and the goal's first line) and the request body comes on standard input; the command prints the address.
  Merging stays with you.

## 0.11.1 — 2026-12-05

- **Acceptance criteria are no longer cut at 400 characters** (now 2,000, up to 16 per milestone). A crew's long
  criteria had been ending mid-sentence and the Developer guessed the rest.
- **Notes left during a pause reach the role when it resumes** (with the "continue" message), not one task later.
- **A replan keeps the notes** of the milestones it replaced: they wait for the last new milestone, and the
  boardroom says so.
- Every task says that the day of the week or the time of day is never a reason to stop or postpone work (roles had
  read a project's "no work at weekends" rule, meant for the product, as a rule for the crew).

## 0.11.0 — 2026-12-04

- **Review coverage.** After every Reviewer and gate turn the boardroom says how much of the change the role
  actually saw — the files its task showed in full plus those it opened or printed itself, as a share of the changed
  production and test lines (e.g. *Security auditor saw 92% of the changed production lines (41 of 45 files), 10% of
  the test lines*). Kept on the milestone and in the trace (`coverage` events). Sessions now keep the tool calls of
  the current turn for this.

## 0.10.1 — 2026-12-04

- Gate replay: `--scan-cache DIR` keeps each (command, tree) scan, so other configurations reuse it.

- **A cut diff says what it leaves out.** The Reviewer and the gates read a long staged diff as its head and tail
  (30k + 6k characters). On a large milestone that was a small part of the change — in one measured crew, 5–25% of
  the changed lines — and nothing told the role. Now, when the diff is cut, the task lists every changed file not
  shown in full (with its line counts, the partly shown one and the tests marked) and asks the role to read the
  staged diff of each non-test file itself and name any it did not read.
- Gate replay builds the same note, and its worktree checkout may take longer (large repositories).

## 0.10.0 — 2026-12-04

- **Gate replay** (`python3 -m kovan.replay`): runs a crew gate on prepared changes for experiments — the same
  task a crew builds (charter, staged and masked diff, optional scan output, block rules), one reviewer turn in a
  fresh read-only session in a throwaway worktree; records verdict, findings, blocking and tokens per case and
  repetition. `--dry` writes the tasks without calling Claude.

## 0.9.0 — 2026-12-04

- **Crew trace.** Every crew appends what it does to `~/.local/state/kovan/traces/<crew>.jsonl`, one JSON object
  per line in a stable, versioned shape: state changes, each role turn with its model, effort, tokens and the
  decision it returned, the security scans, the advisor's answers, commits and finished milestones, usage readings,
  your actions and every boardroom line. The boardroom keeps the last few hundred lines; the trace keeps everything,
  for studying a crew afterwards. A mistake in a trace hook is logged and never stops a crew. Per-crew setting
  `trace` (on by default).
- Each finished turn also keeps its per-model token counts (`modelUsage`, which includes subagents such as the scout).

## 0.8.1 — 2026-12-04

- **Role sessions refuse messages from other Claude sessions** (`crossSessionInbound: refuse`, also for the scout
  and the advisor). A broadcast can no longer wake a role outside the working hours or steer it.
- **A long usage pause rests the crew.** When a usage limit pauses the crew for more than an hour, the idle command
  runs as at the end of the working hours (containers no longer stay up for days).
- **The uncommitted work is kept** when the crew rests, pauses for long or is blocked: a local commit under
  `refs/kovan/wip/<crew>/`, made with a temporary index, so the working tree, the index and the branches are
  untouched. The newest five stay.
- **Notes for a later milestone.** A note (`/api/crew/note` with `milestone`: its id or number) waits until that
  milestone is being worked on.

## 0.8.0 — 2026-12-04

- **With the advisor approving, it answers the crew's blockers too.** When a role reports it is stuck, or a
  milestone fails all its attempts, the advisor reads the blocker before you are asked: it lets the crew try again
  with a note for the Developer, or leaves the blocker to you (credentials, a merge into main, spending, a decision
  the project keeps for its owner). Twice per milestone at most, then blockers come to you directly. Nothing goes to
  your notifications while the advisor reads.
- **Roles ignore messages from other Claude sessions.** Every task now says that the crew's work comes only from
  kovan: a message another session sends (for example a "the computer slept" notice) is not an instruction, and a
  role must not stop or block because of one.

## 0.7.3 — 2026-12-03

- **A shift the usage limit took is reported too.** When the crew pauses at a usage limit during a shift, often right
  at its start, the shift report says so: nothing finished, paused at the limit, when it resumes and the reading
  that paused it. Before, such a shift sent nothing and the silence read as a night of work. The later shifts of the
  same pause stay quiet.

## 0.7.2 — 2026-12-01

- **The shift report's usage is the crew's own last reading in that shift**, kept with the crew, so a restart or
  another session's reading no longer changes it. A shift without a reading has no usage line.

## 0.7.1 — 2026-12-01

- **The shift report counts milestones finished before 0.7.0 too** (from their "is done" line in the boardroom), and
  shows the usage as last read, with the time of the reading: at the end of a night shift the 5-hour window has
  often reset already, and the reading before the reset is what the crew used.

## 0.7.0 — 2026-12-01

- **Security scans before the security gate, at no token cost.** A crew can have a *scan command*. kovan runs it
  itself in the crew's folder right before the Security auditor reads a milestone, once per reviewed tree. Its report
  goes into the auditor's task after the diff, and its first line goes to the boardroom. The auditor confirms or
  dismisses each finding in the code; a real secret or a known malicious package counts as critical. Scanners catch
  the mechanical problems (secrets, known-vulnerable or malicious packages, insecure patterns) and the auditor spends
  its reading on logic and authorisation. The command is yours: for example a script that runs your CI's scanners
  with the same images and rules.
- **A report when each shift ends.** With working hours, kovan writes a short report when a shift ends: what was
  finished (titles, commits, whether they were pushed and to which branch), where the crew is now (working, resting
  until when, paused at the usage limit, or blocked and waiting for you), the 5-hour and weekly usage, and a link to
  the branch on GitLab or GitHub. It goes to the boardroom and to your notification channels (Claude, webhook,
  Telegram), once per shift, and only if the crew did something in it. It can be switched off in the settings.

## 0.6.3 — 2026-11-30

- **Working hours end on time.** At the end of the working hours a running turn stops. At the next start the same
  session continues where it stopped. A night shift such as 02:00–08:00 never runs into your day.
- **A limit that resets within the working hours resumes the crew right then.** For example, a full 5-hour window
  that resets at 03:00 restarts a 02:00–08:00 crew at 03:00, so the night is not lost. A reset after the end waits
  for the next start, and the boardroom says when that is.

## 0.6.2 — 2026-11-30

- **Pause stops the running turn.** Before, a pause only kept new turns from starting, so a long Developer turn went
  on using the usage window. Now it is interrupted, and on resume the same session continues where it stopped (a turn
  that had already finished is used as it is).
- **No "page is out of date" after kovan restarts.** The page fetches the new token from its own origin and sends
  again, instead of refusing to send until you reload.

## 0.6.1 — 2026-11-30

- **Denied commands now apply with the Trusted policy.** With Trusted, Claude Code never asks, so kovan never saw a
  command and a crew's deny list had no effect. Each denied pattern now also goes to every role session as a Claude
  Code deny rule (`docker compose ** config **` → `Bash(docker compose * config *)` and its variants). Claude Code
  refuses those commands in every permission mode. A rule is never narrower than its pattern.

## 0.6.0 — 2026-11-30

Lean roles. On a real crew one milestone took about half of a 5-hour window, and about 80% of that was the
Developer. Its context grew to 300–500k tokens because every file read and every thinking block stayed in it, and
every call re-read all of it. Replayed on that crew's transcripts, the context ceiling alone saves about 28% of the
Developer's usage, and the ceiling plus a brief about 45%. Model and effort stay as you set them.

- **The scout.** Before each milestone a read-only session on a cheaper model (`sonnet` by default) reads the project
  and writes the Developer's brief: binding decisions quoted with file:line, the code to change, commands and
  pitfalls. The brief goes into the Developer's task and into the boardroom. The Developer also gets the scout as a
  subagent for broad searches. If the scout fails, the milestone goes on without a brief.
- **A context ceiling for every role** (200k by default; 150k–500k or Claude Code's default). Claude Code summarises
  a session at that size instead of re-reading half a million tokens on every call.
- **5-minute cache writes and short command output** for role sessions (`promptCacheTtl: 5m`,
  `bashOutputMaxChars: 12000`). The 1-hour cache writes Claude Code uses on a subscription cost more, and roles do
  not sit idle within a turn.
- **Read guard.** A Read of a whole document over 30 KB is answered with the document's outline (headings with line
  numbers), so the role reads the part it needs. Source files are never refused. The hook fails open.
- **The usage pause works within a turn.** At the 5-hour or weekly limit the running turn is interrupted and the crew
  pauses; after the reset the same session continues where it stopped. A turn that ends with "you've hit your
  limit" no longer blocks the crew as "did not return the JSON" (before, it asked again and then stopped).
- Finance reports each milestone's share of the 5-hour window, and the milestone list shows it.

## 0.5.4 — 2026-11-27

- **The advisor can approve the plan.** With *Who approves the plan: the advisor*, you only watch. The advisor ends
  its review with a verdict. On *changes* the Planner revises the plan with the advisor's list, three rounds at most.
  On *approve* the crew starts by itself. Without a clear verdict, or after the last round, the plan waits for you.
  This works for a crew's first goal and for its next one, and it can be switched on for a crew that already runs.
- No phone notification about the plan while the advisor is still reading it.

## 0.5.3 — 2026-11-27

The safe policy asks far less often. Replayed on the 100 commands a real crew ran, it asked about 17 instead of 64.

- **Quoted text is text.** `git grep -E "a|b"` or `curl -d '{"a":"b&c"}'` no longer count as pipes or background
  jobs. `$( )` and backticks still do inside double quotes. Dangerous words count even inside quotes: a quoted
  `sh -c 'rm -rf /'` is still rm.
- **Read-only tools and pipelines.** `git grep`, `rg`, `find`, `sed -n …p`, `sort`, `uniq`, `jq`, `cut`, `diff` and
  others run without asking, also chained with pipes (`git grep -n x | sort | uniq -c`). Flags that make them write,
  run programs or read files a crew must not see are refused: recursive grep over a folder, `sed -i`, `sort -o`,
  `find -exec/-delete`, `rg --pre/--hidden/-uu`, `git grep --no-index/-O`. A pipe into `sh`, `xargs` or `tee` still
  asks.
- `2>/dev/null`, `2>&1` and `$?` anywhere in a line are harmless. Patterns and sed scripts that start with `/` are no
  longer taken for absolute paths. `mv`, `cp`, `rmdir`, `git mv` and `git check-ignore` inside the workspace need no
  prompt.
- `.env.example`, `.env.sample`, `.env.template` and `.env.dist` are templates, not secrets. Roles may read them, and
  commits no longer leave them out.
- `docker compose --env-file .env …` may run; `config`, which prints the secrets, stays denied.

## 0.5.2 — 2026-11-27

Crews use much less of your limits.

- **No replan after a clean milestone.** When a milestone passes at the first attempt, the crew goes straight on to
  the next one. The Planner's turn re-reads its whole, ever-growing session and was often the most expensive turn
  of a milestone; it now comes only after a milestone that needed another attempt. *The Planner reviews every
  milestone* brings the old behaviour back.
- **Every role works economically.** Each charter tells the role that what it reads stays in its context and is paid
  for again on every step. Roles search with Grep or Glob, read only the relevant part of large files, never re-read a
  file and open only the documents the task needs.
- **A new boardroom.** Seats are page elements, so names and states stay readable at any table size. Every label
  hangs below its seat. The middle of the table shows where the crew is: milestone, steps with the current one
  lit, and the latest words. The small table is one row of seats above the conversation. The conversation can show
  everything, only the roles' conversation or only decisions. Long messages fold, and a role's consecutive messages
  are grouped.
- **Share column** in the crew's usage table: the approximate share of your limits each role used. Output weighs
  most, cache reads least.

## 0.5.1 — 2026-11-27

- **Fix: a crew paused and resumed every second** when the last usage reading came from a window that had already
  reset (for example yesterday's "5-hour window at 93%"). The pause flooded the boardroom and pushed out its
  history. kovan now ignores the numbers of a window whose reset time has passed (in the crews and in the page). A
  usage pause lasts at least a minute; without a reset time it looks again in ten minutes. The finance officer
  does not repeat the same line within 15 minutes.
- **A finished crew takes its next goal.** A project that runs in stages keeps the same crew, roles and boardroom.
  The crew gets a new plan and, with git, a new branch made from the current one. The Planner is told what was
  already done. Crews can be renamed.
- After kovan restarts, an open page says to reload when its token is stale.

## 0.5.0 — 2026-11-25

Crews can now work on a real project for days without growing their context.

- **Models and effort per role**: for example Opus at high effort for the Planner and the Security auditor, Sonnet
  for the Tester. They can be changed while a crew runs; a change applies to the role's next session.
- **Fresh sessions every milestone** (on by default): the Developer, Tester, Reviewer and extra roles start each
  milestone with an empty context, and their task says what is already done. Earlier sessions stay listed with
  the crew.
- **Usage per role and milestone**: turns, output tokens, cache reads, context size and time, and how the weekly
  usage window moved. Crews also pause at the weekly window (95% by default), not only the 5-hour one.
- **Working hours and a start time**: a crew starts no new turn outside the days and hours you set, and goes on at
  the next start. A crew with a start time makes its branch when it starts. An **idle command** (e.g. `make down`)
  runs when it rests for the day or finishes.
- **Allowed and denied command patterns** per crew. `**` stands for any arguments, and URLs must be written in the
  pattern. The Developer is told which commands run without asking. Optional web access for every role.
- **Your own branch, push command and commit trailer.** At the end the crew gives you a link that opens the merge or
  pull request with the branches filled in. Commit subjects are kept to 72 characters.
- **Advisor**: before you approve the plan, an advisor reviews it once, read-only. The advisor is either a fresh session
  that reads the project (with your brief and up to five files in its task) or one of your sessions in a fork, whose
  own transcript is left untouched.
- **Settings → Edit** on the crew page changes these while the crew runs.
- Every role session starts with Claude Code deny rules for `.env`, keys and similar files. Commands that name such
  files are never auto-allowed.
- The boardroom table is larger: it can be switched between large, full and small. Seats show each role's model,
  effort and output tokens, and older exchanges fade.
- The Messages graph was redrawn: the busiest session sits in the middle, arrows are small, two-way lines run side
  by side and counts sit in labels.

## 0.4.0 — 2026-11-22

kovan can now notify you through Claude itself.

- **Notifications through Claude**: `"notify": {"claude": true}` sends a push from the Claude app on your phone,
  the same kind Claude Code sends itself, when a crew needs you or is done. You don't need a bot, a token or a
  webhook. kovan keeps one small Claude Code session connected with Remote Control. It shows up as **kovan** in
  the Claude app with every message and its details, and its only tool is PushNotification.
- The relay session starts with the first notification and rests after 20 quiet minutes. When it comes back it
  rejoins the same Claude conversation, also after kovan restarts. It uses a small model by default (`haiku`;
  `"model"` changes it), about 2,000 mostly cached tokens per notification.
- The crews page shows each channel's state. When a push did not go out it says why, for example that "Push when
  Claude decides" is off in `/config` or that Remote Control is not connected. `kovan --notify-test` covers the
  new channel too.

## 0.3.0 — 2026-11-21

Crews get extra roles, templates, a real CI gate and pull requests; kovan can reach you on your phone.

- **Extra crew roles**: up to four per crew, ready-made (Security auditor, Documenter, Performance reviewer) or
  your own — a name, its job, and whether it works after the Developer (may edit files) or reads the staged
  diff before the commit (blocks on the severities you choose). Your roles can be remembered for later crews.
- The **Security auditor** reviews every milestone's staged diff for injection, leaked secrets, authorisation and
  session flaws, risky dependencies and unsafe defaults; critical or high findings block the commit and go back to
  the Developer, lower ones are recorded in the commit message.
- **Crew templates**: Feature, Secure feature, Bug-fix and Security audit crews.
- Only reviewed work is committed: if the workspace changes after the Reviewer read the diff, kovan runs the check
  and the review again.
- The boardroom seats extra roles; milestones show each gate's findings; the New crew dialog has templates and a
  role editor (English and Turkish).
- README: a boardroom GIF (`scripts/make-gif.mjs`) and fresh screenshots; the package is ready for PyPI (absolute
  image links, metadata, a trusted-publishing workflow).
- **Pull requests and the CI gate**: a crew can work on its own branch and open a pull request (GitHub, `gh`) or a
  merge request (GitLab, push options), and wait for the project's real CI after every commit — GitHub check runs
  and commit statuses (Jenkins…), GitLab pipelines (`glab`), or your own status command. Red CI goes back to the
  Developer with the failing jobs, their annotations and log tails.
- **Notifications**: a Slack/Mattermost-compatible webhook and a Telegram bot tell you when a crew needs you or is
  done. Telegram buttons approve, revise or stop a plan, pick an idea, retry, skip or stop a blocked crew, and
  continue or pause after a milestone — only for the user ids you allow, never for an outdated message.
  Approving permission prompts from the phone is opt-in. `kovan --notify-test` checks the setup.

## 0.2.0 — 2026-11-20

kovan now lives in one repository with the swarm engine (formerly ai-dev-swarm) and gains crews and the
boardroom.

- **Crews**: a Planner, a Developer, an optional Tester and a Reviewer — real Claude Code sessions — build a
  goal milestone by milestone. Ideas mode (an Ideator proposes and scores ideas), plan approval and revision,
  your check command as the CI gate, review of the real staged diff, a commit per milestone, replanning
  (continue / amend / split / escalate), a retry budget, steering notes, pause / resume / stop / retry / skip,
  and a finance officer that pauses before the usage limit. Crews survive restarts.
- A permission policy for crews (safe / ask / trusted) that auto-answers only workspace file access, test
  runners and read-only git; secret-looking files are never staged; a Planner-proposed check command needs your
  approval unless it is on the safe list.
- **The boardroom**: one room per crew, one for the messages between your sessions, and one per swarm project;
  a round table with live seats and arcs for who spoke to whom, the meeting as a chat, action cards and a Speak
  box.
- `--swarm URL` (loopback only, token from `KOVAN_SWARM_TOKEN`) shows the swarm engine's boardroom and sends it
  notes, approvals, pauses and resumes.
- Crew role sessions are tagged in the sidebar; toasts when a crew needs you or finishes.
- Fix: the holder socket no longer fails to start when the state directory path is long (Unix sockets are
  limited to ~104 bytes); kovan falls back to a private directory under `$TMPDIR`.
- **Turkish UI** (EN/TR switch, `--lang`, `"lang"` in the config); crews created from a Turkish page get Turkish
  role prose and boardroom lines. User content is never translated.
- New sessions can start in any existing folder; it is added to the watched list and remembered.
- Notes: journals with `###` entries under bare `## <day>` headings (and mixed `##`/`###` files) are read
  correctly, newest first; undated files are shown as documents.
- Started from the Dock or launchd (a bare `/usr/bin:/bin` PATH), kovan takes the login shell's PATH so
  sessions find Homebrew, `~/.local/bin` and friends; `scripts/make-macos-app.sh` no longer leaks `PYTHONPATH`
  into sessions.
- The demo includes two crews and a swarm project.

## 0.1.0 — 2026-11-20

First public release.

- Watch every Claude Code session of one or more project directories in one live view: status,
  current tool call, last prompt and reply, context size, background tasks, subagents.
- See the messages sessions send each other, as a graph and a list.
- Drive sessions from the browser: new sessions, continue sessions you closed in VS Code, streaming
  replies, queued prompts, stop, images, slash commands, question and plan-approval cards, permission prompts.
- Tool call details on demand: commands and output, colored diffs with line numbers, likely secrets masked.
- Per-session controls: model, effort, permission mode, context meter with one-click compact, rename,
  rewind files to a prompt (with a preview), usage limits.
- ⌘K palette: jump to sessions and search every session and note.
- Sessions live in a small holder process, so restarting kovan never interrupts them.
- `kovan --demo` with synthetic data; zero dependencies (Python 3.9+ standard library).
