"""Run the review search against the OpenAlex API and save the results.

OpenAlex accepts boolean queries (AND, OR, quoted phrases) only in its general
`search` parameter, which looks at titles, abstracts and, where OpenAlex holds
it, full text. To match the title-and-abstract scope used in Scopus and Web of
Science, the script runs the boolean query, rebuilds each abstract from
OpenAlex's inverted index, and keeps only records whose title or abstract
contains at least one term from each of the three blocks.

The query is run once per hazard term, combined with the full insurance and
housing blocks, and results are merged by OpenAlex ID. Two files are written:
the raw pull (every record OpenAlex returned) and the filtered set used for
screening. Both carry the query date so the search can be reported and repeated.

OpenAlex requires a free API key for paging beyond the first page of results.
Create an account at openalex.org, copy the key from openalex.org/settings/api,
and make it available to this script without putting it in any file you share:

    export OPENALEX_API_KEY=your-key            # macOS / Linux, this Terminal window
    set OPENALEX_API_KEY=your-key               # Windows Command Prompt

A free key has a daily budget. Progress is saved after every page, so if the
budget runs out the script stops cleanly and picks up where it left off the
next time it is run.

Usage:
    python src/openalex_search.py --counts      # one request per term: sizes and cost estimate
    python src/openalex_search.py               # full download (resumes automatically)

Requires: requests
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

import requests

from common import (
    OPENALEX_HAZARD, OPENALEX_HOUSING, OPENALEX_INSURANCE, YEAR_FROM, YEAR_TO,
    matches_all_blocks, read_csv, write_csv,
)

API = "https://api.openalex.org/works"
ROOT = Path(__file__).resolve().parents[1]
TYPES = "article|review|preprint|report"
PER_PAGE = 100
PAUSE_SECONDS = 0.6           # complex boolean searches are limited to two per second
COST_PER_SEARCH_PAGE = 0.001   # US dollars, from OpenAlex's published request costs
FIELDS = [
    "openalex_id", "doi", "title", "year", "type", "venue", "authors",
    "cited_by_count", "abstract", "matched_hazard_terms", "query_date",
]


class BudgetExhausted(Exception):
    pass


def block(terms):
    return "(" + " OR ".join(terms) + ")"


def query_for(hazard_term: str) -> str:
    return " AND ".join([hazard_term, block(OPENALEX_INSURANCE), block(OPENALEX_HOUSING)])


def reconstruct_abstract(inverted: dict | None) -> str:
    """Turn OpenAlex's {word: [positions]} index back into text."""
    if not inverted:
        return ""
    slots: dict[int, str] = {}
    for word, positions in inverted.items():
        for p in positions:
            slots[p] = word
    return " ".join(slots[i] for i in sorted(slots))


def remaining_budget(session: requests.Session) -> float | None:
    """Ask OpenAlex how much of today's budget is left (None if it can't be read)."""
    try:
        r = session.get("https://api.openalex.org/rate-limit", timeout=30)
        return float(r.json()["rate_limit"]["daily_remaining_usd"])
    except Exception:
        return None


def get(session: requests.Session, params: dict, max_retries: int = 8) -> dict:
    """GET one page. Waits out per-second rate limits; stops only when the daily budget is spent."""
    for attempt in range(max_retries):
        r = session.get(API, params=params, timeout=90)
        if r.status_code == 200:
            return r.json()
        if r.status_code == 401:
            raise SystemExit(
                "OpenAlex refused the request (401). This usually means the API key is missing or not yet\n"
                "active. Check that OPENALEX_API_KEY is set in this Terminal window (echo $OPENALEX_API_KEY)."
            )
        if r.status_code == 400:
            raise SystemExit(f"OpenAlex rejected the query: {r.text[:500]}")
        if r.status_code == 429:
            left = remaining_budget(session)
            if left is not None and left < COST_PER_SEARCH_PAGE:
                raise BudgetExhausted(r.text[:300])
            try:
                wait = float(r.headers.get("Retry-After") or 0)
            except ValueError:
                wait = 0
            time.sleep(max(wait, min(60, 2 ** attempt)))
            continue
        time.sleep(min(60, 2 ** attempt))
    raise SystemExit(f"OpenAlex kept returning HTTP {r.status_code}: {r.text[:500]}")


def base_params(hazard_term: str) -> dict:
    return {
        "search": query_for(hazard_term),
        "filter": f"publication_year:{YEAR_FROM}-{YEAR_TO},language:en,type:{TYPES}",
        "per_page": PER_PAGE,
        "select": "id,doi,title,publication_year,type,primary_location,authorships,"
                  "cited_by_count,abstract_inverted_index",
    }


def to_row(work: dict, today: str) -> dict:
    loc = work.get("primary_location") or {}
    source = loc.get("source") or {}
    authors = "; ".join(
        (a.get("author") or {}).get("display_name", "") for a in work.get("authorships") or []
    )
    return {
        "openalex_id": work.get("id", ""),
        "doi": work.get("doi") or "",
        "title": work.get("title") or "",
        "year": work.get("publication_year") or "",
        "type": work.get("type") or "",
        "venue": source.get("display_name") or "",
        "authors": authors,
        "cited_by_count": work.get("cited_by_count", ""),
        "abstract": reconstruct_abstract(work.get("abstract_inverted_index")),
        "matched_hazard_terms": "",
        "query_date": today,
    }


