"""Merge database exports, remove duplicates, and build the next screening sheet.

Inputs (any combination):
  --scopus     Scopus CSV export(s) (all fields, including Abstract)
  --wos        Web of Science tab-delimited export(s) (Full Record)
  --openalex   CSV(s) written by openalex_search.py
  --screened   CSV(s) of records already screened (default: the two files in data/)

Outputs (in data/derived/ unless --outdir is given):
  search_merged.csv   every unique record with the sources that returned it
  to_screen.xlsx      records not yet screened, with drop-down decision columns
  search_counts.json  numbers for the PRISMA-ScR flow diagram

Usage:
    python src/merge_dedupe.py --scopus exports/scopus.csv --wos exports/savedrecs*.txt \
        --openalex data/raw/openalex_2026-12-01.csv

Requires: openpyxl
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
from collections import Counter
from pathlib import Path

import re

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.worksheet.datavalidation import DataValidation

from common import DECISIONS, REASON_CODES, normalize_doi, normalize_title, read_csv, write_csv

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCREENED = [
    ROOT / "data" / "screening_coder1.csv",
    ROOT / "data" / "screening_openalex.csv",
    ROOT / "data" / "screening_openalex_firstpass.csv",
]
FIELDS = ["key", "sources", "doi", "title", "year", "authors", "venue", "doc_type", "abstract"]


def expand(patterns):
    """Expand wildcards. Raw OpenAlex pulls (*_raw.csv) are skipped; only the
    title-and-abstract filtered file is screened."""
    files = []
    for p in patterns or []:
        files.extend(sorted(glob.glob(p)) or [p])
    return [f for f in files if not f.endswith("_raw.csv")]


def read_scopus(path):
    for r in read_csv(path):
        yield {
            "doi": r.get("DOI", ""), "title": r.get("Title", ""), "year": r.get("Year", ""),
            "authors": r.get("Authors", ""), "venue": r.get("Source title", ""),
            "doc_type": r.get("Document Type", ""), "abstract": r.get("Abstract", ""),
        }


def _open_wos(path):
    for enc in ("utf-8-sig", "utf-16"):
        try:
            with open(path, encoding=enc, newline="") as f:
                text = f.read()
            if "\t" in text.splitlines()[0]:
                return text
        except (UnicodeError, IndexError):
            continue
    raise ValueError(f"Could not read {path} as a WoS tab-delimited export")


def read_wos(path):
    lines = _open_wos(path).splitlines()
    for r in csv.DictReader(lines, delimiter="\t", quoting=csv.QUOTE_NONE):
        yield {
            "doi": r.get("DI", ""), "title": r.get("TI", ""), "year": r.get("PY", ""),
            "authors": r.get("AU", ""), "venue": r.get("SO", ""),
            "doc_type": r.get("DT", ""), "abstract": r.get("AB", ""),
        }


def read_openalex(path):
    for r in read_csv(path):
        yield {
            "doi": r.get("doi", ""), "title": r.get("title", ""), "year": r.get("year", ""),
            "authors": r.get("authors", ""), "venue": r.get("venue", ""),
            "doc_type": r.get("type", ""), "abstract": r.get("abstract", ""),
        }


_ILLEGAL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def clean(value):
    """Remove control characters that Excel files cannot contain."""
    return _ILLEGAL.sub(" ", value) if isinstance(value, str) else value


def build_sheet(rows, path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Screening"
    header = ["key", "sources", "doi", "title", "year", "authors", "venue", "doc_type", "abstract",
              "decision", "reason_code", "hazard", "us_state", "insurance_mechanism",
              "outcome", "method", "equity", "note"]
    ws.append(header)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in rows:
        ws.append([clean(r.get(h, "")) for h in header])
    n = len(rows) + 1
    col = {h: i + 1 for i, h in enumerate(header)}
    letters = {h: ws.cell(row=1, column=i).column_letter for h, i in col.items()}
    dv_dec = DataValidation(type="list", formula1='"I,U,X"', allow_blank=True)
    dv_rsn = DataValidation(type="list", formula1='"' + ",".join(REASON_CODES) + '"', allow_blank=True)
    dv_eq = DataValidation(type="list", formula1='"Yes,Partial,No"', allow_blank=True)
    for dv, h in ((dv_dec, "decision"), (dv_rsn, "reason_code"), (dv_eq, "equity")):
        ws.add_data_validation(dv)
        dv.add(f"{letters[h]}2:{letters[h]}{max(n, 2)}")
    ws.column_dimensions[letters["title"]].width = 60
    ws.column_dimensions[letters["abstract"]].width = 90
    for row in ws.iter_rows(min_row=2, min_col=col["abstract"], max_col=col["abstract"]):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "B2"

    codes = wb.create_sheet("Codes")
    codes.append(["Decision", "Meaning"])
    for k, v in DECISIONS.items():
        codes.append([k, v])
    codes.append([])
    codes.append(["Reason code", "Meaning"])
    for k, v in REASON_CODES.items():
        codes.append([k, v])
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scopus", nargs="*")
    ap.add_argument("--wos", nargs="*")
    ap.add_argument("--openalex", nargs="*")
    ap.add_argument("--screened", nargs="*", default=[str(p) for p in DEFAULT_SCREENED])
    ap.add_argument("--outdir", default=str(ROOT / "data" / "derived"))
    args = ap.parse_args(argv)

    readers = (("Scopus", read_scopus, args.scopus), ("Web of Science", read_wos, args.wos),
               ("OpenAlex", read_openalex, args.openalex))
    identified = {}
    merged: list[dict] = []
    by_doi: dict[str, dict] = {}
    by_title: dict[str, dict] = {}

    def title_key(rec):
        t = normalize_title(rec.get("title"))
        return f"{t}|{str(rec.get('year') or '')[:4]}" if t else ""

    for name, reader, patterns in readers:
        count = 0
        for path in expand(patterns):
            for rec in reader(path):
                count += 1
                d, t = normalize_doi(rec["doi"]), title_key(rec)
                m = (by_doi.get(d) if d else None) or (by_title.get(t) if t else None)
                if m:
                    if name not in m["sources"]:
                        m["sources"] += "; " + name
                    for f in ("abstract", "doi", "venue", "authors"):
                        if not m.get(f) and rec.get(f):
                            m[f] = rec[f]
                else:
                    m = {"key": d or t, "sources": name, **rec}
                    merged.append(m)
                if d:
                    by_doi.setdefault(d, m)
                if t:
                    by_title.setdefault(t, m)
        if patterns:
            identified[name] = count

    seen_doi, seen_title = {}, {}
    for path in args.screened:
        if Path(path).exists():
            for r in read_csv(path):
                # Provisional (P) and candidate (C) records still need abstract screening,
                # so they go back into the new screening sheet.
                if r.get("decision") in {"P", "C"}:
                    continue
                if normalize_doi(r.get("doi")):
                    seen_doi.setdefault(normalize_doi(r.get("doi")), Path(path).stem)
                if title_key(r):
                    seen_title.setdefault(title_key(r), Path(path).stem)
        else:
            print(f"Note: {path} not found; its records will not be treated as screened.")

    def already(r):
        return seen_doi.get(normalize_doi(r.get("doi"))) or seen_title.get(title_key(r))

    rows = sorted(merged, key=lambda r: (str(r["year"]), r["title"]), reverse=True)
    new = [r for r in rows if not already(r)]

    outdir = Path(args.outdir)
    write_csv(outdir / "search_merged.csv", rows, FIELDS)
    build_sheet(new, outdir / "to_screen.xlsx")
    counts = {
        "identified_by_source": identified,
        "identified_total": sum(identified.values()),
        "unique_after_deduplication": len(rows),
        "duplicates_removed": sum(identified.values()) - len(rows),
        "already_screened": len(rows) - len(new),
        "already_screened_by_file": dict(Counter(already(r) for r in rows if already(r))),
        "new_to_screen": len(new),
        "new_by_source": dict(Counter(r["sources"] for r in new)),
    }
    (outdir / "search_counts.json").write_text(json.dumps(counts, indent=2))
    print(json.dumps(counts, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
