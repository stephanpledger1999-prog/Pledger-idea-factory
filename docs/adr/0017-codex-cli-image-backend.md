# ADR 0017: OpenAI Codex CLI on a ChatGPT plan as the image backend

- Status: Accepted. Proof of concept passed 2026-12-09; factory integration built and tested against a simulated CLI; live factory run pending
- Date: 2026-12-09
- Extends: ADR 0005 (provider independence), ADR 0016 (execution backends and subscription execution)

## Context
Stephan wants the image work (artwork, edits, mockups, branding, apparel and packaging visuals) to run on his existing ChatGPT subscription through the official OpenAI Codex CLI, non-interactively. Claude Code stays the reasoning backend. His rules: do not automate the ChatGPT website, do not extract credentials, do not get around usage limits, and never fall back to a paid API automatically. Every execution provider stays independently configurable. Technical and contractual limits must be reported before autonomous operation. Stephan has said he has the terms covered; this ADR still records what was found.

## Findings (Codex CLI 0.156.1 on Stephan's Windows PC, 2026-12-09)
| Need | Finding |
| --- | --- |
| Headless run | `codex exec --json --skip-git-repo-check -s workspace-write -C <empty dir> -` with the prompt on stdin. No approvals were asked. |
| Image generation | Starting the prompt with `$imagegen` makes Codex use its built-in image tool. Images are 1254x1254 PNG. |
| Where images go | `$CODEX_HOME/generated_images/<thread id>/exec-*.png` (default `~/.codex`). The event stream does not name the file, so the runner looks for new files in that folder, preferring the run's thread folder. |
| Edits | `-i <image>` attaches an input image; edits worked in the PoC. |
| Billing route | `codex login status` reports "Logged in using ChatGPT". If `OPENAI_API_KEY` (or `CODEX_API_KEY`) is present, usage can bill the API instead. |
| Events | `thread.started`, `turn.started`, `item.*` (agent messages, commands, errors), `turn.completed` with token usage. No rate-limit or quota events. |
| Cost per image | Factory runs (user config skipped): 48 to 67 seconds and about 52,000 input tokens per image, about 86,000 for an edit, mostly cached. The first manual PoC used about 125,000 to 150,000. OpenAI says image generation uses plan limits 3 to 5 times faster than text. |

## Decision
1. **Adapter** (`adapters/codex_cli`). The runner runs the unmodified CLI:
   - It starts from an allowlisted environment, so OpenAI keys, base URLs and org or project ids never reach Codex.
   - Before every run it checks `codex login status`. Anything other than a ChatGPT sign-in is refused, and the queue is suspended until a person resumes it.
   - It uses a fresh empty working folder and the workspace-write sandbox, and skips the user's own Codex config.
   - It enforces a timeout and stops the whole process group when the timeout is reached.
   - It writes a log per run (prompt hash, events, outcome). It never reads auth files.
2. **Limits.** A failed run whose errors or stderr mention a usage limit, rate limit, quota or credits closes the usage gate with backoff (ADR 0016's gate, stored in Postgres per backend). The queue then waits instead of retrying. A sign-in problem suspends the backend until a person resumes it. Each image call has `max_attempts=1`, because a call that may have run must not repeat silently.
3. **Dispatch.** The backend is `codex_cli`, billing class `subscription_usage`, cost $0 and no budget reservations. It runs only after `authorize-codex --by <person>`, and only for workflows routed to it (`visual_concept`). Routing never selects a paid image API. None is configured, and adding one needs its own authorization (ADR 0016).
4. **Assets** (migration 0006):
   - Each file is copied into a content-addressed store `<root>/<sha[:2]>/<sha><ext>`, a plain folder that can be backed up anywhere.
   - Each file is recorded as an `asset` row with its lineage: business, idea or brand, parent asset for edits, kind, brief, full prompt, prompt version, provider, model, operation id, Codex thread id, license note and creator.
   - Recording is idempotent per operation and file.
5. **Commands.**
   - `authorize-codex` records the authorization.
   - `visualize --ideas N` makes product visuals for ideas that have none.
   - `edit-asset <id> "<instruction>"` makes an edited child asset.
   - `assets` lists what has been made.
   - The Creative Studio (Phase 3) and Brand Incubator (BR track) will reuse the same `visual_concept` workflow and asset table, with `brand_id` and the kinds `logo`, `pattern`, `packaging` and `apparel`.

## Limitations to accept before autonomous operation
1. **Paid credits cannot be detected.** After plan limits run out, Codex can continue on purchased credits, and nothing in the event stream says so. Mitigation: Stephan keeps credit auto-purchase or auto top-up off in his ChatGPT settings. The factory stops on the first limit message it sees. It cannot prove that no credits were used.
2. **Limit detection relies on error wording.** There are no structured quota events, so the remaining allowance cannot be shown, only "limited" or "not limited". A change in OpenAI's wording could make a limit look like a plain failure. In that case the run fails and is not retried, so the effect is lost work, not extra spending.
3. **Plan usage is heavy.** Each image carries about 52,000 tokens (86,000 for an edit) of Codex's own context, and images draw down limits faster than text. Image runs share the plan with Stephan's own ChatGPT and Codex use.
4. **The images folder is shared.** Images Stephan makes himself in Codex at the same moment could be picked up as the factory's output. The thread-folder preference makes this unlikely, but not impossible.
5. **Windows stop path is untested.** Stopping a timed-out run on Windows (terminate, then kill) has not yet been exercised.
6. **Rights.** Generated images fall under OpenAI's terms at the time they are generated. No trademark or copyright clearance is done. Each asset row carries this note.
7. **Unattended use.** Running image jobs on a schedule is a separate step from running them on request. It stays off until Stephan enables it after reading this list.

8. **Intermediate renders.** Codex sometimes saves more than one image per run (seen on an edit). The factory keeps only the newest file and logs the rest as discarded intermediates. If Codex ever saves the final image first, the wrong one would be kept; the log keeps the paths so it can be checked.

## Consequences
- Images cost no money beyond the existing plan, at the price of the limits above.
- Image generation is a backend like any other. Another image provider can be added beside it without changing workflows or asset records.
