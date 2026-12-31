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

## 0.3 development measurements

The preceding tables describe 0.2. These new Linux runs used the same
i3-7100U, 7.6 GiB RAM, Python 3.14.10, pypdf 6.21.4 and temporary files on
tmpfs. The 0.2 comparison package was built from ceb61e6 in a separate
environment. No personal index or release artifact was used.

### Structural queries

`python benchmarks/academic.py` generates 12 labelled Markdown lecture notes
and 12 competing reviews. Each review repeats the topic in body text and a
fenced example. Queries include 12 headings, six partial or reordered clues
and four absent cases. Expected filenames are independent of result order.
For a baseline run use the same script with the 0.2 interpreter.

| Mode | First | Within three | MRR | Correct heading, line and excerpt | Absent with hits |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0.2 literal | 4/18 | 14/18 | 0.500 | Not available | 0/4 |
| 0.3 combined | 18/18 | 18/18 | 1.000 | 18/18 | 0/4 |
| 0.3 heading | 18/18 | 18/18 | 1.000 | 18/18 | 0/4 |

The older order often preferred a review and missed four nonconsecutive
clues. The new modes favor the labelled structure by design. This small
controlled sample tests heading preference, not general relevance, PDF
layout quality or semantic understanding. Original 0.2 evaluation datasets
are unchanged. The original name results stayed at 37/40 first and 40/40
within three. Independent name results stayed at 28/29 and 29/29. All eight
literal result sets and 13 source and excerpt checks still passed.

### Metadata and broad retrieval

Run `python benchmarks/retrieval.py 1000` and repeat with `10000` under each
installation. Timings in ms exclude fixture generation. The selective query
has one result. Updates are single measurements and search uses 20 samples.

| Files | Version | Initial | Unchanged | 1% edited | Search median / p95 | DB bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 0.2 | 83.31 | 44.99 | 37.45 | 1.293 / 2.747 | 524288 |
| 1,000 | 0.3 | 86.34 | 36.88 | 51.80 | 1.834 / 3.883 | 532480 |
| 10,000 | 0.2 | 488.15 | 344.96 | 339.83 | 7.128 / 9.355 | 4947968 |
| 10,000 | 0.3 | 592.68 | 398.02 | 411.48 | 7.675 / 9.533 | 4956160 |

`python benchmarks/workloads.py` uses the 20-run method above. Each cell
is median / p95 ms. These are the existing name and literal query paths.

| Matches | 0.2 | 0.3 |
| --- | ---: | ---: |
| 0 names | 1.331 / 2.214 | 1.430 / 1.795 |
| 1 name | 2.244 / 3.902 | 2.100 / 2.682 |
| 100 names | 13.300 / 14.900 | 13.037 / 13.629 |
| 3,000 names | 436.513 / 600.265 | 349.162 / 422.361 |
| 3,000 text sources | 811.056 / 921.158 | 712.944 / 971.552 |
| 100 hard links | 22.694 / 23.336 | 22.127 / 23.608 |

An earlier development run measured 694 ms for 3,000 names and 960 ms for
3,000 text hits. To reduce run-order bias, use
`python benchmarks/compare.py --old-python /path/to/0.2/bin/python`.
Eight alternating trials per installation on a shared synthetic schema 1
index gave 348.679 versus 360.181 ms for names and 674.690 versus 674.619
ms for text. There is no consistent broad-query speedup. Source checks still
scale with matches and 3,000 independent sources still require 3,000 hashes.
The 100 hard links needed one digest. Broad 0.3 DB size was 5,976,064 bytes.
Parent peak RSS was 60,724 KiB and maximum child RSS was 49,116 KiB.

### Polling

Run `python benchmarks/synchronization.py 1000` and repeat with `10000`.
Three idle metadata samples each followed by a one-second wait estimate
process CPU time divided by wall time (one logical core). The foreground
default waits five seconds. Bulk timing includes a 500 ms stability delay,
two samples and transactional refresh after renaming 10% of files. It
excludes the file operations themselves. There was no watcher in 0.2.

| Files | CPU at 1 s | Rename sync ms | Before → after bytes | Peak RSS KiB |
| ---: | ---: | ---: | ---: | ---: |
| 1,000 | 3.04% | 628.93 | 430080 → 450560 | 30036 |
| 10,000 | 21.96% | 1898.39 | 4108288 → 4468736 | 49572 |

For the 18 positive academic queries the final combined and heading search
medians were 3.236 ms and 3.279 ms. The 0.2 literal median was 1.761 ms.
The literal path did less work and missed four queries.

A separate default-interval check retained one initial 10,000-file snapshot
and compared three more after five-second waits. It used 0.696 CPU seconds
over 15.701 wall seconds (4.43% of one logical core). These short idle tests
exclude startup, periodic writes and extraction. For large trees consider
longer polling intervals.

## Focused 0.3 engineering audit

The comparison below uses the uncommitted 134-test 0.3 snapshot as the
baseline, installed separately before edits. The earlier 0.2 comparison
and development figures above are historical. Same i3-7100U Linux laptop,
7.6 GiB RAM, tmpfs, Python 3.14.10, optional pypdf 6.21.4. Other local
activity and concurrent test jobs affected timings. No personal corpus was
used. Run the same benchmark scripts with either environment's interpreter.

### Held-out retrieval and PDF evidence

Use `python benchmarks/heldout.py` for 53 labelled Markdown documents, 100
positive queries and 12 deliberately absent queries. This collection was
written separately after ranking changes. It was not used for tuning. The
original 18-query set remains the development set. Relevant sets include
ties. P@3 divides the number of relevant documents in the first three by
three, even for short result lists. Only 110 relevant query/document pairs
exist, so the maximum mean P@3 here is 110/300.

