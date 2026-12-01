# Incidex v2

The clean-slate rewrite. Three pages, one CSV, one extractor. No cron jobs.

## Structure

```
v2/
  map.html             # the map — primary page
  stats.html           # statistics, thematic patterns, accountability
  jurisdictions.html   # state-by-state LGBTIQ+ legal protections
  legal_cases.html     # civil legal matters (vilification, defamation)
  report.html          # community incident reporting form
  about.html           # methodology, schema, scope rule, definitions
  styles.css           # shared styles (light + dark)
  data/
    incidents.csv      # single source of truth
    legal_cases.csv    # civil legal matters
    jurisdictions.json # per-jurisdiction legal reference
    incidents.audit-flags.csv  # review-queue record (audit history)
  scripts/
    migrate.py         # one-shot: v1 CSV -> v2 CSV
    add.py             # add one incident from a news URL
    seed_status.py     # one-off: add status field + seed heuristically
  vendor/              # self-hosted Leaflet + PapaParse (no CDN dependency)
  SCHEMA.md            # the full field / enum reference
  README.md            # this file

# Serverless (outside v2/)
api/
  report.js            # POST endpoint for community reports -> GitHub issue
```

## Community reporting pipeline

The `report.html` form POSTs to `/api/report`, a Node.js serverless
function that creates a GitHub issue labelled `community-report` in this
repository. A human reviews the issue; if accepted, run
`python3 v2/scripts/add.py <source-url>` to extract the incident into
the dataset.

**Required Vercel env var**: `GITHUB_TOKEN`
  - Fine-grained Personal Access Token
  - Scope: only this repository (`incidexau-source/Incidex`)
  - Permissions: Issues: Read and write (nothing else)
  - Set in Vercel: Project Settings -> Environment Variables (Production + Preview)

Without the token the endpoint returns a graceful 503 pointing reporters
to `incidexau@gmail.com`.

Spam defence: honeypot field (invisible to humans). Additional controls
(Cloudflare Turnstile, rate limiting) can be layered later if needed.

## Local preview

The pages are static. Serve the repo root and visit `/v2/`:

```
python3 -m http.server 8000
```

Then open <http://localhost:8000/v2/map.html>.

## Deploying

Vercel serves `/v2` alongside the current live site: visit
`https://incidex.au/v2` when the branch is deployed. The old site at `/`
keeps working unchanged. Flip the root to v2 by updating `vercel.json`'s
`/` rewrite to point at `/v2/map.html` when you're ready.

## Adding an incident

```
export ANTHROPIC_API_KEY=...
pip install anthropic requests trafilatura
python3 v2/scripts/add.py https://www.abc.net.au/news/.../...
```

The script fetches the article, asks Claude (`claude-opus-5-5` with
adaptive thinking) to extract structured fields, geocodes with Nominatim,
prints the proposed row, and appends on confirm. For cheaper extraction,
change `MODEL` in `scripts/add.py` to `"claude-haiku-5-5"` — ~40x cheaper
with a modest quality tradeoff.

## Re-migrating

After schema changes, re-run the migration to rebuild the CSV from the
v1 dataset:

```
python3 v2/scripts/migrate.py
```

This rebuilds `v2/data/incidents.csv` from `data/incidents_in_progress.csv`.
Manual edits to `v2/data/incidents.csv` are preserved between migrations
only if you commit them to v1 first — the migration is a rebuild, not a
merge.

---

<sup>Last Vercel webhook check: 2026-11-30.</sup>

