# Known limitations, technical debt and unverified assumptions

Kept current with every change. Nothing here is hidden from status reports.

Last updated: 2026-12-11. The capability-level view with evidence is in [status-matrix.md](status-matrix.md).

## Incomplete functionality
- No idea generation, knowledge, evaluation or interface yet. Built so far (M1): schema v1, migrations, reservation ledger, controls, row-level security, routing, shared usage gate, durable dispatch on DBOS, and the subscription CLI adapter.
- The CLI adapter is wired into `dispatch` (`claude_cli_provider`) but only tested against the simulated CLI; usage-limited and timed-out runs are deferred with nothing charged, overage is marked uncertain and never retried.
- No sign-in expiry alert yet (planned: warn 10 days before a long-lived token expires).
- No connection pooling yet; G-08 ran with 80 concurrent workers instead of 200.
- No nightly CI job yet for the long-running trial counts (G-02 at 1,000 trials).
- Windows process-group handling in the CLI runner is written but untested; tests run on Linux only.

- Similarity is still the lexical hashing embedder on the PC until `embeddings calibrate`, `backfill` and `use` are run there (ADR 0024); the app labels it a word-overlap check. The calibration benchmark is 44 pairs written by Claude; automatic duplicate marking stays off because no threshold reached 90% precision.
- Artwork image-similarity thresholds are provisional (synthetic checks only).
- Production files are raster PNGs: no vector paths, colour separations, embroidery digitizing or stitch files. Each carries a readiness verdict and is never called machine-ready.
- Scheduled runs: nothing calls `run-due` on a timer yet; operating hours, cross-mode allocation and idle explanations are not built. Unattended subscription-backed execution stays off until authorized.
- No two-factor sign-in. No external penetration test (HawkScan needs a StackHawk key the project does not have).
- `discover-topics` stores topic names without exclusion screening (art made from them is screened).
- Backups: built and drilled in the cloud container only; the PC drill and off-machine storage (A-08) are still to do.

## Unverified assumptions
| Assumption | Where | How it will be checked |
| --- | --- | --- |
| Worst-case cost estimates are true upper bounds for each provider | ADR 0007 | V-08 reconciliation |
| Cost estimates in the architecture review (about 10,000 raw ideas a month within $30) | Architecture review | V-10 and the M2 slice report |
| A local embedding model is good enough for duplicate detection and theme discovery | Milestone M2 | V-04, V-06 |
| Official trademark data can be searched programmatically in a permitted way for knock-out screening | ADR 0014 | Research task before BR-3 |
| Social platforms offer a permitted way to check username availability | ADR 0014 | Research task before BR-3; otherwise manual check |
| A specificity (swap) test can reliably catch generic brand statements | ADR 0014 | B-03 blind audit |
| Unattended, scheduled factory use of Claude Code on a consumer subscription is permitted | ADR 0016 | A-15: ask Anthropic; until then personal-batch mode only |
| `apiKeySource` reads `none` with `CLAUDE_CODE_OAUTH_TOKEN` (verified only for `claude auth login`) | ADR 0016 | Re-run smoke test after Stephan sets up a long-lived token |
| Per-window `resetsAt` sits under `unifiedWindows.<window>.resetsAt` (utilization location verified; reset field name not yet confirmed) | ADR 0016 | Inspect logs from the next real runs |
| `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` stops the CLI writing per-run memory folders under `~/.claude/projects` | runner.py | Check after next real run |
| Initial thresholds (distinctness 0.85 cosine, saturation rules) are sensible | docs/metrics.md | Calibration against human ratings in M2 and Phase 2 |

| Codex limit messages contain words like "usage limit", "rate limit", "quota" or "credits" | ADR 0017 | Capture a real limit message from Stephan's PC |
| No paid ChatGPT credits are used after plan limits, as long as credit auto top-up is off | ADR 0017 | Stephan confirmed 2026-12-09 that credits are disabled and top-up is off; re-check if plans or settings change (cannot be detected from Codex output) |

