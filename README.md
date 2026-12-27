# google-maps-list-standardizer-editor

An agent skill (Claude Code, Codex and others that read `SKILL.md`) plus a small Python tool. Together they tidy
**hundreds of saved lists in Google Maps**: consistent bilingual names within the 40-character limit, one emoji icon
per type, descriptions, and safe merging of duplicates.

Existing tools mostly export lists or create new ones. This skill fixes the lists you already have. It takes a
snapshot first, audits it with code, lets you decide, and then applies changes in logged batches.

## What is inside
| File | Purpose |
|---|---|
| `SKILL.md` | The procedure, the naming standard, and the pitfalls of the Maps web UI |
| `scripts/gmls.py` | `audit`, `similar`, `plan`, `export` (CSV for review), `decisions`, `log`. Standard library only. |
| `scripts/maps_snippets.js` | JavaScript for the browser tab: collect all list names, read one list, go back, add a place |
| `config.example.json` | Limits, description language markers, place abbreviations, icon legend |
| `examples/lists.example.json` | A fake snapshot to try the tool on |

## Quick start
```bash
python scripts/gmls.py audit   --lists examples/lists.example.json --config config.example.json
python scripts/gmls.py similar --lists examples/lists.example.json --config config.example.json
python scripts/gmls.py plan    --lists examples/lists.example.json --config config.example.json
python -m pytest tests
```

Install with the [skills](https://skills.sh) CLI (Claude Code, Codex, Cursor and other agents):

```bash
npx skills add dobrawwwcom/google-maps-list-standardizer-editor
```

Or copy this folder to `~/.claude/skills/google-maps-list-standardizer-editor/`
(for a single project: `.claude/skills/`).

## Snapshot format
Each list is one object: `id`, `name`, `places`, `icon`, `description`, and optionally `private`, `deleted`,
`decision` and `proposed: {name, icon, description}`. A list without `proposed` is treated as already OK.

## Important
- **There is no Google API for saved lists.** Everything goes through the web UI, which Google changes without
  notice. The selectors in `maps_snippets.js` were checked in December 2026.
- Automating your own account is at your own risk. Go slowly: trial lists first, then batches of 20.
- Maps has no undo. The tool writes backups and a change log, but deletions in Maps are final.
- Use it on your own account only.

## License
MIT
