# Parquet files

`--input-format parquet` reads a Parquet file, or the files a pattern names, as the table it is. The columns are the file's and so are their types, so nothing is declared, and only the columns the plan
names are read.

```console
$ table --input-format parquet sales.parquet                                   # the columns and the number of rows, from the footer alone
$ table --input-format parquet --group day --agg count,sum:total sales.parquet  # total is a decimal(12,2) in the file: summed as one
$ table --input-format parquet --query "select day, total from 'sales.parquet' where total > 100 order by total desc"
$ table --input-format parquet --group day --agg count 'sales/part-*.parquet'   # every file the pattern names, read as one table
```

Every plan works as on a CSV file of the same cells with each column's type written, and gives the same bytes: `--select`, `--where`, `--group`, `--agg`, `--order-by`, `--report types`, `--query`,
`--explain`, `--format csv|jsonl`, `--out`.

## 1. What is read

| | read |
|---|---|
| columns | one value a row, also inside structs, as `struct.field` |
| types | booleans, integers, floats, decimals, text, bytes, dates, times, timestamps, UUIDs |
| compression | Snappy, gzip, Zstandard, none |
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

**A pattern names several files.** An operand (or a query's `from`) whose last part holds a `*` is the files of its directory whose names it matches, `*` matching any run of
bytes and every other byte itself, read one after another in bytewise order of their names as one table: the same answer as one file of their rows in that order. A name that begins with `.` is
matched only by a pattern that does too, a directory or a link is never matched, and a pattern that matches nothing is `io.not-found`. Every file must have the first one's columns, the same names
in the same order with the same types; a file that does not is refused (`parse.parquet-unsupported`, `detail.reason` `columns-differ`, naming the file and the column). Row numbers, `--from`
and `--max-rows` count the rows of every file; a refusal of a file's own bytes or rows names that file (`detail.path`) and its row in it, and a bound of the whole read names the pattern. A pattern of
CSV files is read the same way, each file beginning with the first one's header line ([readers.md](readers.md) section 14); a JSON-lines operand is the one file it names, `*` and all.

## 2. Refusals

| rule | when |
|---|---|
| `parse.parquet-null` | a column the plan reads has a null |
| `parse.parquet-unsupported` | a list or a map, another type, encoding or compression (Brotli, LZ4), an encrypted file, a column kept in another file; a file of a pattern whose columns are not its first file's |
| `parse.parquet-damaged` | not a Parquet file, or cut, or a page that does not decode or is not what its checksum says |
| `limit.parquet-too-large` | past a bound of section 3 |
| `limit.record-too-large` | the cells the plan reads of one row are more than `--max-line-bytes` |

`detail.reason` says which, and `detail.column` where. Pages are read as they are needed, so with `--format csv` rows can have been written before a damaged page is met: the exit status says that they are not all.

`args.conflict`: standard input (the footer is at the end of the file), `--compute`, `--fields`, `--discover`, `--max-json-nodes`, `--skip-lines`, `--skip-prefix`, `--na`, `--decimal` and `--thousands`. For a
computed column, write the columns it needs with `--format csv --out FILE` and ask that. A join reads a Parquet file otherwise, as the csv text of the columns its plan names (`docs/joins.md` section 25), and a join grouped by one text column adds the later rows of a key's dictionary index without their text (section 26).

## 3. How it is built

`pqread.cho` is a read loop beside the CSV and the JSON-lines ones, over the same engine (engine.cho's reader contract); the CSV loops are as they were. The file is decoded by the package `parquet.reader`
(cancho-parquet), which is lent the open file and gives at most 1,024 rows at a time: one run of text, and where each cell is in it.

- **Memory** does not grow with the rows. A page is at most 256 MiB, the pages and dictionaries of all the columns read 1 GiB together, the text of a batch 64 MiB and of one row 256 MiB; a usual file takes a few MB.
  `--max-state-bytes` bounds the answer, as for CSV, and not these.
- **An integer of the file's own type is not made text.** In a plan of groups with no `--order-by`, no report and no `distinct`, a column used only as a group key, an aggregate,
  or a comparison or `in` of the `--where` against values, each of the type its file gives it (an integer, or a decimal stored as one), is read as the integer (`reader.open_bare`): the
  group adds it as it is and the condition compares it as it is (`expr.holds_value`). A DOUBLE used only by aggregates of `:float` is read as its 64 bits (`reader.open_bare`, 3),
  which the exact sum adds as they are; a NaN or an infinity is read as its text, and refused as it is row by row. Its row is as long against `--max-line-bytes` as its text would
  be. Any other column, or the same column in any other plan, is read as text, and the answer is the same bytes.
- **A key is grouped by an index in its row group.** In such a plan with one group column and aggregates that are counts or integers read so, a row group's rows are counted by an index of
  their key: a text key's index in the row group's dictionary (`reader.open_bare`, 2), and an integer key's value less the least its writer wrote for the row group (`meta.chunk`), when the
  least and the most are fewer than 65,536 apart. Each index's rows are added to its group at once when the row group ends; the first row of each index makes or finds the group as any
  row does. With a `--where`, a batch's rows are kept or dropped first, and the key may be in it: a condition on an integer read so by its value, and one on
  a column of text, which is then read with its dictionary indexes too, once an index of a row group, by the index's text, since its answer is its text's. When the conditions are
  joined by `and` alone, each is decided over the whole batch in turn, on the rows the ones before it kept. A batch
  with a null, a page without a dictionary, a cell a typed condition refuses, a comparison of two columns, a row too long, or a value outside the least and the
  most is read row by row. The first row of each index meets any refusal (a
  row too long, a group past `--max-groups`) where it would row by row, so the answer and every refusal are the same bytes.
- **A `--where` is read before the rest of the row.** In a plan grouped by an index as above, with no `--where` or one of conditions joined by `and` alone, each on a column read as
  its integer or with its dictionary indexes, a row group is read a column at a time, 32,768 rows at a time: the first condition's column for every row, and each other column only at
  the rows the conditions before it kept (`column.ints_at`), so a `--where` that keeps few rows decodes little of the rest; with no `--where`, every column for every row, with no
  text made of any. An aggregate of doubles read as their bits is added up an index in a window of eight 32-bit limbs set by the row group's first double that is not zero (from
  about 2^-96 times it to 2^60 times it), and the window is added to the group's exact sum: the sum is the same bits. A condition of text is decided once an index of a row group, as
  above. The rows kept are counted by index as above, and the first row of each index is made a row, its text from its words, and grouped as any row is. It is so when the footer
  says that no column the plan reads has a null in a row group read (but a text key no condition names, with `--absent empty`: a null is then one index more, the empty cell), that
  every page of a column of text it reads is of its dictionary, and that an integer key is within its row group's least and most; a read that meets anything else (a cell a condition
  refuses, a double that is not finite or outside its window, a row that could be longer than `--max-line-bytes`, a group past `--max-groups`, `--max-rows`, a damaged page) is read
  again as before, from the first row, so the answer and every refusal are the same bytes. On one core and on threads.
