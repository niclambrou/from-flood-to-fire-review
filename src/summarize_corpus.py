"""Summarize the screened corpus: counts, tables and figures for the manuscript.

Reads the screening files, keeps the included records (decision I, plus P if
--include-provisional is given), assigns each to its primary strand, and
writes:

  outputs/tables/*.csv          counts by hazard, strand, method, insurance
                                mechanism, outcome, equity, state and period
  outputs/tables/included_studies.csv
  outputs/tables/exclusion_reasons.csv
  outputs/figures/fig_hazard_by_period.png
  outputs/figures/fig_strand_counts.png
  outputs/figures/fig_methods.png
  outputs/prisma_counts.json

Usage:
    python src/summarize_corpus.py
    python src/summarize_corpus.py --include-provisional

Requires: matplotlib
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import MaxNLocator  # noqa: E402

from common import REASON_CODES, STRANDS, primary_strand, read_csv, write_csv  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
UPDATE_FILES = ("screening_openalex.csv", "screening_scopus_wos.csv")

# Categorical slots validated for CVD separation on a light surface.
HAZARD_ORDER = ["Flood", "Hurricane", "Wildfire", "Other or multiple hazards"]
HAZARD_COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]
SINGLE = "#2a78d6"
TEXT = "#0b0b0b"
MUTED = "#52514e"
GRID = "#e4e3df"
PERIODS = [(2000, 2004), (2005, 2009), (2010, 2014), (2015, 2019), (2020, 2026)]


def hazard_group(h: str) -> str:
    return h if h in {"Flood", "Hurricane", "Wildfire"} else "Other or multiple hazards"


def period(year) -> str:
    y = int(str(year)[:4])
    for a, b in PERIODS:
        if a <= y <= b:
            return f"{a}–{str(b)[2:]}"
    return "other"


def style(ax):
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(MUTED)
    ax.tick_params(colors=MUTED, labelsize=9)
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def hbar(counts: list[tuple[str, int]], title: str, path: Path):
    labels = [c[0] for c in counts][::-1]
    vals = [c[1] for c in counts][::-1]
    fig, ax = plt.subplots(figsize=(6.5, 0.45 * len(labels) + 1.0), dpi=300)
    ax.barh(labels, vals, color=SINGLE, height=0.6, edgecolor="white", linewidth=2)
    for i, v in enumerate(vals):
        ax.text(v + 0.15, i, str(v), va="center", fontsize=9, color=TEXT)
    style(ax)
    ax.set_xlabel("Number of studies", color=MUTED, fontsize=9)
    ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    ax.tick_params(axis="y", length=0, labelcolor=TEXT)
    fig.tight_layout(rect=(0, 0, 1, 0.92))
    fig.text(0.02, 0.97, title, ha="left", va="top", fontsize=10.5, color=TEXT)
    fig.savefig(path)
    plt.close(fig)


def stacked_period(rows, path: Path):
    labels = [f"{a}–{str(b)[2:]}" for a, b in PERIODS]
    data = {h: [0] * len(labels) for h in HAZARD_ORDER}
    for r in rows:
        p = period(r["year"])
        if p in labels:
            data[hazard_group(r["hazard"])][labels.index(p)] += 1
    fig, ax = plt.subplots(figsize=(6.5, 3.6), dpi=300)
    bottom = [0] * len(labels)
    for h, col in zip(HAZARD_ORDER, HAZARD_COLORS):
        ax.bar(labels, data[h], bottom=bottom, color=col, width=0.6, label=h,
               edgecolor="white", linewidth=2)
        bottom = [b + v for b, v in zip(bottom, data[h])]
    for i, t in enumerate(bottom):
        ax.text(i, t + 0.2, str(t), ha="center", fontsize=9, color=TEXT)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.spines["left"].set_color(MUTED)
    ax.spines["bottom"].set_color(MUTED)
    ax.tick_params(colors=MUTED, labelsize=9)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.set_ylabel("Number of studies", color=MUTED, fontsize=9)
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    ax.set_title("Included studies by publication period and hazard", loc="left", fontsize=10.5, color=TEXT)
    ax.legend(frameon=False, fontsize=8.5, ncol=4, loc="upper left", bbox_to_anchor=(0, -0.12))
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def counter_rows(counter: Counter, label: str):
    return [{label: k, "n": v} for k, v in counter.most_common()]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--screened", nargs="*", default=[
        str(ROOT / "data" / "screening_coder1.csv"),
        str(ROOT / "data" / "screening_openalex.csv"),
        str(ROOT / "data" / "screening_scopus_wos.csv"),
        str(ROOT / "data" / "screening_openalex_firstpass.csv"),
    ])
    ap.add_argument("--include-provisional", action="store_true")
    ap.add_argument("--outdir", default=str(ROOT / "outputs"))
    args = ap.parse_args(argv)

    keep = {"I", "P"} if args.include_provisional else {"I"}
    all_rows, inc = [], []
    for path in args.screened:
        for r in read_csv(path):
            r["_file"] = Path(path).name
            all_rows.append(r)
            if r["decision"] in keep:
                inc.append(r)
    for r in inc:
        r["strand"] = primary_strand(r.get("outcome", ""))

    out = Path(args.outdir)
    (out / "tables").mkdir(parents=True, exist_ok=True)
    (out / "figures").mkdir(parents=True, exist_ok=True)

    tables = {
        "hazard": Counter(hazard_group(r["hazard"]) for r in inc),
        "strand": Counter(STRANDS.get(r["strand"], "Unassigned") for r in inc),
        "method": Counter(r.get("method", "") or "Not coded" for r in inc),
        "insurance_mechanism": Counter(r.get("insurance_mechanism", "") or "Not coded" for r in inc),
        "outcome": Counter(o.strip() for r in inc for o in (r.get("outcome") or "Not coded").split(";")),
        "equity": Counter(r.get("equity", "") or "Not coded" for r in inc),
        "us_state": Counter(s.strip() for r in inc for s in (r.get("us_state") or "Not coded").split(";")),
        "period": Counter(period(r["year"]) for r in inc),
    }
    for name, c in tables.items():
        write_csv(out / "tables" / f"by_{name}.csv", counter_rows(c, name), [name, "n"])

    cross = Counter((STRANDS.get(r["strand"], "Unassigned"), hazard_group(r["hazard"])) for r in inc)
    write_csv(out / "tables" / "strand_by_hazard.csv",
              [{"strand": s, "hazard": h, "n": n} for (s, h), n in sorted(cross.items())],
              ["strand", "hazard", "n"])

    write_csv(out / "tables" / "included_studies.csv",
              sorted(inc, key=lambda r: (r["strand"] or 9, str(r["year"]))),
              ["record_id", "decision", "strand", "authors", "year", "title", "venue", "doi",
               "hazard", "us_state", "insurance_mechanism", "outcome", "method", "equity", "note"])

    FT = "full text"
    excl = Counter(r["reason_code"] for r in all_rows if r["decision"] == "X"
                   and r.get("screen_stage") != FT
                   and r["_file"] != "screening_openalex_firstpass.csv")
    excl_ft = Counter(r["reason_code"] for r in all_rows if r["decision"] == "X" and r.get("screen_stage") == FT)
    codes = list(dict.fromkeys([k for k, _ in excl.most_common()] + [k for k, _ in excl_ft.most_common()]))
    write_csv(out / "tables" / "exclusion_reasons.csv",
              [{"reason_code": k, "meaning": REASON_CODES.get(k, ""), "title_abstract": excl.get(k, 0),
                "full_text": excl_ft.get(k, 0)} for k in codes],
              ["reason_code", "meaning", "title_abstract", "full_text"])

    stacked_period(inc, out / "figures" / "fig_hazard_by_period.png")
    strand_counts = [(f"{k}. {v.split(':')[0]}", sum(1 for r in inc if r["strand"] == k)) for k, v in STRANDS.items()]
    hbar(strand_counts, "Included studies by primary synthesis strand", out / "figures" / "fig_strand_counts.png")
    hbar(tables["method"].most_common(), "Included studies by research design", out / "figures" / "fig_methods.png")

    stage_dec = lambda r: "U" if r.get("screen_stage") == FT else r["decision"]
    by_file = Counter((r["_file"], stage_dec(r)) for r in all_rows)
    ft_rows = [r for r in all_rows if r.get("screen_stage") == FT]
    prisma = {
        "original_search_assessed": sum(v for (f, _), v in by_file.items() if f == "screening_coder1.csv"),
        "original_search": {d: by_file[("screening_coder1.csv", d)] for d in ("I", "U", "X")},
        "update_search": {d: sum(by_file[(f, d)] for f in UPDATE_FILES) for d in ("I", "U", "X")},
        "update_search_by_file": {f: {d: by_file[(f, d)] for d in ("I", "U", "X")} for f in UPDATE_FILES},
        "update_title_excluded": sum(1 for r in all_rows if r["_file"] in UPDATE_FILES
                                     and r.get("screen_stage") == "title"),
        "update_abstract_assessed": sum(1 for r in all_rows if r["_file"] in UPDATE_FILES
                                        and r.get("screen_stage") == "abstract"),
        "other_methods": {d: by_file[("screening_openalex_firstpass.csv", d)] for d in ("U", "X", "DUP")},
        "full_text_needed": sum(1 for r in all_rows if r["decision"] == "U"),
        "full_text": {
            "assessed": len(ft_rows),
            "from_databases": sum(1 for r in ft_rows if r["_file"] != "screening_openalex_firstpass.csv"),
            "from_other_methods": sum(1 for r in ft_rows if r["_file"] == "screening_openalex_firstpass.csv"),
            "included": sum(1 for r in ft_rows if r["decision"] == "I"),
            "included_from_other_methods": sum(1 for r in ft_rows if r["decision"] == "I"
                                               and r["_file"] == "screening_openalex_firstpass.csv"),
            "excluded": sum(1 for r in ft_rows if r["decision"] == "X"),
            "reasons": dict(excl_ft),
        },
        "exclusion_reasons": dict(excl),
        "included_in_this_summary": len(inc),
        "provisional_included": args.include_provisional,
    }
    (out / "prisma_counts.json").write_text(json.dumps(prisma, indent=2))
    print(json.dumps(prisma, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
