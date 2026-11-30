# Incidex v2 — Incident Schema

One CSV is the source of truth: `v2/data/incidents.csv`. Every row describes a
single documented incident. The map and stats pages read this file directly;
nothing else writes to it except the `scripts/add.py` extractor and manual
edits reviewed by a human.

## Fields

| Field            | Type              | Required | Notes                                               |
|------------------|-------------------|----------|-----------------------------------------------------|
| `id`             | string            | yes      | Stable slug, e.g. `2020-02-fitzroy-jacobs`          |
| `title`          | string            | yes      | One-line headline, ≤140 chars                       |
| `date`           | ISO date          | yes      | Date of the incident itself, not reporting date     |
| `location`       | string            | yes      | Free-text, e.g. `Fitzroy Gardens, Melbourne, VIC`   |
| `latitude`       | float             | yes      | Geocoded; Nominatim default                         |
| `longitude`      | float             | yes      |                                                     |
| `summary`        | string            | yes      | 2–3 sentences, plain prose                          |
| `incident_type`  | enum (single)     | yes      | See below                                           |
| `target_identity`| enum (single)     | yes      | See below                                           |
| `context_tags`   | enum list, `;`-sep| no       | Zero-to-many. See below                             |
| `severity`       | enum (single)     | yes      | See below                                           |
| `status`         | enum (single)     | yes      | Outcome status (see below). Powers the accountability metrics on the stats page. |
| `status_date`    | ISO date          | no       | When status was last confirmed. Defaults to `added_at` if blank. |
| `status_detail`  | string            | no       | Free-text qualifier, e.g. `"2 years prison, 6 months non-parole"` or `"man charged, awaiting trial"`. |
| `sources`        | URL list, `;`-sep | yes      | One or more trustworthy news / official sources     |
| `added_at`       | ISO datetime      | yes      | When the row was committed to the dataset           |

State/territory is derived from the geocode at render time, not stored.

## Enumerations

### `incident_type` (single)
- `murder`
- `assault`
- `threat`
- `harassment`
- `hate_speech`
- `vandalism`
- `conversion_practice`

### `target_identity` (single)
- `gay_man`
- `lesbian`
- `bisexual`
- `trans_woman`
- `trans_man`
- `non_binary`
- `intersex`
- `lgbtiq_general` — article names "LGBTIQ community" with no specific subgroup
- `unknown`

### `context_tags` (multi, zero-to-many, semicolon-separated)

These are the thematic bylines that surfaced from analysis of the v1 dataset.
They power the map's filter chips and the "patterns" section of the stats page.

- `dating_app_lure` — Grindr / Tinder / Scruff lure attack
- `beat_or_cruising_area` — park, beach, headland historically used as a beat
- `venue_or_bar` — attack on or near an LGBTIQ-serving venue
- `street_public` — public street with no venue / beat context
- `home_invasion` — in the victim's residence
- `gang_or_group` — multiple attackers acting together
- `weapon_involved` — knife, bottle, firearm, machete
- `coward_punch` — one-punch / king-hit
- `religious_extremism` — IS-inspired or Islamist motive named by police / court
- `far_right` — neo-Nazi, white nationalist motive named
- `drag_event_target` — drag performer, drag storytime, drag show targeted
- `pride_symbol_vandalism` — rainbow crossing, flag, mural
- `school_or_youth` — perpetrator or victim school-aged, or setting is a school
- `online_harassment` — doxxing, co-ordinated social media abuse
- `police_conduct` — police bias, mishandling or misconduct central to the story
- `cold_case_historic` — pre-2000, unsolved at the time, or reopened by the
  Parrabell review / Sackar Special Commission of Inquiry

### `severity` (single)
- `critical` — fatal or life-threatening
- `high` — serious injury or significant lasting harm
- `medium` — minor injury, significant property damage, or credible threats
- `low` — vandalism, hate speech, verbal abuse, minor property

### `status` (single)

Outcome of the matter at the point of our last check. A row's status can
change over time as new reporting emerges; `status_date` records when the
status was last confirmed.

- `convicted` — perpetrator was convicted (plea or verdict). `status_detail`
  should record the sentence where known.
- `charged` — charges have been laid and the matter is before the courts, or
  awaiting trial / sentencing.
- `arrested` — arrest made but no charges laid yet (or charges not yet
  reported).
- `no_conviction` — charges dropped, acquittal, or no further action by
  police. Covers cases where the matter was ventilated by authorities and
  ended without a conviction.
- `no_arrest` — reported publicly (and usually to police) but no arrest,
  charge or suspect named at time of last check. The most common outcome.
- `unresolved_historic` — pre-2000 case that was never resolved at the time.
  Many of these have been re-examined by the NSW Parrabell review and the
  Sackar Special Commission of Inquiry; use this status for those cases
  unless a conviction has since been secured.
- `unknown` — status cannot be determined from available reporting.

## Editorial scope — what counts as an incident

An entry qualifies when **both** are true:

1. **The conduct is criminal or physically threatening.** Bodily harm (or
   attempt), threats of violence, arson, criminal damage to property, weapon
   use, trespass, stalking, or a course of conduct amounting to criminal
   harassment. Hate speech qualifies **only when charges are laid under
   incitement or threatening-speech laws** — offensive opinion on its own
   does not.
2. **Anti-LGBTIQ hostility is evidenced.** Attributed by police, named in
   court, or clearly conveyed by the perpetrator's conduct (slurs during
   the act, targeting of pride symbols, lured via a queer dating app,
   lured over the target's known identity).

### Explicit exclusions

- **Opinion by public figures** (councillors, MPs, commentators, columnists)
  — however disagreeable — unless it becomes a criminal threat or incitement
  that has actually been charged.
- **Defamation of named individuals.** A civil wrong distinct from hate
  crime, even when the content is anti-LGBTIQ. Belongs in a different
  tracker.
- **Discrimination complaints and civil vilification orders.** Significant
  matters, but a separate category from the map; could live on a legal-cases
  page later.
- **Policy announcements, parliamentary debates, inquiries, reports.**
  Context, not incidents.
- **Overseas incidents involving Australians** (e.g. abuse of an Australian
  athlete during an away match). Out of scope — Incidex is an Australian
  map.

### Editorial principles

- An incident is documented when at least one trustworthy source (mainstream
  media, court record, parliamentary report, verified community reporting
  outlet) has reported it.
- One row per incident. Related charges, follow-ups and sentencing updates
  are additional sources on the same row, not new rows.
- If identity is not stated by sources, use `lgbtiq_general` or `unknown`;
  never infer.
- `context_tags` are factual descriptors of how the incident happened,
  drawn from source reporting. Do not tag `religious_extremism` or
  `far_right` unless a named authority (police, court, journalist with
  named source) has made that attribution.
