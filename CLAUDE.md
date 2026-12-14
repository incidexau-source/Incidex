# Incidex — project context for Claude

A public, map-based record of LGBTIQ+ hate crimes in Australia. Live at
<https://www.incidex.org>. One person maintains it; auditability and
source-grounded claims are the whole point.

## Layout

```
.
├── map.html              # primary page — Leaflet map
├── stats.html            # numeric summaries + aggregate-vs-mapped gap
├── jurisdictions.html    # state-by-state LGBTIQ+ legal protections
├── legal_cases.html      # 61 landmark legal cases
├── report.html           # two-track community reporting form
├── about.html            # methodology, scope rule, definitions
├── styles.css            # shared, light + dark via prefers-color-scheme
├── og-image.png          # 1200×630 social preview card
├── data/
│   ├── incidents.csv            # map source of truth (265 rows)
│   ├── legal_cases.csv          # legal cases page source (61 rows)
│   ├── jurisdictions.json       # jurisdictions page source
│   ├── aggregates.json          # suburb-level official counts (NSW Police, Vic CSA, Vic Police)
│   └── incidents.audit-flags.csv # review trail for borderline scope calls
├── scripts/
│   ├── add.py           # the ONLY approved way to add an incident
│   ├── migrate.py       # historical — already run
│   ├── migrate_legal.py # historical — already run
│   └── seed_status.py   # one-off; idempotent if re-run
├── vendor/              # self-hosted Leaflet + PapaParse (no CDN)
├── api/report.js        # Vercel serverless — receives report.html POSTs
├── vercel.json          # routing + per-file-type Cache-Control
└── SCHEMA.md            # authoritative field + enum reference
```

`incidex-lgbtiq-legal-guide/` is a separate sub-project. Don't touch it unless
asked.

## The editorial scope rule (apply to every candidate incident)

Both must be true:

1. **Criminal OR threatening conduct** — not opinion, not civil-vilification
   only, not defamation.
2. **Hostility toward LGBTIQ+ people is evidenced** in the act, the words, or
   the context.

Public-figure opinion, disagreeable public statements, and civil defamation
cases do **not** qualify. Civil vilification goes on `legal_cases.html`, not
on the map. When in doubt, log the decision in
`data/incidents.audit-flags.csv` rather than editing silently.

Full rules in `SCHEMA.md` and `about.html#what-counts`.

## Dataset conventions

- **Never edit `data/incidents.csv` by hand.** Always run
  `python3 scripts/add.py <url>`. The hook in `.claude/settings.json` will
  warn you if you try.
- Enum values live in `SCHEMA.md`. Status enum:
  `convicted` / `charged` / `arrested` / `no_conviction` / `no_arrest` /
  `unresolved_historic` / `unknown`.
- `data/aggregates.json` is for **official aggregate counts** (police
  releases, FOI, inquiries). Never invent individual incidents from
  aggregates — they live in separate layers.
- `data/incidents.audit-flags.csv` is append-only. Don't delete rows from it;
  that's the record of why a borderline case was or wasn't included.

## Git flow

- Development branch: `claude/project-updates-cleanup-s3xg3w`.
- Feature branches named `feature/*`; historical ones named `v2/*`.
- Open PRs to `main`. **The human merges — don't merge via API.**
- Vercel auto-deploys on every push to `main`.

## Style

- Vanilla HTML/CSS/JS. No React, no build step, no framework-of-the-month.
  `vendor/` is self-hosted Leaflet + PapaParse, deliberately CDN-free.
- Assets are versioned with `?v=YYYYMMDD` on `<link>` / `<script>` / `fetch()`
  URLs. Bump the date when CSS/JS changes behaviourally.
- `vercel.json` headers: **last-matching rule wins per header**, so catch-all
  rules go first, specific overrides last. Rewrites (`/map`, `/v2/*`) do NOT
  carry their destination's headers — headers match the request URL.
- No emojis in files. No multi-line docstrings. No one-off helper functions
  for something only called once. Three similar lines beats a premature
  abstraction.

## Never do

- Claim a figure without a citeable source. Every number has a URL behind it.
- Put aggregate counts and individual incidents in the same CSV row.
- Name an alleged perpetrator in an anecdotal report — defamation risk.
  `api/report.js` carries a reviewer checklist that flags this.
- Add tests, CI, or a build system that would break "static files on Vercel".
- Resurrect anything from the pre-root-promote `v2/` namespace. All paths now
  live at the repo root.

## Setup for Claude Code sessions

- Hooks in `.claude/settings.json` validate JSON and CSV files on edit.
- No sub-agents or slash commands yet — they're planned additions after this
  PR. For now, if you need a specialised workflow, just ask directly.
- The deploy credential for Vercel and the GitHub PAT for `api/report.js` live
  in the Vercel project environment variables, not in this repo.

## Weekly discovery automation

`.github/workflows/weekly-discovery.yml` runs every Thursday at 06:00 AEDT
and can be triggered manually from the Actions tab. See
`scripts/discovery/README.md` for the full flow. Summary:

- Fetches RSS from Star Observer, QNews, OUTinPerth, SBS Pride.
- Grades each new article with Claude against the four 95%-confidence
  conditions (scope, not-duplicate, mappable, reputable source).
- ≥ 0.95 on all four → commits directly to `main` (new incident, or
  patches an existing row if the article is a material update like a
  sentencing / appeal outcome).
- Below threshold → opens a GitHub issue for review.
- Every URL seen is recorded in `data/discovery-cache.json` so nothing
  is re-processed.

Required repo secret: `ANTHROPIC_API_KEY`.

The hook in `.claude/settings.json` is independently invoked by
`scripts/weekly_discovery.py` as a pre-commit guard, so the schema
contract still applies even when Claude Code isn't driving the edit.
