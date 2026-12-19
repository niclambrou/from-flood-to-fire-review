"""Compare the second screener's full-text decisions with the first screener's.

The second screener independently assessed every report that went to
full-text review, in the 'Second coder' tab of the full-text workbook
(columns coder2_decision, coder2_reason, coder2_notes). This script
compares those decisions (I or X) with the final full-text decisions
recorded in the screening CSVs, reports percent agreement and Cohen's
kappa, and writes the disagreements to a CSV for reconciliation.

Usage:
    python src/agreement.py --coder2 data/screening_fulltext_coder2.csv
    python src/agreement.py --coder2 data/screening_fulltext_coder3.csv --prefix coder3 --label _coder3

Agreement is computed against the first screener's full-text decisions
before reconciliation (data/screening_fulltext_coder1_original.csv).

Requires: openpyxl
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook

from common import read_csv, write_csv

ROOT = Path(__file__).resolve().parents[1]


def cohens_kappa(a: list[str], b: list[str]) -> float:
    n = len(a)
    if n == 0:
        return float("nan")
    cats = sorted(set(a) | set(b))
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[c] * cb[c] for c in cats) / (n * n)
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def confusion(a, b):
    cats = sorted(set(a) | set(b))
    table = {x: {y: 0 for y in cats} for x in cats}
    for x, y in zip(a, b):
        table[x][y] += 1
    return table


SCREENING_FILES = ("screening_coder1.csv", "screening_openalex.csv",
                   "screening_scopus_wos.csv", "screening_openalex_firstpass.csv")


def first_coder_full_text(datadir: Path) -> dict:
    recs = {}
    for name in SCREENING_FILES:
        path = datadir / name
        if not path.exists():
            continue
        for r in read_csv(path):
            if (r.get("screen_stage") or "").strip().lower() == "full text":
                recs[r["record_id"]] = r
    return recs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--coder2", required=True, help="Full-text workbook with the 'Second coder' tab filled, or data/screening_fulltext_coder2.csv")
    ap.add_argument("--coder1", default=str(ROOT / "data" / "screening_fulltext_coder1_original.csv"),
                    help="First screener's full-text decisions before reconciliation")
    ap.add_argument("--prefix", default="coder2", help="Column prefix in the --coder2 file (coder2 or coder3)")
    ap.add_argument("--label", default="", help="Suffix for output file names, e.g. _coder3")
    ap.add_argument("--datadir", default=str(ROOT / "data"))
    ap.add_argument("--outdir", default=str(ROOT / "data" / "derived"))
    args = ap.parse_args(argv)

    c1 = first_coder_full_text(Path(args.datadir))
    if args.coder1 and Path(args.coder1).exists():
        for r in read_csv(args.coder1):
            if r["record_id"] in c1:
                c1[r["record_id"]] = {**c1[r["record_id"]], "decision": r["decision"], "reason_code": r["reason_code"]}
    if args.coder2.lower().endswith(".csv"):
        c2 = [{k.replace(args.prefix, "coder2"): v for k, v in r.items()} for r in read_csv(args.coder2) if r.get("record_id")]
    else:
        ws = load_workbook(args.coder2, read_only=True, data_only=True)["Second coder"]
        rows = list(ws.iter_rows(values_only=True))
        hdr = [str(h) for h in rows[0]]
        c2 = [dict(zip(hdr, r)) for r in rows[1:] if r and r[0]]

    unknown = [r["record_id"] for r in c2 if r["record_id"] not in c1]
    if unknown:
        raise SystemExit(f"Records not marked as full text in the screening CSVs: {unknown}")
    pairs = [(r["record_id"], c1[r["record_id"]]["decision"].strip().upper(),
              str(r.get("coder2_decision") or "").strip().upper(), r) for r in c2]
    missing = [rid for rid, _, d2, _ in pairs if d2 not in {"I", "X"}]
    if missing:
        raise SystemExit(f"{len(missing)} records have no I or X in coder2_decision, e.g. {missing[:5]}")

    a = [d1 for _, d1, _, _ in pairs]
    b = [d2 for _, _, d2, _ in pairs]
    reason_pairs = [(c1[rid]["reason_code"], str(r.get("coder2_reason") or "").strip().upper())
                    for rid, d1, d2, r in pairs if d1 == d2 == "X"]
    result = {
        "stage": "full text",
        "n_double_screened": len(pairs),
        "percent_agreement": round(100 * sum(x == y for x, y in zip(a, b)) / len(a), 1),
        "cohens_kappa": round(cohens_kappa(a, b), 3),
        "confusion_coder1_rows": confusion(a, b),
        "same_reason_when_both_exclude": f"{sum(x == y for x, y in reason_pairs)} of {len(reason_pairs)}",
    }
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / f"agreement{args.label}.json").write_text(json.dumps(result, indent=2))
    dis = [{"record_id": rid, "title": c1[rid]["title"], "coder1": d1, "coder1_reason": c1[rid]["reason_code"],
            "coder2": d2, "coder2_reason": r.get("coder2_reason") or "", "coder2_note": r.get("coder2_notes") or "",
            "resolved_decision": "", "resolution_note": ""}
           for rid, d1, d2, r in pairs if d1 != d2]
    write_csv(outdir / f"disagreements{args.label}.csv", dis,
              ["record_id", "title", "coder1", "coder1_reason", "coder2", "coder2_reason",
               "coder2_note", "resolved_decision", "resolution_note"])
    print(json.dumps(result, indent=2))
    print(f"{len(dis)} disagreements written to {outdir / f'disagreements{args.label}.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