- **A grouping on threads.** With `--threads N`, a grouping (`--group` or `--agg`) of a file of at least `--parallel-min-bytes` is read by up to N threads, one a row group at most: each
  reads a run of row groups with a file of its own, as the one-core read reads them, and the parent adds their groups in the file's order (`agg.merge`, as for a CSV file). A thread hands back each group's integers as its runs that are not zero, so
  an exact sum of doubles (73 integers, most of them zero) takes a tenth of its room. A
  grouping's answer does not depend on the order of its rows. A thread that meets a refusal or `--max-rows`, groups that need more than 8 MiB to be handed back, or a merge that
  could answer otherwise sends the read back to one core, from the first row: the answer and every refusal are one core's bytes. Anything else is read on one core, and `--explain`
  says which. The files of a pattern are each read so in their turn, the groups of each added to those of the files before it as a thread's are (the file is read on one core when
  they could not be); a file of one row group is read on one core.
- **A row group no row of which can hold the `--where` is not read.** A writer writes each column's least and most value in a row group; when the `--where` is conditions joined by
  `and` (no `or`, no `not`, no two columns compared), each of text or of the type the file gives its column (not `:float`), a row group is passed over when one condition is an integer,
  decimal, date or timestamp comparison or `in` that no value between that least and most holds. It is passed over only when reading it could change nothing else: no column the plan
  reads has a null there, no row there can be longer than `--max-line-bytes` (a value of text at most as long as its dictionary page says, any other at most 64 bytes), and its rows do
  not take the read past `--max-rows`. Its rows are counted as rows the `--where` dropped, so the answer and every refusal are the same bytes, except what a page of a row group not read
  would have refused, as for a column the plan does not name. It is so on one core and on threads, in any plan but a report.
