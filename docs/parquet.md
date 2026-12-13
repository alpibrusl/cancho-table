# Parquet files

`--input-format parquet` reads a Parquet file as the table it is. The columns are the file's, so nothing is declared, and only the columns the plan names are read.

```console
$ table --input-format parquet sales.parquet                                   # the columns and the number of rows, from the footer alone
$ table --input-format parquet --group day --agg count,sum:total:dec(2) sales.parquet
$ table --input-format parquet --query "select day, total from 'sales.parquet' where total:int > 100"
```

Every plan works as on a CSV file of the same cells and gives the same bytes: `--select`, `--where`, `--group`, `--agg`, `--order-by`, `--report types`, `--query`, `--explain`, `--format csv|jsonl`, `--out`.

## 1. What is read

| | read |
|---|---|
| columns | one value a row, also inside structs, as `struct.field` |
| types | booleans, integers, floats, decimals, text, bytes, dates, times, timestamps, UUIDs |
| compression | Snappy, gzip, none |
| encodings | plain, dictionary, run-length, in pages of version 1 and 2, with their checksums verified when they have them |

That is what PyArrow, pandas and DuckDB write unless told otherwise. A column that is not read is refused only when the plan names it; `--rows`, and a plan without `--select`, name all of them.

**A cell is the value as text**, and a number still takes its type in the plan (`sum:bytes:int`), as everywhere in this tool. A float is the shortest decimal that reads back, a timestamp `2026-01-02T03:04:05.678Z` if
the file says it is UTC (`:timestamp`) and `2026-01-02T03:04:05.678` if it does not (`:datetime`).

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

`tests/conformance/test_parquet.py`: PyArrow writes a table, Python writes its cells as CSV, and 31 plans in five output shapes have to give the same answer over both, on files of small and large pages. Then nulls,
columns and files that are not read, damaged files (never a trap), and the flags it does not go with. `scripts/parquet_mutants.py` breaks the loop to see that the tests notice. The decoding has a judge of its own in
cancho-parquet.
