"""Shared definitions for the From Flood to Fire scoping review pipeline.

Search terms, screening codes and the strand mapping live here so that every
script (query builder, OpenAlex search, merge, summaries) uses the same rules.
"""

from __future__ import annotations

import csv
import re
import unicodedata
from pathlib import Path

# ---------------------------------------------------------------------------
# Search blocks. A record must match at least one term from each block.
# Scopus and Web of Science use the wildcard forms; OpenAlex stems words
# itself, so its query uses the plain forms in OPENALEX_* below.
# ---------------------------------------------------------------------------

HAZARD_TERMS = [
    "wildfire*", '"wild fire*"', "bushfire*", '"wildland-urban interface"',
    '"wildland urban interface"', "flood*", "hurricane*", '"tropical cyclone*"',
    '"storm surge"', '"natural disaster*"', '"natural hazard*"',
]

INSURANCE_TERMS = [
    "insurance", "insured", "uninsured", "underinsur*", '"under-insur*"',
    '"FAIR plan*"', '"insurer of last resort"', '"residual market*"',
    "nonrenewal*", '"non-renewal*"', "NFIP", '"National Flood Insurance"',
]

HOUSING_TERMS = [
    "rebuild*", "reconstruct*", '"housing recovery"', '"home value*"',
    '"house price*"', '"home price*"', '"property value*"', '"housing market*"',
    '"property sale*"', '"home sale*"', '"real estate"', "mortgage*",
    "delinquen*", "foreclos*", "homeownership", '"home ownership"',
    "displace*", "relocat*", "migrat*", "buyout*", '"managed retreat"',
    '"manufactured hous*"', '"mobile home*"', '"housing supply"',
    '"housing tenure"', '"land tenure"',
]

OPENALEX_HAZARD = [
    "wildfire", '"wild fire"', "bushfire", '"wildland-urban interface"',
    '"wildland urban interface"', "flood", "hurricane", '"tropical cyclone"',
    '"storm surge"', '"natural disaster"', '"natural hazard"',
]
OPENALEX_INSURANCE = [
    "insurance", "insured", "uninsured", "underinsured", "underinsurance",
    '"FAIR plan"', '"insurer of last resort"', '"residual market"',
    "nonrenewal", '"non-renewal"', "NFIP", '"National Flood Insurance"',
]
OPENALEX_HOUSING = [
    "rebuilding", "reconstruction", '"housing recovery"', '"home values"',
    '"house prices"', '"home prices"', '"property values"', '"housing market"',
    '"property sales"', '"home sales"', '"real estate"', "mortgage",
    "delinquency", "foreclosure", "homeownership", '"home ownership"',
    "displacement", "relocation", "migration", "buyout", '"managed retreat"',
    '"manufactured housing"', '"mobile home"', '"housing supply"',
    '"housing tenure"', '"land tenure"',
]

YEAR_FROM = 2000
YEAR_TO = 2026

# ---------------------------------------------------------------------------
# Screening codes
# ---------------------------------------------------------------------------

DECISIONS = {
    "I": "Include",
    "U": "Unsure; needs full text",
    "X": "Exclude",
    "P": "Provisional include from title or summary; confirm at abstract",
    "C": "Candidate; screen at abstract",
    "DUP": "Duplicate of another record",
}

REASON_CODES = {
    "NOHOUS": "No housing or property-market outcome",
    "INSOUT": "Insurance is the outcome (purchase, take-up, coverage choice), not an explanatory or contextual variable",
    "NOTINS": "Insurance is not a central variable",
    "NONPROP": "Non-property insurance (health, crop, life, marine)",
    "ENG": "Engineering or physical modeling with no social science or housing application",
    "PSY": "Psychosocial outcome with insurance only as a covariate",
    "COMM": "Commercial property only",
    "TYPE": "Excluded publication type (book, chapter, conference paper, dissertation, editorial)",
    "DATE": "Published before 2000",
    "NONUS": "Outside the United States (review scope is US only)",
    "PRIORREVIEW": "Prior or overlapping review; engaged in the text, not counted in the corpus",
    "DUP": "Another version (working paper or preprint) of a record already screened",
}

# Primary synthesis strand, assigned from the first outcome coded for a record.
STRANDS = {
    1: "Capitalization: insurance costs and flood-zone status in property values and sales",
    2: "Household balance sheets: mortgage credit, default and repayment after loss",
    3: "Rebuilding and recovery finance",
    4: "Tenure, mobility and displacement",
}

OUTCOME_TO_STRAND = {
    "Property value": 1,
    "Property sales": 1,
    "Property sales/buyer sorting": 1,
    "Mortgage/credit": 2,
    "Rebuilding/recovery": 3,
    "Rebuilding/development": 3,
    "Homeownership": 4,
    "Homeownership/location": 4,
    "Housing cost/tenure": 4,
    "Displacement/migration": 4,
    "Buyout/ownership change": 4,
    "Housing supply": 4,
    "Housing supply/development": 4,
    "Retreat/remaining in place": 4,
    "Home purchase decision": 1,
}


def term_regex(term: str) -> re.Pattern:
    """Turn a Scopus-style term ('flood*', '"wild fire*"') into a regex.

    Wildcards become word characters, and spaces or hyphens inside a phrase
    match either a space or a hyphen, so "wildland-urban interface" and
    "wildland urban interface" are treated alike.
    """
    t = term.strip().strip('"')
    parts = re.split(r"[\s\-]+", t)
    pieces = [re.escape(p).replace(r"\*", r"\w*") for p in parts]
    return re.compile(r"\b" + r"[\s\-]+".join(pieces) + (r"\b" if not t.endswith("*") else ""), re.I)


BLOCK_REGEX = {
    "hazard": [term_regex(t) for t in HAZARD_TERMS],
    "insurance": [term_regex(t) for t in INSURANCE_TERMS],
    "housing": [term_regex(t) for t in HOUSING_TERMS],
}


def matches_all_blocks(text: str) -> bool:
    """True when the text contains at least one term from each search block."""
    return all(any(rx.search(text) for rx in rxs) for rxs in BLOCK_REGEX.values())


def primary_strand(outcome: str) -> int | None:
    """Return the strand number for the first outcome listed in a record."""
    if not outcome:
        return None
    first = outcome.split(";")[0].strip()
    return OUTCOME_TO_STRAND.get(first)


# ---------------------------------------------------------------------------
# Normalization helpers for deduplication
# ---------------------------------------------------------------------------

_DOI_PREFIX = re.compile(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", re.I)


def normalize_doi(doi: str | None) -> str:
    if not doi:
        return ""
    doi = str(doi).strip()
    if doi.lower() in {"none", "nan", "null"}:
        return ""
    return _DOI_PREFIX.sub("", doi).strip().lower()


def normalize_title(title: str | None) -> str:
    if not title:
        return ""
    t = unicodedata.normalize("NFKD", str(title))
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^a-z0-9 ]", " ", t.lower())
    return re.sub(r"\s+", " ", t).strip()


def dedupe_key(doi: str | None, title: str | None, year) -> str:
    d = normalize_doi(doi)
    if d:
        return "doi:" + d
    return f"title:{normalize_title(title)}|{str(year or '').strip()[:4]}"


def read_csv(path: Path | str) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path | str, rows: list[dict], fieldnames: list[str] | None = None) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        fieldnames = list(rows[0].keys()) if rows else []
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
