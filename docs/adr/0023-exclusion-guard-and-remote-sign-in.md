# ADR 0023: One exclusion guard for every generation entry point; sign-in before remote access

- Status: Accepted (Stephan's stabilization directive, 2026-12-10). Built and tested; live check on the PC pending
- Date: 2026-12-11
- Extends: ADR 0020 (exclusions, runs, quarantine), the command center app (operators, sign-in)

## Context
The audit found that the direct commands (`generate`, `make-art`, `create-universe`, `incubate-brand`, and the commands that work from an existing item: `adapt`, `versions`, `edit-asset`, `visualize`, `develop`) did not pass through the run engine, so a person's global or mode exclusions did not stop them. App jobs call these commands, so the gap reached the app too. ADR 0020 also left open what happens when a global exclusion changes while a run is going.

## Decision
1. **One guard** (`generation/guard.py`). Every direct generating command records a `generation_run` (requested by "command line") with the current global and mode exclusions, refuses to start when a strict requirement cannot be evaluated, screens each output with the same keyword and semantic layers as the run engine, and quarantines what fails. On a crash the unscreened outputs are quarantined, not released. Runs from the Generation Control Center, presets, projects, schedules and `run-due` already used the run engine and are unchanged.
2. **Sources are checked too.** Commands that start from an existing artwork, idea or asset refuse a quarantined source and refuse a source whose text matches a current exclusion, recording a `blocked_run` violation.
3. **Policy for exclusions changed during a run: tighten only.** At each batch boundary the run re-reads the person's persistent exclusions. New ones are added to the run's recorded rules (`resolved.added_during_run`) and apply to every output not yet screened, including outputs of earlier batches that had not been screened. Exclusions lifted during the run keep applying until the run ends. A stored preset, project or run configuration can never lift a persistent exclusion. Late hits found after an output was saved are quarantined (`hold_late`).
4. **Remote access needs sign-in.** A request that arrives through a proxy (`X-Forwarded-*`, `Forwarded`, `Tailscale-User-Login`) or from a non-loopback address is refused (403, every `/api` route except `/api/auth/status`) until an operator has set a passphrase. The UI shows a "sign-in required" screen instead of a blank app.
5. **Sign-in throttling survives restarts**: failures are stored in the database (`setting app.signin_failures`), per operator, with one shared bucket for unknown names, so restarting the app does not reset a lockout. `signin-reset` clears it.

## Limits
- Exclusion checks remain model and keyword judgments; a semantic check can miss or over-hold.
- `discover-topics` stores topic names without screening them; the art made from a topic is screened.
- Two-factor sign-in is not built. A TOTP second factor fits the current passphrase design (one secret per operator in settings) and is the recommended next step before phone access is turned on again.
- No external penetration test was run: HawkScan needs a StackHawk key that this project does not have. The in-repo probe (`test_api_security_probe.py`) calls every route in the API schema without a session, with dressed-up paths and with forged headers.
