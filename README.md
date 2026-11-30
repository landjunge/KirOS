# KirOS

**English** | [Deutsch](README.de.md)

KirOS is a terminal agent CLI with its own source repository. Distribution through the KiraBridge desktop installer is planned.

> The first S2/S3 CLI and its mock tests are merged. Desktop integration is pending.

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
uv run kiros key status
uv run kiros --model nvidia/nemotron-3-ultra-550b-a55b:free "Summarize this text"
uv run kiros --model deepseek/deepseek-v4.1-flash --allow-paid --max-cost 0.10 "Explain this error"
```

The REPL supports `/model [ID]`, `/cost`, `/new`, `/help`, and `/quit`. Ctrl-C cancels a running request and returns to the prompt; Ctrl-C at the empty prompt or Ctrl-D exits. In single-prompt mode Ctrl-C exits with status 130. It uses the pinned KiraBridge OpenRouter adapter and closed model list. Free models are the default. Paid use requires both `--allow-paid` and a positive `--max-cost` session ceiling. `kiros key status` lists each key source and which one a session would use. The key comes from the 4AllPass broker (with `FOURALLPASS_BROKER_TOKEN`), then the Keychain item `KiraBridge.OpenRouter`, then OpenCode `auth.json`; see [docs/BROKER.md](docs/BROKER.md). Key values stay in memory, out of command-line arguments, environment and output.

Output language is German by default; `--lang en` or `language = "en"` in the config switches to English. The optional read-only config `~/.config/kiros/config.toml` (`KIROS_CONFIG_HOME` or `XDG_CONFIG_HOME` override the location) accepts `default_model`, `max_cost`, `allow_paid`, `language` and `history`; command-line flags win, unknown keys or bad values exit with status 2, and a group- or world-readable file triggers a warning. Each session is logged to `~/.local/state/kiros/` (`XDG_STATE_HOME`; directory 0700, files 0600, one JSONL file per session) with secret patterns replaced by `[REDACTED]`; disable it with `--no-history` or `history = false`. Free models that are busy fall back to the other pinned free models; paid models never fall back. Answers are not streamed: the pinned KiraBridge adapter sends non-streaming requests.

The [UI schema](docs/UI-SCHEMA.md) records the available commands, terminal behavior and verification steps.

Planning lives in the ThreadDesk thread "KirOS Arbeiten". Family-wide decisions live in the Big Plan.

## License

Netzwerkpunkt Personal Use License 1.0 (see `LICENSE`).
