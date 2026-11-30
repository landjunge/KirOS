# KirOS UI schema

KirOS 0.1.0 exposes a terminal interface. The `kiros` executable and `python -m kiros.cli` share the [CLI entry point](../src/kiros/cli.py). The terminal application controls the window, scrolling and font. KirOS prints German by default and English with `--lang en` or `language = "en"` in the config; all user-facing strings come from the [text catalog](../src/kiros/i18n.py).

KirOS is the terminal chat of the tool family. Agents, their tools and approvals belong to KiraBridge; usage limits, budgets and the model list belong to TollGate; credentials to 4AllPass. KirOS has no tools, no ACP client, no worker role and no session history of its own.

## Terminal commands

| Entry | Behavior |
| --- | --- |
| `kiros --help` | Shows the prompt argument and the model, cost, paid and language flags, plus the subcommand list. `kiros --version` prints `kiros 0.1.0`. |
| `kiros "PROMPT"` | Runs one OpenRouter request. Prints the answer and a footer with model, token and cost information to stdout. Errors and incomplete-answer notices go to stderr. A failed or incomplete request exits with status 2. |
| `kiros` | Opens the `kiros>` prompt. Enter submits a nonempty line. `/quit`, Ctrl-D or Ctrl-C at the prompt closes the session. Ctrl-C during a request cancels it and returns to the prompt (a cancelled paid request reserves the remaining budget). Line editing uses `readline`; no readline history file is kept. |
| `kiros models` | Lists the allowed free and paid model IDs. |
| `kiros key status` | Shows one line per key source (4AllPass broker, Keychain, OpenCode `auth.json`, `OPENROUTER_API_KEY`) with its availability, then the source a session would use. It never shows a value or prefix and never sends an access request to 4AllPass. |
| `/model [ID]`, `/cost`, `/new`, `/help` | In the interactive session, show or set the model, show spending and remaining budget, clear conversation context while retaining the model and budget, or list these commands. |
| `/send TEAM RECIPIENT TEXT`, `/inbox [TEAM]` | Send a team message or read the inbox or a team log, as the subcommands below. Usage errors print a usage line on stderr and keep the session open. |
| `kiros team send TEAM RECIPIENT TEXT`, `kiros team inbox [TEAM]` | Team channel of the local KiraBridge service. `send` prints the service's JSON reply; `inbox` prints one line per message (`[kind] sender -> recipient: body`, control characters escaped) or `Keine Nachrichten.` / `No messages.`; `--json` prints the raw reply. |
| `kiros mcp tools`, `kiros mcp call TOOL [JSON]` | Lists the service's granted MCP tools, or calls one with a JSON object and prints the JSON reply. A reply with `error` exits 2. |

## KiraBridge connection

| Item | Behavior |
| --- | --- |
| Team channel and MCP | Connects with `--principal` (default `local`) through the KiraBridge config (`--bridge-config`, else `KIRABRIDGE_CONFIG` or the installed config) to the local service, like `kirabridge team`. Each `send` gets a fresh idempotency key. Missing config or credentials and an unreachable service print one line and exit 2, without paths or tokens. [Coordinator](../src/kiros/coordinator.py) |

## Configuration and key

| Item | Behavior |
| --- | --- |
| `~/.config/kiros/config.toml` | Optional, read-only. Keys: `default_model`, `max_cost`, `allow_paid`, `language`. `KIROS_CONFIG_HOME` (directory) or `XDG_CONFIG_HOME` relocate it. Flags override it; unknown keys or bad values exit 2; a group- or world-readable file prints a warning. |

Prompt commands and the interactive session obtain the key once at start, in the order 4AllPass broker, Keychain, OpenCode `auth.json`, then `OPENROUTER_API_KEY` only with `KIROS_ALLOW_ENV_KEY=1`. A 4AllPass refusal, an invalid broker reply or a missing key everywhere prints a German message to stderr and exits with status 2 before any provider request. [Key sourcing](../src/kiros/keys.py), [broker protocol](BROKER.md)

KirOS writes no files.

## Desktop status and decisions

A graphical surface in the KiraBridge desktop app is planned; Agent Authority is the visual reference for it. Model calls move to the TollGate gateway once it runs locally. [KirOS specification](SPEC.md)

## Verification

With the locked dependencies available, run `uv run --locked pytest -q` for the mocked command and provider tests. Use `uv run --locked kiros --help` and `uv run --locked kiros models` to inspect the entry point and model list without a provider request. [CLI tests](../tests/test_cli.py), [provider tests](../tests/test_provider.py), [key tests](../tests/test_keys.py), [team and MCP tests](../tests/test_coordinator.py), [CI workflow](../.github/workflows/ci.yml)
