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

> KirOS is the terminal chat of the tool family. Every turn goes to a KiraBridge agent; KiraBridge brings the agents, their keys, models, tools and approvals, and asks TollGate before each run. KirOS has no provider access, key or budget of its own.

## Use

```sh
uv sync --locked
uv run kiros
uv run kiros "Explain this error"
uv run kiros --agent qwen "Review this diff"
uv run kiros agents
uv run kiros team send TEAM codex "Status: done" --kind result
uv run kiros team inbox [TEAM]
uv run kiros mcp tools
```

Each prompt becomes one `agent.execute` task for the chosen agent (default `openrouter`; `--agent`, `agent = "..."` in the config or `/agent NAME`). KirOS waits for the task to end and prints the answer and a footer with agent, model, tokens, reported cost and TollGate's decision. A task that needs approval prints the local approval link. Ctrl-C stops waiting; a task KiraBridge already accepted keeps running there and is never sent twice. `kiros agents` lists the agents KiraBridge reports and marks the ones this principal may not use.

The REPL supports `/agent [NAME]`, `/cost`, `/new`, `/send`, `/inbox`, `/help`, and `/quit`. The conversation context (last 8 turns) is sent with each prompt; switching the agent clears it. KirOS writes no files.

`kiros team send/inbox`, `/send`, `/inbox`, `kiros agents` and `kiros mcp tools/call` use the same authenticated connection to the local KiraBridge service as `kirabridge team` (`--principal`, default `local`; `--bridge-config`).

Output language is German by default; `--lang en` or `language = "en"` in the config switches to English. The optional read-only config `~/.config/kiros/config.toml` (`KIROS_CONFIG_HOME` or `XDG_CONFIG_HOME` override the location) accepts `agent` and `language`; command-line flags win, unknown keys or bad values exit with status 2, and a group- or world-readable file triggers a warning.

The [UI schema](docs/UI-SCHEMA.md) records the available commands, terminal behavior and verification steps.

## License

Netzwerkpunkt Personal Use License 1.0 (see [LICENSE](LICENSE)).
