# Dependencies requiring Stephan's authorization

Nothing in this list is activated until Stephan authorizes it explicitly. Status values: **Needed now**, **Needed later**, **Authorized** (with date), **Declined**.

| ID | Dependency | Why | Cost | Needed for | Status |
| --- | --- | --- | --- | --- | --- |
| A-01 | Private GitHub repository `pledger-idea-factory` in Stephan's account (`stephanpledger1999-prog`) | The development container's disk is temporary; code must live in version control | Free | M0 | Done 2026-12-09: Stephan created `Pledger-idea-factory` (private) and M0 commits are pushed to `main` |
| A-02 | Development cloud environment for Claude Code sessions in this project, with a setup script that installs PostgreSQL 16 + pgvector, `uv` and Python 3.12 | This project currently runs on a built-in environment with no settings, so the database setup does not persist between sessions | Free | M1 | Done 2026-12-09: Stephan added a cloud environment as the project default (applies to sessions started after that); setup script contents to be verified in the next new session |
| A-03 | Development language-model API key (Claude by default) with a provider-side spend limit, stored as an environment variable in the development environment (readable by commands in that environment's sessions) | Real generation for the vertical slice, only if the subscription backend is not usable | Proposed development cap: $25 for M2 | M2 | Optional (ADR 0016) |
| A-04 | Development image-generation key (Recraft proposed for the slice) with a provider-side spend limit | Basic visual concepts in the slice | Proposed cap: $5 for M2 | M2 | Needed later |
| A-05 | Embeddings for the slice: a local open-source model running in the development environment | Duplicate detection, themes, search, without a paid service | Free | M2 | No authorization needed unless a hosted embedding API is preferred |
| A-06 | Production database and storage (Supabase Pro proposed) | Production environment | From $25 per month | After M3 | Needed later |
| A-07 | Production worker host (Railway or Fly.io proposed) and interface host (Vercel proposed) | Production environment | About $10 to $40 per month combined (estimate) | After M3 | Needed later |
| A-08 | Owned backup storage bucket in Stephan's account (for example AWS S3 or Backblaze B2) | Data ownership independent of the host | A few dollars per month at expected size (estimate) | M3 (restore drill), production | Needed later |
| A-09 | Production model and image provider keys with spend limits | Production operation within the $200 ceiling | Within the approved budget | After M3 | Needed later |
| A-10 | Tracing service (Langfuse) | Trace browsing and prompt management | Free tier or self-hosted | Optional, after M2; the slice uses our own tables | Needed later |

| A-11 | Brand engine budget line ($25 a month proposed, reallocated within the $200 ceiling) | Brand discovery and development from BR-1 | No new spend; reallocation | BR-1 | Needed later |
| A-12 | Any paid trademark, domain or social-handle screening service | Better screening than free public sources | To be quoted | BR-3, optional | Needed later |
| A-14 | Stephan runs `scripts/claude_cli_smoke.py` once on his own machine, signed in to Claude Code with his subscription (or lets a Remote Control session run it there) | Verifies the subscription backend for real (E-10) | Two short requests of subscription usage | M1 | Done 2026-12-09: passed on Stephan's Windows PC (Claude Max) |
| A-15 | Confirmation from Anthropic that unattended, scheduled factory use of Claude Code on Stephan's plan is permitted (or a move to a plan where it is) | Consumer Terms restrict automated access; until confirmed, only personal-batch mode is enabled | Free to ask | Before unattended operation | Needed later |
| A-13 | Any registration, purchase, filing, public account, public market test, or supplier contact for a brand | Launch actions; never done by the factory itself | Varies | BR-5 onward | Requires a separate explicit authorization each time |

## Not required
- DBOS Transact is open-source and runs inside our process; DBOS's paid cloud is not used.
- No domain, email service, marketplace or payment account is needed through Phase 5.
