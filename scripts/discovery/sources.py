"""Trusted RSS/feed sources monitored by the weekly discovery run.

Each source is Australian, long-established, and known for substantive
coverage of LGBTIQ+ community issues. Keeps the source list narrow so
false-positives stay rare — the discovery job weights an article's
reputability check partly on being from one of these outlets.

To add a source, append a dict with id/url/base_host. The discovery
script will pick it up automatically.
"""
from __future__ import annotations

SOURCES: list[dict] = [
    {
        "id":        "star-observer",
        "name":      "Star Observer",
        "feed_url":  "https://www.starobserver.com.au/feed",
        "base_host": "starobserver.com.au",
    },
    {
        "id":        "qnews",
        "name":      "QNews",
        "feed_url":  "https://qnews.com.au/feed/",
        "base_host": "qnews.com.au",
    },
    {
        "id":        "outinperth",
        "name":      "OUTinPerth",
        "feed_url":  "https://www.outinperth.com/feed/",
        "base_host": "outinperth.com",
    },
    {
        "id":        "sbs-pride",
        "name":      "SBS Pride",
        "feed_url":  "https://www.sbs.com.au/pride/feed",
        "base_host": "sbs.com.au",
    },
]

# Article timestamps older than this (days) are skipped — we're only
# interested in genuinely new incidents / updates each week, not back-
# catalogue re-publications.
MAX_ARTICLE_AGE_DAYS = 45
