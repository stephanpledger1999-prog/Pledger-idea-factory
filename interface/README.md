# interface

The command center: Next.js + TypeScript + Tailwind, built as a static export (`out/`) that
the factory's Python app serves on 127.0.0.1 (`python -m idea_factory.api`). There is no
Node server at run time.

```bash
npm ci --ignore-scripts
npm run build        # writes out/
npm run typecheck
npm run api-types    # regenerate src/lib/schema.d.ts from ../factory/openapi.json
```

API types are generated from the factory's OpenAPI schema (ADR 0002). After changing an
endpoint, run `uv run python -m idea_factory.api --openapi > openapi.json` in `factory/`, then
`npm run api-types` here; CI fails if either file is out of date.

Branding: black, charcoal and metallic gold (`src/app/globals.css`). shadcn/ui from ADR 0002
is not used yet; the few components live in `src/components/ui.tsx`.
