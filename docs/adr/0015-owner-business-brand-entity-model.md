# ADR 0015: Owner, legal entity, business, brand and product line model

- Status: Accepted (design)
- Date: 2026-12-09
- Supersedes the "one `business_id` per row" wording in the architecture review; the intent (separation of business-specific data) is unchanged.

## Definitions
| Concept | What it is | Example |
| --- | --- | --- |
| Owner | The person or people who own the ventures | Stephan (with Dani where agreed) |
| Legal entity | A registered company or sole proprietorship, if any. Optional; recorded only, never created by the factory | Pledger Customs LLC (if and when registered) |
| Business | An **operating profile**: budgets, registries (capabilities, suppliers), catalog, customers, performance data, settings | Pledger Customs; later, an independently operated brand business |
| Brand | An identity with its own profile, collections and strategy. A brand belongs to one business at a time and may move | A streetwear brand incubated by the factory |
| Product line / collection | A set of products under one brand | A spring collection |
| Product | A sellable item | A specific hoodie design |

A business may operate several brands; a brand does not need its own company; a legal entity may hold several businesses. The factory never assumes which applies.

## Workspace and tenancy
- The **workspace** (the owner's factory) holds shared, non-business knowledge: the idea corpus, themes, research, market signals, creative assets not yet assigned.
- Each business is a tenant inside the workspace: every business-specific row carries `business_id`, with row-level security in PostgreSQL.
- Brands under incubation belong to the **incubator** business until an owner moves them.

## Graduation: brand to independent business
Launch approval can create a new business profile and move the brand into it with its full history, assets, collections, lineage and research. Moving is a recorded event; nothing is copied or lost. The new business gets its own budgets, capability registry, catalog and performance data.

## Knowledge sharing between businesses
Sharing is explicit, granular and recorded: a sharing grant names the source business, target business, data categories (for example research, supplier records, design assets, performance data), and the person who authorized it. Without a grant, a business cannot read another business's private data. Workspace-level knowledge is shared by default; the owner can mark items private to a business.

## Why now
These keys and policies are cheap to put in the first schema and expensive to retrofit, so they are part of milestone M1's schema even though the brand engine is built later.
