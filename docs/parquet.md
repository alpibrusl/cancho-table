# Parquet files

`--input-format parquet` reads a Parquet file as the table it is. The columns are the file's and so are their types, so nothing is declared, and only the columns the plan names are read.

```console
$ table --input-format parquet sales.parquet                                   # the columns and the number of rows, from the footer alone
$ table --input-format parquet --group day --agg count,sum:total sales.parquet  # total is a decimal(12,2) in the file: summed as one
$ table --input-format parquet --query "select day, total from 'sales.parquet' where total > 100 order by total desc"
```

Every plan works as on a CSV file of the same cells with each column's type written, and gives the same bytes: `--select`, `--where`, `--group`, `--agg`, `--order-by`, `--report types`, `--query`,
`--explain`, `--format csv|jsonl`, `--out`.

## 1. What is read

| | read |
|---|---|
| columns | one value a row, also inside structs, as `struct.field` |
| types | booleans, integers, floats, decimals, text, bytes, dates, times, timestamps, UUIDs |
| compression | Snappy, gzip, none |
| encodings | plain, dictionary, run-length, in pages of version 1 and 2, with their checksums verified when they have them |

That is what PyArrow, pandas and DuckDB write unless told otherwise. A column that is not read is refused only when the plan names it; `--rows`, and a plan without `--select`, name all of them.

**A column named with no type takes the type its file says it has**, as if the plan had written it:

| in the file | in the plan |
|---|---|
| a signed integer of any width, an unsigned one of 8 to 32 bits | `:int` |
| a decimal of scale S, 0 to 18 | `:dec(S)` |
| a float or a double | `:float` |
| a date | `:date` |
| a timestamp in milliseconds or microseconds that the file says is UTC | `:timestamp` |
| the same that the file does not say is UTC | `:datetime` |
| text, bytes, a boolean, a UUID, a time, an unsigned 64-bit integer, a decimal of scale above 18, a timestamp in nanoseconds, a column of nulls alone | text |

So `--where "bytes > 100"` compares numbers and `--order-by day` orders days, where text would put `5` after `100`. A type written in the plan is the one used (`bytes:dec(1) > 99.5`), and `contains` compares
text whatever the file says. Each mention takes its type on its own: `--where "bytes:dec(1) > 1" --group bytes` names one column with two types, which is refused (`column.type-conflict`), as it is on
CSV. The two columns of a comparison (`a < (b)`) must have one type, so an integer column and a float column are compared by writing both. A cell that is not of its type is refused as it would be on CSV:
a NaN of a float column, a decimal past 18 digits.

`--explain` shows the type each mention has, and its `sql` writes the types out (`where bytes::int > 100`). The types come from the footer, which is read once before the plan for them (and again by the run).

**A cell is the value as text** before it is read as its type: a float is the shortest decimal that reads back, a timestamp `2026-01-02T03:04:05.678Z` if the file says it is UTC and
`2026-01-02T03:04:05.678` if it does not.

**A null is refused** (`parse.parquet-null`, with the row and the column) unless `--absent empty` is given, which reads it as the empty cell: a null and an empty text would otherwise be one thing, silently. It is the rule
of JSON lines (docs/readers.md section 5.3), and the repair runs.

## 2. Refusals

| rule | when |
|---|---|
| `parse.parquet-null` | a column the plan reads has a null |
| `parse.parquet-unsupported` | a list or a map, another type, encoding or compression (zstd, Brotli, LZ4), an encrypted file, a column kept in another file |
| `parse.parquet-damaged` | not a Parquet file, or cut, or a page that does not decode or is not what its checksum says |
| `limit.parquet-too-large` | past a bound of section 3 |
| `limit.record-too-large` | the cells the plan reads of one row are more than `--max-line-bytes` |

`detail.reason` says which, and `detail.column` where. Pages are read as they are needed, so with `--format csv` rows can have been written before a damaged page is met: the exit status says that they are not all.

