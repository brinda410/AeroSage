# Evaluation

## Corpus

`corpus.json` lists 20 public documents in three connected investigations, plus the rules that tie them together:

- **Piper PA-28/PA-32 wing spar**: NTSB ERA18FA120, AD 2020-26-16, the 2020 SNPRM and the 2024 NPRM.
- **CFM56-7B fan blade failure**: NTSB AAR-19/03, the A-19-17 to A-19-23 recommendations, and ADs 2018-09-10, 2018-10-11, 2018-18-01 and 2018-26-01.
- **737-9 door plug**: NTSB AIR-25-04 and AD 2024-02-51.
- **Rules and guidance**: 14 CFR Parts 39, 43 and 91 Subpart E; AC 39-7D, 39-9, 39-10, 43-9D and 91-82A.

```bash
python -m evals.fetch_corpus --email you@example.com --password '...'
```

This downloads the PDFs to `evals/corpus/` (git-ignored) and uploads them with fixed titles. If a site blocks the download, save the file there by hand under the name the script prints and run it again.

## Questions

`dataset.draft.jsonl` has 44 questions in six types:

| type | tests |
|---|---|
| `single_doc` | answer on one page of one document |
| `multi_doc` | needs two documents, such as an AD and the accident report behind it |
| `terminology` | abbreviations and terms such as AMOC, FSH, CSH, USI |
| `regulatory_ref` | a named reference such as 14 CFR 91.409 or AD 2018-18-01 |
| `insufficient` | not answerable from the corpus; the system should abstain |
| `misleading` | contains a false premise; the expected page contradicts it |

Each expectation names a document and an **evidence phrase** from it, not a page number. When all documents show Ready, run:

```bash
python -m evals.resolve_pages --email you@example.com --password '...'
```

This searches the extracted text of each document for its phrase and writes `dataset.jsonl` with the page numbers it found. Questions whose phrase isn't found are listed and marked `unresolved`, and `run_eval` skips them. Fix the phrase or drop the question; don't type page numbers in by hand.

## Running

```bash
python -m evals.run_eval --email you@example.com --password '...'             # retrieval only
python -m evals.run_eval --email you@example.com --password '...' --answers   # also answers (uses the LLM)
```

The script reports page-level recall, precision and MRR at k, citation page accuracy, abstention accuracy, statements removed by verification, and latency, overall and per type. Results go to `evals/results/`. Report the numbers exactly as produced.

On a free LLM tier, `--answers` uses one or two requests per question, so check your daily limit first.
