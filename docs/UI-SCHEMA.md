# KirOS UI schema

The KirOS Family workspace hosts its own CLI sessions. The bundled `kiros` executable still provides an API chat and commands for Team and MCP. `python -m kiros.cli` shares the [CLI entry point](../src/kiros/cli.py). German is the default output language. Use `--lang en` or set `language = "en"` in the config for English. [Text catalog](../src/kiros/i18n.py)

Each chat turn is one `agent.execute` task for the active KiraBridge API profile. OpenRouter is the default when configured and authorized. Keys, the model list, file tools, approvals and the TollGate budget check come through KiraBridge. Chat history stays in the running process. The separate Codex pilot stores task evidence locally. [Specification](SPEC.md) · [Codex pilot](CODEX-HOST.md)

## OpenRouter account setup

The CLI and Family controls use the same [account command](../src/kiros/accounts.py).
The local owner chooses a name and one source. Use 1–64 ASCII letters, digits,
dots, underscores or hyphens, beginning with a letter or digit. The prefix
`sk-` is reserved for keys. Adding an existing name returns `account_exists`
without reading the clipboard.

| Control | CLI | Effect |
| --- | --- | --- |
| Vault choices | `kiros account choices` | List the unambiguous account names that KiraBridge confirms in TollGate. |
| Aus 4AllPass auswählen | `kiros account add --provider openrouter --account NAME --source 4allpass [--reference REF]` | Select a listed account by name or register an explicit public `4allpass:` reference with 64 lowercase hexadecimal digits. This leaves approval with the vault. |
| Aus Zwischenablage übernehmen | `kiros account add --provider openrouter --account NAME --source clipboard` | Read one OpenRouter key via the desktop clipboard and store it in macOS Keychain or Linux Secret Service. Requires no 4AllPass installation. |
| Accounts | `kiros account list` | Return the configured names, providers, sources and references. |
| Storage status | `kiros account status --account NAME` | Return `local_available` as a boolean for local storage or null for a vault entry. This check makes no provider request. |

The desktop launcher can invoke `python -IB -m kiros.accounts` with the same
subcommands. Success returns JSON with `status` set to `ok`. An error returns a
fixed code and exit status 2. A successful import confirms local setup only.
The owner-only metadata directory uses mode 0700 and the metadata file uses
0600. Neither includes key material. Linux passes the key to `secret-tool`
through stdin. macOS uses the native Security framework.

`--api PROFILE` continues to select the exact Bridge alias. For a local direct
worker the account name, `access_id` and final component of
`kiros:openrouter:NAME` must match. KirOS checks the local registration and the
approved Bridge lane and route. An automatic model change or second credential
source invalidates direct admission. Existing protected 4AllPass lanes work
without local enrollment. The two sources never substitute for each other.

## Owner-reviewed vault model route (source only)

`kiros vault request --model MODEL` reads a bounded prompt from stdin and writes
one private request to the separately provisioned owner gate. Its ID is shown;
the request has not dispatched yet. In 4AllPass, choose a verified OpenRouter
entry and use **KirOS CLI – Einzelauftrag** to load that request ID, read its
exact model and prompt, then explicitly approve it. `kiros vault status ID`
reads the confirmed receipt or reports pending/unconfirmed without replay.
Only two free model IDs are supported initially. No tools or automatic approval.
The native vault transport binds the reviewed payload and requires TollGate
reservation, dispatch and matching generation settlement before receipt.
The existing housekeeper grant cannot be used; no OpenCode fallback. The route
requires its own configured account binding and TollGate project/workflow,
not created by these commands. The native source awaits a later package and
live owner acceptance; no provider call has been made in fixtures.

## Terminal commands

Plain input remains local even if an inbox item has the same body. A Team note must resolve to one active message with matching sessions and a single-use claim before acknowledgement. Unconfirmed routes stop. Legacy ticket-only routing cannot provide this proof.

Addressed requests receive an isolated transcript per turn. Switching API profiles clears the local transcript. A rejected switch keeps the current context. Usage totals remain cumulative. If interrupted during origin lookup, the client stops. If interrupted while waiting, the remote outcome remains unknown.

