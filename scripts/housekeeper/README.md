# KirOS Hausmeister

Run `python3 scripts/housekeeper/configure.py` from the KirOS checkout. Choose this
computer or an existing trusted Debian SSH alias and one profile per app task.
The wizard never asks for an API key. A profile starts paused. Use the same profile
name after pausing to change the runtime or model. Existing event receipts remain.
Select the same app to retain the task. Profile files live under
`~/.local/state/kiros/housekeeper/PROFILE`. Requires Python 3.11 or newer.

## Runtime choices

- Local and CLI use an installed Ollama server on loopback. Check the installed
  model before inference. No automatic server setup or model download. Keep
  remote models and cloud fallback disabled. Supply a custom local port with
  `runtime.py setup --port`. A CLI name alone does not establish entitlement.
- An existing CLI quota or cloud worker uses an explicit owner-trusted executable
  adapter pinned by path and file digest. Cloud accepts individual events only.
  No Codex or Claude cloud entitlement is presumed. There is no built-in provider
  login or purchase path. A generic adapter test is not a real cloud job.
- Vault profiles only name an existing TollGate account. The generic runner
  refuses API dispatch. Only the dedicated direct 4AllPass route can process the
  fixed DeepSeek V4.1 Flash daily TollGate comparison. Other provider profiles
  are configuration only until a corresponding protected executor exists.

From this directory use `python3 runtime.py status --profile NAME`, then
`test`, `activate`, `pause` or `history`. To submit an event once use
`python3 runtime.py run --profile NAME --event UNIQUE_ID --input REPORT`.
The report must be a non-sensitive text file of at most 1024 bytes, approved
for the selected runtime. A timed profile uses `tick` from a host timer.
With no report, the generic task receives only its fixed question. These
are analysis jobs. No changes to application data are granted. A trusted
connector is responsible for read-only execution and actual quota enforcement.
The runtime does not sandbox arbitrary executables. Unknown results remain
unconfirmed under their original event ID and cannot be replayed automatically.

A quota connector accepts one JSON object on stdin and returns one on stdout.
Probe receives action=probe, profile and job. Return available=true, model,
billing=quota, scope=read-only, positive quota_remaining and paid_fallback=false.
Run additionally receives the fixed prompt with approved context. It must enforce
the same policy at dispatch and return exactly the job identity, billing=quota,
api_usd=0 and answer. No paid fallback or additional subscription. The adapter
may need a dedicated credential store. No parent shell credentials are forwarded.

## Existing Debian session

Use the private directory `~/.local/state/kiros/hausmeister-490` for the Python
files, existing binding.json referencing the issued KiraBridge session file,
hausmeister-profile.json and owner-only kiros-python launcher pointing to the
installed KirOS environment. No team or new session is created. The role relies
on KirOS with housekeeper_order support, its local daemon and an existing
TollGate server catalog. Keep the two observer units as regular files under
`~/.config/systemd/user`. Load with `systemctl --user daemon-reload`.
Run `./kiros-python -B role.py install-profile` only for first setup.

- `role.py activate` and `pause` control the daily read-only observer. Use
  `check` for an immediate comparison and `status` or `history` for evidence.
  It reads the existing provider database without modifying it. The public
  endpoint list and stored catalog can represent different pricing scopes.
  A difference asks for review and never overwrites prices.
- `role.py offer` allows the observer to offer today's comparison to the
  owner desktop. `withdraw` or `pause` removes this permission. Offers alone
  never trigger billing. On the Mac the owner separately selects the checked
  entry in the matching 4AllPass desktop. See protected_executor/KIROS.md
  there. The vault must stay unlocked and the Mac must reach the SSH host.
- Generic profile timers are separate optional templates. Install the two
  kiros-hausmeister@ units and enable only the intended instance. Do not
  add a second provider updater. On macOS use an existing owner scheduler
  to invoke tick if timed generic runs are needed.

The CLI and Automator implementations are unchanged. The review uses KirOS
order generation, live session verification and a dedicated transport.
This is not a global reassignment of the daemon or a background cloud session.

## Family storage on macOS and Debian

The existing housekeeper owns an optional, local-only storage task. It needs no
model, accounts, remote connection or new service. Deploy the storage modules
next to runtime.py together after review. Setup is paused. Existing profiles
and timers are unchanged. Use the same interpreter as the housekeeper.

