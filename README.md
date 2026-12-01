# Incidex

Documenting LGBTIQ+ hate crimes in Australia — a public, map-based record
compiled from news reporting, court records and community submissions.

Live site: <https://www.incidex.org>

## Structure

```
.
├── map.html             # the map — primary page
├── stats.html           # statistics, thematic patterns, accountability
├── jurisdictions.html   # state-by-state LGBTIQ+ legal protections
├── legal_cases.html     # landmark legal cases (vilification, family law, etc.)
├── report.html          # community incident reporting form
├── about.html           # methodology, schema, scope rule, definitions
├── styles.css           # shared styles (light + dark)
├── data/
│   ├── incidents.csv         # single source of truth for the map
│   ├── legal_cases.csv       # landmark legal matters
│   └── jurisdictions.json    # per-jurisdiction legal reference
├── scripts/
│   ├── add.py           # add one incident from a news URL (uses Claude API)
│   ├── migrate.py       # rebuild incidents.csv from a working CSV
│   ├── migrate_legal.py # one-off: expand legal_cases.csv schema
│   └── seed_status.py   # one-off: heuristically seed the status field
├── vendor/              # self-hosted Leaflet + PapaParse (no CDN dependency)
├── api/
│   └── report.js        # Vercel serverless endpoint for the report form
├── SCHEMA.md            # the full field / enum reference
└── vercel.json          # routing + cache headers
```

## Running locally

The pages are static. Serve the repo root:

```bash
python3 -m http.server 8000
```

Then open <http://localhost:8000/>.

## Adding an incident

```bash
export ANTHROPIC_API_KEY=sk-...
python3 scripts/add.py https://www.abc.net.au/news/.../...
```

`add.py` fetches the article, extracts structured fields with the Claude
API, prints the draft row for review, and appends it to
`data/incidents.csv` after confirmation.

## Community reporting pipeline

`report.html` POSTs to `/api/report`, a Node.js serverless function
(deployed on Vercel) that creates a GitHub issue in this repository.
A human reviews the issue; if accepted, run `scripts/add.py` to
extract the incident.

Environment variables required for `/api/report`:

- `GITHUB_TOKEN` — fine-grained PAT with `Issues: write` on this repo.

## Scope

See [SCHEMA.md](./SCHEMA.md) and [about.html](./about.html#what-counts)
for the editorial scope rule (criminal / threatening conduct evidencing
hostility toward LGBTIQ+ people).

## Contributing

Report incidents through the form at <https://www.incidex.org/report>,
or by email to <incidexau@gmail.com> with a link to trustworthy news
reporting.