## Command center app (M3, first version)
- No sign-in: the app listens on 127.0.0.1 only and asks who is using it; anyone at the computer can pick a name. Fine for Stephan's own PC, not for any shared or remote use (F-02). Phone access through `tailscale serve` (Enable-PhoneAccess.ps1) extends this to every device signed in to Stephan's own Tailscale account, which then has the same no-sign-in access; do not share the tailnet or the PC node with anyone else, and never use Funnel.
- Runs started from the app ("Generate ideas", "Make visuals") are the existing command line started as a child process. Their records live in memory, so restarting the app forgets the job list (ideas and images stay in the database). One job at a time; the app refuses to start one while any model call from another process is reserved or in flight.
- Cancelling a job, or pressing stop or emergency stop, terminates the child process and every Claude or Codex process it started (terminate, then kill after 10 s), before the job is shown as cancelled. The job's unfinished durable workflows are cancelled first (so a later run can't recover and resume them), and only that job's operations are settled (reserved released, armed recorded as uncertain); runs started by hand are never touched. Tested on Linux; not yet tested on Windows. Pause lets running jobs finish their current step.
- An in-flight call counts as active for the longest route timeout plus 10 minutes. A command line started by hand with a longer `--timeout` that then crashes can be missed by that check.
- Approve in the Review Queue records a decision only. Prototyping and production authorization (ADR 0008, 0012) are later phases.
- Image editing, briefs and comparison in the Creative Studio, the knowledge graph, sub-categories, the Brand Incubator, lanes and schedules settings are not built; their screens say so.
- No automated browser tests; screens were checked by hand against a seeded database.