| Command in this directory | Effect |
| --- | --- |
| `python3 -B runtime.py setup --storage` | Create the private storage area, initially paused. |
| `python3 -B runtime.py status --storage` | Show allocated bytes, protected areas, held IDs, growth and warnings. |
| `python3 -B runtime.py tick --storage` | Preview while paused. When enabled, check each approved object and record results. |
| `python3 -B runtime.py history --storage` | Show snapshots and decisions with timestamps, reasons and removed bytes. |
| `python3 -B runtime.py activate --storage --profile NAME` | After independent review, bind to the named existing tick. Pause before changing this selection. |
| `python3 -B runtime.py pause --storage` | Disable automatic removal. Keep receipts and history. |

On macOS, the regular `runtime.py tick --profile NAME` of an active profile
also runs its selected storage task once per UTC day. Manual owner invocation
works without a LaunchAgent. A scheduled invocation depends on the existing
owner scheduler. On Debian select `observer` to run after a successful
`observe.py` observation. No provider settings change. Installing source alone
does not activate any task.

When enabled, the existing direct `python3 -B test_runtime.py` suite also runs
storage maintenance on completion. Explicit `test_runtime.py --storage` runs
a rehearsal after setup. Its private scratch, browser, venv and build directories
are separate. The suite owner only permits the exact independently recompiled
bytecode and empty scratch areas. Failed tests, unexpected outputs and
incomplete reviews remain for inspection. The automated test path has no
authority over other suites or shared caches.

### Boundaries and audit

Only new objects created through `storage.generated` under the private
housekeeper area can enter a removal plan. Never place projects, user data,
credentials, archives, reports or live runtime files there. Keep evidence
outside the object. Producers must hold `maintenance()` during backups and
reference changes. An overlapping operation fails closed. Shared installations,
old test environments, operator data, release trees, backup and recovery
directories are for size reporting only. Missing measurements are null.
Block counts may differ from free space changes on cloned or busy volumes.
Growth of 100 MiB, or 25% with at least 1 MiB added, triggers a warning.
A new inventory of at least 1 GiB also raises a warning.

For other producers, an independent inventory owner must supply a private
review under reviews/ for the exact generated ID. It binds the app, kind,
recipe digest, fingerprint and checked_ns. It must attest complete coverage,
rebuild_verified and backup_idle and supply empty links, references, processes
and maintenance lists. Reviews expire after ten minutes. Age never selects
an object. Program and backup generation reviews must additionally identify
two distinct newer verified siblings, current and last_good. Missing,
changed or referenced anchors veto removal. Existing backup generations
are never imported. Hold stale objects for renewed review.

The owner checks process access before disposal. On Linux an unprivileged scan can veto but never clear disposal.
A complete all-user process check is mandatory. An independently reviewed maintenance caller may
supply an inherited local SOCK_SEQPACKET pair through KIROS_STORAGE_PROBE_FD.
Only the trusted parent may run storage_proc.answer_once on its end with
the fixed owner home. Run this function from independently verified code,
never from a writable client checkout. It answers a scoped nonce with busy
or clear and has no filesystem write operation. The client checks kernel
credentials and the target digest. No listener or privilege grant is installed.
An unattended tick without that evidence continues to hold ambiguous objects.

A private durable intent is written before unlinking verified entries.
Each decision records the reason, allocated bytes and removal count.
Never replay a prior intent automatically. Inspect any interrupted operation
against its retained receipt and intent before a new decision.

### Process visibility limits

On macOS, the owner invokes lsof and ps without elevation. A command error,
warning or missing process inventory vetoes disposal. A successful command can
still omit another account's or a protected system process's descriptors.
Use the automatic test hook only for the closed, owner-private scratch tree
that the suite creates and never shares. Do not approve shared objects on the
basis of that output. Where other accounts or privileged consumers may have
access, require independent full coverage or keep the object protected.

On Linux, visible processes of any UID can veto. Even a seemingly empty
unprivileged scan cannot clear a target. The trusted caller must cover the
host process namespace and all users. A maintenance endpoint in a restricted
container is insufficient. Verify a busy result with a different UID holding
a directory descriptor and a clear result only after closing the descriptor.
The on-demand caller is separate from the scheduled observer. Without this
caller the unprivileged Linux tick reports the hold and preserves the files.
