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

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/design/wordmarks/KirOS-dark.svg"><img src="assets/design/wordmarks/KirOS-light.svg" alt="KirOS" width="160"></picture></p>

<!-- AUTO-DOWNLOADS:START -->
<p align="center">
  <a href="https://github.com/landjunge/KirOS/archive/refs/heads/main.zip" title="KirOS-main.zip herunterladen / download"><img src="assets/readme/download-source.svg" alt="Download Quellcode / Source ZIP · 0.1.0" width="190" height="52"></a>
</p>
<!-- AUTO-DOWNLOADS:END -->

## Benefits

KirOS is the tool family's terminal chat. Use it for one text prompt or an
interactive session, with a choice of OpenRouter model and a spending view
in the terminal. Use a configured KiraBridge connection to follow your team
or call tools granted by that service.

> KirOS is the terminal chat of the tool family. It builds nothing the other tools already do: agents and the team channel come from KiraBridge, budgets, limits and the model list will come from TollGate, keys from 4AllPass.

## Features

| Status | What you can use |
| --- | --- |
| Available in source | Terminal chat, model selection, session cost display, and German or English output. Team and MCP commands use a configured KiraBridge connection and its grants. |
| Experimental | An earlier KirOS CLI bundled in KiraBridge development packages was tested on macOS Intel. The bundle follows KiraBridge's own KirOS pin. |
| Planned | TollGate will own budgets, usage limits, model lists and provider routing when its gateway is available locally. |

KirOS delegates agents, tools and approvals to KiraBridge. The current CLI
keeps only terminal chat and KiraBridge client commands. The earlier ACP
client, worker mode, own tools, model sync and session history were removed
from the standalone source. [Current CLI contract](docs/UI-SCHEMA.md) ·
[Scope change](https://github.com/landjunge/KirOS/pull/17)

- **KirOS:** chat in the terminal with a free or an approved paid OpenRouter model, session cost display, German or English.
- **KiraBridge:** agents (Claude, Codex, Qwen, OpenRouter and more), their tools and approvals, the team channel. KirOS sends and reads messages there; agents and tools stay KiraBridge's.
- **TollGate:** usage limits, budgets, the model list and the provider call. KirOS will route its model calls through the TollGate gateway as soon as it runs locally; until then KirOS calls OpenRouter through KiraBridge's adapter and keeps its per-session ceiling.
- **4AllPass:** credentials. 4AllPass hands no key to programs; with TollGate, KirOS needs no key of its own.

## Downloads

KirOS is a terminal agent CLI with its own source repository. KiraBridge packages already include the KirOS CLI in development builds, and the earlier bundled revision `3078399` was tested locally on macOS Intel. That test predates KirOS #17. KirOS is available here as source code. A separate public installer is pending. [KiraBridge packaging source](https://github.com/landjunge/KiraBridge/blob/9a12cfb4dac24fb55d0bb74f952574ee365459f7/scripts/build_release.py#L144)

## Installation

A source setup needs Python 3.11 or newer and uv. Open the extracted source
directory and sync the lockfile. Start the chat or use the commands below.

```sh
uv sync --locked
uv run kiros
uv run kiros "Explain this error"
uv run kiros models
uv run kiros key status
uv run kiros --model nvidia/nemotron-3-ultra-550b-a55b:free "Summarize this text"
uv run kiros --model deepseek/deepseek-v4.1-flash --allow-paid --max-cost 0.10 "Explain this error"
uv run kiros team send TEAM codex "Status: done" --kind result
uv run kiros team inbox [TEAM]
uv run kiros mcp tools
```

The REPL supports `/model [ID]`, `/cost`, `/send`, `/inbox`, `/new`, `/help`, and `/quit`. Ctrl-C cancels a running request and returns to the prompt; Ctrl-C at the empty prompt or Ctrl-D exits. In single-prompt mode Ctrl-C exits with status 130. Free models are the default; a busy free model falls back to the other free models, paid models never fall back. Paid use requires both `--allow-paid` and a positive `--max-cost` session ceiling. Answers are text only and not streamed. KirOS writes no files: there is no session history, and results of agent work belong in ThreadDesk through KiraBridge.

`kiros key status` lists each key source and which one a session would use: the 4AllPass broker (with `FOURALLPASS_BROKER_TOKEN`), the Keychain item `KiraBridge.OpenRouter`, then OpenCode `auth.json`; see [docs/BROKER.md](docs/BROKER.md). Key values stay in memory, out of command-line arguments, environment and output.

`kiros team send/inbox`, `/send`, `/inbox` and `kiros mcp tools/call` use the same authenticated connection to the local KiraBridge service as `kirabridge team` (`--principal`, default `local`; `--bridge-config`). Work for Claude, Codex, Qwen or another agent goes to KiraBridge, for example with the daemon's `team_work_create` tool.

## Documentation

Output language is German by default; `--lang en` or `language = "en"` in the config switches to English. The optional read-only config `~/.config/kiros/config.toml` (`KIROS_CONFIG_HOME` or `XDG_CONFIG_HOME` override the location) accepts `default_model`, `max_cost`, `allow_paid` and `language`; command-line flags win, unknown keys or bad values exit with status 2, and a group- or world-readable file triggers a warning.

The [UI schema](docs/UI-SCHEMA.md) records the available commands, terminal behavior and verification steps.

[CLI and test workflow](docs/UI-SCHEMA.md) · [Credential sources](docs/BROKER.md) · [Development history and design](docs/SPEC.md)

## License

Netzwerkpunkt Personal Use License 1.0 (see [LICENSE](LICENSE)).