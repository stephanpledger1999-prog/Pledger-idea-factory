# ADR 0016: Execution backends, subscription-backed Claude Code, and spending categories

- Status: Accepted (design). Terms question open; adapter proof of concept in progress
- Date: 2026-12-09
- Extends: ADR 0005 (provider independence), ADR 0006 and 0007 (reservations, uncertain charges), ADR 0011 (environments)

## Context
Stephan wants language-model work to run mainly on his existing Claude subscription through the official Claude Code CLI in headless mode (`claude -p`). He doesn't want to pay separately for API tokens. A paid API must never be a mandatory dependency. The factory must never switch to a paid API automatically.

## Findings (checked 2026-12-09, Claude Code 2.1.340)

### Technical: supported
`claude -p` is documented as the command-line form of the Agent SDK. It supports everything the adapter needs:

| Need | How |
| --- | --- |
| Model and reasoning effort | `--model`, `--effort low/medium/high/xhigh/max` |
| Structured JSON output | `--json-schema` plus `--output-format json/stream-json`; the result carries `structured_output` |
| Streaming | `--output-format stream-json --verbose` emits newline-delimited events |
| No tools, no file system, no settings | `--tools ""`, `--setting-sources ""`, `--strict-mcp-config`, `--disable-slash-commands`, `--permission-mode dontAsk`, `--permission-prompts none`, an empty working directory |
| Sessions | `--no-session-persistence` for one-shot calls; `--session-id` / `--resume` where continuity is wanted |
| Cancellation | SIGINT ends the turn cleanly; SIGTERM exits with code 143 |
| Which credential is in use | The `system/init` event reports `apiKeySource` |
| Usage limits | A `rate_limit_event` reports `status` (`allowed`, `allowed_warning`, `rejected`), `rateLimitType` (`five_hour`, `seven_day`, `overage`), `utilization`, `resetsAt` and `isUsingOverage` |
| Retries and errors | `system/api_retry` events with an error category (`rate_limit`, `authentication_failed`, `billing_error`…); the final `result` carries `is_error`, `api_error`, `total_cost_usd` and `usage` |
| Unattended sign-in | `claude setup-token` creates a one-year subscription token through Anthropic's own browser flow. It is supplied as `CLAUDE_CODE_OAUTH_TOKEN`. Note that `--bare` mode ignores it. |

These were captured from the real CLI in a run with no credentials, which makes no model call and costs nothing. Behavior with a real subscription has not been observed yet. See the proof of concept below.

