# ADR 0022: Notifications and new-content tracking

- Status: Accepted (Stephan's request, 2026-12-10). Built and tested; live use on the PC pending
- Date: 2026-12-10
- Extends: ADR 0020 (projects, runs), the command center app (operators, sign-in, jobs, activity)
- Numbering: ADR 0021 is reserved for the equipment registry built in parallel

## Context
Stephan wants the factory to feel alive: sidebar counters for new content in every section, a bell and a Notification Center, "New" marks on items, filters (new, recent, updated, viewed), separate read state for Stephan and Dani that survives restarts and devices, grouped batches, follow/mute of projects, brands, universes and categories, preferences, live updates, and notifications only for work that was really saved, with no duplicates from retries or recovery. The Activity Log stays separate.

## Decision
1. **Database triggers record events in the same transaction as the content** (migration 0015). Triggers on ideas, idea versions, review entry, development, artwork and colour versions, product designs, studio assets, categories, discovered creative areas, art topics, projects, collections and their members, brands and brand concepts, universes, characters, proposals, exclusion suggestions, generation runs, failed or uncertain AI calls, rejected outputs, usage-gate events, factory controls and budget thresholds write `content_event` and `notification` rows. A rolled-back write leaves nothing, so only persisted work is announced. `pg_notify('factory_notify')` is delivered on commit.
2. **No duplicates.** Each event has a unique `dedupe_key` (for example `member:<collection>:<type>:<id>`, `job:<id>`); a retried, recovered or restarted step that writes the same thing again finds the key and adds nothing.
3. **Grouping.** Events of one kind and scope from the same app job (`app.job_id`, passed to CLI jobs through `PGOPTIONS`) or within 30 minutes join one notification ("24 new ideas") under an advisory lock. `notification_item` keeps every member, so the notification opens exactly that batch and each item keeps its own read state.
4. **Per-person read state.** `content_read` (item opened; `read_at` NULL means marked unread on purpose) and `notification_read` (unread again when a grouped notification grows). Opening a section changes nothing; opening an item, or an explicit "mark read", does. What a person made by hand (`app.notify_actor`, set by the API with the operator) is not new for that person.
5. **Kinds are data** (`notification_kind`: category, priority, section, wording). Operational kinds (failures, usage limits, budget, stops) are high or critical, show in red and may pop up; routine work never pops up.
6. **Public hook** `notify_content(business, kind, entity_type, entity_id, title, dedupe, project, brand, universe, source)` lets other features (equipment) announce their content without new plumbing.
7. **Live updates** by Server-Sent Events (`/api/notifications/stream`, a LISTEN connection per open window, 10-minute stream lifetime, bursts coalesced), with polling as fallback and when live updates are off.
8. **Preferences and follows** per person (`notification_preference`, `notification_follow`); muted things add to no counter and no notification. Retention prunes read notifications after the longest retention any person chose (at least 7 days).

## Limits
- Daily and weekly summaries are shown in the app on demand; nothing is emailed or sent anywhere.
- Desktop notifications and sounds work only while the app is open in a browser tab.
- Counters are computed per request; fine for tens of thousands of items, may need indexes or materialized counts much beyond.
