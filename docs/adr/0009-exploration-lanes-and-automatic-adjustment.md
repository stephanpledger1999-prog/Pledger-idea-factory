# ADR 0009: Exploration lanes and limits on automatic adjustment

- Status: Accepted
- Date: 2026-12-09

## Settings owned by humans
Only Stephan or Dani can change these:
- Lane **targets** (initially 35% established, 30% adjacent, 35% experimental).
- Lane **bands**: how far automatic adjustment may move away from a target (default plus or minus 5 percentage points).
- Lane **floors** (default: experimental never below 20%).
- Every budget ceiling, layer budget, review capacity and mission budget pool.

## Three kinds of change
| Kind | Example | Approval | Constraints |
| --- | --- | --- | --- |
| Automatic, within bands | Diversity is falling, so experimental moves from 35% to 39% for the next week | None; logged and visible in the digest | Stays inside bands and floors; never changes a ceiling; reverts to target when its trigger clears or after 14 days |
| Proposal | Change the experimental target from 35% to 30% | Required | Must cite **verified commercial evidence** (sales, test sales). Approval and rejection counts may be shown but cannot be the basis. At most 5 points per lane per month. Expires after 30 days unanswered |
| Human change | Stephan sets experimental to 50% | Is the approval | Bands move with the new target; logged in the audit log |

Precedence: a human change always wins and cancels any open proposal for the same setting. Automatic adjustments are computed against the current human targets and bands only.

## Strategy bandit
Within each lane, a bandit shifts budget between generation strategies. Its reward is qualified distinct ideas per dollar until commercial evidence exists; human approvals are a separate, labeled taste signal. No strategy falls below a minimum share (default 5% of its lane).
