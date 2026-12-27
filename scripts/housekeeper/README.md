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
