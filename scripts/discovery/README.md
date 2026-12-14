# Weekly discovery automation

Runs every Thursday at 06:00 AEDT from `.github/workflows/weekly-discovery.yml`
and on demand via the Actions tab's "Run workflow" button.

## What it does

1. Fetches RSS from the trusted outlets in `scripts/discovery/sources.py`
   (Star Observer, QNews, OUTinPerth, SBS Pride). Articles older than 45
   days are skipped.
2. Filters out URLs already seen (tracked in `data/discovery-cache.json`,
   capped at the 5000 most-recent).
3. For each new article, fetches the body text (via `trafilatura`) and
   asks Claude (`claude-opus-5-5`) to grade it against the project's
   four 95%-confidence conditions:

   - **Scope match** — the two-part editorial rule from `CLAUDE.md`
     (criminal/threatening + hostility evidenced).
   - **Not a duplicate** of any existing entry in `data/incidents.csv`
     or `data/legal_cases.csv` — and if it IS the same event, detects
     whether it is a material update (sentencing, conviction, appeal
     outcome).
   - **Mappable** — a specific suburb or locality is derivable.
   - **Reputable source** — one of the trusted outlets.

4. Decision:

   - **All four conditions ≥ 0.95** AND not a stale duplicate →
     automatic ingest.
     - New incident: extract via `scripts/add.py`'s Claude extractor,
       append a row to `data/incidents.csv`, run the project's own
       `.claude/hooks/validate.py` as a pre-commit guard, commit and
       push to `main` (which auto-deploys through Vercel).
     - Material update: patch the matching existing row's
       `status_detail` + `status_date` (incidents) or `outcome_text`
       (legal cases), same commit + push.
   - **Below threshold, OR unclear, OR a new legal case** (not yet
     automated) → open a GitHub issue with the classifier's verdict so
     you can decide manually.

5. Updates `data/discovery-cache.json` with every URL seen this run,
   including rejections, so nothing is re-processed next week.

## Required secret

Set once in the repository settings → Secrets and variables → Actions:

- `ANTHROPIC_API_KEY` — a working Claude API key.

`GITHUB_TOKEN` is automatically provided by Actions and has enough scope
(`contents: write`, `issues: write`) because the workflow declares those
permissions explicitly.

## Running on demand

- Actions tab → "Weekly discovery" → "Run workflow".
- The `dry_run` input, when set to `true`, opens issues for every
  candidate but commits nothing. Useful for tuning the threshold or
  sanity-checking a week without deploying.

## Why the threshold can be wrong

Claude's `overall_confidence` is a self-estimate. It has no probabilistic
guarantee. The 0.95 cut-off is a calibration choice that assumes:

- Every candidate article already comes from a short list of reputable
  outlets (so "reputable source" is usually a given).
- Duplicate detection uses a compact id/title index, not fuzzy text
  similarity on the article body, so near-duplicates with very different
  wording may slip past.
- Scope decisions on edge cases (public-figure opinion, civil
  vilification) are handled correctly by the system prompt most of the
  time, but border-cases should land in the issue queue.

If false positives appear, lower `THRESHOLD` in
`scripts/discovery/classifier.py` or stop the workflow via its concurrency
group. Every auto-ingested row is logged in the commit message so it's
trivial to revert.
