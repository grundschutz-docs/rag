# Agent notes

Data pipeline of grundschutz-docs.de: `export.py` turns the BSI's Grundschutz++ OSCAL catalog into
`data/grundschutzpp-controls.jsonl`; `index.py` embeds it into Qdrant; `query.py` searches. Read
`README.md` and `CONTRIBUTING.md` first.

## Commands

- Tests: `python3 -m unittest discover -s tests`
- Export: `python3 export.py` (inputs via the `GRUNDSCHUTZPP_*` variables, see `.env.example`)

## Rules

- `data/` is generated. Change `export.py`, never the files. `export.py` stays standard library only.
- Link requirements by UUID (`oscal_uuid` in the mapping, `alt-identifier` in the catalog), never by ID: the BSI
  has reassigned IDs. `scripts/generate_docs.py` in `grundschutz-docs/docs` does the same; change both together.
  Background: <https://grundschutz-docs.de/befunde/vergleich-falsche-ziele-nach-neuvergabe/>
- If the export stops because mapping UUIDs disappeared or moved, review the named requirements before
  extending `KNOWN_MISSING_UUIDS` or deleting `data/mapping-uuids.json`.
- The old IT-Grundschutz-Kompendium text is never included, only IDs, relationship and the link to the BSI's PDF.
- Every new check gets a counter-test: break it on purpose and see the test fail.
