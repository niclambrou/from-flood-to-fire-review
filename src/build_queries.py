"""Write the Scopus, Web of Science and OpenAlex query strings to queries/.

All three are built from the term lists in common.py, so the databases are
searched with the same three blocks: hazard AND insurance AND housing outcome.

Usage:
    python src/build_queries.py
"""

from pathlib import Path

from common import (
    HAZARD_TERMS, HOUSING_TERMS, INSURANCE_TERMS, OPENALEX_HAZARD,
    OPENALEX_HOUSING, OPENALEX_INSURANCE, YEAR_FROM, YEAR_TO,
)

ROOT = Path(__file__).resolve().parents[1]


def block(terms):
    return "( " + " OR ".join(terms) + " )"


def scopus() -> str:
    core = " AND ".join(block(t) for t in (HAZARD_TERMS, INSURANCE_TERMS, HOUSING_TERMS))
    return (
        f"TITLE-ABS-KEY ( {core} )\n"
        f"AND PUBYEAR > {YEAR_FROM - 1} AND PUBYEAR < {YEAR_TO + 1}\n"
        'AND ( LIMIT-TO ( DOCTYPE , "ar" ) OR LIMIT-TO ( DOCTYPE , "re" ) )\n'
        'AND ( LIMIT-TO ( LANGUAGE , "English" ) )\n'
    )


def wos() -> str:
    core = " AND ".join(block(t) for t in (HAZARD_TERMS, INSURANCE_TERMS, HOUSING_TERMS))
    return (
        f"TS=( {core} )\n"
        f"AND PY=({YEAR_FROM}-{YEAR_TO})\n"
        "AND DT=(Article OR Review)\n"
        "AND LA=(English)\n"
    )


def openalex() -> str:
    core = " AND ".join(block(t) for t in (OPENALEX_HAZARD, OPENALEX_INSURANCE, OPENALEX_HOUSING))
    return (
        "search=" + core + "\n"
        f"filter=publication_year:{YEAR_FROM}-{YEAR_TO},language:en,type:article|review|preprint|report\n\n"
        "OpenAlex accepts boolean queries only in its general search parameter, which also\n"
        "covers full text. openalex_search.py runs the query once per hazard term, then keeps\n"
        "only records whose title or abstract contains a term from each block, matching the\n"
        "title-and-abstract scope of the Scopus and Web of Science searches.\n"
    )


def main() -> None:
    out = ROOT / "queries"
    out.mkdir(exist_ok=True)
    (out / "scopus.txt").write_text(scopus())
    (out / "web_of_science.txt").write_text(wos())
    (out / "openalex.txt").write_text(openalex())
    print(f"Wrote queries to {out}")


if __name__ == "__main__":
    main()