### Terms: permitted for personal use, unclear for unattended continuous use
Sources:
- Claude Code [Legal and compliance](https://code.claude.com/docs/en/legal-and-compliance)
- [Consumer Terms](https://www.anthropic.com/legal/consumer-terms), effective 2025-10-08

What the terms say:
1. Subscription sign-in (OAuth) is "intended exclusively for purchasers of Claude Free, Pro, Max, Ultra, Team, and Enterprise subscription plans and is designed to support ordinary use of Claude Code and other native Anthropic applications."
2. "Advertised usage limits for Pro, Max, and Ultra plans assume ordinary, individual usage of Claude Code and the Agent SDK."
3. "Developers building products or services that interact with Claude's capabilities, including those using the Agent SDK, should use API key authentication." Subscription credentials may not be used to serve other people. Third-party apps may not collect or intermediate Claude credentials or session tokens.
4. The Consumer Terms (Free, Pro, Max, Ultra) forbid access "through automated or non-human means, whether through a bot, script, or otherwise", "except when you are accessing our Services via an Anthropic API Key or where we otherwise explicitly permit it."
5. Team and Enterprise plans fall under the Commercial Terms instead.

Our reading:
- **Clearly fine:** Stephan, signed in with his own subscription, running the unmodified CLI on his own machine for his own work. Each run is bounded and at a modest volume.
- **Unclear:** the Idea Factory as a scheduled, unattended, continuous pipeline running on a consumer plan for a business. It may count as a "product or service" or as automated access, and it may exceed "ordinary, individual usage". Anthropic's documentation does not settle this.
- **Resolving it:** only Anthropic can give a definitive answer, through its [contact page](https://www.anthropic.com/contact-sales). Until it answers, we do not treat unattended continuous subscription use as permitted.

What we will never do:
- Extract, copy or intercept tokens.
- Modify the CLI.
- Bypass or game usage limits.
- Rotate accounts.
- Let anyone other than Stephan use his subscription through the factory.

## Decision

### 1. Execution backends behind one interface
A language-model interface (ADR 0005) with these backends:

| Backend | Billing class | Default state |
| --- | --- | --- |
| `claude_cli_subscription`: official CLI, Stephan's own sign-in | Subscription allowance | Enabled only on a machine where Stephan has signed in, and only in the allowed operating modes (below) |
| `anthropic_api` | Metered API | Disabled; needs authorization A-03/A-09 |
| Other cloud providers (OpenAI-compatible, Google…) | Metered API | Disabled; needs authorization |
| `local` (Ollama, vLLM, llama.cpp server) | Infrastructure only | Enabled when configured |
| Image providers | Metered image | Disabled; needs authorization A-04 |
| `mock` | None | Default in tests and CI |

### 2. Routing per workflow
Each workflow has a routing entry in settings:
- Primary backend, model and effort.
- An ordered list of fallbacks.
- Concurrency limit, timeout and operating schedule.

Workflows include discovery, categorization, qualification, development, brand development, strategic planning, evaluation and research missions.

Fallback rules:
- A fallback may only be a backend that is both authorized and enabled.
- Moving to a backend with a different billing class never happens automatically unless Stephan has set `allow_automatic_fallback` on that routing entry. The default is off.
- When no allowed backend is available, the work waits in its queue. It is never silently re-routed.

### 3. Usage gate for the subscription backend
The gate state is stored in the database from M1 onward.
- **Hard limit:** when a run reports `status: rejected` or a rate-limit error, the queue for that backend suspends until `resetsAt`. If `resetsAt` is missing, it waits with exponential backoff, capped at one hour. Interrupted work is marked retryable, not failed.
- **Headroom:** the factory voluntarily suspends when utilization reaches Stephan's configured share, for example 60% of the five-hour window and 50% of the weekly window. This leaves room for his own interactive use.
- **Resume:** the queue resumes automatically after reset. Every suspension and resumption is logged.
- **Paid overage:** a run whose `rate_limit_event` shows `isUsingOverage: true` is stopped immediately. The backend is suspended until Stephan acts. The run is recorded as an uncertain charge (ADR 0007). Stephan should also keep paid extra usage switched off in his Claude account settings.

### 4. Credential safety for the subscription backend
- The CLI child process gets an allowlisted environment. `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL` and the cloud-provider switches are never passed. This matters because they take precedence over the subscription, which would silently turn subscription work into paid API work.
- The `system/init` event must report `apiKeySource: "none"`. Anything else stops the run before it completes and disables the backend.
- The factory never reads, stores or logs Claude credentials. `CLAUDE_CODE_OAUTH_TOKEN` is passed through only when Stephan has set it himself on that machine.

### 5. Spending categories
These replace a single "spend" figure in ledgers and the dashboard:

| Category | Examples | Counted against the $200 ceiling |
| --- | --- | --- |
| Fixed subscription | Claude plan fee | Reported, but outside the $200 ceiling, which Stephan pays regardless. We'll confirm this with Stephan. |
| Subscription allowance | Claude Code usage measured as utilization and estimated tokens | Not money. Limited by the usage gate, not by the budget ledger |
| Metered API | Any language-model API | Yes, through reservations (ADR 0006) |
| Image generation | Image providers | Yes, through reservations |
| Infrastructure | Database, hosting, storage, backups | Yes, monthly |
| Development | Development-environment API and image spend | Separate development budget (ADR 0011) |

The ceiling is not a target:
- An allocation is a maximum, not a plan to spend.
- Unused metered allocations stay unspent and are never redistributed automatically.
- When the subscription backend can do the work, metered backends are not used. Stephan can override this per workflow.

The CLI's `total_cost_usd` for subscription runs is an API-equivalent estimate. It is recorded as a usage indicator, never as spend.

### 6. AI Execution and Provider Management (interface)
A settings section with:
- Primary backend.
- Available models.
- Model and effort per workflow.
- Subscription headroom limits.
- Maximum concurrent sessions.
- Operating schedules.
- Paid-backend permissions.
- Fallbacks.
- Pause and resume behavior.
- Current gate state.
- Usage and spending history by category.

It is planned for M3 alongside the controls interface. Settings exist as configuration from M1.

### 7. Allowed operating modes for the subscription backend (until the terms question is resolved)
- **Personal batch:** default. Bounded batches that Stephan starts, or schedules within his configured hours, on his own machine with his own sign-in, at a modest volume.
- **Unattended continuous:** off. It can be turned on only after Anthropic confirms that this use is permitted on his plan, or after a move to a plan under the Commercial Terms where that is permitted.

## Consequences
- The vertical slice (M2) can run on the subscription backend without paid keys. A-03 becomes optional rather than required.
- The factory's own machine must be one where Stephan is signed in. Cloud sessions such as this one cannot use his subscription for the factory.
- Throughput is bounded by subscription limits and headroom, so discovery volume targets become "up to", not guaranteed.

## Verification (acceptance register E-01 to E-10)
Contract tests run against a simulated CLI. A real smoke test needs Stephan's machine and sign-in.

## Revisit when
- Anthropic answers the terms question.
- Stephan changes plan.
- The CLI's event format changes. Contract tests pin the fields we rely on.
