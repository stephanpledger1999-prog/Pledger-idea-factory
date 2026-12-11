# ADR 0024: Local semantic similarity, artwork image similarity, owned backups, file readiness

- Status: Accepted (Stephan's stabilization directive, 2026-12-10). Built and tested in the cloud container; calibration, backfill and the backup drill still to run on the PC
- Date: 2026-12-11
- Extends: ADR 0003 (owned backups), ADR 0012 (manufacturing verification), ADR 0013 (creative metrics), ADR 0018 (artwork, adaptation)

## Context
Similarity used a lexical hashing embedder (`hashing-v1-512`), and its statistics were shown as if they measured originality. Backups were planned but never built or tested. Production files from `adapt` were resized PNGs that the app listed as "Production files".

## Decision
1. **Local text embeddings** through `fastembed` (ONNX, runs on the CPU, no paid service): `local-bge-small-en-v1.5` (default, MIT) and `local-minilm-l6-v2`. Models download once (about 70 MB) into `FACTORY_MODEL_CACHE`.
2. **Nothing switches silently.** A model becomes active only through `embeddings use`, which requires a saved calibration and vectors for every active idea (`embeddings calibrate`, `embeddings backfill`). Until then the hashing embedder stays active, and the Command Center and reports say "word-overlap check, not semantic".
3. **Calibration on a labelled benchmark** (`knowledge/semantic_benchmark.json`, 44 hand-written pairs: duplicate, variant, related, unrelated). Thresholds are chosen from the benchmark; automatic duplicate marking stays off unless a threshold reaches 90% precision. With bge-small it does not (paraphrased duplicates and close variants overlap: means 0.79 vs 0.86), so duplicates are listed as candidates for a person (`embeddings duplicates`) and never marked automatically. Ranking accuracy on the benchmark: bge 0.85, MiniLM 0.84, hashing 0.69.
4. **Artwork image similarity** with a local CLIP image model (`local-clip-vit-b-32-flat`: transparent art is flattened onto mid-grey first, because ink separations keep the design only in the alpha channel), vectors in `artwork_embedding` (migration 0018) keyed by the file's sha256, so a changed file gets a new vector. `GET /api/artwork/{id}/similar` and `embeddings artwork-similar|artwork-duplicates`. Thresholds (0.95 same picture, 0.85 looks alike) are provisional, from synthetic checks only (resized 0.99, inverted 0.96, recoloured 0.89, unrelated 0.55-0.75).
5. **Owned backups**: `backup --out DIR [--check]` writes `pg_dump` output taken from the same snapshot as a manifest of per-table row counts and content digests, plus a copy of every asset file with its sha256. `restore-check DIR` restores into a scratch database and compares migrations, every table row for row, all foreign keys and every file hash, and reports missing or damaged files instead of passing them.
6. **Readiness verdict on production files**: every adaptation records `reference_only`, `needs_checks` or `print_candidate` with reasons (embroidery needs digitizing, vinyl a vector cut path, screen print separations, laser a material test, low effective dpi, automatic background removal, crop share). Every verdict ends with "Not verified on a machine or material". The app calls them production drafts.

Addendum (2026-12-11, Stephan: "allow both model methods"): the check is a choice of three, set in Settings > Idea similarity or `embeddings use --method lexical|semantic|both`. **Both** links each new idea with the active semantic model first, then runs the hashing model's own pass, so word-for-word copies are still marked near-duplicates (the semantic model never marks any while its duplicate precision is under 90%). A pair keeps one similarity edge, from whichever check found it first. Search always combines keyword search with the semantic model when one is active.

## Limits
- The benchmark is small and written by Claude, not by Stephan or Dani; thresholds should be re-calibrated with pairs they label.
- No vectorizing, colour separation, embroidery digitizing or stitch files are produced.
- A restore onto a different PostgreSQL server needs the factory roles created first (`factory_app` and the owner role); `restore-check` uses a scratch database on the same server.
- Backup storage in a separate account (A-08) is still not set up; the backup folder is wherever the person points it.
