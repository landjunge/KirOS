# KirOS UI schema

KirOS 0.1.0 exposes a terminal interface. The `kiros` executable and `python -m kiros.cli` share the [CLI entry point](../src/kiros/cli.py). The terminal application controls the window, scrolling and font. KirOS prints German by default and English with `--lang en` or `language = "en"` in the config; all user-facing strings come from the [text catalog](../src/kiros/i18n.py).

## Terminal commands

| Entry | Behavior |
| --- | --- |
| `kiros --help` | Shows the prompt argument and the model, cost, paid, tools, approval, history and language flags, plus the subcommand list. `kiros --version` prints `kiros 0.1.0`. |
| `kiros "PROMPT"` | Runs one OpenRouter request. Prints the answer and a footer with model, token and cost information to stdout. Errors and incomplete-answer notices go to stderr. A failed or incomplete request exits with status 2. |
| `kiros` | Opens the `kiros>` prompt. Enter submits a nonempty line. `/quit`, Ctrl-D or Ctrl-C at the prompt closes the session. Ctrl-C during a request cancels it and returns to the prompt (a cancelled paid request reserves the remaining budget). Line editing uses `readline`; no readline history file is kept. |
| `kiros models` | Lists the allowed free and paid model IDs; tool-capable models are marked `(tools)`. |
| `kiros models sync` | Reads OpenRouter's public catalog (no key, bounded to 4 MiB) and prints `ok`, `MISSING`, `NO LONGER FREE`, `OVER THE PRICE CEILING` (USD per 1M tokens) or `TOOLS GONE` per pinned model, a note for pinned models that now offer tools, and up to 10 unpinned free tool-capable models. Adopts nothing. Exit 0 all fine, 1 a problem, 2 catalog unreachable or invalid. [Model sync](../src/kiros/models.py) |
| `kiros key status` | Shows one line per key source (4AllPass broker, Keychain, OpenCode `auth.json`, `OPENROUTER_API_KEY`) with its availability, then the source a session would use. It never shows a value or prefix and never sends an access request to 4AllPass. |
| `/model [ID]`, `/cost`, `/new`, `/help` | In the interactive session, show or set the model, show spending and remaining budget, clear conversation context while retaining the model and budget, or list these commands. |
| `/tools on\|off` | Turns agent tools on or off for the rest of the session. `on` needs a tool-capable model and prints the working-directory root. |
| `/send TEAM RECIPIENT TEXT`, `/inbox [TEAM]`, `/acp AGENT PROMPT` | Send a team message, read the inbox or a team log, or run one ACP turn, as the subcommands below. Usage errors print a usage line on stderr and keep the session open. |
| `kiros worker --json` | Reads one prompt from stdin, prints JSON lines on stdout and exits 0 on success, 2 otherwise. Diagnostics and tool lines go to stderr. |
| `kiros team send TEAM RECIPIENT TEXT`, `kiros team inbox [TEAM]` | Team channel of the local KiraBridge service. `send` prints the service's JSON reply; `inbox` prints one line per message (`[kind] sender -> recipient: body`, control characters escaped) or `Keine Nachrichten.` / `No messages.`; `--json` prints the raw reply. |
| `kiros mcp tools`, `kiros mcp call TOOL [JSON]` | Lists the service's granted MCP tools, or calls one with a JSON object and prints the JSON reply. A reply with `error` exits 2. |
| `kiros acp AGENT [PROMPT] [--auto-approve]` | Drives an ACP agent (`qwen`, `claude`, `codex` or an absolute path). With a prompt: one turn. Without: one turn per input line (`acp> ` on a terminal), `/quit` or Ctrl-D ends. The answer text of each turn goes to stdout; a stop reason other than `end_turn` is noted on stderr and exits 2. |

## Agent tools

