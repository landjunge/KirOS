# KirOS UI schema

The KirOS Family workspace hosts its own CLI sessions. The bundled `kiros` executable still provides an OpenRouter chat and commands for Team and MCP. `python -m kiros.cli` shares the [CLI entry point](../src/kiros/cli.py). German is the default output language. Use `--lang en` or set `language = "en"` in the config for English. [Text catalog](../src/kiros/i18n.py)

Each OpenRouter chat turn is one `agent.execute` task for KiraBridge's OpenRouter agent. Keys, the model list, file tools, approvals and the TollGate budget check come through KiraBridge. Chat history stays in the running process. The separate Codex pilot stores task evidence locally. [Specification](SPEC.md) · [Codex pilot](CODEX-HOST.md)

## Terminal commands

| Entry | Behavior |
| --- | --- |
| `kiros --help` | Shows the prompt argument and the model, tools, principal, bridge-config, language and workdir flags, plus the subcommand list. `kiros --version` prints `kiros 0.1.0` without contacting KiraBridge. |
| `kiros "PROMPT"` | Sends one turn to KiraBridge's permitted `openrouter_api` agent (`openrouter` preferred) with the chosen model (`--model`, config `model`, else KiraBridge's configured model) and, with `--tools` or config `tools = true`, the agent's granted file operations. It waits for the task to end and prints the answer, then a footer `KirOS · model · tokens · tools: N · cost · TollGate: decision` on stdout. A model outside KiraBridge's list, or tools with a model or agent that cannot use them, exits 2 before anything is sent. Errors go to stderr; a failed task, an empty answer or an unreachable service exits 2; Ctrl-C exits 130 without resending. |
| `kiros` | Opens the `kiros>` prompt. Enter submits a nonempty line with the last 8 turns as context. `/quit`, Ctrl-D or Ctrl-C at the prompt closes the session. Ctrl-C during a turn stops waiting and returns to the prompt; the accepted task keeps running in KiraBridge. Line editing uses `readline`; no readline history file is kept. |
| `/model [ID]` | Lists KiraBridge's selectable models (`*` current; free/paid, tools), or switches to one of them. |
| `/tools [on\|off]` | Shows or switches KiraBridge's file tools for the next turns; `on` needs a model with tools. KiraBridge limits file operations to the task's working directory; KirOS refuses tools when that is the home folder or `/`. |
| `/cost`, `/new`, `/help` | Show the session's summed tokens and reported cost, clear the context, or list the commands. |
| `/send TEAM RECIPIENT TEXT`, `/inbox [TEAM]` | Send a team message or read the inbox or a team log, as the subcommands below. Usage errors print a usage line on stderr and keep the session open. |
| `kiros team send TEAM RECIPIENT [--to-session SESSION] -- TEXT` | Sends through KiraBridge and prints its JSON reply. Pass the receiving principal as `RECIPIENT` and optional active session (for example `kiros#2`) as `SESSION`. KiraBridge validates the address and stores the message for that session. |
| `kiros team inbox [TEAM] [--json]` | Reads the authenticated inbox or team log. It prints one line per message (`[kind] sender -> recipient: body`) or `Keine Nachrichten.` / `No messages.`. Session addresses appear when available. `--json` prints the raw reply. KiraBridge's receive hook applies to the inbox read. |
| `kiros team codex-once TEAM MESSAGE --codex PATH --workdir PATH` | Opt-in pilot for one active Team question or work message from a recorded sender session, explicitly addressed to the authenticated `kiros#…` session. Uses the existing `KIRABRIDGE_SESSION_FILE` for authentication. It runs one owned read-only Codex thread, or reuses the result already verified for that message. It acknowledges the original only after verifying the correlated Team reply. Output contains status and message IDs. |
| `kiros mcp tools`, `kiros mcp call TOOL [JSON]` | Lists the service's granted MCP tools, or calls one with a JSON object and prints the JSON reply. A reply with `error` exits 2. |

## KiraBridge connection

| Item | Behavior |
| --- | --- |
| Turn | `task_request` with `operation = "agent.execute"` and `{agent, prompt, cwd, timeout}` (300 s), plus `model` when chosen and `mcp_operations` / `local_tools` (true only with `file.write` or `file.mkdir`) when tools are on. The agent, its models and file operations come from `agent_inventory` (`selectable_models`, `tool_operations`), read once per process; task ID = idempotency key, then `task_get` every second until `completed`, `failed`, `blocked`, `unknown` or `cancelled`. After timeout + 60 s KirOS stops waiting with "outcome unknown"; nothing is sent again. |
| Approval | If KiraBridge reports `approval_required`, KirOS prints the local approval link once and keeps waiting. |
| Connection | `--principal` (default `kiros` once KiraBridge knows it, else `local`) through the KiraBridge config (`--bridge-config`, else `KIRABRIDGE_CONFIG` or the installed config), like `kirabridge team`. Missing config or credentials and an unreachable service print one line and exit 2, without paths or tokens. [Coordinator](../src/kiros/coordinator.py) |
| Untrusted text | Answers, model names, agent names and messages are printed with control characters escaped. |

## Configuration

| Item | Behavior |
| --- | --- |
| `~/.config/kiros/config.toml` | Optional, read-only. Keys: `model` (a model ID from KiraBridge's list), `tools` (true/false), `language`. `KIROS_CONFIG_HOME` (directory) or `XDG_CONFIG_HOME` relocate it. Flags override it; unknown keys or bad values exit 2; a group- or world-readable file prints a warning. |

## Desktop workspace

The macOS Family surface has a KirOS workspace for embedded CLI sessions. A team tab selects a saved configuration and layout. Its CLI tabs select individual sessions. The workspace offers a team editor, single, grid, horizontal, vertical and free arrangements, resizing, maximizing and detaching. A detached window uses the same terminal view and owned PTY. Closing that window returns the terminal to the workspace. Switching a team or the Family product leaves the running sessions available. Opening a saved configuration after an application restart restores its configuration and layout. Starting a CLI then creates a new process and session identity.

The left sidebar uses the selected team as context. The right sidebar shows work results. The Family controls handle sidebar visibility and sizing. Existing external Mac terminals are managed by KiraBridge. Interactive terminals accept the user's typed input. A native CLI completion or Team reply requires evidence from that CLI's supported interface. The `codex-once` command uses its own app-server process and does not attach it to an interactive PTY. [KirOS specification](SPEC.md) · [Family UI schema](https://github.com/landjunge/KiraBridge/blob/main/docs/UI-SCHEMA.md)

## Verification

Run `uv run --locked pytest -q` for the CLI, host probe and isolated KiraBridge Team tests. The Team test sends to one session, verifies the sibling session cannot read the request and reads the correlated response after acknowledgement. `uv run --locked kiros --version` and `uv run --locked kiros --help` need no KiraBridge service. [CLI tests](../tests/test_cli.py) · [Team pilot test](../tests/test_codex_team_once.py) · [CI workflow](../.github/workflows/ci.yml)
