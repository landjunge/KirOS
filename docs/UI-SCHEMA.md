# KirOS UI schema

KirOS 0.1.0 exposes a terminal interface. The `kiros` executable and `python -m kiros.cli` share the [CLI entry point](../src/kiros/cli.py). The terminal application controls the window, scrolling and font. KirOS prints German by default and English with `--lang en` or `language = "en"` in the config; all user-facing strings come from the [text catalog](../src/kiros/i18n.py).

## Terminal commands

| Entry | Behavior |
| --- | --- |
| `kiros --help` | Shows the prompt argument and the model, cost, paid, history and language flags. |
| `kiros "PROMPT"` | Runs one OpenRouter request. Prints the answer and a footer with model, token and cost information to stdout. Errors and incomplete-answer notices go to stderr. A failed or incomplete request exits with status 2. |
| `kiros` | Opens the `kiros>` prompt. Enter submits a nonempty line. `/quit`, Ctrl-D or Ctrl-C at the prompt closes the session. Ctrl-C during a request cancels it and returns to the prompt (a cancelled paid request reserves the remaining budget). Line editing uses `readline`; no readline history file is kept. |
| `kiros models` | Lists the allowed free and paid model IDs. |
| `kiros key status` | Shows one line per key source (4AllPass broker, Keychain, OpenCode `auth.json`, `OPENROUTER_API_KEY`) with its availability, then the source a session would use. It never shows a value or prefix and never sends an access request to 4AllPass. |
| `/model [ID]`, `/cost`, `/new`, `/help` | In the interactive session, show or set the model, show spending and remaining budget, clear conversation context while retaining the model and budget, or list these commands. |

The default model is `nvidia/nemotron-3-ultra-550b-a55b:free`. `--model` selects from the fixed model list. Paid use requires both `--allow-paid` and a positive `--max-cost` in USD per process. An unconfirmed paid outcome reserves the remaining budget. A paid request that would exceed the remaining session ceiling is refused before it is sent. Free models fall back to the other pinned free models when busy; paid models never fall back. Provider errors (rate limit, authentication, payment) are shown with a hint, never with raw provider text. Single-prompt mode exits with 130 on Ctrl-C. Conversation context and usage counters are held in memory for the process lifetime. [Session state](../src/kiros/session.py)

## Configuration and history

| Item | Behavior |
| --- | --- |
| `~/.config/kiros/config.toml` | Optional, read-only. Keys: `default_model`, `max_cost`, `allow_paid`, `language`, `history`. `KIROS_CONFIG_HOME` (directory) or `XDG_CONFIG_HOME` relocate it. Flags override it; unknown keys or bad values exit with status 2; group- or world-readable files warn on stderr. [Config loader](../src/kiros/config.py) |
| `~/.local/state/kiros/` | One JSONL file per session (time, model, prompt, answer, tokens, cost), directory 0700, files 0600, `XDG_STATE_HOME` honored. Secret patterns become `[REDACTED]`. `--no-history` or `history = false` turns it off. [History writer](../src/kiros/history.py) |

Prompt commands and the interactive session obtain the key once at start, in the order 4AllPass broker, Keychain, OpenCode `auth.json`, then `OPENROUTER_API_KEY` only with `KIROS_ALLOW_ENV_KEY=1`. A 4AllPass refusal, an invalid broker reply or a missing key everywhere prints a German message to stderr and exits with status 2 before any provider request. [Key sourcing](../src/kiros/keys.py), [broker protocol](BROKER.md)

## Desktop status and decisions

KiraBridge desktop distribution and graphical embedding are planned. Track delivery and implementation in ThreadDesk **KirOS Arbeiten** `93f71033d45f` (entries `468dbf971aa1` and `320dc8cd5267`). The Big Plan decision `7fb455b083f7:cd7aae5362cd` names Agent Authority as the Family visual reference for graphical surfaces. [KirOS specification](SPEC.md)

## Verification

With the locked dependencies available, run `uv run --locked pytest -q` for the mocked command and provider tests. Use `uv run --locked kiros --help` and `uv run --locked kiros models` to inspect the entry point and model list without a provider request. [CLI tests](../tests/test_cli.py), [provider tests](../tests/test_provider.py), [key tests](../tests/test_keys.py), [CI workflow](../.github/workflows/ci.yml)
