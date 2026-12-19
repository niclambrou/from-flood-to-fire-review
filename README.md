# From Flood to Fire: scoping review pipeline

Search, screening and summary code for the scoping review *From Flood to Fire: Insurance, Housing Recovery, and the Limits of an Established Literature in the Wildfire Context*. The review asks what the US literature has established about how insurance shapes housing outcomes after disasters, and which of those findings can be expected to hold for wildfire.

The review follows PRISMA-ScR. A record is included when insurance access, coverage adequacy, pricing or market structure is a central explanatory or contextual variable, at least one housing or property-market outcome is measured or analyzed, the setting is a natural hazard in the United States, and the work was published in English from 2000 to 2026.

## Repository layout

```
src/
  common.py               search terms, screening codes, strand definitions
  build_queries.py        writes the Scopus, Web of Science and OpenAlex query strings
  openalex_search.py      runs the search against the OpenAlex API and keeps title/abstract matches
  merge_dedupe.py         merges database exports, removes duplicates, builds the next screening sheet
  agreement.py            percent agreement and Cohen's kappa between screeners at full text
  summarize_corpus.py     counts, tables and figures for the manuscript
  prisma_flow.py          draws the PRISMA-ScR flow diagram
queries/                  query strings as run
data/
  screening_coder1.csv              first screener's decisions on the 178 records from the original search
  screening_openalex.csv            decisions on the 790 new records from the OpenAlex update search
                                    (screen_stage = title or abstract)
  screening_scopus_wos.csv          decisions on the 345 records found only by Scopus or Web of Science
  screening_fulltext_coder1_original.csv  first screener's full-text decisions before reconciliation
  screening_fulltext_coder2.csv     second screener's independent full-text decisions (55 reports)
  screening_fulltext_coder3.csv     third screener's independent full-text decisions (55 reports)
  screening_openalex_firstpass.csv  records found by targeted searching before the update search;
                                    DUP = returned by the update search and screened there
  search_log.csv                    date, query file and record count for each database search
  raw/                              database exports and API pulls (not tracked)
  derived/                          merged search, counts, agreement results
outputs/
  tables/  figures/  prisma_counts.json
```

The screening files hold bibliographic metadata and decisions only. Abstracts are publisher text and are not stored here; the scripts read them from local exports when a screener needs them.

## Screening codes

Decisions: `I` include, `U` unsure (needs full text), `X` exclude, `DUP` duplicate. Older files may also use `P` (provisional include) and `C` (candidate); the merge script sends those back to screening.

Exclusion reasons are listed in `src/common.py` (`REASON_CODES`). Each included record is assigned to one primary synthesis strand from its first coded outcome:

1. Capitalization: insurance costs and flood-zone status in property values and sales
2. Household balance sheets: mortgage credit, default and repayment after loss
3. Rebuilding and recovery finance
4. Tenure, mobility and displacement

Equity is coded for every record (`Yes`, `Partial`, `No`) and treated as a cross-cutting dimension.

## Running the pipeline

Python 3.10 or later.

```
pip install -r requirements.txt

python src/build_queries.py
export OPENALEX_API_KEY=your-key   # free key from openalex.org/settings/api; never commit it
python src/openalex_search.py --counts   # sizes and expected cost first
python src/openalex_search.py            # full download; resumes if the daily budget runs out
# Run queries/scopus.txt and queries/web_of_science.txt in each database and export
# Scopus as CSV (all fields) and Web of Science as tab-delimited Full Record.
python src/merge_dedupe.py --scopus data/raw/scopus*.csv --wos data/raw/savedrecs*.txt \
    --openalex data/raw/openalex_*.csv
# Screen data/derived/to_screen.xlsx, then save the decisions as a CSV in data/.
# Two further screeners assessed every full-text report without seeing the first decisions;
# their answers are in data/screening_fulltext_coder2.csv and _coder3.csv. Agreement is computed against
# the first screener's decisions before reconciliation (results in data/derived/).
python src/agreement.py --coder2 data/screening_fulltext_coder2.csv
python src/agreement.py --coder2 data/screening_fulltext_coder3.csv --prefix coder3 --label _coder3
python src/summarize_corpus.py
python src/prisma_flow.py
```

`summarize_corpus.py --include-provisional` adds `P` records to the counts, which is useful for checking how the synthesis would change before those records are confirmed.

The second screener assessed all 55 full-text reports rather than a sample, so no sampling seed is involved.