Before launching Codex for an addressed request, the client requires a one-shot claim on the same connection. The proof must match both sessions, team, message, body digest, queue revision and nonce. A missing capability or ambiguous reply stops before launch or acknowledgement. Inspect the host record before any further action.

The Python session host reports written characters only after the complete UTF-8 buffer reaches the PTY. The host.input_uncertain error reports confirmed_bytes for this request. The session accepts no further writes, including Return. Inspect the terminal before starting a fresh session. Transport success does not confirm command execution.

| Entry | Behavior |
| --- | --- |
| `kiros --help` | Shows the prompt argument and the chat, order and connection options, plus the subcommand list. `kiros --version` prints `kiros 0.1.0` without contacting KiraBridge. |
| `kiros "PROMPT"` | Sends one turn to the permitted KiraBridge API profile selected by `--api PROFILE` (`openrouter` preferred by default), with the chosen model (`--model`, config `model`, else KiraBridge's configured model) and, with `--tools` or config `tools = true`, the agent's granted file operations. It waits for the task to end and prints the answer, then a footer `KirOS · model · tokens · tools: N · cost · TollGate: decision` on stdout. A model outside KiraBridge's list, or tools with a model or agent that cannot use them, exits 2 before anything is sent. Errors go to stderr; a failed task, an empty answer or an unreachable service exits 2; Ctrl-C exits 130 without resending. |
| `kiros --order-id JOB --principal PRINCIPAL [--instructions-file FILE] [--allow-tool OPERATION …] ["PROMPT"]` | Runs one existing order through the same KiraBridge engine and model checks. `--api PROFILE` selects an authorized profile for the order. `--instructions-file` reads one local nonempty regular UTF-8 file, such as a saved prompt or skill document, as the prompt or as instructions before the optional prompt. Tool grants still come from KiraBridge's policy and `--allow-tool`. Each `--allow-tool` adds one operation from the principal's authorized inventory. With zero operations selected, the order runs without file tools. Prints one JSON result with `order_id`, `task_id`, `state`, `success`, `text`, `error` and available model, usage and TollGate evidence. The order receipt includes `evidence.tollgate_catalog_revision` with only the catalog epoch and nonnegative integer revision from the turn, or `null` if missing or invalid. |
| `kiros [--api PROFILE]` | Opens the `kiros>` prompt with the default or explicitly selected API profile. Enter submits a nonempty line with the last 8 turns as context. `/quit`, Ctrl-D or Ctrl-C at the prompt closes the session. Ctrl-C during a turn stops waiting and returns to the prompt; the accepted task keeps running in KiraBridge. Line editing uses `readline`; no readline history file is kept. |
| `/api [PROFILE]` | Lists the API aliases granted by KiraBridge, with the current profile marked `*`. Select an alias for the next turn. OpenRouter aliases can use distinct KiraBridge credential routes. A configured Groq alias uses its own API and default model. Switching profile preserves chat history and uses the new profile's default model. Turn tools must be available on the selected profile. Credentials stay in KiraBridge. |
| `/model [ID]` | Shows the active KiraBridge access and its selectable models (`*` current; free/paid, tools), or switches to one of them. Confirmed TollGate input and output prices use USD per million tokens. A paid model without a confirmed price shows price unavailable. |
| `/tools [on\|off]` | Shows or switches KiraBridge's file tools for the next turns; `on` needs a model with tools. KiraBridge limits file operations to the task's working directory; KirOS refuses tools when that is the home folder or `/`. |
| `/cost`, `/new`, `/help` | Show the session's summed tokens and reported cost, clear the context, or list the commands. |
| `/send TEAM RECIPIENT TEXT`, `/inbox [TEAM]` | Send a team message or read the inbox or a team log, as the subcommands below. Usage errors print a usage line on stderr and keep the session open. |
| `kiros team send TEAM RECIPIENT [--to-session SESSION] -- TEXT` | Sends through KiraBridge and prints its JSON reply. Pass the receiving principal as `RECIPIENT` and optional active session (for example `kiros#2`) as `SESSION`. KiraBridge validates the address and stores the message for that session. |
| `kiros team overview TEAM [--json]`, `/overview TEAM` | Read-only via `team_get`, `team_session_get` and one `team_work_list` request with `compact=true` and `limit=50`. Preserves host order per member. A DE/EN notice marks `truncated=true`. No cursor follow-up or history fallback. Legacy hosts produce an update hint on stderr and exit 2. Shows coordinator, session state, assignment, blocker, dependencies, parent, evidence and explicit per-task `usage` and `budget` counters. No inferred totals. Terminal text is escaped and clipped. JSON includes the same selection, full references, `truncated`, session scope and `null` for unknown figures. A denied team session list falls back to the caller’s own session. No inbox read, acknowledgement or model call. |
| `kiros team overview TEAM --work-id WORK_ID [--json]`, `/overview TEAM --work-id WORK_ID` | One read-only `team_work_get(team_id, work_id)` with existing caller checks. Both IDs must match. No list, inbox, retry or action. Text and JSON expose only `team_id`, `work_id`, `state`, target `assignee_session`, evidenced `worker_session` and `session_generation` (nullable), `acceptance` (recorded or unknown), `activity` (unknown, reported_progress, reported_blocker, worker_report, core_running or core_completed), `live` (unknown) and `evidence_status` (missing, inconsistent, stale, recorded or historical). Only targeted `accepted_manual` receipts can show a report. Optional host-validated `progress_evidence` requires a positive integer `seq`, `status` of progress or blocked, and matching principal, worker_session and session_generation. Missing or stale reports leave activity unknown. A target or role alone never proves acceptance or execution. No raw evidence, contents or history. |
| `kiros team inbox [TEAM] [--json]` | Reads the authenticated inbox or team log. It prints one line per message (`[kind] sender -> recipient: body`) or `Keine Nachrichten.` / `No messages.`. Session addresses appear when available. `--json` prints the raw reply. KiraBridge's receive hook applies to the inbox read. |
| `kiros team assign TEAM ASSIGNEE TITLE TEXT… [--assignee-session SESSION] [--parent WORK] [--key K]` | Queues work through the existing `team_work_create` tool, once. For manual work on a compatible Bridge, `--assignee-session` sets only `request.assignee_session` (local ID such as `codex#2`, full match `[a-z][a-z0-9_-]{0,40}#[1-9][0-9]{0,6}` before connecting). Omission leaves the field absent. Account verification and roles stay unchanged. The target records intent. A successful claim supplies `evidence.worker_session`. No retry or fallback after rejection or timeout. `ASSIGNEE` is a lower-case KiraBridge identity (`[a-z][a-z0-9_-]*`, 80 characters), `TITLE` 1–256 characters and `TEXT` 1–65536. Prints KiraBridge's reply. |
| `kiros team claim TEAM WORK [--key K]` | Acknowledges manually assigned work through `team_work_claim`. KiraBridge accepts it only from the manual assignee, so pass `--principal` as that identity (for example `--principal claude`). |
| `kiros team progress TEAM WORK TEXT… [--blocked] [--key K]` | Reports one printable single-line status (1–240 characters) through `team_work_progress`, or a temporary blocker with `--blocked`. It never ends the work. KiraBridge requires active, accepted work. |
| `kiros team complete TEAM WORK [TEXT…] [--failed] [--key K]` | Reports the result (up to 65536 characters, may be empty) through `team_work_complete`, or a failure with `--failed`. Put `--failed` after the text. The evidence stays an assignee report. |
| `kiros team coordinator status TEAM [--json]` | Reads `team_coordinator_status`: coordinator, revision, whether this identity may manage, the current session, a pending handoff and the eligible session candidates. The same read may include historical `codex_threads` for the owner and current coordinator. Text shows up to 20 rows in server order (newest first), with principal, source, `cli_session_id`, `provider_session_id`, `thread_id`, generation (including zero), `observed_at` (Unix seconds) and `work_id`. Live state is always unknown. Only `candidates` supplies handoff targets. Missing or invalid IDs and numbers show `?`. IDs over 36 characters show a middle ellipsis. Absent history and an empty array have separate messages. `codex_threads_truncated` or local overflow triggers a notice, and an absent or invalid flag leaves completeness unknown. No extra reads or probes. JSON preserves the response. |
| `kiros team coordinator handoff TEAM PRINCIPAL SESSION [--state TEXT] [--key K]` | Reads the status once, then offers that listed session (`PRINCIPAL`, `SESSION`; `SESSION` is the provider session id from the status, letters, digits and `. _ : -` starting with a letter or digit, at most 256 characters and no `#`, e.g. `claude-2`, checked against KiraBridge's `TeamCoordinatorHandoff` before any call) the coordinator role through `team_coordinator_handoff`, using the generation and revision just read. It sends nothing when the identity may not manage, a handoff is pending, the session is not exactly one listed candidate or the revision or generation is unreadable. The role changes only after the target accepts. |
| Sender session for Team and MCP commands | `--session-file FILE` before `team` or `mcp`, or on the action, overrides `KIRABRIDGE_SESSION_FILE` for this invocation. The expected sender ID comes from the same configured peer used for the call. A bound write requires an exact principal and session match from `session_whoami` before dispatch, including before handoff status lookup. A different or absent session stops the command with exit 2, without exposing credentials or retrying. `--assignee-session` selects only the recipient of an assignment. |
| Account check for the writing commands | `assign`, `claim`, `progress`, `complete` and `handoff` first call `session_whoami` on the same connection. The returned principal must equal the requested one (`--principal`, default `kiros` or `local`) and the answer must contain the field `session`: a local id such as `claude#2`, or an explicit `null` for the legacy path of a client without a session. A missing field is unreadable. Otherwise KirOS prints `Wrong account: KiraBridge knows this access as ACTUAL, but EXPECTED was requested. Nothing was sent.` (or that the check is unreadable or refused, with KiraBridge's code), exits 2 and sends nothing, so no idempotency key is spent and no outcome is unknown. `coordinator status` is a read and skips the check. |
| Sender check at dispatch | For the five writes above, including direct `mcp call`, KirOS requires `team_expected_sender_v1` to be exactly boolean `true` in the existing `session_whoami` response. No additional lookup is made. Missing or unconfirmed support for `expected_sender` stops the command before writing (exit 2). The MCP arguments contain the unchanged `request` and a separate `expected_sender` object with both verified fields, `principal` and `session` (ID or explicit `null`). KiraBridge compares them to the authenticated write. A mismatch is final. No downgrade or automatic retry. |
| Retries for the six commands above | Every write is sent at most once with one idempotency key chosen before the call (`kiros-` plus a random id, or `--key`). Arguments are checked against KiraBridge's limits before any call. If the outcome cannot be read (transport failure, timeout, unreadable reply) KirOS prints that the result is unknown, shows the key and sends nothing again. Only the operator may repeat the exact request with `--key KEY`; KiraBridge then answers from its own record. A refusal from KiraBridge is final and prints its code. |
| `kiros team codex-once TEAM MESSAGE --codex PATH --workdir PATH` | Opt-in pilot for one explicitly selected, unacknowledged Team question or work message from a recorded sender session, explicitly addressed to the authenticated `kiros#…` session. Uses the existing `KIRABRIDGE_SESSION_FILE` for authentication. Held, withdrawn or archived requests and concurrent direct transfers are excluded. History is never polled for work. A new read-only Codex thread requires a one-shot host claim. Without it, KirOS reports no confirmed request and leaves it unacknowledged. Recovery reuses the result already verified for that message. It acknowledges the original only after verifying the correlated Team reply. Output contains status and message IDs. |
| `kiros mcp tools`, `kiros mcp call TOOL [JSON]` | Lists the service's granted MCP tools, or calls one with a JSON object and prints the JSON reply. A reply with `error` exits 2. |

Order IDs accept up to 128 ASCII letters, digits, underscores and hyphens, beginning with a letter
or digit. KirOS derives the KiraBridge task ID and idempotency key from the existing order ID and
principal. Before submitting, KirOS checks the principal and any bound session on the task
connection. After a timeout, use the same task ID to read its status. Repeating an order with the
same principal and unchanged input addresses that same task. KiraBridge compares the effective
prompt, including the contents read from the instructions file. Changes conflict with the original
task's request. The complete prompt is limited to 256 KiB. A required approval returns
`approval_required` through the JSON result. Exit status is 0 for success, 2 for an unsuccessful
or unconfirmed result, and 130 if waiting was interrupted.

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
| `kiros host session start TEAM MEMBER [--pane PANE_ID] [--workdir DIR] [--command CMD]` | On Linux, starts one owned CLI process and prints its status JSON (`id`, `pid`, `generation`, `owner`, `state`). Only a confirmed running session can be returned as an existing session. On macOS, the command can return the existing session. New sessions start from the visible KirOS workspace. A pending or unconfirmed start blocks another launch with exit code 2. The KiraBridge gateway issues the session ID for normal starts. `--command` hosts an explicit command under a host-allocated `<cli>#<n>` (per team, never reused). |
| `kiros host session list [TEAM] [--json]` | Lists session records with their owners. Filtering by team finds native and CLI records across UUID letter case. Owned processes that are gone are reconciled to `ended`. |
| `kiros host session status SESSION` / `read SESSION [--tail N]` / `write SESSION TEXT` | Shows state/process/identity, reads recent terminal output, or sends input. |
| `kiros host session resize SESSION --rows R --cols C` | Sets the PTY window size. |
| `kiros host session detach SESSION` / `attach SESSION` | Marks the terminal detached to its own window or re-attached. The same pid and generation keep running; nothing restarts. |
| `kiros host session stop SESSION` | Ends the session (SIGTERM, then SIGKILL after a bounded wait). |
| `kiros host session register --id ID --cli CLI --team TEAM --member MEMBER [--owner swift\|python] [--pid N] [--generation G] [--bridge-session ID]` | Records an externally owned session (the native surface) under its canonical identity in the shared registry. The owner keeps the PTY; the registry only shares the identity. |
| `kiros host session unregister SESSION` | Drops a session registration after its owner released it. |

The native editor and KiraBridge team setup use the same saved KirOS workspace. A team or member created through the linked setup can be read back by its stable ID. A saved member can exist before a terminal pane is allocated.

The role catalog reads the local KiraBridge facade without starting the service or a session. KirOS offers team-scoped `coordinator` and `worker` roles marked selectable by KiraBridge. Global roles such as the housekeeper are excluded. Existing saved role IDs remain readable. The profile text describes roles and leaves execution permissions with the existing KiraBridge authorization.

Layout, team and selection changes never restart a running session. A detached supervisor keeps one session alive across CLI invocations and serves a local socket; closing a detached window re-attaches the same session. Only an explicit stop or the child exiting ends it. External Mac terminals stay with KiraBridge; the host launches only its own CLI processes.

**Launch context.** Session start and registration require unambiguous team and member references. A supplied `--pane` must identify a pane of that member. Without it only a unique pane qualifies. Changing focus never selects a different origin. Registry `origin` captures the start context before launch. The Python supervisor adds the process generation and retains it across detach, attach and exit. Native reservations capture the saved workspace only. The native owner publishes its generation on the reserved row. Its registry digest is unchanged by overview.

In `host overview --json`, team-level `bridge_team_id` and `thread_id` describe current configuration. A single attributed session or an orphan carries `binding` with `origin`, `changed`, `missing`, `status` and `live_state`. Origin fields are `team_id` (local), `member_id`, `pane_id`, `bridge_team_id`, `thread_id` (ThreadDesk), `generation` and `source` (`launch` or `workspace`). This ThreadDesk ID is independent of historical Codex thread IDs. A verified Python process with a complete matching snapshot can show `matching`. A mismatch yields `changed`, changes an otherwise running profile to `unknown` with `origin_changed`, and prevents reuse. Absent or partial evidence shows `legacy` or `incomplete`. Other snapshots remain `unconfirmed`. Process state is separate from binding evidence. No status authorizes delivery, and `live_state` is always `unknown`.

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
| Turn | `task_request` with `operation = "agent.execute"` and `{agent, prompt, cwd, timeout}` (300 s), plus `model` when chosen and `mcp_operations` / `local_tools` (true only with `file.write` or `file.mkdir`) when tools are on. API profiles, available models and file operations come from `agent_inventory`. KirOS caches the active profile and reads the inventory again for `/api`; task ID = idempotency key, then `task_get` every second until `completed`, `failed`, `blocked`, `unknown` or `cancelled`. After timeout + 60 s KirOS stops waiting with "outcome unknown"; nothing is sent again. |
| Approval | If KiraBridge reports `approval_required`, KirOS prints the local approval link once and keeps waiting. |
| Connection | `--principal` (default `kiros` once KiraBridge knows it, else `local`) through the KiraBridge config (`--bridge-config`, else `KIRABRIDGE_CONFIG` or the installed config), like `kirabridge team`. Missing config or credentials and an unreachable service print one line and exit 2, without paths or tokens. [Coordinator](../src/kiros/coordinator.py) |
| Untrusted text | Answers, model names, agent names and messages are printed with control characters escaped. |

The shared turn API for OpenRouter and Groq chat profiles accepts text prompts.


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

A `tollgate_budget_denied` response identifies a denied subcall before provider dispatch. The KirOS terminal points to TollGate for budget and approval and warns that earlier steps may have run. A stopped request is never resent automatically.

For an authenticated interactive terminal and a host advertising `tollgate_budget_resume_v1`, a live budget pause prompts for Enter to continue after TollGate approval. Ctrl+C ends local waiting. The confirmation applies only to the same task and pause. An older host retains its existing refusal behavior.

## Foreground worker

The worker adds `kiros doctor` and `kiros task`. In an interactive session use
`/doctor` and `/task` with the same arguments. These commands retain the current
principal and session. The task has its own conversation and accounting.
The regular chat, one-shot `--order-id`, TeamWork and host commands retain their formats.

| Command | Effect and evidence |
| --- | --- |
| `doctor [--api PROFILE] [--model MODEL] [--allow-tool OP]` | Verifies the Bridge identity and reads the authorized inventory. Shows selectable models, grants and known pricing. A configured OpenRouter model with no selectable route is blocked. No inference probe. |
| `task preview ID --step TEXT [--step TEXT …]` | Offline, prints prompts and explicit options before dispatch. Nothing is stored or submitted. |
| `task run ID --step TEXT [--instructions-file FILE]` | Creates a private durable plan, 1–64 steps. File contents form the first step. Each step uses one existing agent.execute task. File tools require explicit, granted `--allow-tool OP`. |
| `task status ID [--refresh / --watch]` | Local snapshot by default. Refresh observes the same task once. Watch follows the runner or observes its pending task. Neither option starts a successor. |
| `task list`, `task log ID` | Local summaries and dated state transitions, original IDs, usage, budget and handoff evidence. |
| `task resume ID` | Requires the original directory, endpoint, config path, principal and session. Reconciles the existing task ID before considering any pending step. |
| `task extend ID --step TEXT` | Adds work to a completed local session. Reconstructs up to eight previous exchanges. |
| `task handoff ID --team TEAM --to MEMBER [--to-session SESSION] --note TEXT [--send]` | Preview by default. Send creates one TeamWork item with expected sender, a durable key and optional exact target. Local execution stays closed after the attempt. |
| `task receipt ID` | Reads the recorded TeamWork ID, verifies sender, team, assignee and target session, and shows the current state and available reply. |

Plain output separates progress on stderr from final output on stdout. `--json`
writes one object. `--jsonl` streams events followed by the result. A status
read can succeed while the underlying job is incomplete. Exit 0 means the
command succeeded, 2 reports a rejection or error, 3 means waiting or paused
execution, and 130 means the user stopped waiting. An uncertain submission
is never replayed. A matching negative admission diagnostic means blocked.

See [Worker guide](WORKER.md) for spending controls, storage and recovery.

### Standalone housekeeper source tools

The terminal wizard at scripts/housekeeper/configure.py selects the execution host,
profile, app, runtime and model. API configuration accepts a TollGate account ID only.
Setup starts paused. Activation, status and history are separate from the main CLI.
Debian role.py controls the catalog observer and the daily offer independently
of owner approval in 4AllPass. See scripts/housekeeper/README.md.

### Model selection and dispatch

`/model` and `doctor --model ID` show only confirmed choices when the host
reports a catalog. The per-model tool flag still requires a separate route
grant. A stale local fallback alone never authorizes inference. For an
unbound profile the CLI can recheck free models through the host-pinned
read-only TollGate catalog. This diagnostic can confirm selection only.
`selection_source` identifies that read as `pinned_tollgate_readonly`.
`selection_verified` and `dispatch_verified` are separate. A blocked route
returns exit 2 even when selection succeeds. RC101's legacy macOS Keychain
route may use OpenCode and is blocked for both chat and task submission.

## Direct Worker CLI v1

The console entry point exposes `kiros worker`. Each command emits one JSON
envelope with `version: 1` and either `result` or a safe error code.
[Operator reference](DIRECT.md) covers the request, installation and boundaries.

* `inventory`, `capacity`, `context THREAD` and `placement THREAD` discover
  authorized resources, current load and the exact ThreadDesk binding.
* `configure` reads JSON from stdin. `check WORK` checks the saved profile.
  `start WORK` reserves the assignment before starting its dedicated KirOS PTY.
  The generic macOS restriction on arbitrary headless terminal launches stays in place.
* `status WORK` separates the journal, confirmed live PTY, usage and last ten
  board events. `trace WORK` builds an Authority Event Envelope v1 trace.
* `change`, `answer`, `pause`, `resume`, `stop`, `verify`, `switch` and
  `recover` take a work ID and JSON on stdin. `reconcile WORK` checks an
  interrupted run against its original task ID. Internal `serve` requires the
  actual foreground PTY. Internal `rpc` carries a versioned request over SSH.
* `configured`, `blocked`, `assigning`, `starting` and `ready` describe setup.
  ThreadDesk records `assigned` or `reassigned`, then `delivered`, `accepted`,
  `active`, progress, questions, checkpoints and the terminal outcome.
  A change progresses through `received` and `applied`. A separate reviewer
  supplies an assessment and evidence to move from `result` to `verified`.
  Unconfirmed delivery remains `unknown`. A stopped or failed generation
  requires explicit recovery.

Coverage lives in tests/test_direct*.py. Cross-package checks require the
ThreadDesk source tree with the worker command contract on the interpreter path.

### Sitzungsgebundener Arbeitszugang

Vor dem Start verlangt KirOS bei session_required eine aktuelle, zum gespeicherten
Teammitglied passende worker_access-Auskunft mit Profil, Modell und Werkzeugfreigabe.
Im laufenden Auftrag muss die Bridge die Sitzung selbst als verified bestätigen.
Eine ausstehende Nachricht bleibt nach Transportende bis zur einmaligen Übernahme
sichtbar. Die Übernahme prüft weiterhin Revision und Empfänger.

## Housekeeper storage

The existing `scripts/housekeeper/runtime.py` accepts `--storage` with
`setup`, `status`, `history`, `activate`, `pause` and `tick`.
JSON output separates managed bytes, protected inventories, deltas,
warnings and removal reasons. Unknown sizes remain null. The existing
`test_runtime.py` entry point accepts `--storage` for a managed test run.
See [housekeeper operations](../scripts/housekeeper/README.md).

### Standalone macOS packaging

The standalone installer targets `/Applications/KirOS.app` and uses the
KirOS bundle from the matching KiraBridge runtime. It does not register a
Family target, replace the CLI or migrate profiles. Packaging and launch
acceptance are documented in [Mac package checks](MAC-PKG.md).

For Intel Macs, the [RC111 KirOS PKG](https://github.com/landjunge/KirOS/releases/download/macos-0.8.0rc111-intel/KirOS-macOS-Intel.pkg)
is available with its [checksums](https://github.com/landjunge/KirOS/releases/tag/macos-0.8.0rc111-intel).
Use the [matching KiraBridge Intel RC111 runtime](https://github.com/landjunge/KiraBridge/releases/tag/macos-0.8.0rc111-intel).
Quit KirOS before opening the PKG and launch the installed app from
`/Applications/KirOS.app`. The app uses an ad hoc signature and the package
is unsigned and unnotarized. macOS may block installation. For Apple Silicon, use the
[RC113 KirOS PKG](https://github.com/landjunge/KirOS/releases/download/macos-0.8.0rc113-arm64/KirOS-macOS-AppleSilicon.pkg)
with the [Apple Silicon RC113 host](https://github.com/landjunge/KiraBridge/releases/tag/macos-0.8.0rc113-arm64).
Its [checksums and verification scope](https://github.com/landjunge/KirOS/releases/tag/macos-0.8.0rc113-arm64)
are separate from Intel. The same signature limitations apply.
