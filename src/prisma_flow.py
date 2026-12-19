"""Draw the PRISMA-ScR flow diagram from outputs/prisma_counts.json.

Reads outputs/prisma_counts.json (written by summarize_corpus.py) and
data/derived/search_counts.json (written by merge_dedupe.py). Rerun both
after the Scopus and Web of Science exports are merged and screened.

Usage:
    python src/prisma_flow.py
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TEXT = "#0b0b0b"
EDGE = "#52514e"
FILL = "#f3f2ef"


def box(ax, x, y, w, h, text, fill=FILL):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.01,rounding_size=0.01",
                                linewidth=0.8, edgecolor=EDGE, facecolor=fill))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=7.2, color=TEXT, wrap=True)


def arrow(ax, x1, y1, x2, y2):
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                arrowprops=dict(arrowstyle="-|>", color=EDGE, lw=0.8, shrinkA=0, shrinkB=0))


def main() -> int:
    p = json.loads((ROOT / "outputs" / "prisma_counts.json").read_text())
    s = json.loads((ROOT / "data" / "derived" / "search_counts.json").read_text())
    o, u, om, ex, ft = p["original_search"], p["update_search"], p["other_methods"], p["exclusion_reasons"], p["full_text"]
    by_src = s.get("identified_by_source", {})
    src_line = "\n".join(f"{k} {v:,}" for k, v in by_src.items())
    by_file = s.get("already_screened_by_file", {})

    short = {"NOHOUS": "No housing outcome", "NONUS": "Outside the US", "INSOUT": "Insurance is the outcome",
             "NOTINS": "Insurance not central", "ENG": "Engineering or physical model",
             "NONPROP": "Non-property insurance", "PSY": "Psychosocial outcome", "TYPE": "Publication type",
             "COMM": "Commercial property", "DATE": "Before 2000", "DUP": "Duplicate version",
             "PRIORREVIEW": "Overlapping review"}
    lines = lambda c: "\n".join(f"{short.get(k, k)}: {v}" for k, v in sorted(c.items(), key=lambda kv: -kv[1]))
    screened = sum(o.values()) + sum(u.values())
    excluded = o["X"] + u["X"]
    ft_db = ft["from_databases"]
    ft_om = ft["from_other_methods"]
    inc_abs = o["I"] + u["I"]
    total = inc_abs + ft["included"]

    fig, ax = plt.subplots(figsize=(7.6, 8.6), dpi=300)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    L, W = 0.01, 0.33
    M, MW = 0.37, 0.30
    R, RW = 0.70, 0.29

    ax.text(L + W / 2, 0.988, "Records identified from databases", ha="center", va="bottom", fontsize=8, weight="bold")
    ax.text(R + RW / 2, 0.988, "Records identified from other methods", ha="center", va="bottom", fontsize=8, weight="bold")

    # identification
    box(ax, L, 0.82, W, 0.16,
        "Original search (March 2026):\nScopus 897; Google Scholar 400\n\n"
        f"Update search (June and November 2026):\n{src_line}")
    box(ax, M, 0.82, MW, 0.16,
        "Removed before screening\n\nOriginal: 41 Scholar duplicates;\n1,078 by keyword scoring and\n"
        f"type, language and date filters\nUpdate: {s['duplicates_removed']} duplicates; "
        f"{by_file.get('screening_coder1', 0)} screened\nin the original search; "
        f"{by_file.get('screening_openalex_firstpass', 0)} found\nby targeted searching", fill="#ffffff")
    arrow(ax, L + W, 0.90, M, 0.90)
    box(ax, R, 0.82, RW, 0.16, f"Targeted OpenAlex and\nGoogle Scholar searches,\ncitation chasing: {sum(om.values())}")

    # title/abstract screening
    box(ax, L, 0.64, W, 0.13,
        f"Records screened by title\nand abstract: {screened:,}\n({sum(o.values())} original; {sum(u.values()):,} update,\n"
        f"{p['update_title_excluded']} of them on title alone)")
    arrow(ax, L + W / 2, 0.82, L + W / 2, 0.77)
    box(ax, M, 0.45, MW, 0.32, f"Excluded at title and abstract:\n{excluded:,}\n\n" + lines(ex), fill="#ffffff")
    arrow(ax, L + W, 0.705, M, 0.705)
    box(ax, R, 0.64, RW, 0.13,
        f"Returned by the OpenAlex\nsearch: {om['DUP']}\nOverlapping review\nexcluded: {om['X']}")
    arrow(ax, R + RW / 2, 0.82, R + RW / 2, 0.77)

    # full text
    box(ax, L, 0.33, W, 0.09, f"Unsure at title and abstract,\nassessed in full text: {ft_db}")
    arrow(ax, L + W / 2, 0.64, L + W / 2, 0.42)
    box(ax, R, 0.33, RW, 0.09, f"Assessed in full text: {ft_om}")
    arrow(ax, R + RW / 2, 0.64, R + RW / 2, 0.42)
    box(ax, M, 0.17, MW, 0.25, f"Excluded at full text: {ft['excluded']}\n\n" + lines(ft["reasons"]), fill="#ffffff")
    arrow(ax, L + W, 0.375, M, 0.375)
    arrow(ax, R, 0.375, M + MW, 0.375)

    # included
    box(ax, L, 0.01, R + RW - L, 0.11,
        f"Studies included: {total}\n({inc_abs} at the title and abstract stage; {ft['included']} after full-text review, "
        f"{ft['included_from_other_methods']} of them\nfrom other methods)")
    ax.plot([L + W / 2, L + W / 2], [0.33, 0.12], color=EDGE, lw=0.8)
    arrow(ax, L + W / 2, 0.14, L + W / 2, 0.12)
    ax.plot([R + RW / 2, R + RW / 2], [0.33, 0.12], color=EDGE, lw=0.8)
    arrow(ax, R + RW / 2, 0.14, R + RW / 2, 0.12)

    out = ROOT / "outputs" / "figures" / "fig_prisma_scr.png"
    fig.savefig(out, bbox_inches="tight")
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
