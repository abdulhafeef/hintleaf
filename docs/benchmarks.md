# Synthetic measurements

Run these commands from the checkout with development and document extras
installed. Each retrieval invocation uses its own temporary root and database.
The memory reader requires Linux.

```sh
for size in 100 1000 10000 documents; do python benchmarks/retrieval.py "$size"; done
python benchmarks/evaluate.py
python benchmarks/scan.py 1000
```

## Search and indexing

Observed on Linux x86-64, Intel Core i3-7100U, about 8 GB RAM, CPython 3.14.10,
SQLite 3.54.1 and pypdf 6.21.4. Files were recently written. OS caches and
other activity affect the results. Times below are milliseconds.

| Files | Scan | Initial metadata index | Unchanged refresh | 1% edited refresh | DB bytes | Peak RSS KiB |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 1.57 | 32.92 | 3.53 | 3.36 | 102400 | 28408 |
| 1,000 | 15.22 | 61.27 | 26.01 | 26.82 | 520192 | 30048 |
| 10,000 | 160.45 | 386.02 | 250.37 | 250.65 | 4935680 | 42984 |

| Files | Memory median | Memory p95 | Indexed median | Indexed p95 |
| ---: | ---: | ---: | ---: | ---: |
| 100 | 1.509 | 1.659 | 0.620 | 0.649 |
| 1,000 | 15.772 | 18.649 | 1.107 | 1.200 |
| 10,000 | 166.193 | 171.867 | 5.925 | 6.343 |

Scan and update timings are single runs excluding fixture creation. Each folder
holds 100 tiny files named Cloud Computing followed by a number. Queries pair
cloud with the last number, yielding one result. Each latency sample set has
20 runs with the median and nearest-rank p95 (19th sorted sample). Memory
search starts with existing records. Indexed timing includes opening SQLite,
candidate selection and live match checks. Neither includes CLI startup.

Filtering only on the longest term initially took a median 313.618 ms for
10,000 files because every name contained cloud. Requiring up to four literal
substrings before ranking improved this workload. Common single-term queries
can still inspect every path. Both refresh modes traverse every registered tree.

## Documents

The document run generated a selectable 25-page PDF with 40 lines per page,
45 short Markdown files and five longer ones with 5,000 English/Kannada lines
each. Standalone PDF extraction including worker startup took 342.93 ms.
Initial content indexing, including a fresh PDF extraction, took 813.18 ms.
The phrase cloud storage design matched one document on all 25 pages.
Search median was 1.450 ms and p95 was 1.730 ms. Database size was
3,502,080 bytes and peak parent RSS was 44,540 KiB. Linux VmHWM includes
the interpreter and fixtures and excludes worker processes.

## Relevance evaluation

The fixed labels in [evaluate.py](../benchmarks/evaluate.py) specify one
intended path for each of 40 positive queries across 35 synthetic records.
The set includes short identifiers, reordered terms, competing numbers,
extension clues, punctuation, directory-only matches, case folding and
Kannada. It evaluates filename retrieval, not PDF extraction or user behavior.

- Top-1 was 37/40 (92.5%). Top-3 was 40/40 (100%). Each measures the share
  of positive queries with the intended path among the first K results.
- Mean reciprocal rank was 0.9625. Each query contributes 1 divided by the
  one-based target position, or zero for a miss.
- Six deliberately absent queries were evaluated separately. Zero produced
  any result. This sample does not estimate real-world precision.

Three intended paths placed second. For `computing cloud` and `ಕನ್ನಡ`, an
equally matching shorter name won the tie. For `SQL`, the exact stem SQL.txt
beat the intended multi-token filename. More specific clues can disambiguate
these cases. Labels were retained.

## Pre-publication audit

Run `python benchmarks/validate.py` for the independent checks and
`python benchmarks/workloads.py` for the Linux workloads. Install the
documents extra. Use the default Python settings so assertions are active.
These scripts use synthetic data in temporary directories.

### Independent filename judgments

The original labels and results above are unchanged. In the second collection,
28 of 29 targets ranked first, all 29 ranked within three, and MRR was 0.9828.
None of seven absent queries matched. Results, including ordering and reasons,
agreed for direct and indexed retrieval in all 36 cases. The second-place query
`design compiler` specified no extension. The shorter Markdown name beat the
labelled PDF with the same stem. The benchmark retained that judgment.

### Independent document judgments

Five positive phrases and three absent phrases produced the exact expected
document sets in eight cases. All 11 expected document hits were found with
no extra hits. All 13 expected source references and case-preserving excerpt
checks passed. The set includes TXT, Markdown, a five-page PDF with an image
and a blank page, and a synthetic DOCX body. An additional metadata-only copy
was excluded. Changing one source and deleting another suppressed both stale
results before refresh. These checks measure literal phrase retrieval on a
small controlled set. They do not estimate general search accuracy.

### Broad searches

The audit used 3,000 distinct tiny text files, 100 names for one roughly
128 KiB hard-linked source, a 290-page PDF and a 1,000-paragraph DOCX with
962,000 characters. The last two approach the default page and character caps.
Each row reports median / nearest-rank p95 in milliseconds from 20 warm
queries per version. The before column uses the uncommitted 0.2 implementation
at audit start. A separate instrumented call counts path checks and hashes
outside the timings. Output is limited to 20 files and one excerpt per file.

| Query | Paths verified | Before ms | After ms | Hashes before → after |
| --- | ---: | ---: | ---: | ---: |
| Filename, absent | 0 | 3.972 / 9.215 | 1.835 / 3.420 | 0 → 0 |
| Filename, unique | 1 | 2.545 / 5.293 | 2.248 / 3.839 | 0 → 0 |
| Filename, subject | 100 | 15.700 / 20.461 | 14.979 / 19.442 | 0 → 0 |
| Filename, lecture | 3,000 | 346.971 / 491.349 | 448.321 / 475.444 | 0 → 0 |
| Text, shared curriculum | 3,000 | 866.064 / 1033.369 | 964.351 / 1249.340 | 3,000 → 3,000 |
| Text, hard links | 100 | 88.034 / 124.184 | 27.546 / 33.040 | 100 → 1 |
| PDF, 290 matching pages | 1 | 4.834 / 7.202 | 4.360 / 7.434 | 1 → 1 |
| DOCX, 1,000 matching paragraphs | 1 | 6.445 / 9.864 | 5.974 / 9.301 | 1 → 1 |

Separate initial indexing runs took 4.439 and 5.002 seconds. Unchanged
refresh took 125.55 and 98.25 ms. After the audit the database used
5,963,776 bytes. Parent peak RSS was 60,460 KiB including instrumentation,
and Linux reported 48,944 KiB maximum child RSS across workers. These peaks
are separate high-water marks. No combined process-tree peak was measured.
The two broad independent-file medians increased between runs. Storage,
CPU scheduling and cache conditions vary. The repeatable work reduction
is hashing unchanged hard links once per query. All independent sources
are still verified, including those past the display limit.

As a sensitivity check, eight alternating runs per version against the same
text collection gave before/after medians of 439.757/451.652 ms for 3,000
names, 920.744/950.498 ms for 3,000 content matches, and 83.599/25.206 ms
for the hard links. One separately instrumented broad content call spent
259.2 of 934.3 ms in fingerprint calls, including file operations and
metadata checks. This time cannot be attributed solely to SHA-256 arithmetic.
