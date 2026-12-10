# Pledger Customs Idea Factory

The autonomous creative, research, development and innovation system of Pledger Customs.

**Status (2026-12-09): M1 safety core and M2 vertical slice built; M3 command center app, first version.**
What works and what does not is tracked in the [acceptance register](docs/acceptance-register.md) and [known limitations](docs/known-limitations.md).

## Start the command center (Windows)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\Start-IdeaFactory.ps1
powershell -ExecutionPolicy Bypass -File scripts\windows\Install-DesktopShortcut.ps1   # once: desktop shortcut
```

It opens http://127.0.0.1:8766 (this computer only). The first start builds the interface with Node.js.
Elsewhere: `cd interface && npm ci && npm run build`, then `cd factory && uv run python -m idea_factory.api --open`
with `DATABASE_URL` and `FACTORY_ENV` set.

**On your phone (free, private):** install Tailscale on the PC and the phone, signed in to the same
account, then run `scripts\windows\Enable-PhoneAccess.ps1` once and restart the app. It prints a
private `https://<pc>.<tailnet>.ts.net/` address that only devices in your tailnet can open (`-Off`
turns it off). The app has no sign-in yet, so every device in that tailnet gets full use of it: keep
the tailnet to your own devices, or restrict it with Tailscale access rules. The app still listens on
127.0.0.1 only; never use `tailscale funnel` for it.

## Where to start

| Document | Purpose |
| --- | --- |
| [Architecture review](https://claude.ai/artifact/Lmsm2vWxTYdu5aZs4GT7Mg) | Approved architecture (revision 2, approved 2026-12-09) |
| [docs/adr/](docs/adr/) | Architecture decision records |
| [docs/milestones.md](docs/milestones.md) | Implementation milestones, including the early vertical slice |
| [docs/acceptance-register.md](docs/acceptance-register.md) | Every acceptance criterion, how it is verified, and its current status |
| [docs/testing-standards.md](docs/testing-standards.md) | Testing rules and definition of done |
| [docs/metrics.md](docs/metrics.md) | Creative intelligence indicators and how they are computed |
| [docs/dependencies-and-authorizations.md](docs/dependencies-and-authorizations.md) | Everything that needs Stephan's authorization before use |
| [docs/environment.md](docs/environment.md) | Development environment inspection and setup |
| [docs/log/progress.md](docs/log/progress.md) | Progress log |
| [docs/log/decisions.md](docs/log/decisions.md) | Decision log (human decisions and ADR index) |
| [docs/known-limitations.md](docs/known-limitations.md) | Incomplete functionality, technical debt, unverified assumptions |

## Repository layout

```
factory/      Python 3.12 factory engine: API, workflows, gateway, knowledge
interface/    Next.js command center (static export, served by the factory app)
infra/dev/    Local development database (PostgreSQL 16 + pgvector)
scripts/      Developer utilities and the Windows launcher
docs/         Decisions, plans, standards, registers and logs
```

The planned module layout inside `factory/` is described in [ADR 0002](docs/adr/0002-repository-layout-and-languages.md).

## Ground rules

1. No paid service is activated and no charge is incurred without Stephan's explicit authorization.
2. Development and production are separate environments with separate keys, databases and budgets.
3. A guarantee is unverified until the test listed for it in the acceptance register passes.
4. Placeholder or partial functionality is never described as complete.
