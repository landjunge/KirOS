<!-- readme-header-v1: Kopf nach ThreadDesk docs/contracts/readme-header-v1.md. Nicht von Hand umgestalten; scripts/readme_header.py apply/check verwenden. -->

**English** · [Deutsch](README.de.md)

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

Actual macOS screenshots from 26 December 2026. Image previews open the full-size originals. The screenshots will be replaced as the UI is updated.

_macOS 0.8.0 RC91 · empty team overview; further session views will follow._

<p align="center">
  <a href="assets/readme/media/kiros-01-overview.png" title="Team overview"><img src="assets/readme/media/kiros-01-overview.png" alt="Team overview" width="220"></a>
</p>

Additional views are being prepared.

<!-- README-MEDIA:END -->


<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/design/wordmarks/KirOS-dark.svg"><img src="assets/design/wordmarks/KirOS-light.svg" alt="KirOS" width="160"></picture></p>

<!-- AUTO-DOWNLOADS:START -->
<p align="center">
  <a href="https://github.com/landjunge/KirOS/archive/refs/heads/main.zip" title="KirOS-main.zip herunterladen / download"><img src="assets/readme/download-source.svg" alt="Download Quellcode / Source ZIP · main" width="190" height="52"></a>
</p>
<!-- AUTO-DOWNLOADS:END -->

<!-- family-discovery-v1 -->
## Start here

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

The macOS development source can build a separate `KirOS.app`. Its title-bar magnet keeps compatible Family windows aligned, and its product icons bring each app forward. [Desktop workspace](docs/UI-SCHEMA.md#desktop-workspace)

## Downloads

**Private test builds:** An installed development build may be newer than the public downloads. Private packages are not public releases.

Use the source ZIP above. A separate public KirOS installer is pending. [KiraBridge packaging source](https://github.com/landjunge/KiraBridge/blob/9a12cfb4dac24fb55d0bb74f952574ee365459f7/scripts/build_release.py#L144)

## Installation

Install Python 3.11 or newer and uv. Open the extracted source directory and sync the lockfile. Chat, team commands and MCP tools require an authenticated connection to the local KiraBridge service.

```sh
uv sync --locked
uv run kiros
uv run kiros "Explain this error"
uv run kiros --model baidu/ernie-5.5-flash-preview:free "Summarize this"
uv run kiros --tools "Write a README for this directory"
uv run kiros team send TEAM codex "Status: done" --kind result
uv run kiros team send TEAM kiros --kind question --to-session 'kiros#2' -- "Status?"
uv run kiros team inbox [TEAM]
uv run kiros mcp tools
uv run kiros host team create "My Team"
uv run kiros host member roles
uv run kiros host member add TEAM --cli codex --role coordinator
uv run kiros host layout mode TEAM grid
uv run kiros host session start TEAM codex
uv run kiros host session list
```

Each turn becomes one `agent.execute` task for KiraBridge's OpenRouter agent (kind `openrouter_api`, `openrouter` preferred). Choose the model with `--model`, `model = "..."` in the config or `/model ID` from the list KiraBridge reports; without a choice the model configured there applies. `--tools`, `tools = true` or `/tools on` switches on the file tools KiraBridge granted this agent (read, list and, where allowed, write); this needs a model with tools. The tools act only inside the current working directory; KirOS refuses them in the home folder and in `/`. KirOS runs no commands. `--workdir DIR` starts the session in that folder; `--session-file FILE` (handed over by KiraBridge) makes KirOS speak as its own session, such as `kiros#2`. KirOS waits for the task to end and prints the answer and a footer with model, tokens, tool calls, reported cost and TollGate's decision. A task that needs approval prints the local approval link. Ctrl-C stops waiting; a task KiraBridge already accepted keeps running there and is never sent twice. KirOS reaches other agents only through the team channel, never through their windows.

KirOS also takes work in its visible session. When KiraBridge delivers a request to the agent `kiros`, the text appears at the `kiros>` prompt and KirOS works on it like a typed line. After Return KirOS prints a working row; KiraBridge reads it as proof that the line was taken. KirOS then acknowledges the matching request and sends its answer back to the sender: as a reply message, or for a team message as a reply in that team. KiraBridge delivers only into an empty prompt; a busy KirOS session is never typed into. Delivered requests are one plain line of at most 2000 characters, without a leading slash.

The REPL supports `/model [ID]`, `/tools [on|off]`, `/cost`, `/new`, `/send`, `/inbox`, `/help`, and `/quit`. It keeps the last eight turns in memory and sends them with each prompt. KiraBridge performs file operations through the granted tools.

`kiros team send/inbox`, `/send`, `/inbox` and `kiros mcp tools/call` use the same authenticated connection to the local KiraBridge service as `kirabridge team` (`--principal`, default `kiros` once KiraBridge knows that identity, else `local`; `--bridge-config`).

`kiros host` is the portable, headless core of the session host and shares the saved workspace document with the Family surface. `team` and `member` manage saved teams and launch profiles (CLI, model, role); `layout` manages the arrangement (single, grid, horizontal/vertical splits, free, sizes, maximizing). `session start` starts an own CLI session in an owned PTY with a stable identity `<cli>#<n>`; without `--command` the launch is prepared through KiraBridge, with `--command` KirOS hosts an explicit command. `session read/write/resize/detach/attach/stop` controls the session over a local socket. Layout, team, maximize and detach changes never restart the process; the same pid and generation keep running. External Mac terminals stay with KiraBridge.

`kiros host member roles` shows the selectable team profiles from KiraBridge. Use `--bridge-config FILE` to include product-specific references from the operator configuration. Older adapters keep `coordinator` and `worker` available by ID and report that profile details are unavailable.

Terminal reads fetch the requested suffix from disk. A failed read reports an error and exits with status 2.

Connection, submission and polling share one turn deadline. Expiry leaves the task unconfirmed and never retries it.

## Documentation

Output language is German by default; `--lang en` or `language = "en"` in the config switches to English. The optional read-only config `~/.config/kiros/config.toml` (`KIROS_CONFIG_HOME` or `XDG_CONFIG_HOME` override the location) accepts `model`, `tools` and `language`; command-line flags win, unknown keys or bad values exit with status 2, and a group- or world-readable file triggers a warning.

The [UI schema](docs/UI-SCHEMA.md) records the available commands, terminal behavior and verification steps.

## License

Netzwerkpunkt Personal Use License 1.0 (see [LICENSE](LICENSE)).
