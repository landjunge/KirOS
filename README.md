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

The REPL supports `/model [ID]`, `/cost`, `/new`, and `/quit`. It uses the pinned KiraBridge OpenRouter adapter and closed model list. Free models are the default. Paid use requires both `--allow-paid` and a positive `--max-cost` session ceiling. `kiros key status` lists each key source and which one a session would use. The key comes from the 4AllPass broker (with `FOURALLPASS_BROKER_TOKEN`), then the Keychain item `KiraBridge.OpenRouter`, then OpenCode `auth.json`; see [docs/BROKER.md](docs/BROKER.md). Key values stay in memory, out of command-line arguments, environment and output.

The [UI schema](docs/UI-SCHEMA.md) records the available commands, terminal behavior and verification steps.

Planning lives in the ThreadDesk thread "KirOS Arbeiten". Family-wide decisions live in the Big Plan.

## License

Netzwerkpunkt Personal Use License 1.0 (see `LICENSE`).
