# ADR 0012: Manufacturing verification against authoritative sources

- Status: Accepted
- Date: 2026-12-09

## Decision
A manufacturing procedure or material-process compatibility rule is either **unverified** (AI-drafted, sourced or estimated) or **verified for production**. Only verified items can be used in a production authorization.

To be verified, an item needs:
1. A citation to authoritative manufacturer information: the equipment maker's official material settings or manuals, the material supplier's data sheet or safety data sheet, or the outsourced supplier's written specification.
2. The specific equipment model, laser source or process, and material it applies to.
3. A named human verification with date.
4. For safety-relevant items (fumes, fire, eye safety, ventilation), a check against the deterministic prohibited-combination rules, which AI cannot override.

AI-drafted procedures remain useful for planning and costing, clearly marked unverified. Verification expires when the equipment, firmware, material supplier or source document changes.