| Mode | First (P@1) | Top three | MRR | P@3 | False-positive absent queries |
| --- | ---: | ---: | ---: | ---: | ---: |
| Heading | 100/100 | 100/100 | 1.000 | 0.367 | 0/12 |
| Combined | 99/100 | 100/100 | 0.995 | 0.367 | 0/12 |

Both versions had the same results. All 110 relevant returned hits in each
mode had the expected line, hierarchy and excerpt. For “SQL join algorithms”
an unrelated exact filename came before the intended heading. The set is
heading-heavy and manually labelled by the developer. It cannot establish
general relevance on real libraries. Source checks here cover relevant hits,
not every possible extra result.

`python benchmarks/pdf_layout.py` creates two 20-page PDFs. Each has eight
labelled headings and twelve distractor pages. A true positive requires
both the correct page and exact heading text. Without bookmarks the old
reader returned zero candidates (recall 0, precision undefined). The new
reader had 6 TP, 0 FP, 2 FN, precision 1.00 and recall 0.75. It missed the
unbolded “Data Compression” and small “Compiler Construction”. With matching
bookmarks both readers had 8 TP, 0 FP, 0 FN. These are synthetic single-column
Latin-font examples. They do not validate arbitrary layout, script or font
encodings.

### Broad queries

`python benchmarks/broad.py` creates 3,000 distinct text files. Each row is
20 queries, median / nearest-rank p95 in milliseconds. Limits bound the
returned list. The operation includes exact counts, global selection and
live source validation, excluding CLI startup. The harness compares each
limited list to the prefix of the full order. It does not measure streaming
time to the first byte.

| Engine | Limit | Before | After |
| --- | ---: | ---: | ---: |
| Filename | 10 | 408.38 / 780.93 | 274.24 / 467.16 |
| Filename | 20 | 484.55 / 725.62 | 236.87 / 436.11 |
| Filename | All | 511.70 / 947.58 | 214.59 / 276.46 |
| Literal | 10 | 839.69 / 1097.40 | 469.36 / 618.85 |
| Literal | 20 | 718.02 / 939.24 | 506.58 / 759.10 |
| Literal | All | 784.84 / 1341.89 | 586.09 / 869.06 |
| Combined | 10 | 1238.58 / 1793.19 | 793.36 / 1221.22 |
| Combined | 20 | 1007.39 / 1297.06 | 764.43 / 872.13 |
| Combined | All | 1129.65 / 1513.29 | 841.07 / 1511.14 |

Peak RSS across all cases was 41,512 / 41,608 KiB. These process high-water
marks include setup. Small limits can still take longer in a noisy sample.
Eight alternating runs per version on a shared index with
`python benchmarks/compare.py --old-python /path/to/baseline/python` gave
469.992 / 348.413 ms for names and 903.153 / 666.630 ms for literal text.
Different workload names, paths and system load affect comparisons.

Run `python benchmarks/broad.py --profile` for cumulative timing. The baseline
literal profile spent 0.612 s in 6,000 availability calls and 0.433 s in
3,000 fingerprint calls out of 1.571 s. SQLite execute calls took 0.105 s.
These instrumented times can overlap and are not production latency.
The revised path avoids redundant Python objects during stat and POSIX
canonicalization checks. Structural evidence is reused per validated
document and format variant. Exact opening phrases bypass proximity queues.
The same content verification and permission checks still apply to all
hits. The cost of exact totals limits gains from top-k and pagination.

### Foreground monitoring

`python benchmarks/monitor.py 10000` also accepts 1000 and 25000.
Each collection has that many nested files and one additional offline
arrival. Each run confirms the arrival at startup, then measures 60 seconds
of process CPU as a fraction of one logical core before any edits. The
default registration interval is five seconds and periodic refresh is
300 seconds, so idle samples exclude periodic work. Snapshot counts measure
full tree samples started, not individual system calls. Resident memory is
sampled at the end of idle. Peak RSS includes fixture setup and all edits.

| Nested files | Idle CPU before → after | Samples | Idle RSS KiB | Peak RSS KiB |
| ---: | ---: | ---: | ---: | ---: |
| 1,000 | 0.6575% → 0.0312% | 11 → 0 | 35832 → 35508 | 36716 → 36592 |
| 10,000 | 7.7232% → 0.0312% | 11 → 0 | 66104 → 46016 | 70008 → 59484 |
| 25,000 | 14.1151% → 0.0306% | 10 → 0 | 101416 → 48456 | 122244 → 95500 |

The new runs used Linux inotify. The target was below 1% of one core
at 10,000 files. These runs used a shallow tree with very few watched
directories. They do not predict native performance on deep trees or the
cost of polling remote filesystems.

One observation per operation, seconds from initiating the action through
the synchronization callback, including the stability delay and commit.

| Files | Startup before → after | One edit | 50 rewrites | Bulk | Move folder |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 0.634 → 0.632 | 1.037 → 0.587 | 5.759 → 0.587 | 5.637 → 0.951 | 5.627 → 0.937 |
| 10,000 | 2.041 → 1.492 | 6.493 → 0.580 | 7.116 → 0.591 | 7.159 → 1.705 | 7.233 → 1.824 |
| 25,000 | 3.146 → 4.078 | 8.525 → 0.579 | 8.388 → 0.580 | 8.623 → 5.171 | 10.075 → 4.367 |

Bulk creates 100 files and renames 100 others. A preliminary notification
implementation took 12.926 s for the 10,000-file bulk case because it began
scanning while names were changing and applied storage retry delays.
Short coalescing, stability retries and isolated write reconciliation
reduced that cost. The larger startup took longer in this run. Full
refreshes still walk every registered tree. A silent-event test exercised
periodic recovery and synthetic inotify records exercised overflow handling.
Neither test measures a physical disconnect or kernel queue exhaustion.