## Creative Projects and generation controls (ADR 0020)
- Exclusion checks (brief, idea and image) are model judgments and can miss things; strict rules are checked twice, which reduces misses but cannot rule them out. If a check cannot run, the work is held, not passed.
- Codex has no image model, resolution, seed or aspect setting; aspect, palette, style and reference strength are requested in words only.
- Brand name and slogan screening is preliminary (existing names in the factory plus the model's knowledge); no trademark registry or web search. Never legal clearance.
- Preset and project schedules are stored and authorized, but nothing runs them until a scheduler calls `run-due`.
- The rule guard (`app.person`) protects against the factory's own code lifting a person's exclusion; it is not a security boundary against someone with database access.
- Notification summaries (daily, weekly) are shown in the app on demand; nothing is emailed. Desktop notifications and sounds work only while the app is open in a browser tab.
- HawkScan (DAST) could not run on the notifications work: no StackHawk API key is configured.

## Equipment registry (ADR 0021)
- Manufacturing plans are model drafts (time and cost are estimates); compatibility is checked deterministically against the registry, whose rules are mostly AI-generated or sourced, not verified by a person. Nothing reaches "compatible (verified)" until equipment is owned and verified and the rules it uses are verified.
- Size checks only use dimensions written in millimetres; others are skipped.
- Equipment research uses the model's knowledge (no web); every field it writes is AI-generated until a person checks it.
- Artwork made for a process is a concept; automatic file checks (resolution, colours, line weight) per process are not built.
- Seeded machine specifications and prices are from manufacturer pages read 2026-12-10 and can change.
- A plan that uses a conditional material rule (for example "needs marking spray") stays "compatible (unverified)" even when the rule is verified: confirming a condition for one specific plan is not built yet, so such plans can't be authorized for production.
- Equipment recorded by type (not model) is only as capable as the registered machines of that type; a type with no registered machine leaves its processes unconfirmed.
- Follow-up: when the same equipment type is included at two persistent scopes (for example global and brand), only its highest-ranked scope keeps it, which can make overlapping restrictions look disjoint and block a strict run. To fix by building restrictions from the original rules.
- Production authorization re-checks the plan against the registry at the moment of authorizing; the database guard itself only sees the stored status.

## Artistic intelligence (ADR 0032)
- Pipeline v2 is the default but unproven on real artwork until the 12-category benchmark runs on the PC and people vote blind. If it fails the gate, set Settings → Creative pipeline back to v1.
- Claude image input (`--input-format stream-json` with image blocks) is taken from the Claude Code docs; it has not run on the PC. Until `vision-check --backend claude_cli` passes there, the critic is Codex.
- The roughly 150 seed knowledge entries are Claude's curation of cited books and museum pages, labelled "not checked by a person". Source URLs were not fetched from the cloud container.
- "Research" reasons over the knowledge base and the model's own knowledge; live, sourced research is Build 2.
- The critic is a model: its observations, boxes and fix checks can be wrong. A wrong box edits the wrong place (the rest is proven unchanged and a failed fix check discards the revision). Blind votes and feedback outrank it.
- Analysis of selected or uploaded artwork, learning from it, an originality monitor (Build 2), live lettering layers in generation and vectorization (Build 3) are not built.

## Art direction settings (ADR 0033)
- The settings, the art director review and the image check were tested with simulated CLIs only. Whether the art is less literal and less cartoony is decided on the PC (a real batch with the mature look, then a fresh benchmark with blind votes).
- The short art-direction rule is added to render prompts only when the person set explicit settings; runs with only the defaults rely on the concepts and art direction, as before.
- The image check runs for every pipeline v2 piece (every brief stores the art direction, defaults included). The critic is a model and can miss or invent a mismatch.
- Learning from references gives text guidance (traits only); the image model never sees the reference images. Claude as the reference reader needs its vision check to pass on the PC; Codex is the default.
- One revision round per batch: a concept that still fails after it is drawn anyway, and the critique reports the miss.
- Hoodie try-on is not built (print files only).

## Visual Style Studio (ADR 0034)
- Tested with simulated CLIs only. How well a blend looks, and how faithfully a restyle keeps the composition, is judged on real images on the PC.
- Style cards show drawn swatches until sample images are made (Library > Visual styles > More > Make sample images; one image call per style on the ChatGPT plan). 107 styles need about 18 jobs of 6.
- AI recommend is rule-based (words in the brief, the six settings, garment, favourites, locks); it calls no model and says so.
- Reading styles from an image is one Codex reading; it can name the wrong styles. New looks it adds are custom styles that can be retired.
- A restyle redraws the whole image through the image model; the preserve paragraph asks it to keep the composition, but only an area edit guarantees untouched pixels outside the selection.
- Styles remembered for a collection or brand can be saved through the API; the panel offers "my default" and "this project".

## Artwork DNA (ADR 0035)
- Acceptance on the PC (2026-12-13, 4 analysed pieces, 2 DNA generations): 6 checks passed outright and 6 passed only in part; the gaps found then are fixed (Codex answers were cut at 12,000 characters, named subjects were reinterpreted away, saved styles could drop a blend's textures, lineage did not follow blends).
- Intensity scores such as contrast are the analyst's reading of the image and can disagree with the measured value (one piece read 80 against a measured 42).
- Requested-vs-observed matches trait names by their words, so a synonym the analyst chose ("etched metal" vs "engraved steel") counts as a deviation; the deviation count is an upper bound.
- Project DNA counts only accepted project members; pieces still pending or declined in a project are left out.
- Shares are a model's estimate from the image, not measurements; two analyses of one image can differ. Only the "measured from the pixels" values are measurements.
- Image models take no style weights: requested DNA becomes prose guidance, and whether it was kept is judged by analysing the result again (also an estimate).
- Analysis costs one call per image on the subscription and runs serially, at most 24 images per job.
- Project and brand DNA and preferences are simple statistics over analysed pieces; with few pieces they say little (the preference report states its evidence level).

## Streetwear and tactical apparel graphics (ADR 0036)
- Tested with simulated CLIs only. Whether the pieces read as premium apparel graphics is judged on real images on the PC.
- Lettering is drawn by the image model: it can misspell or bend ring text unevenly. Check every word before printing; exact curved type can be set with the Studio's text layers.
- Ink versions separate the art by brightness; for art drawn in light lines choose white or black ink by eye.
- The starter names no brand and the prompts forbid copying, but similarity to existing graphics is not measured automatically; a person checks before selling.

## Technical debt
- Each CLI call carries about 9,500 cached input tokens of Claude Code's own system prompt (measured 2026-12-09). Workflows should batch several items per call to use the subscription allowance efficiently; to be designed with the generation workflows.
- The CLI on Stephan's PC (2.1.280) is too old to report sign-in expiry dates (needs 2.1.318+); expiry alerts depend on updating it.

## Quarantined or failing tests
None.
