# ADR 0007: External operations, retries and uncertain charges

- Status: Accepted (design); unverified until G-05, G-06, G-07 and G-09 pass
- Date: 2026-12-09

## Decision
1. **Worst-case estimates.** Before reserving: counted input tokens plus `max_tokens` output at the adapter's current price; server-side tools at their configured maximum uses; images at count times unit price. Agent loops (research) reserve per iteration and have a hard iteration and tool-use cap.
2. **One `external_operation` row per attempt**, created in the reserve transaction (ADR 0006).
3. **Idempotent step body.** The DBOS step that arms, sends and settles first reads its operation row:
   - `succeeded`: return the stored result; never resend.
   - `armed` (the process died after arming, possibly after sending): mark `uncertain`, keep the full reservation counted as spent, and, if the retry policy allows, create a **new** operation with its own reservation.
   - `reserved`: proceed to arm.
4. **Uncertain charges** stay counted at the full reserved amount until reconciliation confirms or corrects them from provider usage or billing data where the provider offers it. This over-counts rather than under-counts.
5. **Provider job IDs.** Where a provider returns a job ID or accepts an idempotency key, it is stored before polling, and recovery looks up the job instead of resubmitting.
6. **Retry caps** per step (default 2 retries), with exponential backoff. Every attempt is visible in the ledger.
7. **Multi-step artifacts** (generate, upload, record) use content hashes; a nightly sweep reconciles storage objects without records and records without objects.
8. **Daily reconciliation** compares ledger totals with provider-reported usage; drift beyond a tolerance raises an alert and updates the price table.

## What is not guaranteed
- Duplicate paid calls cannot always be prevented, because most model and image APIs accept no idempotency key. They are bounded (each needs its own reservation), capped and visible.
- Reconciliation depends on what each provider reports; where nothing is reported, uncertain charges remain at their reserved amount.
