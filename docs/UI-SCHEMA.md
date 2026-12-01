# KirOS UI schema

KirOS 0.1.0 exposes a terminal interface. The `kiros` executable and `python -m kiros.cli` share the [CLI entry point](../src/kiros/cli.py). The terminal application controls the window, scrolling and font. KirOS prints German by default and English with `--lang en` or `language = "en"` in the config; all user-facing strings come from the [text catalog](../src/kiros/i18n.py).

KirOS is the terminal chat of the tool family. Each turn is one KiraBridge `agent.execute` task; agents, keys, models, tools, approvals and the TollGate budget check belong to KiraBridge and TollGate. KirOS has no provider access, key, budget, tools or history of its own and writes no files.

## Terminal commands

| Entry | Behavior |
| --- | --- |
| `kiros --help` | Shows the prompt argument and the agent, principal, bridge-config and language flags, plus the subcommand list. `kiros --version` prints `kiros 0.1.0` without contacting KiraBridge. |
| `kiros "PROMPT"` | Sends one turn to the agent (`--agent`, config `agent`, default `openrouter`), waits for the task to end and prints the answer, then a footer `agent · model · tokens · cost · TollGate: decision` on stdout. Errors go to stderr; a failed task, an empty answer or an unreachable service exits 2; Ctrl-C exits 130 without resending. |
| `kiros` | Opens the `kiros>` prompt. Enter submits a nonempty line with the last 8 turns as context. `/quit`, Ctrl-D or Ctrl-C at the prompt closes the session. Ctrl-C during a turn stops waiting and returns to the prompt; the accepted task keeps running in KiraBridge. Line editing uses `readline`; no readline history file is kept. |
| `/agent [NAME]` | Shows the agent, or switches to a permitted one (checked against `agent_inventory`) and clears the context. |
| `/cost`, `/new`, `/help` | Show the session's summed tokens and reported cost, clear the context, or list the commands. |
| `kiros agents` | Lists `id (kind)` for each agent KiraBridge reports; agents this principal may not run are marked `(nicht freigegeben)` / `(not permitted)`. |
| `/send TEAM RECIPIENT TEXT`, `/inbox [TEAM]` | Send a team message or read the inbox or a team log, as the subcommands below. Usage errors print a usage line on stderr and keep the session open. |
| `kiros team send TEAM RECIPIENT TEXT`, `kiros team inbox [TEAM]` | Team channel of the local KiraBridge service. `send` prints the service's JSON reply; `inbox` prints one line per message (`[kind] sender -> recipient: body`, control characters escaped) or `Keine Nachrichten.` / `No messages.`; `--json` prints the raw reply. |
| `kiros mcp tools`, `kiros mcp call TOOL [JSON]` | Lists the service's granted MCP tools, or calls one with a JSON object and prints the JSON reply. A reply with `error` exits 2. |

## KiraBridge connection

| Item | Behavior |
| --- | --- |
| Turn | `task_request` with `operation = "agent.execute"` and `{agent, prompt, cwd, timeout}` (300 s), task ID = idempotency key, then `task_get` every second until `completed`, `failed`, `blocked`, `unknown` or `cancelled`. After timeout + 60 s KirOS stops waiting with "outcome unknown"; nothing is sent again. |
| Approval | If KiraBridge reports `approval_required`, KirOS prints the local approval link once and keeps waiting. |
| Connection | `--principal` (default `local`) through the KiraBridge config (`--bridge-config`, else `KIRABRIDGE_CONFIG` or the installed config), like `kirabridge team`. Missing config or credentials and an unreachable service print one line and exit 2, without paths or tokens. [Coordinator](../src/kiros/coordinator.py) |
| Untrusted text | Answers, model names, agent names and messages are printed with control characters escaped. |

## Configuration

| Item | Behavior |
| --- | --- |
| `~/.config/kiros/config.toml` | Optional, read-only. Keys: `agent` (KiraBridge agent name), `language`. `KIROS_CONFIG_HOME` (directory) or `XDG_CONFIG_HOME` relocate it. Flags override it; unknown keys or bad values exit 2; a group- or world-readable file prints a warning. |

## Desktop status and decisions

A graphical surface in the KiraBridge desktop app is planned; Agent Authority is the visual reference for it. [KirOS specification](SPEC.md)

## Verification

With the locked dependencies available, run `uv run --locked pytest -q` for the mocked chat, team and MCP tests. `uv run --locked kiros --version` and `uv run --locked kiros --help` need no KiraBridge service. [CLI tests](../tests/test_cli.py), [team, MCP and turn tests](../tests/test_coordinator.py), [CI workflow](../.github/workflows/ci.yml)
