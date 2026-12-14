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
| `kiros team overview TEAM [--json]`, `/overview TEAM` | Read-only via `team_get`, `team_session_get` and one `team_work_list` request with `compact=true` and `limit=50`. Preserves host order per member. A DE/EN notice marks `truncated=true`. No cursor follow-up or history fallback. Legacy hosts produce an update hint on stderr and exit 2. Shows coordinator, session state, assignment, blocker, dependencies, parent, evidence and explicit per-task `usage` and `budget` counters. No inferred totals. Terminal text is escaped and clipped. JSON includes the same selection, full references, `truncated`, session scope and `null` for unknown figures. A denied team session list falls back to the caller’s own session. No inbox read, acknowledgement or model call. |
| `kiros team inbox [TEAM] [--json]` | Reads the authenticated inbox or team log. It prints one line per message (`[kind] sender -> recipient: body`) or `Keine Nachrichten.` / `No messages.`. Session addresses appear when available. `--json` prints the raw reply. KiraBridge's receive hook applies to the inbox read. |
| `kiros team assign TEAM ASSIGNEE TITLE TEXT… [--parent WORK] [--key K]` | Queues work through the existing `team_work_create` tool, once. `ASSIGNEE` is a lower-case KiraBridge identity (`[a-z][a-z0-9_-]*`, 80 characters), `TITLE` 1–256 characters and `TEXT` 1–65536. Prints KiraBridge's reply. |
| `kiros team claim TEAM WORK [--key K]` | Acknowledges manually assigned work through `team_work_claim`. KiraBridge accepts it only from the manual assignee, so pass `--principal` as that identity (for example `--principal claude`). |
| `kiros team progress TEAM WORK TEXT… [--blocked] [--key K]` | Reports one printable single-line status (1–240 characters) through `team_work_progress`, or a temporary blocker with `--blocked`. It never ends the work. KiraBridge requires active, accepted work. |
| `kiros team complete TEAM WORK [TEXT…] [--failed] [--key K]` | Reports the result (up to 65536 characters, may be empty) through `team_work_complete`, or a failure with `--failed`. Put `--failed` after the text. The evidence stays an assignee report. |
| `kiros team coordinator status TEAM [--json]` | Reads `team_coordinator_status`: coordinator, revision, whether this identity may manage, the current session, a pending handoff and the eligible session candidates. |
| `kiros team coordinator handoff TEAM PRINCIPAL SESSION [--state TEXT] [--key K]` | Reads the status once, then offers that listed session (`PRINCIPAL`, `SESSION`; `SESSION` is the provider session id from the status, letters, digits and `. _ : -` starting with a letter or digit, at most 256 characters and no `#`, e.g. `claude-2`, checked against KiraBridge's `TeamCoordinatorHandoff` before any call) the coordinator role through `team_coordinator_handoff`, using the generation and revision just read. It sends nothing when the identity may not manage, a handoff is pending, the session is not exactly one listed candidate or the revision or generation is unreadable. The role changes only after the target accepts. |
| Retries for the six commands above | Every write is sent at most once with one idempotency key chosen before the call (`kiros-` plus a random id, or `--key`). Arguments are checked against KiraBridge's limits before any call. If the outcome cannot be read (transport failure, timeout, unreadable reply) KirOS prints that the result is unknown, shows the key and sends nothing again. Only the operator may repeat the exact request with `--key KEY`; KiraBridge then answers from its own record. A refusal from KiraBridge is final and prints its code. |
| `kiros team codex-once TEAM MESSAGE --codex PATH --workdir PATH` | Opt-in pilot for one explicitly selected, unacknowledged Team question or work message from a recorded sender session, explicitly addressed to the authenticated `kiros#…` session. Uses the existing `KIRABRIDGE_SESSION_FILE` for authentication. Held, withdrawn or archived requests and concurrent direct transfers are excluded. History is never polled for work. A new read-only Codex thread requires a one-shot host claim. Without it, KirOS reports no confirmed request and leaves it unacknowledged. Recovery reuses the result already verified for that message. It acknowledges the original only after verifying the correlated Team reply. Output contains status and message IDs. |
| `kiros mcp tools`, `kiros mcp call TOOL [JSON]` | Lists the service's granted MCP tools, or calls one with a JSON object and prints the JSON reply. A reply with `error` exits 2. |

## Session host (`kiros host`)

The portable host core manages saved teams, launch profiles, terminal layouts and owned CLI sessions. It reads and writes the same workspace document as the native Family surface, so the terminal and the app share one saved configuration. [Host core](../src/kiros/host.py) · [Session host](../src/kiros/host_session.py) · [Host commands](../src/kiros/host_commands.py)

| Entry | Behavior |
| --- | --- |
| `kiros host team list [--json]` | Lists saved teams (`id  name  (N profiles)`), or the raw team objects with `--json`. |
| `kiros host team create NAME [--thread ID] [--bridge-team ID]` | Creates a team and selects it; prints its id. `--thread` links a ThreadDesk thread, `--bridge-team` a KiraBridge team. |
| `kiros host team edit TEAM [--name N] [--thread ID\|none] [--bridge-team ID\|none]` | Renames a team or changes its links; `none` clears a link. `TEAM` is an id or name. |
| `kiros host team delete TEAM` / `team select TEAM` | Deletes a team (selection moves to the first remaining) or selects one. |
| `kiros host member roles [--bridge-config FILE] [--json]` | Shows tasks, permissions, tools and communication for each selectable KiraBridge role. `--bridge-config` includes the operator's product references from `roles.products.kiros`. With an older KiraBridge facade, only the existing `coordinator` and `worker` IDs are known and `--json` returns `profiles: null`. |
| `kiros host member add TEAM --cli CLI [--model M] [--role ROLE] [--name N]` | Adds a launch profile and a layout slot, then prints the member id. `CLI` is `codex`, `claude`, `qwen`, `grok` or `kiros`. `ROLE` defaults to `worker` and must be selectable in the catalog when the facade provides it. A team has at most one coordinator. |
| `kiros host member list TEAM [--json]` / `member remove TEAM MEMBER` | Lists profiles, or removes a profile and its layout slots. |
| `kiros host overview [TEAM] [--json]` | Read-only table per saved profile for one team or all teams: profile, CLI, role, state, session id, pid and generation. The state comes only from the saved workspace and the session registry. `running` needs a record for exactly this team and profile with a positive pid, a generation that matches the pid for a KirOS-owned session, a live process and a process age that matches the record within 5 seconds, older or younger (a reused pid is not accepted). The pid must be an integer from 1 to 2147483647, the start time a finite number, and the record must name a known CLI equal to the profile's and an owner of `python` or `swift`. Its id must be a local identity `<cli>#<n>` of that same CLI, and its bridge session must be absent (a command session) or equal to the id; a record such as `cli=codex`, `id=codex#1`, `bridge_session=claude#99` is `unknown`. Two live records that claim one identity are both `unknown`, except command sessions without a bridge session in different teams, which are numbered per team and may share an id. `starting` is a reservation (`starting` or `launching`). `free` means that no live record can belong to the profile, or that a KirOS-owned child is verifiably gone. Everything else is `unknown` and is never shown as free: missing, out-of-range or mismatched pid or generation, a non-finite or future start time, an unreadable or non-finite process age, a foreign holder whose pid is gone, another CLI, an unknown owner, a malformed id or a contradicting or duplicated bridge session in the record, several live records for one profile, a live record without a usable team or profile that could be this CLI's, any defective live row (not an object, no id, unknown CLI, no state; this makes every profile unknown), and a registry that is unreadable or not a list. Records that match no saved profile are listed as `unattributed`. The command never starts, stops, reconciles or rewrites a session. It needs `ps` and works on macOS and Linux without KiraBridge. [Overview source](../src/kiros/host_overview.py) · [Tests](../tests/test_host_overview.py) |
| `kiros host layout show TEAM [--json]` | Shows the mode and the computed canvas fraction per slot (`x,y,width,height` in 0..1, `*` marks visible). |
| `kiros host layout mode TEAM MODE` | Sets `single`, `grid`, `horizontal`, `vertical` or `free`. |
| `kiros host layout select TEAM PANE` | Puts the single view on one slot. |
| `kiros host layout resize TEAM PANE [--weight F] [--frame x,y,w,h]` | Sets a split weight (horizontal/vertical) or a free frame. Weights are finite and > 0; frames must fit the canvas. |
| `kiros host layout maximize TEAM PANE\|none` | Maximizes one slot or clears it. Other slots keep their sessions; only the presentation collapses. |
| `kiros host session start TEAM MEMBER [--workdir DIR] [--command CMD]` | Starts one owned CLI process and prints its status JSON (`id`, `pid`, `generation`, `owner`, `state`). Only a confirmed running session can be returned as an existing session. A pending or unconfirmed start blocks another launch with exit code 2. The KiraBridge gateway issues the session ID for normal starts. `--command` hosts an explicit command under a host-allocated `<cli>#<n>` (per team, never reused). |
| `kiros host session list [TEAM] [--json]` | Lists session records with their owners. Filtering by team finds native and CLI records across UUID letter case. Owned processes that are gone are reconciled to `ended`. |
| `kiros host session status SESSION` / `read SESSION [--tail N]` / `write SESSION TEXT` | Shows state/process/identity, reads recent terminal output, or sends input. |
| `kiros host session resize SESSION --rows R --cols C` | Sets the PTY window size. |
| `kiros host session detach SESSION` / `attach SESSION` | Marks the terminal detached to its own window or re-attached. The same pid and generation keep running; nothing restarts. |
| `kiros host session stop SESSION` | Ends the session (SIGTERM, then SIGKILL after a bounded wait). |
| `kiros host session register --id ID --cli CLI --team TEAM --member MEMBER [--owner swift\|python] [--pid N] [--generation G] [--bridge-session ID]` | Records an externally owned session (the native surface) under its canonical identity in the shared registry. The owner keeps the PTY; the registry only shares the identity. |
| `kiros host session unregister SESSION` | Drops a session registration after its owner released it. |

The role catalog reads the local KiraBridge facade without starting the service or a session. KirOS offers team-scoped `coordinator` and `worker` roles marked selectable by KiraBridge. Global roles such as the housekeeper are excluded. Existing saved role IDs remain readable. The profile text describes roles and leaves execution permissions with the existing KiraBridge authorization.

Layout, team and selection changes never restart a running session. A detached supervisor keeps one session alive across CLI invocations and serves a local socket; closing a detached window re-attaches the same session. Only an explicit stop or the child exiting ends it. External Mac terminals stay with KiraBridge; the host launches only its own CLI processes.

**Shared session identity.** The native surface and the Python host share one registry (`sessions.json`) and one canonical identity per team member. The KiraBridge `kiros_workspace` gateway issues the `cli#N` identity and records the owner (`swift` or `python`). A gateway claim without a process reserves the member. An explicit native owner registration can report a running session without publishing a PID. Older PID-less native records without this confirmation remain reserved until the owner reports again or releases them. Python sessions require a matching supervisor status, PID and generation. PTY control stays with the owner.

**Start reservations.** The Python host assigns a unique `reservation_id` to each attempt. Only the matching supervisor can change `starting` to `launching` before creating a child. Cancellation competes for the same transition under the registry lock. If cancellation wins, a late supervisor cannot launch. A local command can then end immediately. For an issued identity, only a matching positive `session_end` response releases the reservation as `ended`. An unknown issue outcome appears as an `unconfirmed` local `pending-…` entry. A failed end confirmation leaves the issued ID `unconfirmed`. Neither timeout nor a missing PID releases a member. Check the owner before manual removal. A supervisor that already claimed the launch may still publish its running generation after the caller times out.

| Item | Behavior |
| --- | --- |
| Workspace document | `~/.config/kirabridge/kiros-workspace.json`, `{version: 1, workspace: {teams, selectedTeamID}}`; `KIROS_WORKSPACE_FILE` or `XDG_CONFIG_HOME` relocate it. Private (0600, owner-only), atomic replace, lock sidecar and optimistic concurrency: a concurrent change aborts the save. Same schema and rules as the native store. |
| Session state | Registry and terminal logs under `XDG_STATE_HOME/kiros` (`sessions.json`, `sessions/<id>.log`, `<id>.err.log`). IPC sockets live in a short runtime dir (`KIROS_RUNTIME_DIR`, else `XDG_RUNTIME_DIR/kiros`, else the state sessions dir) because macOS caps AF_UNIX paths at 104 bytes. |
| Errors | Invalid names, frames, weights, unknown teams/profiles/slots/sessions and an unreachable supervisor print one line and exit 2. |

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

On macOS, the native KiraBridge workspace opens `native/KirOS.app` from the active release. The separate window uses the same saved teams and layouts and participates in the Family window magnet. Each explicit CLI start checks the active runtime. Switching releases leaves an older running window open. Rolling back the active release selects its bundled app for subsequent launches. Check the target of any preserved `kiros` CLI launcher separately.

The Tauri console’s Family Dock uses the Family broker. KirOS is an optional sixth target. Without a KirOS registration, the Dock reports that the app is unavailable even if a versioned bundle exists. [Desktop build and controls](https://github.com/landjunge/KiraBridge/blob/ac9f33c8d11a853bf8d52443c2aa34ce3f3eb9e1/docs/UI-SCHEMA.md#kiros-team-workspace)

The macOS Family surface has a KirOS workspace for embedded CLI sessions. A team tab selects a saved configuration and layout. Its CLI tabs select individual sessions. The workspace offers a team editor, single, grid, horizontal, vertical and free arrangements, resizing, maximizing and detaching. A detached window uses the same terminal view and owned PTY. Closing that window returns the terminal to the workspace. Switching a team or the Family product leaves the running sessions available. Opening a saved configuration after an application restart restores its configuration and layout. Starting a CLI then creates a new process and session identity.

The left sidebar uses the selected team as context. The right sidebar shows work results. The Family controls handle sidebar visibility and sizing. Existing external Mac terminals are managed by KiraBridge. Interactive terminals accept the user's typed input. A native CLI completion or Team reply requires evidence from that CLI's supported interface. The `codex-once` command uses its own app-server process and does not attach it to an interactive PTY. The native surface and the portable `kiros host` core share one workspace document; the host core provides the same team, layout and session-identity model headlessly and for other platforms. [KirOS specification](SPEC.md) · [Family UI schema](https://github.com/landjunge/KiraBridge/blob/main/docs/UI-SCHEMA.md)

## Verification

Run `uv run --locked pytest -q` for the CLI, host probe, isolated KiraBridge Team, workspace host and owned-session tests. The Team test sends to one session, verifies the sibling session cannot read the request and reads the correlated response after acknowledgement. The host tests cover the saved workspace (validation, optimistic concurrency, layout frames for every mode) and owned PTY sessions: one process and identity survive layout, team, maximize, detach and re-attach changes, and a detached supervisor serves start/read/write/resize/detach/stop across CLI invocations. `uv run --locked kiros --version` and `uv run --locked kiros --help` need no KiraBridge service. [CLI tests](../tests/test_cli.py) · [Team pilot test](../tests/test_codex_team_once.py) · [Host tests](../tests/test_host.py) · [Session tests](../tests/test_host_session.py) · [CI workflow](../.github/workflows/ci.yml)


### Host contract required for a new `codex-once` turn

The proposed async `kirabridge.kiros_api.claim_team_turn(pool, **binding)` must use
the authenticated session on the existing connection. The binding contains
`team_id`, `message_id`, `sender_session`, `recipient_session`, `body_sha256`
(UTF-8), the queue entry's `revision` and a fresh client `nonce`. Only the exact
binding plus `state="newly_claimed"` authorizes one new turn.

The host must atomically consume an unused grant issued for this specific new
request at handoff. Never mint a grant from history or a claim attempt. Reject
failed, ambiguous, withdrawn, held, archived, already claimed or acknowledged
requests and mismatched sessions or revisions. Concurrent callers must never
both succeed. A lost response cannot authorize a retry. The claim itself does
not acknowledge the message. Neither tested rc88 host exports this capability.