| Item | Behavior |
| --- | --- |
| Enabling | Off by default. `--tools`, `tools = true` in the config or `/tools on`. Only tool-capable models (`kiros models`) may use them; otherwise KirOS refuses before sending (exit 2 at start). [Tool host](../src/kiros/tools.py) |
| Read-only tools | `list_directory`, `read_file`, `search_text` run without a prompt, inside the working directory at start only; paths that leave it (also through symlinks) return an error to the model. Tool results (file contents, command output) are sent to the model provider. |
| Writes and commands | `write_file`, `edit_file` print the path, line counts and the full unified diff; `run_command` prints the directory and the full command. Control and invisible characters are shown escaped (`\u001b`). The prompt `Ausführen? [j/N]` / `Run it? [y/N]` is printed on stderr and reads one line from stdin; only `j`, `ja`, `y`, `yes` approve, anything else or Ctrl-D denies. Ctrl-C at the prompt or during a command cancels the request (a running command is killed). |
| Piped input | Writes and commands are denied without asking; a note on stderr says so. `--auto-approve` approves every write and command, prints each summary and `(automatisch freigegeben …)`. It is a flag only, not a config key. |
| Display | One stderr line per call, `» TOOL TARGET`, with `(abgelehnt)`/`(denied)` or `(Fehler)`/`(error)` appended when it did not run. Tool calls (tool, target, status) are added to the session history record, secret patterns redacted, also when the request fails afterwards. |
| Limits | Commands: minimal environment (`PATH`, `HOME`, `USER`, `LOGNAME`, `SHELL`, `LANG`, `LC_*`, `TERM`, `TMPDIR`, `TZ`; secret-looking names dropped), 60 s timeout, 12 KB output. KiraBridge's tool loop: at most 16 tools, 32 KiB per tool result, 8 model turns and 16 tool calls per prompt, a 10-minute deadline for the whole prompt including approval waits, paid cost reserved per turn against the session ceiling. A limit hit ends the prompt with `Anfrage fehlgeschlagen (CODE)`. |

The default model is `particle-ai/particle-1:free` (free, tool-capable). Turning tools on with a free model that has none switches to the default model with a notice; an explicit `--model` or `/model` without tools is refused, and paid models are never swapped. `--model` selects from the fixed model list. Paid use requires both `--allow-paid` and a positive `--max-cost` in USD per process. An unconfirmed paid outcome reserves the remaining budget. A paid request that would exceed the remaining session ceiling is refused before it is sent. Free models fall back to the other pinned free models when busy; paid models never fall back. Provider errors (rate limit, authentication, payment) are shown with a hint, never with raw provider text. Single-prompt mode exits with 130 on Ctrl-C. Conversation context and usage counters are held in memory for the process lifetime. [Session state](../src/kiros/session.py)

## Worker and coordinator

| Item | Behavior |
| --- | --- |
| Worker protocol | Every stdout line is JSON with `"kiros_worker": "1"`: first `{"type": "started"}`, last exactly one `{"type": "result", "success", "text", "model", "prompt_tokens", "completion_tokens", "reported_cost_usd"}`; failures add `error` (a catalog key such as `key.unavailable`). KiraBridge's agent kind `kiros` reads this protocol. [Worker](../src/kiros/worker.py) |
| Worker grants | Free models only unless `--allow-paid --max-cost`. No tools without `--tools`; with `--tools` reads run, writes and commands only with `--auto-approve`; nothing is ever asked on the terminal. KiraBridge passes `--tools --auto-approve` only when Core granted `local_tools`. No session history is written. |
| Completion hook | `--board BOARD --order-entry ENTRY [--task-id ID] [--workspace DIR] [--actor NAME]` records `completed` or `failed` with a one-line summary via KiraBridge `record_completion` (no next-task claim). The result line then carries `completion` (`entry_id`, `content_sha256`, `storage_confirmed`). A refused or unconfirmed write sets `success: false` and `completion_error`. Without `--workspace` the ThreadDesk workspace comes from the KiraBridge config. |
| Team channel and MCP | Connects with `--principal` (default `local`) through the KiraBridge config (`--bridge-config`, else `KIRABRIDGE_CONFIG` or the installed config) to the local service, like `kirabridge team`. Each `send` gets a fresh idempotency key. Missing config or credentials and an unreachable service print one line and exit 2, without paths or tokens. [Coordinator](../src/kiros/coordinator.py) |
| ACP | One agent process and one ACP v1 session per command; at most 50 turns, 300 s per turn (`--timeout`), 64 KiB answer text per turn, protocol lines up to 1 MiB. `qwen` starts with `--approval-mode default`; after `session/new` KirOS sets the asking session mode with `session/set_mode` (`qwen`/`claude`: `default`, `codex`: `read-only`) and refuses a known agent that does not offer it (`acp.mode_missing`), so each agent asks before writes and commands. An agent given as a path keeps its own mode. Closing the session ends the agent's whole process group (helpers included), bounded in time. The agent gets no file or terminal capability from KirOS and a minimal environment; it uses its own tools in the current directory. A timeout counts approval waits. A timeout sends `session/cancel` and ends with `ACP-Sitzung abgebrochen (agent_interrupted)`; the prompt is never resent. [ACP session](../src/kiros/acp.py) |