`args.conflict`: standard input (the footer is at the end of the file), `--join`, `--compute`, `--fields`, `--discover`, `--max-json-nodes`, `--skip-lines`, `--skip-prefix`, `--na`, `--decimal` and `--thousands`. For a
join or a computed column, write the columns it needs with `--format csv --out FILE` and ask that.

## 3. How it is built

`pqread.cho` is a read loop beside the CSV and the JSON-lines ones, over the same engine (engine.cho's reader contract); the CSV loops are as they were. The file is decoded by the package `parquet.reader`
(cancho-parquet), which is lent the open file and gives at most 1,024 rows at a time: one run of text, and where each cell is in it.

- **Memory** does not grow with the rows. A page is at most 256 MiB, the pages and dictionaries of all the columns read 1 GiB together, the text of a batch 64 MiB and of one row 256 MiB; a usual file takes a few MB.
  `--max-state-bytes` bounds the answer, as for CSV, and not these.
- **One core.** `--threads` gives the same bytes and `--explain` says so.
- **A row has no line**: where a refusal or the type report says a line, it is the row's number.

Measured on an Apple M-series Mac, 2026-12-13, one core, load 9, a file of 5 million rows and seven columns (94 MB, Snappy), best of three: `--group status --agg count,sum:bytes:int` in 0.33 s and 4.5 MB of memory; the same
question of the same cells as CSV (412 MB) 0.45 s.

## 4. How it is checked

`tests/conformance/test_parquet.py`: PyArrow writes a table, Python writes its cells as CSV, and 49 plans in five output shapes have to give the same answer over both, the CSV's with each column named
without a type given the file's type (`typed`), on files of small and large pages. Then the type of each kind of column, written types and `contains`, the `sql` of `--explain` run again as a query, an
empty file whose text is a column of nulls, a sort that reads one column of many (a trap before 2026-12-15), a name the header has twice, nulls, columns and files that are not read, damaged files (never a trap), and the flags it does
not go with. `scripts/parquet_mutants.py` breaks the loop to see that the tests notice. The decoding has a judge of its own in
cancho-parquet.

## 5. Against DuckDB and Polars

Three questions of one Parquet file, 20,000,000 rows in 20 row groups and seven columns (`id`, `status` and `bytes` int64, `customer` and `note` text, `x` a double, `day` a date; 329 MB,
Snappy, written by PyArrow 24). Wall time, best of three, and the peak resident memory of the last run; every answer the same bytes in all five. Apple M4 Max (16 cores), macOS 26.2, 2026-12-15,
load average 9.6 falling to 4.4 from other work on the machine; DuckDB 1.5.6, Polars 2.2.0.

| question | `table`, 1 core | DuckDB, 1 thread | DuckDB, 16 | Polars, 1 thread | Polars, 16 |
|---|---:|---:|---:|---:|---:|
| count by `status` (2 keys) | 0.61 s, 2 MB | 0.10 s, 24 MB | 0.02 s, 27 MB | 0.18 s, 85 MB | 0.11 s, 228 MB |
| sum of `bytes` by `status` | 1.05 s, 7 MB | 0.15 s, 35 MB | 0.03 s, 59 MB | 0.22 s, 164 MB | 0.11 s, 457 MB |
| the 3 commonest of 1,000 customers | 0.80 s, 2 MB | 0.08 s, 27 MB | 0.02 s, 47 MB | 0.23 s, 105 MB | 0.11 s, 253 MB |

DuckDB is 6 to 10 times as fast as `table` on one thread and 30 to 40 times on sixteen; Polars 3 to 5 times on one. `table` reads every cell as text before its type, groups row by row and
reads a Parquet file on one core; it holds 2 to 7 MB where the others hold 24 to 457 MB, and its authority has no network, which `manifests/table.authority.json` states and the compiler checks.
The commands: `table --input-format parquet --max-rows 1000000000 --group status --agg count` (then `--agg sum:bytes`, and `--group customer --agg count --sort -count --top 3`), each with
`--format csv`; DuckDB `set threads=N; select status, count(*) from 'f.parquet' group by 1 order by 1` and the like; Polars `scan_parquet(...).group_by(...)` with `POLARS_MAX_THREADS=N`.