def counts(session: requests.Session) -> int:
    total_pages = 0
    print(f"{'hazard term':32} {'matches':>9} {'pages':>7}")
    for term in OPENALEX_HAZARD:
        params = base_params(term) | {"per_page": 1, "select": "id"}
        time.sleep(PAUSE_SECONDS)
        n = get(session, params).get("meta", {}).get("count", 0)
        pages = -(-n // PER_PAGE)
        total_pages += pages
        print(f"{term:32} {n:9d} {pages:7d}")
    print(f"\nAbout {total_pages} requests in total, roughly ${total_pages * COST_PER_SEARCH_PAGE:.2f} "
          f"of OpenAlex budget (a free key allows $1 a day).")
    print("Terms overlap, so the number of unique records will be lower than the sum of matches.")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api-key", default=None, help="OpenAlex API key (default: OPENALEX_API_KEY environment variable)")
    ap.add_argument("--counts", action="store_true", help="Only report matches per term and the expected cost")
    ap.add_argument("--out", default=None, help="Filtered output CSV (default data/raw/openalex_<date>.csv)")
    ap.add_argument("--max-per-term", type=int, default=30000,
                    help="Download at most this many records per hazard term (default 30000)")
    ap.add_argument("--restart", action="store_true", help="Ignore saved progress and start again")
    ap.add_argument("--mailto", default=None, help=argparse.SUPPRESS)  # accepted for older instructions; unused
    args = ap.parse_args(argv)

    key = args.api_key or os.environ.get("OPENALEX_API_KEY", "")
    if not key:
        raise SystemExit(
            "No OpenAlex API key found. Create a free account at openalex.org, copy your key from\n"
            "openalex.org/settings/api, then run:  export OPENALEX_API_KEY=your-key"
        )
    session = requests.Session()
    session.headers["Authorization"] = f"Bearer {key}"

    if args.counts:
        return counts(session)

    raw_dir = ROOT / "data" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    state_path = raw_dir / "openalex_progress.json"
    state = {} if args.restart or not state_path.exists() else json.loads(state_path.read_text())
    today = state.get("query_date") or dt.date.today().isoformat()
    partial_path = raw_dir / "openalex_partial.csv"
    records: dict[str, dict] = {}
    if state and partial_path.exists():
        records = {r["openalex_id"]: r for r in read_csv(partial_path)}
        print(f"Resuming the search started {today}: {len(records)} records already downloaded.", file=sys.stderr)
    state.setdefault("query_date", today)
    state.setdefault("terms", {})

    def save():
        write_csv(partial_path, list(records.values()), FIELDS)
        state_path.write_text(json.dumps(state, indent=2))

    try:
        for term in OPENALEX_HAZARD:
            ts = state["terms"].setdefault(term, {"cursor": "*", "downloaded": 0, "done": False})
            if ts["done"]:
                print(f"{term}: already complete ({ts['downloaded']} records)", file=sys.stderr)
                continue
            params = base_params(term)
            while not ts["done"]:
                params["cursor"] = ts["cursor"]
                data = get(session, params)
                meta = data.get("meta", {})
                if ts["cursor"] == "*":
                    total = meta.get("count", 0)
                    print(f"{term}: OpenAlex reports {total} matches", file=sys.stderr)
                    if total > args.max_per_term:
                        print(f"  only the first {args.max_per_term} will be downloaded "
                              "(raise --max-per-term to get more)", file=sys.stderr)
                for work in data.get("results", []):
                    wid = work.get("id")
                    if wid not in records:
                        records[wid] = to_row(work, today)
                    terms = records[wid]["matched_hazard_terms"]
                    if term.strip('"') not in terms.split("; "):
                        records[wid]["matched_hazard_terms"] = (terms + "; " if terms else "") + term.strip('"')
                    ts["downloaded"] += 1
                nxt = meta.get("next_cursor")
                if not nxt or not data.get("results") or ts["downloaded"] >= args.max_per_term:
                    ts["done"] = True
                else:
                    ts["cursor"] = nxt
                save()
                time.sleep(PAUSE_SECONDS)
            print(f"  downloaded {ts['downloaded']}", file=sys.stderr)
    except BudgetExhausted:
        save()
        print("\nToday's OpenAlex budget is used up (it resets at 00:00 UTC, 4 pm Pacific). Progress is\n"
              "saved; run the same command after the reset and it will continue from here.", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        save()
        print("\nStopped. Progress is saved; run the same command again to continue.", file=sys.stderr)
        return 130

    out = Path(args.out) if args.out else raw_dir / f"openalex_{today}.csv"
    raw_out = out.with_name(out.stem + "_raw.csv")
    rows = list(records.values())
    write_csv(raw_out, rows, FIELDS)
    kept = [r for r in rows if matches_all_blocks(f"{r['title']} {r['abstract']}")]
    write_csv(out, kept, FIELDS)
    partial_path.unlink(missing_ok=True)
    state_path.unlink(missing_ok=True)
    print(f"{len(rows)} unique records downloaded ({raw_out.name})", file=sys.stderr)
    print(f"{len(kept)} match all three blocks in title or abstract ({out.name}); use this file for screening",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
