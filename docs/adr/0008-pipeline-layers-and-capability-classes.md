# ADR 0008: Pipeline layers and the four capability classes

- Status: Accepted
- Date: 2026-12-09

## Pipeline layers
Five independently configurable layers: (1) raw discovery, (2) qualified concepts, (3) developed concepts, (4) human review, (5) prototyping and production. Each has its own budget, throughput limit, schedule, quality threshold and priority, all stored as settings. Review capacity (initially 10 ideas a week) never limits layers 1 to 3. When a downstream layer is full, upstream layers continue; unspent budget is held or released to discovery according to a setting.

## Capability classes
| Class | Meaning | Discovery and evaluation | Production authorization |
| --- | --- | --- | --- |
| Current | Equipment or process owned, installed and verified by a person | Yes | Possible, subject to ADR 0012 and a named human authorization |
| Planned | Decided or budgeted, not yet owned and verified | Yes | No |
| Future or experimental | Possible later, emerging or speculative | Yes | No |
| Outsourced or partner | Produced by a third-party manufacturer or partner | Yes, including comparison against buying equipment | Only with a **verified supplier record**: confirmed capabilities, current costs and lead times, quality requirements and acceptance checks, plus a named human authorization |

Rules:
- No equipment is assumed purchased. Every registry entry starts as planned, future or unverified outsourced; only a human verification record makes it current or verified outsourced.
- An idea's class is computed from everything it requires; the most restrictive requirement decides production eligibility.
- The capability opportunity analysis compares, for each non-current capability, the value of ideas it unlocks against buying equipment, outsourcing, or waiting. It is advisory and has no purchasing or ordering ability.
- Supplier verification records expire (default 180 days) and must be re-confirmed.
