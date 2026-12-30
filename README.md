<!-- readme-header-v1: Kopf nach ThreadDesk docs/contracts/readme-header-v1.md. Nicht von Hand umgestalten; scripts/readme_header.py apply/check verwenden. -->

<p align="center"><strong>English</strong> &nbsp;|&nbsp; <a href="README.de.md">Deutsch</a></p>

<p align="center">
  <img src="assets/readme/normalized/KirOS-large.svg" alt="KirOS" width="256" height="256">
</p>

<p align="center">
  <a href="https://github.com/landjunge/KiraBridge#readme" title="KiraBridge"><img src="assets/readme/normalized/KiraBridge-small.svg" alt="KiraBridge" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/ThreadDesk#readme" title="ThreadDesk"><img src="assets/readme/normalized/ThreadDesk-small.svg" alt="ThreadDesk" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/4AllPass#readme" title="4AllPass"><img src="assets/readme/normalized/4AllPass-small.svg" alt="4AllPass" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/TollGate#readme" title="TollGate"><img src="assets/readme/normalized/TollGate-small.svg" alt="TollGate" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/AgentAuthority#readme" title="Agent Authority"><img src="assets/readme/normalized/Agent-Authority-small.svg" alt="Agent Authority" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/BlockDesign#readme" title="BlockDesign"><img src="assets/readme/normalized/BlockDesign-small.svg" alt="BlockDesign" width="48" height="48"></a>
</p>

<!-- README-MEDIA:START -->
## Screenshots

_Updated screenshots showing active example teams and sessions will follow._

<!-- README-MEDIA:END -->


<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/design/wordmarks/KirOS-dark.svg"><img src="assets/design/wordmarks/KirOS-light.svg" alt="KirOS" width="160"></picture></p>

<!-- AUTO-DOWNLOADS:START -->
<p align="center">
  <a href="https://github.com/landjunge/KirOS/releases/download/macos-0.8.0rc111-intel/KirOS-macOS-Intel.pkg" title="KirOS macOS Intel · PKG"><img src="assets/readme/download-Intel.svg" alt="KirOS macOS Intel · PKG" width="190" height="52"></a>
  <a href="https://github.com/landjunge/KirOS/releases/download/macos-0.8.0rc113-arm64/KirOS-macOS-AppleSilicon.pkg" title="KirOS macOS Apple Silicon · PKG"><img src="assets/readme/download-AppleSilicon.svg" alt="KirOS macOS Apple Silicon · PKG" width="190" height="52"></a>
  <a href="https://github.com/landjunge/KirOS/archive/refs/heads/main.zip" title="KirOS-main.zip herunterladen / download"><img src="assets/readme/download-source.svg" alt="Download Quellcode / Source ZIP · main" width="190" height="52"></a>
</p>
<!-- AUTO-DOWNLOADS:END -->

### How to get started

**The team view requires a matching KiraBridge runtime.**