- **A row has no line**: where a refusal or the type report says a line, it is the row's number.

Measured on an Apple M-series Mac (16 cores), 2026-12-16, load 2, `table` with the `--where` read first, built with cancho 0.1.4, a file of 20 million rows and seven columns in 20
row groups of a million (329 MB, Snappy, written by PyArrow), with `--max-rows 1000000000` (the default stops a read of this file at 10 million rows), best of five wall times (the
clock reads to 10 ms), the most memory of the five:

| plan | 1 thread | 4 | 16 | the same cells as CSV (1.04 GB), 1 thread |
|---|---|---|---|---|
| `--group status --agg count,sum:bytes:int` | 0.29 s, 6 MB | 0.08 s, 21 MB | 0.04 s, 68 MB | 1.30 s |
| `--group customer --agg count,sum:bytes:int` (a text key) | 0.37 s, 8 MB | 0.10 s, 21 MB | 0.04 s, 70 MB | 1.42 s |
| `--group status --agg count` (no column but the key) | 0.15 s, 2 MB | 0.04 s, 3 MB | 0.02 s, 6 MB | |
| `--where "status = 404"` and the first plan | 0.10 s, 7 MB | 0.03 s, 25 MB | 0.01 s, 77 MB | 1.17 s |
| `--where "bytes > 50000"` and the first plan | 0.14 s, 8 MB | 0.04 s, 26 MB | 0.02 s, 81 MB | |
| `--where "customer = c1" --group status --agg count` | 0.04 s, 3 MB | 0.01 s, 6 MB | under 0.01 s, 19 MB | 1.07 s |
| `--where "id < 1000000"` and the first plan (19 row groups passed over) | 0.02 s, 11 MB | 0.02 s | 0.02 s | |
| `--where "id = 7"` and the first plan | 0.01 s, 10 MB | 0.01 s | 0.01 s | |

A blank CSV cell is a plan whose answer differs over the CSV, where an untyped column compares as text.

## 4. How it is checked

`tests/conformance/test_parquet.py`: PyArrow writes a table, Python writes its cells as CSV, and 49 plans in five output shapes have to give the same answer over both, the CSV's with each column named
without a type given the file's type (`typed`), on files of small and large pages. Integers read without their text and keys grouped by their dictionary index are held to the CSV
in the same way, on files of many row groups, small pages and a dictionary given up for plain pages; a grouping on 2, 3 and 64 threads is held to one core, refusals and bounds
among its plans; the plans of groups with a `--where` of `and` alone, `!=` on a column read after the first among them, are read with the `--where` first, and held to
the CSV in the same way. Then the type of each kind of column, written types and `contains`, the `sql` of `--explain` run again as a query, an
empty file whose text is a column of nulls, a sort that reads one column of many (a trap before 2026-12-15), a name the header has twice, nulls, columns and files that are not read, damaged files (never a trap), and the flags it does
not go with. `tests/parquet_files.sh` holds a pattern of files written by cancho-parquet's `csv2pq` to the one file of their rows: every plan in three shapes on one core and on threads,
files of more than one row group, and each refusal only a pattern can meet. `tests/parquet_join.sh` holds a join with a Parquet file on either side or both to the same join over the
files' `pq2csv` text, in three output shapes, and each refusal a Parquet file of a join can meet. `scripts/parquet_mutants.py` breaks the loop to see that the tests notice. The decoding has a judge of its own in
cancho-parquet.
