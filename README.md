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

KirOS is a terminal agent CLI with its own source repository. KiraBridge packages already include the KirOS CLI in development builds, and the bundled CLI has been tested locally on macOS Intel. KirOS is available here as source code. A separate public installer is pending. [KiraBridge packaging source](https://github.com/landjunge/KiraBridge/blob/9a12cfb4dac24fb55d0bb74f952574ee365459f7/scripts/build_release.py#L144)

> The CLI core (S2–S6) and the worker and coordinator functions (K1) are merged. Graphical integration in the Family app is pending.

## Direction (decided 26 November 2026)

- First a classic CLI in the terminal: prompt input, direct OpenRouter and DeepSeek API access (DeepSeek first through the OpenRouter balance), model selection, agent functions (files, commands, multi-step tasks).
- API keys come from 4AllPass (with the user's approval); budgets per key come from TollGate.
- Native MCP and ACP interfaces, role management, message channel and completion hooks, so KirOS can be a worker or the coordinator next to Codex, Claude and Qwen.
- Only afterwards: a graphical integration in the shared Family app (tabs, sidebars, media preview).

## CLI preview

The first implementation adds a single-prompt command and an in-memory REPL:

```sh
uv sync --locked
uv run kiros
uv run kiros "Explain this error"
uv run kiros models
uv run kiros models sync
uv run kiros key status
uv run kiros --model nvidia/nemotron-3-ultra-550b-a55b:free "Summarize this text"
uv run kiros --model deepseek/deepseek-v4.1-flash --allow-paid --max-cost 0.10 "Explain this error"
uv run kiros --tools --model particle-ai/particle-1:free "Read README.md and fix the typo"
```

The REPL supports `/model [ID]`, `/cost`, `/tools on|off`, `/send`, `/inbox`, `/acp`, `/new`, `/help`, and `/quit`. Ctrl-C cancels a running request and returns to the prompt; Ctrl-C at the empty prompt or Ctrl-D exits. In single-prompt mode Ctrl-C exits with status 130. It uses the pinned KiraBridge OpenRouter adapter and closed model list. Free models are the default. Paid use requires both `--allow-paid` and a positive `--max-cost` session ceiling. `kiros models sync` checks the pinned list against OpenRouter's public model catalog without a key: missing models, free models that now cost money, a paid price above the approved ceiling, changed tool support, and up to 10 free tool-capable models that are not pinned. It changes nothing; the list stays pinned in KiraBridge, and a change needs your explicit approval. Exit status 0 means every pinned model is fine, 1 a problem, 2 the catalog was unreachable. `kiros key status` lists each key source and which one a session would use. The key comes from the 4AllPass broker (with `FOURALLPASS_BROKER_TOKEN`), then the Keychain item `KiraBridge.OpenRouter`, then OpenCode `auth.json`; see [docs/BROKER.md](docs/BROKER.md). Key values stay in memory, out of command-line arguments, environment and output.

Output language is German by default; `--lang en` or `language = "en"` in the config switches to English. The optional read-only config `~/.config/kiros/config.toml` (`KIROS_CONFIG_HOME` or `XDG_CONFIG_HOME` override the location) accepts `default_model`, `max_cost`, `allow_paid`, `language`, `history` and `tools`; command-line flags win, unknown keys or bad values exit with status 2, and a group- or world-readable file triggers a warning. Each session is logged to `~/.local/state/kiros/` (`XDG_STATE_HOME`; directory 0700, files 0600, one JSONL file per session) with secret patterns replaced by `[REDACTED]`; disable it with `--no-history` or `history = false`. Free models that are busy fall back to the other pinned free models; paid models never fall back. Answers are not streamed: the pinned KiraBridge adapter sends non-streaming requests.

Agent tools are off by default. `--tools`, `tools = true` in the config or `/tools on` turn them on for the tool-capable models (`kiros models` marks them; the default model `particle-ai/particle-1:free` is one). If a free model without tools is selected when tools turn on, KirOS switches to the default model with a notice. A model without tools chosen explicitly with `--model` or `/model` is refused, and paid models are never swapped. The model can then list directories, read files and search text inside the current working directory; paths that leave it, also through symlinks, are refused. Every file write or edit shows the path and the full diff, every command shows the full command line, and each one runs only after `y` at the `[y/N]` prompt. With piped input KirOS cannot ask, so writes and commands are denied unless `--auto-approve` is given; that flag approves every write and command without asking. A denied call runs nothing; the model gets a denial back. Commands run with a minimal environment (no keys, tokens or other secret-looking variables), a 60-second timeout and bounded output. File contents and command output that tools return are sent to the model provider. Each tool call appears as one line (`» read_file README.md`) on stderr and is recorded in the session history. KiraBridge's tool loop enforces the limits: at most 16 tools, bounded tool and result sizes, 8 model turns and 16 tool calls per prompt; on paid models every tool turn reserves its cost upper bound against the session ceiling.

## Worker and coordinator (K1)

KirOS works next to Codex, Claude and Qwen in KiraBridge, as a worker or as the coordinator. It uses KiraBridge's own building blocks through the `kirabridge.kiros_api` facade; there is no separate daemon or message store.

```sh
echo "Summarize the open issues" | kiros worker --json
kiros team send TEAM coordinator "Status: done" --kind result
kiros team inbox [TEAM]
kiros mcp tools
kiros mcp call team_work_create '{"request": {...}}'
kiros acp qwen "Review this diff"
kiros acp claude
```

- **Worker:** KiraBridge's agent kind `kiros` starts one `kiros worker --json` per task, with the prompt on stdin. KirOS prints JSON lines (one `started` line, then exactly one `result` line). Role and permissions come from KiraBridge: tools (`--tools --auto-approve`) are passed only when Core granted `local_tools` for the task; otherwise the run is text only. With tools, a free model without tools runs on the default model; the `result` line names the model used. With `--board BOARD --order-entry ENTRY` the result is also written to the ThreadDesk board through KiraBridge's completion hook, read back and confirmed. The hook refuses text that looks like a credential. The worker keeps no history.
- **Team channel and MCP:** `kiros team send/inbox`, the REPL commands `/send` and `/inbox`, and `kiros mcp tools/call` use the same authenticated connection to the local KiraBridge service as `kirabridge team` (`--principal`, default `local`; `--bridge-config`). As coordinator, KirOS gives work to workers with the daemon's `team_work_create` tool.
- **ACP:** `kiros acp qwen|claude|codex [PROMPT]` drives an installed ACP agent through KiraBridge's `ACPClient`: one process and session, one turn per prompt or input line, `/quit` ends. When the agent asks for permission to use one of its own tools, KirOS shows the agent, the tool title, its kind, the paths and the raw input (control characters escaped, bounded) and asks `[y/N]` like for its own tools; `y` allows that one call only (`allow_once`), anything else, Ctrl-D or Ctrl-C rejects it (`reject_once`). KirOS never chooses "always allow", so every request is asked again, and a request without a one-time allow option is rejected. With piped input every request is rejected unless `kiros acp ... --auto-approve` is given. Each decision is one stderr line (`» acp qwen TITLE (allowed)`). KirOS can only answer requests the agent sends, and the agents' own defaults approve on their own. So KirOS starts `qwen` with `--approval-mode default` and, before the first prompt, switches each known agent to its asking session mode (`qwen` and `claude`: `default`, `codex`: `read-only`); an agent that does not offer that mode is refused. An agent given as a path keeps its own mode. The agent works in the current directory with its own tools and a minimal environment; KirOS offers it no file or terminal access of its own. Approval time counts toward the turn timeout. A timeout or disconnect ends the session with outcome unknown, and nothing is retried. `/acp AGENT PROMPT` in the REPL runs one turn. The launchers must be on `PATH`: `qwen` (Qwen Code), `claude-agent-acp` (npm `@agentclientprotocol/claude-agent-acp`) and `codex-acp` (npm `@agentclientprotocol/codex-acp`); they use the agents' existing sign-ins.

The [UI schema](docs/UI-SCHEMA.md) records the available commands, terminal behavior and verification steps.

## License

Netzwerkpunkt Personal Use License 1.0 (see [LICENSE](LICENSE)).
