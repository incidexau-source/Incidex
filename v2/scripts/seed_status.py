"""One-off: add `status`, `status_date`, `status_detail` columns to
v2/data/incidents.csv and seed them heuristically from title + summary.

- Keyword-based inference for the first pass.
- Hand-curated overrides for the 9 Feb-Nov 2026 rows and a handful of
  other recent cases where the automatic inference would be wrong.
- Pre-2000 fatal cases default to `unresolved_historic`; the Sackar /
  Parrabell overlay has already set context_tags on those.

Run once:

    python3 v2/scripts/seed_status.py

Idempotent — safe to re-run; it rewrites all status cells.
"""
from __future__ import annotations

import csv
import re
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CSV_PATH = REPO / "v2" / "data" / "incidents.csv"

STATUS_VALUES = {
    "convicted", "charged", "arrested",
    "no_conviction", "no_arrest",
    "unresolved_historic", "unknown",
}

# Order matters — earlier wins when multiple patterns match.
INFERENCE: list[tuple[str, re.Pattern]] = [
    ("convicted",       re.compile(r"\b(jailed|sentenced|convict(ed|ion)|pleaded? guilty|found guilty|guilty plea|penalised|fined(?!\s+about)|ordered to pay|sent to (detention|prison)|placed on (a )?community corrections? order|good behaviour bond|prison sentence|community corrections? order|suspended sentence|non-parole)\b", re.I)),
    ("no_conviction",   re.compile(r"\b(walks? free|walked free|acquitted|charges dropped|no further action|withdrew charges|not guilty|dismissed by court|case dropped|charges withdrawn)\b", re.I)),
    ("charged",         re.compile(r"\b(charged|facing charges|court appearance|before the courts?|committed to stand trial|awaiting (trial|sentencing)|appeared in court|faces court)\b", re.I)),
    ("arrested",        re.compile(r"\b((multiple|several|dozens of|trentaine de suspects|\d+)\s+(arrests?|arrested|suspects? arrêtés)|arrest(ed|s) (made|have been made)|taken into custody|detained by police|in custody|suspects? arrested)\b", re.I)),
    ("no_arrest",       re.compile(r"\b(no arrests?( made| reported)?|unsolved|cold case|no suspects? identified|no one (has been )?charged|appeal for (information|witnesses)|police seeking|hunt(ing)? for|still at large|yet to be identified)\b", re.I)),
    ("unresolved_historic", re.compile(r"\b(parrabell|sackar|special commission|re-?opened|historic(al)? (case|murder)|decades-old)\b", re.I)),
]

# Hand-curated overrides — the Feb-Nov 2026 additions and a few recent cases
# where the summary text doesn't give a clean keyword hit.
OVERRIDES: dict[str, tuple[str, str]] = {
    # id : (status, status_detail)
    "2024-01-shepparton-tse-couple-homophobic-gang":
        ("no_arrest", "No arrests reported; couple relocated from Shepparton"),
    "2026-02-sydney-is-linked-offender-walks-free":
        ("no_conviction", "Walked free from court despite filmed attack; prompted calls for law reform"),
    "2026-04-brisbane-come-to-daddy-arson":
        ("no_arrest", "No arrests reported; no security cameras at venue"),
    "2026-06-ballarat-floral-pride-flag-vandalism":
        ("no_arrest", "City of Ballarat condemned as malicious; no arrests reported"),
    "2026-08-dandenong-five-teens-arrested-dating-app":
        ("charged", "Five males aged 16-18 charged; two 18-year-olds face kidnapping, armed robbery and sexual assault charges"),
    "2026-08-brisbane-teen-boxer-grindr-honeytrap":
        ("convicted", "Two-year prison sentence; described by Crown as a hate crime"),
    "2026-10-adelaide-film-festival-patron-attacked":
        ("no_arrest", "South Australia Police investigating; no motive determination at time of reporting"),
    "2026-11-newtown-pistou-pride-flag-defaced":
        ("no_arrest", "Reported by business; no arrests"),
    "2026-11-sydney-greenwich-office-vandalism":
        ("charged", "Man charged following NSW Police investigation"),
}


def infer_status(row: dict[str, str]) -> tuple[str, str]:
    text = f"{row.get('title', '')} {row.get('summary', '')}"
    for status, pat in INFERENCE:
        if pat.search(text):
            return status, ""

    date_str = row.get("date") or ""
    year = int(date_str[:4]) if date_str[:4].isdigit() else None

    # Pre-2000 case with no other signal: likely historic, often fatal
    if year is not None and year < 2000:
        return "unresolved_historic", ""

    # 2015+: a recent incident whose reporting mentions no arrest, charge
    # or conviction almost certainly didn't produce one. This is the honest
    # default — Australian hate-crime reporting routinely stops at "police
    # are investigating". Flag it as such rather than hiding behind
    # "unknown".
    if year is not None and year >= 2015:
        return "no_arrest", ""

    # 2000–2014: harder to know retrospectively, leave as unknown for
    # manual review.
    return "unknown", ""


def main() -> None:
    if not CSV_PATH.exists():
        sys.exit(f"CSV not found: {CSV_PATH}")

    with CSV_PATH.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
        original_fields = list(csv.DictReader(CSV_PATH.open(encoding="utf-8")).fieldnames or [])

    # Insert new fields in the right position (after severity, before sources)
    new_fields: list[str] = []
    for f in original_fields:
        new_fields.append(f)
        if f == "severity":
            for nf in ("status", "status_date", "status_detail"):
                if nf not in original_fields:
                    new_fields.append(nf)

    counts: dict[str, int] = {v: 0 for v in STATUS_VALUES}
    overrides_applied = 0

    for row in rows:
        if row["id"] in OVERRIDES:
            status, detail = OVERRIDES[row["id"]]
            overrides_applied += 1
        else:
            status, detail = infer_status(row)

        if status not in STATUS_VALUES:
            sys.exit(f"inference produced invalid status {status!r} on {row['id']}")

        row["status"] = status
        row["status_detail"] = detail
        row["status_date"] = row.get("added_at") or date.today().isoformat()
        counts[status] += 1

    # Write back preserving the original dates and order
    with CSV_PATH.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=new_fields)
        w.writeheader()
        w.writerows(rows)

    print(f"Wrote {len(rows)} rows with status field.")
    print(f"Overrides applied: {overrides_applied}")
    print("Status distribution:")
    for k in sorted(counts, key=lambda x: -counts[x]):
        print(f"  {counts[k]:4d}  {k}")


if __name__ == "__main__":
    main()
