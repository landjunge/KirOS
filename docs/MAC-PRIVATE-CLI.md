# Private Mac CLI preparation

These Python helpers prepare an Intel Mac candidate in an empty private scratch
directory. They never install a wrapper. Use a single preparation process with
umask 077. Keep the existing profile, account overlay, workspace and registry.
No second home, activation receipt or user service is created.

1. Independently approve the complete release archive, its three product commits,
   the CPython 3.11.15 Intel archive, the source export with its private overlay
   and the uv 0.11.6 executable. Keep approval records outside the staging tree.
   Use only a trusted local parent with no writable or redirected ancestors.
2. Call `scripts.kiros_mac_stage.stage` with that parent, the archive paths
   `bundle` and `python_archive`, their SHA-256 values `bundle_sha` and
   `python_sha`, full `bridge`, `core` and `td` revisions and the trusted `uv` path.
   It verifies the selected payload, syncs the locked desktop dependencies
   without source builds, installs the three pinned wheels offline, checks
   requirements and seals the new environment's empty uv lock. A failure leaves
   an unapproved scratch directory. Never reuse a failed or occupied destination.
3. Independently audit the resulting tree and the source export using
   `scripts.kiros_mac_install.fingerprint`. Call `stage_direct` with the returned
   runtime path, the export path, their approved `tree_pin` and `export_pin`
   and the existing operator workspace path. This creates local entry points
   in a sibling directory. The private dependency environment and direct venv
   share one interpreter. Absolute references make this rehearsal non-relocatable.
4. Verify the isolated direct version response, module origins and private overlay.
   Do not start workers or exercise account access. Check the full fingerprints
   again. Scratch fingerprints are never approvals for different destinations.
5. For a prospective installation use a frozen ownership-preserving mirror and
   separately approved inventories for the final paths. The logical runtime root
   is `~/.local/share/kiros/runtime-<full Bridge commit>`. Construct
   `PrivateCLI(root, profile, env, runtime=private_pins)` from
   `scripts.kiros_mac_private` and call `verify(plan, known)` with a MacTransition
   and independent session bindings. PrivatePins binds both Python homes to the
   private interpreter and adds the full runtime fingerprint and project lock hash.
   Source, release, receipt, application, policy, wrapper, workspace, registry and
   team checks remain mandatory. A blocked or unconfirmed session vetoes a switch.
   Writable ancestors remain a blocker. No automatic fallback is allowed.

A passing result is limited to the direct candidate. Actual activation requires
separate review, writer exclusion, a verified backup and a coordinated window.
Keep the previous direct tree and wrapper intact. Check wrapper identity before
a change or rollback. Restore only the approved previous wrapper if needed and
verify the retained environment, workspace and registry again.