## ACP permission requests

| Item | Behavior |
| --- | --- |
| Display | Each `session/request_permission` prints `ACP-Agent AGENT möchte ein Werkzeug nutzen: TITLE` / `ACP agent AGENT wants to use a tool: TITLE`, then `Art:`/`Kind:`, one `Pfad:`/`Path:` line per location (at most 20, `path:line`), and `Eingabe:`/`Input:` with the raw input as JSON (at most 8000 characters, the rest counted). Agent text is escaped (`\u001b`, `\n` in one-line fields) and each field is cut at 300 characters. [ACP session](../src/kiros/acp.py) |
| Approval | Same prompt as agent tools: `Ausführen? [j/N]` / `Run it? [y/N]` on stderr; only `j`, `ja`, `y`, `yes` approve. Yes selects the agent's `allow_once` option; no, empty, Ctrl-D or Ctrl-C selects `reject_once` (or `cancelled` if none is offered) and the turn continues. `allow_always` and `reject_always` are never selected. A request without an `allow_once` option, or for another session, is rejected without asking. |
| Piped input | Every request is rejected without asking and without reading stdin. `--auto-approve` selects `allow_once` for every request, prints each summary and `(automatisch freigegeben …)`. The REPL command `/acp` takes no `--auto-approve`; it asks on a terminal. |
| Display line | One stderr line per request, `» acp AGENT TITLE (freigegeben)` / `(allowed)` or `(abgelehnt)` / `(denied)`. |

## Configuration and history

| Item | Behavior |
| --- | --- |
| `~/.config/kiros/config.toml` | Optional, read-only. Keys: `default_model`, `max_cost`, `allow_paid`, `language`, `history`, `tools`. `KIROS_CONFIG_HOME` (directory) or `XDG_CONFIG_HOME` relocate it. Flags override it; unknown keys or bad values exit with status 2; group- or world-readable files warn on stderr. [Config loader](../src/kiros/config.py) |
| `~/.local/state/kiros/` | One JSONL file per session (time, model, prompt, answer, tokens, cost, tool calls), directory 0700, files 0600, `XDG_STATE_HOME` honored. Secret patterns become `[REDACTED]`. `--no-history` or `history = false` turns it off. [History writer](../src/kiros/history.py) |

Prompt commands and the interactive session obtain the key once at start, in the order 4AllPass broker, Keychain, OpenCode `auth.json`, then `OPENROUTER_API_KEY` only with `KIROS_ALLOW_ENV_KEY=1`. A 4AllPass refusal, an invalid broker reply or a missing key everywhere prints a German message to stderr and exits with status 2 before any provider request. [Key sourcing](../src/kiros/keys.py), [broker protocol](BROKER.md)

## Desktop status and decisions

KiraBridge desktop distribution and graphical embedding are planned. Track delivery and implementation in ThreadDesk **KirOS Arbeiten** `93f71033d45f` (entries `468dbf971aa1` and `320dc8cd5267`). The Big Plan decision `7fb455b083f7:cd7aae5362cd` names Agent Authority as the Family visual reference for graphical surfaces. [KirOS specification](SPEC.md)

## Verification

With the locked dependencies available, run `uv run --locked pytest -q` for the mocked command and provider tests. Use `uv run --locked kiros --help` and `uv run --locked kiros models` to inspect the entry point and model list without a provider request. [CLI tests](../tests/test_cli.py), [provider tests](../tests/test_provider.py), [key tests](../tests/test_keys.py), [tool tests](../tests/test_tools.py), [worker tests](../tests/test_worker.py), [team and MCP tests](../tests/test_coordinator.py), [ACP tests](../tests/test_acp.py), [model sync tests](../tests/test_models_sync.py), [K1 acceptance](../tests/test_k1_acceptance.py), [CI workflow](../.github/workflows/ci.yml)