1. Already set up KiraBridge with KirOS? Open **KirOS** from your applications.
2. Choose the KirOS PKG for Intel or Apple Silicon and the [matching KiraBridge version](#downloads). The ZIP contains source code only.
3. Open the team view and select your team. You can skip the source download above.

<!-- family-discovery-v1 -->
### Start here

**Run several AI CLIs side by side and choose one to coordinate a shared task.**

We built KirOS because several open terminals are hard to keep apart. With Codex in one and Claude in another, a window title alone doesn't tell you which session has accepted which task. KirOS manages the sessions it hosts, identifies them separately and lets you see them in one workspace.

If you know Orca, the side-by-side terminal view is familiar. The workflow we're building around it is provider-independent: choose a coordinator CLI and let it divide one task among other CLIs, even from different providers. [ThreadDesk](https://github.com/landjunge/ThreadDesk) keeps the shared work context, and [KiraBridge](https://github.com/landjunge/KiraBridge) gives you a voice and text entry point. The CLI and workspace are available from source; reliable handoffs across all supported CLIs are still being tested.

[KiraBridge Family overview](https://github.com/landjunge/KiraBridge#the-kirabridge-family)

**Contribute:** [See open tasks and report issues](https://github.com/landjunge/KirOS/issues).

**Good first issues:** [Check the source first run](https://github.com/landjunge/KirOS/issues/43) · [Clarify the Bridge connection](https://github.com/landjunge/KirOS/issues/44).

## Benefits

KirOS hosts visible CLI sessions in the KiraBridge Family app. Group sessions in teams and arrange them in tabs, grids, splits or separate windows. The bundled `kiros` command also provides OpenRouter chat, Team messages and access to KiraBridge MCP tools.

## Features

Plain chat input never acknowledges inbox messages. A Team routing note requires a fresh host claim for the named message and both sessions.

Incoming requests start without local chat history. If the origin check is interrupted, KirOS stops before starting a new turn.

A Team turn requires a new, session-bound claim from KiraBridge. Older bridges without claim_team_turn cannot start this mode.

A partial terminal write reports the confirmed byte count. If delivery becomes uncertain, check the draft before starting a new session. KirOS blocks further input to the affected session.

| Status | What you can use |
| --- | --- |
| CLI source | OpenRouter chat, model choice, file tools, reported session costs, Team messages with optional session addressing, and German or English output. |
| Family workspace source | Saved teams and layouts, customizable terminal arrangements and detached windows that keep their running sessions. The macOS desktop integration lives in KiraBridge. [Workspace specification](docs/SPEC.md) |
| Session host source | `kiros host` manages saved teams, launch profiles and layouts and hosts own CLI sessions in owned PTYs with a stable identity. Layout, team and detach changes keep the same running session. [Host core](docs/SPEC.md) |
| Codex pilot | One session-addressed Team request through an owned Codex app-server with verified reply and acknowledgement. [Codex pilot and evidence](docs/CODEX-HOST.md) |
| Requires KiraBridge | OpenRouter chat uses the local KiraBridge service, which supplies the keys, model list, file tools and approvals and checks TollGate before a run. |
| Tested on an earlier development build | The KirOS revision bundled at `3078399` ran on macOS Intel. The current bundle follows KiraBridge's KirOS source pin. |

Earlier KiraBridge macOS packages include a separate `KirOS.app`. The title-bar magnet aligns participating Family windows. Switching to KirOS from the Tauri console’s Family Dock requires a registered KirOS target. [Desktop workspace](docs/UI-SCHEMA.md#desktop-workspace)

**Checking a handoff.** In this source version, use `kiros team overview TEAM --work-id WORK_ID` to follow one assignment. If the status is unknown, check the receipt for the intended session before sending anything again. The installed desktop app uses the KirOS revision bundled with KiraBridge.

<details>
<summary>Download and setup details</summary>

## Downloads

**Private test builds:** An installed development build may be newer than the public downloads. Private packages are not public releases.

<!-- KIROS-SETUP -->
Quit KirOS. Install the matching KiraBridge runtime first, then open the KirOS PKG. Launch `/Applications/KirOS.app`. Existing profiles are preserved.

- **Intel (PKG)** · [KiraBridge 0.8.0rc111](https://github.com/landjunge/KiraBridge/releases/tag/macos-0.8.0rc111-intel) · [Checksum](https://github.com/landjunge/KirOS/releases/tag/macos-0.8.0rc111-intel)
- **Apple Silicon (PKG)** · [KiraBridge 0.8.0rc113](https://github.com/landjunge/KiraBridge/releases/tag/macos-0.8.0rc113-arm64) · [Checksum](https://github.com/landjunge/KirOS/releases/tag/macos-0.8.0rc113-arm64)
<!-- /KIROS-SETUP -->

Both PKGs are unsigned and have no Apple notarization. macOS may block installation.

## Installation

**Running from source**

Install Python 3.11 or newer and uv. Open the extracted source directory and sync the lockfile. Chat, team commands and MCP tools require an authenticated connection to the local KiraBridge service.

Packaged KirOS uses the host’s Python environment and its KiraBridge adapter. Installing KirOS alone does not install a second bridge. For source runs, keep the default `dev` group enabled. It provides [KiraBridge 0.8.0rc88 (fb6b3a52)](https://github.com/landjunge/KiraBridge/commit/fb6b3a52a7b9831444ab5aacf4b28d0f72ade2be).

For a new `kiros team codex-once` turn, KiraBridge must confirm a fresh request exactly once. The tested hosts (`fb6b3a52` and `97e65059`) lack this capability. KirOS leaves the message unacknowledged and does not start Codex. A verified answer already saved for the same session and message can still be reused without starting another turn.

```sh
uv sync --locked
uv run kiros
uv run kiros "Explain this error"
uv run kiros --model baidu/ernie-5.5-flash-preview:free "Summarize this"
uv run kiros --tools "Write a README for this directory"
uv run kiros team send TEAM codex "Status: done" --kind result
uv run kiros team send TEAM kiros --kind question --to-session 'kiros#2' -- "Status?"
uv run kiros team inbox [TEAM]
uv run kiros team overview TEAM [--work-id WORK_ID] [--json]
uv run kiros team assign TEAM claude "Title" "Text"
uv run kiros team claim TEAM WORK --principal claude
uv run kiros team progress TEAM WORK "Status" [--blocked]
uv run kiros team complete TEAM WORK "Result" [--failed]
uv run kiros team coordinator status TEAM [--json]
uv run kiros team coordinator handoff TEAM claude claude-2
uv run kiros mcp tools
uv run kiros host team create "My Team"
uv run kiros host member roles
uv run kiros host member add TEAM --cli codex --role coordinator
uv run kiros host layout mode TEAM grid
uv run kiros host session start TEAM codex
uv run kiros host session list
uv run kiros host overview [TEAM] [--json]
```

Each turn becomes one `agent.execute` task for KiraBridge's OpenRouter agent (kind `openrouter_api`, `openrouter` preferred). Choose the model with `--model`, `model = "..."` in the config or `/model ID` from the list KiraBridge reports; without a choice the model configured there applies. `--tools`, `tools = true` or `/tools on` switches on the file tools KiraBridge granted this agent (read, list and, where allowed, write); this needs a model with tools. The tools act only inside the current working directory; KirOS refuses them in the home folder and in `/`. KirOS runs no commands. `--workdir DIR` starts the session in that folder; `--session-file FILE` (handed over by KiraBridge) makes KirOS speak as its own session, such as `kiros#2`. KirOS waits for the task to end and prints the answer and a footer with model, tokens, tool calls, reported cost and TollGate's decision. A task that needs approval prints the local approval link. Ctrl-C stops waiting; a task KiraBridge already accepted keeps running there and is never sent twice. KirOS reaches other agents only through the team channel, never through their windows.

KirOS also takes work in its visible session. When KiraBridge delivers a request to the agent `kiros`, the text appears at the `kiros>` prompt and KirOS works on it like a typed line. After Return KirOS prints a working row; KiraBridge reads it as proof that the line was taken. KirOS then acknowledges the matching request and sends its answer back to the sender: as a reply message, or for a team message as a reply in that team. KiraBridge delivers only into an empty prompt; a busy KirOS session is never typed into. Delivered requests are one plain line of at most 2000 characters, without a leading slash.

The REPL supports `/model [ID]`, `/tools [on|off]`, `/cost`, `/new`, `/send`, `/inbox`, `/overview TEAM`, `/help`, and `/quit`. It keeps the last eight turns in memory and sends them with each prompt. KiraBridge performs file operations through the granted tools.

`/model` shows the active KiraBridge access and confirmed TollGate prices in USD per million input and output tokens. Missing prices remain marked as unavailable for paid models.

A KirOS process registered as a workspace worker reads its saved Team editor model before the next turn. Saving a different model keeps the same session and conversation. The chosen model still has to pass KiraBridge’s access and TollGate checks.

For an existing ThreadDesk Hausmeister handoff, the same headless order mode accepts `--housekeeper` with its original `--order-id`. Use the saved order text. KiraBridge admits this order only for the existing bound Hausmeister session and a named OpenRouter route.

Use `kiros team overview TEAM` or `/overview TEAM` to see session status and up to 50 assignments per team. KirOS requests one compact list with active work first and newest first within each group. A notice and `truncated: true` in JSON flag a partial list. Older hosts produce an update message and exit code 2. KirOS never fetches more pages or falls back to full history.

Each assignment shows reported blockers, dependencies, evidence references, token usage and budgets in tokens or USD where available. A parent assignment indicates delegation. Missing figures stay unknown, including team totals. Long text is shortened for terminal display. Use `--json` for the same selection with full references and `null` for unknown values. Members without team-wide session access see only their own session. This query never reads the inbox or acknowledges messages.

Use `kiros team overview TEAM --work-id WORK_ID` or `/overview TEAM --work-id WORK_ID` to check one assignment even outside the first 50. Supply the complete ID (`tw-` followed by 32 lowercase hexadecimal digits). KirOS calls `team_work_get` once for that team and checks both returned IDs. Text and `--json` omit titles, bodies, results, histories and credentials. This read uses existing permissions and triggers no work.

The target window and the session that accepted the work are separate. A receipt proves acceptance only when the account, session, generation and claim agree. Missing or conflicting evidence stays unknown. A generation mismatch marks the evidence stale. A worker’s closing report is historical. A matching Core observation records execution without identifying a window.

For targeted work in `accepted_manual`, KirOS shows **Progress reported** or **Blocker reported** when the host supplies current `progress_evidence` with a positive integer sequence number. The report’s account, session and generation must match the receipt. Without a matching report, including on older hosts, activity stays unknown. The receipt remains visible. Reports omit summaries and history and never establish live activity.

`kiros team send/inbox/overview`, `/send`, `/inbox` and `kiros mcp tools/call` use the same authenticated connection to the local KiraBridge service as `kirabridge team` (`--principal`, default `kiros` once KiraBridge knows that identity, else `local`; `--bridge-config`).

In this source version, `kiros team assign TEAM codex "Review" "Check the changes" --assignee-session 'codex#2'` targets one active local KiraBridge session for manual work. This requires a Bridge that supports `assignee_session`. The sender's account and team roles stay unchanged. `assignee_session` identifies the intended recipient. A successful `claim` records acceptance in `evidence.worker_session`. KirOS never retries without the target after a refusal or timeout. Omit the option for the original assignment behavior.

To select the sender for one command, use `kiros team claim TEAM WORK --session-file FILE`. KirOS also accepts `--session-file FILE` before `team` or `mcp`. An explicit file takes precedence over the inherited `KIRABRIDGE_SESSION_FILE` for that command. KirOS checks the sender ID from the configured connection against `session_whoami` on that same connection before writing, including before a coordinator handoff. A different window on the same account or a missing session stops the command without a write or retry. Only an unbound client can accept `session: null`. The sender and the assignment target (`--assignee-session`) are independent.

**Bridge compatibility in this source version.** For `assign`, `claim`, `progress`, `complete` and coordinator `handoff`, KirOS requires the boolean `team_expected_sender_v1: true` in the existing `session_whoami` reply. No additional query is needed. It sends `expected_sender` alongside `request`, with the verified `principal` and `session` (explicitly `null` for an unbound client). KiraBridge checks both again when the write arrives. This protects against a session header changing or disappearing after the first check. Older bridges such as `245a7094` can ignore unknown arguments. If the flag is missing or has any other value, KirOS stops before writing, including for direct `mcp call` invocations of these tools. It never retries without the check.

`kiros team assign|claim|progress|complete` and `kiros team coordinator status|handoff` use KiraBridge's existing tools `team_work_create`, `team_work_claim`, `team_work_progress`, `team_work_complete`, `team_coordinator_status` and `team_coordinator_handoff` on macOS and Linux, without a new protocol. Before every write KirOS asks KiraBridge `session_whoami` on the same connection. If the access is known under another principal than the one requested (`--principal`), or the answer is missing, refused or malformed (including a missing `session` field; an explicit `null` stays allowed for a client without a session), it reports the wrong account and sends nothing. Each write is then sent once with one idempotency key and is never repeated by KirOS. If the outcome is unclear, KirOS says so and prints the key. Repeat the exact request on purpose with `--key KEY` only; KiraBridge then answers from its own record. `handoff` reads the status first and offers only a session listed there, with the generation and revision read at that moment. The session id comes from `coordinator status`; it may contain only letters, digits and `. _ : -`, must start with a letter or digit and has no `#`, so KiraBridge's local identity `claude#2` is not accepted. Put `--failed` and `--blocked` after the text.

Team owners and current coordinators can see up to 20 historical Codex observations in `kiros team coordinator status TEAM`, newest first. Each row separates CLI, provider and thread IDs and shows the member, source, generation, observation time (`at` in Unix seconds) and work ID. `?` marks missing or invalid values. The CLI distinguishes unavailable history from an empty list and flags omitted rows. Use `--json` for full IDs marked with `…`. Live state remains unknown. Only entries labeled `candidate` can be offered a handoff.

`kiros host` is the portable, headless core of the session host and shares the saved workspace document with the Family surface. `team` and `member` manage saved teams and launch profiles (CLI, model, role); `layout` manages the arrangement (single, grid, horizontal/vertical splits, free, sizes, maximizing). `session start` starts an own CLI session in an owned PTY with a stable identity `<cli>#<n>`; without `--command` the launch is prepared through KiraBridge, with `--command` KirOS hosts an explicit command. `session read/write/resize/detach/attach/stop` controls the session over a local socket. Layout, team, maximize and detach changes never restart the process; the same pid and generation keep running. External Mac terminals stay with KiraBridge.

`kiros host overview [TEAM] [--json]` shows one state per saved profile on macOS and Linux, read-only and without KiraBridge: `free`, `starting`, `running` or `unknown`. `running` requires a record for exactly that team and profile whose pid is a valid integer and alive, whose generation fits the pid and whose process age matches the record within 5 seconds, older or younger. Anything unverifiable (missing, out-of-range or mismatched pid or generation, a reused pid, a non-finite or future start time or process age, another CLI, an unknown owner, a malformed id, a bridge session that differs from the id, an identity claimed twice, several records, a record without a usable team or profile, a defective row, a foreign holder whose process is gone, an unreadable registry) is `unknown`, never `free`. Records that match no profile appear as `unattributed`.

**Where did a session start?** `kiros host overview --json` separates current settings from the launch context in `profiles[].session.binding`. It records the local team, member and pane IDs, Bridge team, ThreadDesk thread and process generation. For a member with several panes, use `kiros host session start TEAM MEMBER --pane PANE_ID` to identify one. An ambiguous pane stays unset. Use IDs when names or CLI aliases collide.

After a link changes, `changed` lists the differences and KirOS refuses to reuse that session. `legacy` and `incomplete` identify missing launch data. For native launches, the saved workspace at reservation time supplies unconfirmed context. Even `matching` means only that the recorded values agree. The current connection between a PTY and a thread remains unknown (`live_state=unknown`).

Launch preparation uses the host’s KiraBridge configuration even outside an active KirOS launch attempt. Only a KirOS-managed launch tracks the issued session ID so KirOS can release it if startup fails.

**Session startup after a timeout.** Check `kiros host session list --json`. A `starting` record reserves the member. It changes to `launching` when the supervisor takes responsibility for starting the process. If startup fails before that point, KirOS prevents the old attempt from launching and waits for confirmation that KiraBridge ended the issued identity before releasing it. An `unconfirmed` or unresolved `launching` record blocks another start (exit code 2). Check with the session owner before unregistering. A missing PID or an elapsed timer alone cannot establish that a process has ended. Older native records without a PID stay reserved until the owner confirms the session is running or releases it.

`kiros host member roles` shows the selectable team profiles from KiraBridge. Use `--bridge-config FILE` to include product-specific references from the operator configuration. Older adapters keep `coordinator` and `worker` available by ID and report that profile details are unavailable.

</details>

Terminal reads fetch the requested suffix from disk. A failed read reports an error and exits with status 2.

Connection, submission and polling share one turn deadline. Expiry leaves the task unconfirmed and never retries it.

### OpenRouter accounts

Choose one source for each name. KirOS never asks you to paste an API key into the terminal.

- **Aus Zwischenablage übernehmen** (Import from clipboard) works independently of the 4AllPass app. Copy your OpenRouter API key, then run `kiros account add --provider openrouter --account work --source clipboard`. The command reads the clipboard once and leaves it unchanged. Clear the clipboard afterward if needed.
- **Aus 4AllPass auswählen** (Select from 4AllPass) uses a public account reference. Run `kiros account choices` to see the names that KiraBridge can confirm in TollGate, then select one with `kiros account add --account NAME --source 4allpass`. If you already have the public reference, use `kiros account add --provider openrouter --account shared --source 4allpass --reference "4allpass:PUBLIC_ID"`, replacing `PUBLIC_ID` with its 64 lowercase hexadecimal characters. 4AllPass retains control of protected use.

On macOS, local keys go into Keychain. On Linux, clipboard import needs a graphical session with `wl-paste` (Wayland) or `xclip` (X11), plus `secret-tool` and an available Secret Service. If storage is unavailable, the import fails. Each host has its own local store. Existing names stay unchanged. Choose a new name to register another account.

`kiros account list` shows account names and public references. `kiros account status --account work` checks local storage availability without contacting the provider. The CLI keeps metadata beside `config.toml` in `accounts/openrouter.json`. Account setup grants no additional permissions and changes no budgets.

For chat, use `kiros --api PROFILE` with the authorized KiraBridge alias that routes to your selected reference, for example `kiros:openrouter:work`. A direct worker also requires the matching access ID (`work` in this example), an approved model and the corresponding TollGate lane. Use a KiraBridge version with KirOS local account support. The source pin above predates this integration.

## Documentation

[Worker guide (German)](docs/WORKER.md) · [CLI reference](docs/UI-SCHEMA.md#foreground-worker). Check a route with `kiros doctor`, preview steps with `kiros task preview` and recover with `kiros task resume`.

Output language is German by default; `--lang en` or `language = "en"` in the config switches to English. The optional read-only config `~/.config/kiros/config.toml` (`KIROS_CONFIG_HOME` or `XDG_CONFIG_HOME` override the location) accepts `model`, `tools` and `language`; command-line flags win, unknown keys or bad values exit with status 2, and a group- or world-readable file triggers a warning.

The [UI schema](docs/UI-SCHEMA.md) records the available commands, terminal behavior and verification steps.

## License

Netzwerkpunkt Personal Use License 1.0 (see [LICENSE](LICENSE)).

If TollGate denies a paid step before dispatch, KirOS identifies the budget stop. Earlier steps may already have run. KirOS keeps the conversation open and never resends the stopped request automatically.

On a compatible KiraBridge host, an authenticated KirOS terminal can hold an unsent paid step while you check approval in TollGate. Press Enter at the budget prompt to continue the same task while its original deadline is still open. Earlier tool results stay in the running conversation.
