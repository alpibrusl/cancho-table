<p align="center"><img src="docs/assets/cancho-table-logo-256.png" alt="cancho-table" width="200"></p>

# table

[![ci](https://github.com/alpibrusl/cancho-table/actions/workflows/ci.yml/badge.svg)](https://github.com/alpibrusl/cancho-table/actions/workflows/ci.yml)

**A deterministic data primitive for AI agents.** `table` queries CSV, TSV and JSON lines data with explicit semantics, bounded resources, structured refusals and machine-verifiable capabilities. It is a command line, not a chat box: you (or an agent) give it flags, it gives back exact answers or a named refusal with a repair. For a person with a CSV and a question: ask it, get an exact answer. One small binary, written in [cancho](https://github.com/alpibrusl/cancho). The [project page](https://alpibrusl.github.io/cancho-table/) has the same in pages.

**Status: early.** It works and is tested; what it cannot do yet is listed below.

> **Kind:** cli · **Tier:** 1 · **Stage:** measured

[![A terminal session of table, a video of about two minutes: a question answered exactly, a refusal with its repair, exact decimals, a plan, JSON lines, a join, a query, the same bytes on 1 and 4 cores, and a pipe. Click to watch it on the project page.](docs/assets/demo/table-demo-poster.png)](https://alpibrusl.github.io/cancho-table/#watch)

*Watch it run (about two minutes, no sound):* [the video on the project page](https://alpibrusl.github.io/cancho-table/#watch), with a transcript. The typing is simulated; every command is run for real. The recording, the script that makes it and the golden transcript are in [scripts/demo](scripts/demo/README.md).

## One complete flow

Ask, get refused with a repair, run the repair. The repair is the corrected command, and the output below is what the built program prints.

<!-- gen:flow -->
```console
# Ask: the customer and bytes of the orders with status 200
$ table --where "status = 200" --select Customer,bytes orders.csv
{"rule": "select.unknown-column", "hint": "pick from detail.available", "repair": {"kind": "choose", "options": [{"argv": ["table", "--where", "status = 200", "--select", "customer,bytes", "orders.csv"]}]}}
# exit status 3; the rule, hint, repair of the JSON line it prints
# The tool offered the corrected command. Run it:
$ table --where 'status = 200' --select customer,bytes orders.csv
{"ok":true,"command":"table","schema":"table.v2","data":{"columns":["customer","bytes"],"rows":[["Doe, Jane","512"],["Doe, Jane","2048"],["Zed","64"]],"row_count":3,"truncated":false,"next":null},"meta":{"version":"0.3.0"}}
```
<!-- /gen:flow -->

## Why table?

Most data tools optimise for flexibility. `table` optimises for predictability.

* **Explicit types.** A column of a CSV or JSON-lines file is text unless you write `:int` (an exact 64-bit integer), `:dec(S)` (an exact decimal with S fractional digits) or `:float` (the nearest double, in `--where` and in every aggregate); `:date`, `:timestamp` (an instant: an offset is required) and `:datetime` (a wall-clock time) read days and times with a real calendar, in microseconds and with no zone database; a cell that is not one is refused. A Parquet column has the type its file says it has, and a type written wins ([docs/parquet.md](docs/parquet.md)). [docs/filter.md](docs/filter.md)
* **Explicit operations.** One plan, from flags or from a `--query` that is translated to them; no functions in a filter, and the only expressions are the exact arithmetic and the numeric functions of `--compute` ([docs/computed-columns.md](docs/computed-columns.md)). [docs/filter.md](docs/filter.md), [docs/query.md](docs/query.md)
* **Bounded resource use.** Rows, line and record size, groups, distinct values and group state each have a limit with its own rule. Peak memory is about 2 MB on a 31.7 MB file (Linux) and 1.6 to 1.8 MB on a 1 GB file (Mac, one core). `table introspect` lists the limits; [benchmarks](https://alpibrusl.github.io/cancho-table/benchmarks.html)
* **No implicit network access.** The authority row, derived by `cancho authority`, lists what the program can reach: no `net_out`, `net_in`, `ffi` or `clock`. Disk is written only with `--out FILE`: one named file beneath `--root`, whole and by a rename, never over a file that is there unless `--overwrite` is given ([docs/out.md](docs/out.md)). CI fails if the binary differs from the committed [`manifests/table.authority.json`](manifests/table.authority.json). [docs/architecture.md](docs/architecture.md)
* **Machine-readable errors.** One JSON line against a schema (`table.v2`); a refusal is `{code, rule, message, hint, repair, detail}`. [docs/refusals.md](docs/refusals.md)
* **Repair hints.** A refusal says how to fix the request: a `hint` in a sentence (every refusal in JSON has one; a failed write of standard output cannot, and is the line `table: io.write-failed: ...` on standard error) and a repair, which is a command to run, a choice of commands, or why there is none. [docs/refusals.md](docs/refusals.md)
* **Capability introspection.** `table introspect` prints the flags, limits, rules and authority; `table skill` prints a compact guide for an agent (about 2 KB) and `table skill --full` the exhaustive one. `introspect` and `skill --full` come from the tables the parser runs on; the compact guide is written by hand and held to the tool by tests.
* **The same bytes on any number of cores.** `--threads N` gives the one-core answer, refusals included. [docs/parallel.md](docs/parallel.md)

![One million additions of 0.1: the exact decimal and table's float sum give 100000.0, a loop of doubles gives 100000.00000133288.](docs/figures/million-tenths.svg)

![The same grouping at 1, 2 and 4 threads: the same SHA-256 digest.](docs/figures/same-bytes.svg)

## For humans, for agents

| for humans | for agents |
|---|---|
| the [project page](https://alpibrusl.github.io/cancho-table/), the [stories](docs/stories.html) (by topic), the [benchmarks](docs/benchmarks.html) | `table skill`, `table introspect`, the [MCP server](docs/mcp.md), [AGENTS.md](AGENTS.md), [llms.txt](llms.txt) |

## Data that lives in Postgres

`table` does not connect to a database: its authority row has no network, and CI fails if that changes. [cancho-pg](https://github.com/alpibrusl/cancho-pg)'s `pg-export` (a cancho program on its own PostgreSQL driver) runs one read-only query and writes JSON lines, which `table` reads. Output of a run against PostgreSQL 16:

```console
$ pg-export 127.0.0.1 5432 postgres shop - "select id, customer, status, amount from orders where placed = '2026-11-13' order by id" > orders-pg.jsonl
$ table --input-format jsonl --fields customer,status,amount --where "status = 200" --group customer --agg "count,sum:amount:dec(2)" --format csv orders-pg.jsonl
table: parse.jsonl-missing-field: a declared path has no value in a line
  hint: --absent empty reads such a path as the empty cell
  repair: table --input-format jsonl --fields customer,status,amount --where 'status = 200' --group customer --agg 'count,sum:amount:dec(2)' --format csv orders-pg.jsonl --absent empty
$ table --input-format jsonl --fields customer,status,amount --where 'status = 200' --group customer --agg 'count,sum:amount:dec(2)' --format csv orders-pg.jsonl --absent empty
customer,count,sum:amount
"Doe, Jane",2,1269.90
```

A SQL `NULL` is a JSON `null`, and `table` refuses a missing value unless `--absent empty` says otherwise. `pg-export` is **not faster than `psql`** (about 16 percent slower and twice the memory at 1,000,000 rows, level at 100,000; [the numbers and conditions](https://github.com/alpibrusl/cancho-pg/blob/main/docs/design.md#107-as-built-and-what-was-measured)).

## Two-minute quick start

You need `git`, `clang` and `python3`. The first build downloads the compiler's and the tool's dependencies, so allow a few minutes the first time.

```sh
git clone https://github.com/alpibrusl/cancho-table && cd cancho-table
REV=$(sed -n 's/^cancho *= *"\([0-9a-f.]*\)".*/\1/p' cancho.toml)        # the compiler release these sources need
curl -fsSL https://raw.githubusercontent.com/alpibrusl/cancho/main/scripts/install.sh | sh -s "$REV"   # into ~/.local/bin
export PATH=$HOME/.local/bin:$PWD/build:$PATH
cancho build                                                            # builds build/table

cat > orders.csv <<'EOF'
id,customer,status,bytes
1,"Doe, Jane",200,512
2,Acme,404,
3,"Doe, Jane",200,2048
4,Acme,500,128
5,Zed,200,64
EOF
```

Three commands, then a refusal:

<!-- gen:qs -->
```console
$ table orders.csv
{"ok":true,"command":"table","schema":"table.v2","data":{"headers":["id","customer","status","bytes"],"column_count":4,"row_count":5,"truncated":false},"meta":{"version":"0.3.0"}}
$ table --select customer,bytes --format csv orders.csv
customer,bytes
"Doe, Jane",512
Acme,
"Doe, Jane",2048
Acme,128
Zed,64
$ table --where "bytes != ''" --group customer --agg count,sum:bytes --sort -sum:bytes --format csv orders.csv
customer,count,sum:bytes
"Doe, Jane",2,2560
Acme,1,128
Zed,1,64
$ table --where "status = 200" --select Customer,bytes orders.csv
{"rule": "select.unknown-column", "hint": "pick from detail.available", "repair": {"kind": "choose", "options": [{"argv": ["table", "--where", "status = 200", "--select", "customer,bytes", "orders.csv"]}]}}
# exit status 3; the rule, hint, repair of the JSON line it prints
```
<!-- /gen:qs -->

## What you can do now

The sections below are the reference for each task (the commands and their output are printed by the binary when the README is generated). For whole cases with data, see the [stories](docs/stories.html): the ledger reconciled to the cent, the batch records of a tablet line, the holdout analysis table.

![Lots out of specification by production line: line C has nine, line A four, line B one.](docs/figures/lots-out-of-spec.svg)

Every example runs on the five-line file above, and the output is what the program prints.

### Pick some columns

They come out in the order you name them. A comma inside a quoted field stays inside it.

<!-- gen:t-select -->
```console
$ table --select customer,bytes --format csv orders.csv
customer,bytes
"Doe, Jane",512
Acme,
"Doe, Jane",2048
Acme,128
Zed,64
```
<!-- /gen:t-select -->

### Keep the rows that match

Text compares byte by byte; `:int` compares whole numbers exactly. Conditions run left to right and stop at the first one that decides the level they are in (the first false one of an `and`, the first true one of an `or`), so the first keeps the empty cell away from the number test, and a typed cell is read only when its condition is reached.

<!-- gen:t-filter -->
```console
$ table --where "bytes != '' and bytes:int > 100" --select id,customer --format csv orders.csv
id,customer
1,"Doe, Jane"
3,"Doe, Jane"
4,Acme
$ table --where "(status = 404 or status = 500) and bytes != '' and bytes:int > 100" --select id,status,bytes --format csv orders.csv
id,status,bytes
4,500,128
```
<!-- /gen:t-filter -->

### Filter on decimals

`price:dec(2)` reads the column as exact decimals with two fractional digits: `12.5` and `12.50` are one value, and the literal is read at the same scale. A cell with more digits than the scale is refused, never rounded, and the repair is the command with the scale the column needs. This second example uses a small `prices.csv`.

<!-- gen:t-decimal -->
```console
$ table --where "price:dec(2) >= 12.50" --format csv prices.csv
item,category,price
book,office,12.50
lamp,home,12.5
$ table --where "price:dec(1) >= 12.5" prices.csv
{"rule": "value.decimal-scale", "hint": "declare a larger scale, :dec(N) with N the most fractional digits the column holds", "repair": {"kind": "choose", "options": [{"argv": ["table", "--where", "price:dec(2) >= 12.5", "prices.csv"]}]}}
# exit status 8; the rule, hint, repair of the JSON line it prints
```
<!-- /gen:t-decimal -->

### Filter and find the extremes of floats

`temp:float` reads the column as the nearest double (ties to even), and compares doubles, not text: `21.5`, `21.50` and `2.15e1` are one value. `min` and `max` print as the shortest decimal that reads back to the same double; rows are copied as they are. `NaN`, `inf`, an out-of-range number and a cell that is not a number are refused, never skipped, with the row, line and column; for `NaN` the hint is the idiom that keeps those rows out (`temp != 'NaN' and temp:float >= 21.5`), and there is no repair, because what the cell was meant to be is not known. `min`, `max`, `distinct`, `count`, `sum` and `mean` work on floats. A column really named `x:float` is written `x\:float`.

<!-- gen:t-float -->
```console
$ table --where "temp != 'NaN' and temp:float >= 21.5" --format csv readings.csv
sensor,temp
a,21.5
c,21.50
d,2.15e1
$ table --where "temp != 'NaN'" --agg "min:temp:float,max:temp:float,distinct:temp:float" --format csv readings.csv
min:temp,max:temp,distinct:temp
-3.4,21.5,3
$ table --where "temp:float >= 21.5" readings.csv
{"rule": "value.not-finite", "hint": "keep them out with --where first: x != 'NaN' and x:float > 5 never reads the NaN cell as a number", "repair": {"kind": "none", "reason": "what the cell was meant to be is not known"}, "detail": {"path": "readings.csv", "context": "where", "column": "temp", "row": 6, "line": 7, "value": "NaN", "value_truncated": false}}
# exit status 8; the rule, hint, repair, detail of the JSON line it prints
```
<!-- /gen:t-float -->

### Sum and average floats, exactly

`sum:x:float` and `mean:x:float` are exact: every cell is added without rounding and the total is rounded once to the nearest double (ties to even), so the answer does not depend on the order of the rows or on the number of cores. Adding the same numbers left to right in double precision gives `0.0` for group `a` and `0.9999999999999999` for group `h`. A `mean` takes no `@N` (it is a double; `mean:x:float@2` is refused). A sum beyond the largest double, about 1.8e308, is `agg.float-overflow`, which names the group; the mean of that group still exists. <!-- gen:sbsline -->
On a file of 2,000,000 doubles (the committed runs of scripts/threads_vs_duckdb.py) DuckDB's DOUBLE `sum` printed a different value for different thread counts and, for different runs of the same command (on the Mac at 2 and 4 threads; on Linux at 2, 4, 8 and 16 threads); it equalled the exact sum in 1 of 15 runs on the Mac and 0 of 15 runs on Linux. Its `kahan_sum` and a DECIMAL sum are in the [side by side](https://github.com/alpibrusl/cancho-table/blob/main/docs/assets/threads-vs-duckdb.json) too. An earlier measurement, on a million rows, gave a different answer at 1, 4 and 16 threads, none equal to the exact one (see the benchmarks).
<!-- /gen:sbsline --> ([benchmarks](https://alpibrusl.github.io/cancho-table/benchmarks.html#floats)).

<!-- gen:t-floatsum -->
```console
$ table --group g --agg "sum:x:float,mean:x:float" --format csv drift.csv
g,sum:x,mean:x
a,2.0,0.5
h,1.0,0.1
$ table --group g --agg sum:x:float big.csv
{"rule": "agg.float-overflow", "hint": "sum fewer rows with --where, group by more columns, or sum in a smaller unit (the mean of the same group is a number: mean:COL:float)", "repair": {"kind": "none", "reason": "which rows to leave out is not known"}, "detail": {"path": "big.csv", "context": "sum", "column": "x", "group": "a", "group_truncated": false}}
# exit status 8; the rule, hint, repair, detail of the JSON line it prints
```
<!-- /gen:t-floatsum -->

### Sum and average decimals

`sum:price:dec(2)` is exact and printed at the column's scale. `mean:price:dec(2)@3` is the exact quotient rounded half to even at three digits (`@N` is required for a whole-number column), the same on any number of cores. `distinct` counts by value, so `12.5` and `12.50` are one. Sums are exact at any width. A column whose name really ends in `:int`, `:dec(2)` or `@2` is written with a backslash: `sum:x\:dec(2)`.

<!-- gen:t-decagg -->
```console
$ table --group category --agg "sum:price:dec(2),mean:price:dec(2)@3" --format csv prices.csv
category,sum:price,mean:price
home,15.70,7.850
office,14.00,7.000
$ table --agg "min:price:dec(2),max:price:dec(2),distinct:price:dec(2)" --format csv prices.csv
min:price,max:price,distinct:price
1.50,12.50,3
```
<!-- /gen:t-decagg -->

### Group and sort by numbers

`--group` and `--order-by` take the same suffixes as `--where`: `:int`, `:dec(S)` and `:float`. The key is the **value** of the cell, not its text. Here `1.5`, `1.50`, `01.5` and `+1.5` are one group at `:dec(2)`, written back at the column's scale, where grouping by text gives four groups for them. Groups come out in numeric order, and `--order-by -price:dec(2)` puts `12.50` before `3.2`, where a text sort puts `3.2` first; rows that tie keep their order in the file. On a million rows with a number written in two spellings (20,001 values), csvtk and Miller grouped by text and reported 22,002 groups: see the [benchmarks](https://alpibrusl.github.io/cancho-table/benchmarks.html#typed).

<!-- gen:t-typedkeys -->
```console
$ table --group level --agg count --format csv spell.csv
level,count
+1.5,1
01.5,1
1.5,1
1.50,1
2.25,1
$ table --group "level:dec(2)" --agg count --format csv spell.csv
level,count
1.50,4
2.25,1
$ table --order-by -price --limit 3 --select item,price --format csv prices.csv
item,price
cup,3.2
book,12.50
lamp,12.5
$ table --order-by "-price:dec(2)" --limit 3 --select item,price --format csv prices.csv
item,price
book,12.50
lamp,12.5
cup,3.2
```
<!-- /gen:t-typedkeys -->

### Check what is in a column

`--report types` reads the file once and prints, for each column, how many cells are empty, whole numbers, decimals, floats or something else, the widest decimal scale, the first row and line that each declaration would refuse, and a **suggested declaration**: `:int`, `:dec(S)`, `:float`, or `none` when a cell is not a number. It prefers the exact reading: a column of `0.1`-shaped cells is `:dec(1)`, not `:float`. It never changes anything; no other flag reads a column as a type unless you write the suffix, and the report is the same on any number of cores. Here `price` has an `n/a` in its last row (suggestion `none`, first offender row 4, line 5), `bytes` has a `1e3` (`:float`, not `:int`) and `cents` has an empty cell (still `:int`; the empty cell is counted apart and refused by any numeric reading). On a million rows with three late wrong cells, DuckDB's type sniffing, which looks at a sample of 20,480 rows, still said `DOUBLE` and `BIGINT`, and its `SUMMARIZE` failed at line 900,001; Miller's `summary` showed the mixtures without counts or rows ([benchmarks](https://alpibrusl.github.io/cancho-table/benchmarks.html#report)). `--report dates` does the same for days and times: for each column it counts the cells that are a `:date`, a `:timestamp`, a `:datetime` or something else, and suggests the declaration when every non-empty cell is of one of them.

<!-- gen:t-report -->
```console
$ table --report types --select price,bytes,cents --format csv dirty.csv
name,cells,empty,int,dec,float,not_finite,other,dec_max_scale,int_digits_max,widest,suggest,first_empty_row,first_empty_line,first_not_int_row,first_not_int_line,first_not_dec_row,first_not_dec_line,first_not_float_row,first_not_float_line,first_other_row,first_other_line,first_other_cell,first_other_cell_truncated
price,4,0,0,3,0,0,1,2,2,5,none,,,1,2,4,5,4,5,4,5,n/a,false
bytes,4,0,3,0,1,0,0,0,2,3,:float,,,4,5,4,5,,,,,,
cents,4,1,3,0,0,0,0,0,3,3,:int,4,5,,,,,,,,,,
```
<!-- /gen:t-report -->

### Sort rows

`--order-by` takes keys: `-` before a name is descending, `:int` compares whole numbers, and rows that tie keep their order in the file. With `--limit` or `--top` it keeps only the best rows, so memory stays flat. A full sort holds every row, up to `--max-sort-rows` (1,000,000 by default); past that it refuses and suggests `--top`, a smaller `--limit` or a `--where`. There is no sort that spills to disk.

<!-- gen:t-sort -->
```console
$ table --where "bytes != ''" --order-by -bytes:int,status --limit 3 --select id,customer,bytes --format csv orders.csv
id,customer,bytes
3,"Doe, Jane",2048
1,"Doe, Jane",512
4,Acme,128
```
<!-- /gen:t-sort -->

### Count and sum by a key

`count`, `sum`, `min`, `max`, `mean` and `distinct`, of whole numbers and of `:dec(S)` columns. Sums are exact at any width: a sum past 64 bits is printed in full (up to 28 digits), and it is the same on any number of cores.

<!-- gen:t-group -->
```console
$ table --where "bytes != ''" --group customer --agg count,sum:bytes --sort -sum:bytes --format csv orders.csv
customer,count,sum:bytes
"Doe, Jane",2,2560
Acme,1,128
Zed,1,64
```
<!-- /gen:t-group -->

### Rename columns

`--rename TARGET=NEW,...` gives the columns of rows or groups the labels the next step expects, without a second tool in the middle: TARGET is a label as the answer prints it (`customer`, `count`, `sum:bytes`) or `#N`, its place (the way to name a label two columns have), and NEW is at least one byte. It changes the csv header, the JSON `columns` and the keys of JSON lines, and nothing else: `--where`, `--group`, `--agg` and `--order-by` keep naming the columns of the file, and `--sort` names the label after the rename (`--rename sum:bytes=total --sort -total`). In a query it is `select customer as name`: `as` is required, an alias wins over a file's column in `order by`, and `where` and `group by` do not see it. A target that is not a column of the answer is `rename.unknown-target` and lists the labels it could have been, a label two columns have is `rename.ambiguous-target`, and one column renamed twice is `rename.repeated-target`.

<!-- gen:t-rename -->
```console
$ table --where "bytes != ''" --group customer --agg count,sum:bytes --rename customer=name,sum:bytes=total --sort -total --format csv orders.csv
name,count,total
"Doe, Jane",2,2560
Acme,1,128
Zed,1,64
$ table --query "select customer as name, sum(bytes) as total from 'orders.csv' where bytes != '' group by customer order by total desc" --format csv
name,total
"Doe, Jane",2560
Acme,128
Zed,64
```
<!-- /gen:t-rename -->

### Join two files

`--join FILE --on PROBE=BUILD` joins the file you name (or standard input) with a second one. The operand is the **probe** side and is streamed; the `--join` file is the **build** side and is held in memory, only the columns the plan names, counted in `--max-state-bytes`. `--join-type` is `inner` (the default: each probe row, in the probe's order, once for every build row with its key, in the build's order, followed by that row's cells), `left` (the same, and a probe row with no match once, with every cell of the build row empty: there is no null), `semi` (each probe row that has a match, once, with its own cells) or `anti` (each probe row that has none, once). A key is compared as text, byte for byte (`007` is not `7`, and an empty cell matches an empty cell: there is no null), or as a number when the pair ends in a type, `--on id=user:int` (also `:dec(S)` and `:float`, and `:date`, `:timestamp` and `:datetime`, where two spellings of one instant are one key): then `007` is `7`, `-0` is `0`, `1.5` is `1.50`, and a cell that is not of the type, an empty one included, is refused. `--on a=x,b=y` is a key of two pairs (up to eight); `--on id` names a column both files have, and the answer shows it once. Two files that share a column name are refused as `join.column-collision`, and the refusal offers the invocation with a `--join-prefix`. A number read from a padded cell of a left join (`--where "tier:int > 1"`) is refused as any empty cell is, and the refusal says `padded`. `--group`, `--agg`, `--sort`, `--order-by`, `--top`, `--limit`, `--from` and `--rename` take the joined row as they take a file's, and the groups or the sorted rows share `--max-state-bytes` with the `--join` file, which is held first (a group that does not fit in what the build leaves is `limit.state-too-large` with `detail.holder` `groups` and `detail.build_bytes`). `--join-where EXPR` is a `--where` over the `--join` file's own columns, applied to its rows before they are held: the `ON` of a SQL join, so that a left join keeps its probe row, padded, where the same condition in `--where` drops it. And the leading run of text conditions in `--where` (no type, none after the first typed one) is applied before the join, to the probe row before its key is read, and for an inner join to the build row before it is held, so `--where "bytes != '' and bytes:int > 100"` guards a typed key as it guards a typed column; `--explain` says which conditions went where ([docs/joins.md](docs/joins.md), sections 16 to 18). The build holds only the columns the plan names (the answer's, and those `--where`, `--group`, `--agg` and `--order-by` read; the other cells of a held row are empty), and counts those bytes against `--max-state-bytes`. A `--join` file that does not fit is `limit.state-too-large`, and when the call can be run with the two files exchanged and give the same rows (an inner join, a probe file that is smaller on disk and fits as the build side, no `--join-prefix`, `--join-where` or column named by position, and an answer that is not a page of rows) the refusal's repair is that call: the rows come in the other file's order and the columns as they were, and `--explain` says in `join.build_state.swap` whether it would be offered (section 22). A `--join` file too large to hold whose key is in order, like the operand's, is joined with `--join-sorted`: a merge that reads each file once and holds the rows of one key of the `--join` file at a time, in the same bytes, and refuses the first row of either file out of order as `join.not-sorted` (section 23).

<!-- gen:t-join -->
```console
$ table --join customers.csv --on customer=name --join-prefix c_ --select id,customer,bytes,c_tier --format csv orders.csv
id,customer,bytes,c_tier
1,"Doe, Jane",512,gold
2,Acme,,silver
2,Acme,,reseller
3,"Doe, Jane",2048,gold
4,Acme,128,silver
4,Acme,128,reseller
5,Zed,64,bronze
$ table --join orders.csv --on id=id orders.csv
{"rule": "join.column-collision", "hint": "give the --join file's columns a prefix with --join-prefix, or select and name them by position", "repair": {"kind": "choose", "options": [{"argv": ["table", "--join", "orders.csv", "--on", "id=id", "orders.csv", "--join-prefix", "orders_"]}]}}
# exit status 2; the rule, hint, repair of the JSON line it prints
$ table --join tiers.csv --on customer --join-type left --select id,customer,tier --format csv orders.csv
id,customer,tier
1,"Doe, Jane",
2,Acme,silver
3,"Doe, Jane",
4,Acme,silver
5,Zed,bronze
$ table --join tiers.csv --on customer --join-type anti --format csv orders.csv
id,customer,status,bytes
1,"Doe, Jane",200,512
3,"Doe, Jane",200,2048
$ table --join tiers.csv --on customer --join-type left --where "tier:int > 1" orders.csv
{"rule": "value.not-integer", "hint": "keep out the rows with such a cell with --where, or do not ask for an integer of this column (a cell with a point is a decimal: declare the column :dec(N))", "detail": {"path": "orders.csv", "context": "where", "column": "tier", "row": 1, "line": 2, "value": "", "value_truncated": false, "padded": true}}
# exit status 8; the rule, hint, detail of the JSON line it prints
$ table --join tiers.csv --on customer --join-type left --join-where "tier != 'silver'" --select id,customer,tier --format csv orders.csv
id,customer,tier
1,"Doe, Jane",
2,Acme,
3,"Doe, Jane",
4,Acme,
5,Zed,bronze
$ table --join customers.csv --on customer=name --join-prefix c_ --where "bytes != ''" --group c_tier --agg count,sum:bytes --sort -sum:bytes --format csv orders.csv
c_tier,count,sum:bytes
gold,2,2560
reseller,1,128
silver,1,128
bronze,1,64
```
<!-- /gen:t-join -->

### Ask in a small SQL

`--query` takes one statement of a small subset of SQL (`select`, `from`, `where` with `and`, `group by`, `order by`, `limit` and `offset`) and means exactly the flags it is translated to: there is one plan, and the same question asked in flags gives the same bytes. `select a as b` gives a column of the answer another label (it is `--rename '#1=b'`). A join is written `from 'orders.csv' as o [inner|left|semi|anti] join 'tiers.csv' as t on o.customer = t.customer [and t.tier != 'bronze']`: `as` names both tables, every column is written `alias.column` (the only bare name is the `as` name of a select item, in `order by`), the `on` is key equalities (one column of each table, up to eight) and then conditions on the second table alone, which are the `ON` of the join (`--join-where`), and the second table's columns are named `t.tier` in the answer; it is exactly the flags of the join section above. What the subset leaves out (expressions, `like`, `null`, a right, full or cross join, a second join, subqueries) is refused with the feature named and what to write instead, and a mistake is refused at the byte where it is, with a corrected command when the correction is certain. [docs/query.md](docs/query.md) has the grammar.

<!-- gen:t-query -->
```console
$ table --query "select customer, count(*), sum(bytes) from 'orders.csv' where bytes != '' group by customer order by sum(bytes) desc limit 2" --format csv
customer,count,sum:bytes
"Doe, Jane",2,2560
Acme,1,128
$ table --query "select customer form 'orders.csv'"
{"rule": "query.syntax", "hint": "detail.expected says what was expected at detail.offset, and the grammar is in the help of --query", "repair": {"kind": "choose", "options": [{"argv": ["table", "--select", "customer", "orders.csv"]}]}, "detail": {"offset": 16, "expected": "the end of the query (one statement)", "query": "select customer form 'orders.csv'"}}
# exit status 2; the rule, hint, repair, detail of the JSON line it prints
$ table --query "select id from 'orders.csv' where status = 404 or status = 500 and bytes != ''"
{"rule": "query.mixed-and-or", "hint": "put parentheses round what goes first: (a = 1 or b = 2) and c = 3 is one question and a = 1 or (b = 2 and c = 3) another, and the tool does not choose between them, the repair offers both", "repair": {"kind": "choose", "options": [{"argv": ["table", "--select", "id", "--where", "status = 404 or (status = 500 and bytes != '')", "orders.csv"]}, {"argv": ["table", "--select", "id", "--where", "(status = 404 or status = 500) and bytes != ''", "orders.csv"]}]}, "detail": {"offset": 63, "query": "select id from 'orders.csv' where status = 404 or status = 500 and bytes != ''"}}
# exit status 2; the rule, hint, repair, detail of the JSON line it prints
$ table --query "select o.id, o.customer, t.tier from 'orders.csv' as o left join 'tiers.csv' as t on o.customer = t.customer and t.tier != 'bronze' where o.bytes != '' order by o.id" --format csv
id,customer,t.tier
1,"Doe, Jane",
3,"Doe, Jane",
4,Acme,silver
5,Zed,
$ table --query "select id, t.tier from 'orders.csv' as o join 'tiers.csv' as t on o.customer = t.customer"
{"rule": "query.syntax", "hint": "detail.expected says what was expected at detail.offset, and the grammar is in the help of --query", "repair": {"kind": "none", "reason": "what the query was meant to say is not known: detail.expected says what the language takes at detail.offset"}, "detail": {"offset": 7, "expected": "a column of a join is written alias.column", "query": "select id, t.tier from 'orders.csv' as o join 'tiers.csv' as t on o.customer = t.customer"}}
# exit status 2; the rule, hint, repair, detail of the JSON line it prints
```
<!-- /gen:t-query -->

### See the plan before it runs

`--explain` takes the flags (or the `--query`) of a call and prints, as one JSON line, what the call would do, without doing it: each column the plan names and where the header puts it, every condition, group, aggregate and order with the type it is read as, the page, the kind of work it is and the limits in force, how many threads it would use and why not more, the rules the data could still refuse it with, and notes. It opens the file and reads its first 64 KiB for the header, and nothing after the header: no row is framed, counted or judged, so what it costs does not grow with the file ([docs/query.md](docs/query.md) section 15 has the measured time). It does not read standard input at all, so the columns of a plan on a pipe are not known, and the notes say so. A plan the run would refuse before it read a row (a bad flag or query, a name the header lacks, a missing file, a header past `--max-line-bytes`) is refused with the run's own error and exit status. The document also has `sql`, the plan written as a `--query` statement that gives the same bytes as the flags (and `sql_flags`, the flags of the call that a query leaves out, such as `--top`), or `null` with a note `sql.NAME` for a plan the dialect cannot say (the shape, a join, a rename, a typed `--group`): [docs/query.md](docs/query.md) section 16.

<!-- gen:t-explain -->
```console
$ table --explain --threads 4 --where "bytes:int > 100" --group customer --agg count,sum:bytes --sort -sum:bytes --limit 2 orders.csv
{"ok":true,"command":"table","schema":"table.v2","data":{"explain":{"source":{"kind":"file","path":"orders.csv","reader":"file","block_bytes":65536,"format":"csv","delimiter":",","size":110,"header_read":true,"columns":4,"bytes_read":110},"plan":{"form":"groups","select":[],"where":[{"column":{"ref":"bytes","position":4,"name":"bytes"},"type":"int","op":">","values":["100"]}],"group":[{"column":{"ref":"customer","position":2,"name":"customer"},"type":"text"}],"aggregates":[{"function":"count","column":null,"type":null,"scale":null},{"function":"sum","column":{"ref":"bytes","position":4,"name":"bytes"},"type":"int","scale":null}],"order_by":[],"sort":"-sum:bytes","top":null,"limit":2,"from":0},"output":{"format":"json","columns":["customer","count","sum:bytes"]},"work":{"class":"grouped single pass","reads":"all rows","bounds":{"max_rows":10000000,"max_line_bytes":1048576,"max_bytes":1048576,"max_groups":100000,"max_state_bytes":67108864},"threads":{"requested":4,"effective":1,"reason":"the file after the header is under --parallel-min-bytes"}},"refusals":{"possible":["io.read-failed","parse.csv-ragged-row","parse.csv-bad-quote","parse.csv-unterminated-quote","limit.line-too-long","limit.record-too-large","value.not-integer","value.integer-overflow","limit.output-too-large","limit.too-many-groups","limit.state-too-large"]},"notes":[],"sql":"select customer, count(*), sum(bytes) from 'orders.csv' where bytes::int > 100 group by customer order by sum(bytes) desc limit 2","sql_flags":[]}},"meta":{"version":"0.3.0"}}
```
<!-- /gen:t-explain -->

### Page through the results

JSON comes in pages; `next` says where the next starts. Resuming re-reads the file from the start, so paging deep into a huge file gets slow.

<!-- gen:t-page -->
```console
$ table --select id,customer --limit 2 orders.csv
{"ok":true,"command":"table","schema":"table.v2","data":{"columns":["id","customer"],"rows":[["1","Doe, Jane"],["2","Acme"]],"row_count":2,"truncated":true,"next":{"from":2}},"meta":{"version":"0.3.0"}}
$ table --select id,customer --limit 2 --from 2 orders.csv
{"ok":true,"command":"table","schema":"table.v2","data":{"columns":["id","customer"],"rows":[["3","Doe, Jane"],["4","Acme"]],"row_count":2,"truncated":true,"next":{"from":4}},"meta":{"version":"0.3.0"}}
```
<!-- /gen:t-page -->

### Get CSV back

`--format csv` writes rows as they are read, whatever the file size. A non-zero exit means the output is only the start of the answer.

<!-- gen:t-csv -->
```console
$ table --where "status = 200" --format csv orders.csv
id,customer,status,bytes
1,"Doe, Jane",200,512
3,"Doe, Jane",200,2048
5,Zed,200,64
```
<!-- /gen:t-csv -->

### Use several cores

`--threads N` (1 to 64) gives the same bytes as one core, refusals included. Files under 1 MiB are read on one core whatever you ask, so this tiny example only shows the same answer.

<!-- gen:t-cores -->
```console
$ table --threads 4 --group status --agg count --format csv orders.csv
status,count
200,3
404,1
500,1
```
<!-- /gen:t-cores -->

### See what a bad request looks like

Every refusal has a fixed rule name, an exit status and, where one exists, a repair. A cell that is not a whole number, an empty one too, is refused with its row, line and column. For an empty cell the repair is the call with the guard `COLUMN != ''` in front of `--where` (the rows with such a cell are left out, which is what the hint says); for any other cell there is no repair, because what the cell was meant to be is not known.

<!-- gen:t-refuse -->
```console
$ table --where "bytes:int > 100" --select id orders.csv
{"rule": "value.not-integer", "hint": "keep out the rows with such a cell with --where, or do not ask for an integer of this column (a cell with a point is a decimal: declare the column :dec(N))", "detail": {"path": "orders.csv", "context": "where", "column": "bytes", "row": 2, "line": 3, "value": "", "value_truncated": false}}
# exit status 8; the rule, hint, detail of the JSON line it prints
```
<!-- /gen:t-refuse -->

## Built to be read by an agent

`table introspect` and `table skill --full` are generated from the same tables the code parses its flags with, so they cannot disagree with the program; the compact `table skill` is written by hand, and its size, its flags and rules and its commands are checked against the tool (docs/agent-cost.md section 4). See [docs/refusals.md](docs/refusals.md) for how an agent should act on each kind of refusal, and [the project page](https://alpibrusl.github.io/cancho-table/#agent) for excerpts of both.

## Compared with

| | table | DuckDB | csvtk | where table is worse |
|---|---|---|---|---|
| answer | one JSON document, schema `table.v2`; refusals with a rule and a repair | a SQL result | text | no SQL beyond the small `--query` |
| numbers | `:int`, `:dec(S)`, `:float` are explicit; a cell with more digits than the scale is refused | not compared here | not compared here | you must declare the types |
| speed, 1,000,000-row CSV, 1 core | 0.046 s to filter, 0.057 s to count by a key (below) | 0.170 s and 0.132 s | 0.293 s and 0.181 s | **group-by with many distinct keys: 1.77 and 1.86 times DuckDB's unsorted time** (Linux, 6 threads) |
| same answer on any number of cores | `--threads N` gives the one-core answer, refusals included | not claimed here | one core | |
| authority | no network, no clock, one file written only with `--out`, derived by the compiler | not measured here | not measured here | |

The speed row is the measurement of the next section, with its conditions: Apple-silicon Mac, best of five, every answer checked against a Python answer first, csvtk 0.38.0, DuckDB 1.5.6. Nothing else in the table is a claim about another tool.

## What it cannot do yet

* **Dates and timestamps are built as far as the four slices of [docs/datetime.md](docs/datetime.md)** (T0 to T3): `:date`, `:timestamp` and `:datetime` work in `--where`, `--group`, `--agg` (`min`, `max`, `distinct` and `count`) and `--order-by`, equal instants are equal whatever their offsets, and a cell that is not a real date, has 24:00, a leap second, seven fractional digits, a zone name, `-00:00` or no offset where one is needed is refused with its own rule and, when it can be written, the repair. A group key may be a period (`--group ts:timestamp@day`, `d:date@month`, `w:datetime@hour`; the units are `hour`, `day`, `month` and `year`, slice T2): the key is the first value of the period, a value of the same type, and the day of a `:timestamp` is the UTC day of its instant. `--query` reads them (`ts::timestamp`, `cast(d as date)`), a join takes them as a key (`--on seen=at:timestamp`: instants in two offsets match) and `--report dates` counts them and suggests the declaration (slice T3). Not yet: `@week`, a period in `--query` or in a join key, epoch integers, zone names, arithmetic; and never a `sum` or a `mean` of dates.
* **Numbers are mostly built.** `:int`, `:dec(S)` and `:float` work in `--where`, `--agg`, `--group` and `--order-by`. Columns of 15- to 17-digit numbers are read by an exact reader that allocates nothing on the paths a real column takes (Clinger, then Eisel-Lemire, then an exact fallback); it matched Python's `float()` on every cell of each differential run, the largest of 100,367,328 cells (the final code), and costs 29.6 ns a cell against 1,151 ns before (one Mac core, load average 6.7 to 13.5; [conditions](https://alpibrusl.github.io/cancho-table/benchmarks.html#float-reader)).
* **A sort uses more cores only for a whole sort written as CSV.** With `--order-by`, `--format csv` and no `--top`, `--limit` or `--from`, `--threads` above 1 sorts in parallel and gives the same bytes; pages, `--top` and JSON output run on one core. A threaded sort peaks at 11.8 to 14.8 times the size of a 39.55 MB file at 16 threads on the Mac, against 4.4 to 6.2 times for the sequential sort ([conditions](https://alpibrusl.github.io/cancho-table/benchmarks.html#psort)). There is no sort that spills to disk.
* **One join, in eight slices of it** (J1 to J3, J3b, J5, J7, J8 and J9 of [docs/joins.md](docs/joins.md)): `--join FILE --on KEYS` joins the operand (or standard input) with a second file, as an `inner`, `left`, `semi` or `anti` join, on up to eight pairs of columns, each compared as text or, with a type (`:int`, `:dec(S)`, `:float`, `:date`, `:timestamp`, `:datetime`), as a number or an instant, giving rows, sorted rows or groups (`--select`, `--where`, `--join-where`, `--group`, `--agg`, `--sort`, `--order-by`, `--top`, `--limit`, `--from`, `--rename`, `--format`). No right or full join, no `--report` over a join (write the join as csv and pipe it into a second call). Either file may be JSON lines (`--input-format jsonl --fields ...` for the operand or standard input, `--join-input-format jsonl --join-fields ...` for the `--join` file, each defaulting to the operand's) and a csv `--join` file may have a delimiter of its own (`--join-delimiter`); a JSON-lines row is held as the csv record of its cells, so it counts in `--max-state-bytes` as the csv row with the same cells would. A `--query` says the same join (`from 'a.csv' as a join 'b.csv' as b on a.k = b.k`, every column written `alias.column`), as one statement; the MCP server has the flags as properties (`join`, `on`, ...) and no query with a join, since a query that names its source has no `file` or `stdin` to go with it. The `--join` file is held in memory, only the columns the plan names, counted in `--max-state-bytes` together with the groups or the sorted rows (resident memory can be up to about three times that while it grows, and more for a build by threads: 1.8 to 4.2 times on the three shapes measured in [docs/joins.md](docs/joins.md) section 24.4, with no bound claimed), and nothing spills to disk; past the bound the refusal offers the call with the two files exchanged when that gives the same rows and the other file fits. With `--join-sorted`, which says that both files are in ascending order of the key (bytewise for text, by value for a typed key), the join is a merge of the two instead: each file is read once, in step, only the rows of one key of the `--join` file are held at a time (so a `--join` file much larger than `--max-state-bytes` runs when no key it shares with the operand repeats enough rows to pass it), the answer is the answer of the same call without the flag, and the first row of either file whose key is below the one before it is `join.not-sorted`; it takes no `--query`. With `--threads` N (at least 2) and a csv `--join` file read with the answer's delimiter and holding at least `--parallel-min-bytes` of data, the `--join` file is read by threads in ranges, cut into N partitions by the hash of the key, built by N threads and put together into the one table the probe looks up in (J8, [docs/joins.md](docs/joins.md) section 24): the answer is the same bytes as with one thread, refusals included, and whatever the threads cannot take simply (a quoted line break, a ragged row, a cell that is refused, the bound) makes the build be read again as one thread reads it. The probe is read on one core whatever `--threads` says, and no speed of the partitioned build is claimed.
* **One input** at a time otherwise: a file named on the command line, or standard input (`-`, or no file), read in one pass on one core, in blocks, at about the speed of a named file on one core. A producer that writes slowly is waited for until the first 512 bytes arrive; a closed descriptor 0 reads as empty; a descriptor that fails is refused with an io.* rule (docs/readers.md 11.1, 11.7). ([docs/readers.md](docs/readers.md), section "R1 as built").
* **Parquet files are read** with `--input-format parquet`: flat columns with Snappy, gzip or no compression, which is what PyArrow, pandas and DuckDB write by default. The columns are the file's and so are their types: a column named with no type is read as the file says it is (an integer as `:int`, a decimal as `:dec(S)`, a date as `:date`), only the columns the plan names are read, and a null is refused unless `--absent empty` is given. Not from standard input, in a join or with `--compute`; no lists, no zstd ([docs/parquet.md](docs/parquet.md)).
* **JSON lines are read.** `--input-format jsonl` (or `ndjson`) reads one JSON object per line, from a file or from standard input, with the columns declared by `--fields` (paths such as `user.name` or `items.0.sku`; `--discover` reports what the first lines hold). A number is the cell its exact text is, never through a double. A line that is not strict JSON, not an object, a declared path with no value, an object or an array in a cell, and a key twice are tagged refusals ([docs/readers.md](docs/readers.md) section 12). `--format jsonl` writes the answer back as JSON lines (one object per row, keys the output columns, every value a string but the aggregates and the group keys that have a type (`--group NAME:int`, `NAME:dec(S)`, `NAME:float`), which are numbers; [docs/readers.md](docs/readers.md) section 13). No JSON array or pretty-printed document (use `jq -c '.[]'`). CSV and TSV (comma, tab or semicolon) as before.
* **`--query` is a small subset of SQL**, not SQL: `or`, `not` and parentheses are there (a level is all `and` or all `or`: `a = 1 or b = 2 and c = 3` is refused as `query.mixed-and-or`, with both readings as the repair; `not a = 1`, `not (...)`, `a not in (1, 2)`, `a not contains 'x'`), and `as` names a column of the answer, but no expressions or functions, no `like`, no `null`, no subqueries, one join and no more (`inner`, `left`, `semi` or `anti`, every column written `alias.column`), and a grouping sorts by one column. Each is refused as `query.unsupported`, with the feature named ([docs/query.md](docs/query.md)).
* **No guessing.** Every column of a CSV or JSON-lines file is text unless you declare `:int`, `:dec(S)`, `:float`, `:date`, `:timestamp` or `:datetime`, and a Parquet column is what its file says it is; `--report types` suggests a declaration and applies none. A computed column is its own stage, `--compute 'total=price:dec(2)*qty:int'` (`+ - *`, parentheses, `a / b @ 2` rounded half to even, and the functions `abs`, `sign`, `greatest`, `least`, `round`, `floor`, `ceil`, `trunc` (`round(x, 2)`, the scale a literal from 0 to 18, ties to even) and `coalesce(price:dec(2), 0)` for an empty cell, `if(qty:int != 0, total:int/qty:int@2, 0)` for a condition (one comparison, or up to four joined by `and` only or `or` only, of numbers or of texts: `if(status = "paid", amount:int, 0)`, bytewise; only the arm taken is evaluated, so a guard works; the arms are numbers or texts, `if(qty:int > 0, "in stock", "sold out")`: a column with no type, a string literal or another `if`, not a call), on dates (`:date` columns or literals in double quotes) `year`, `month`, `day`, `weekday` (Monday is 1) and `days_between(a:date, b:date)`, `add_days(d:date, 30)` for the date that many days later (a text, `YYYY-MM-DD`; a date outside the years 0001 to 9999 is `compute.date-out-of-range`), and on texts (bytes, ASCII case, a column with no type or a string literal in double quotes) `lower`, `upper`, `trim`, `ltrim`, `rtrim`, `substr(s, 1, 3)`, `concat`, `replace(s, "a", "b")` and `len`, exact and printed in full, from a file or standard input (CSV or JSON lines): write CSV and pipe it to a second call for a filter or a sum); a renamed one is `--rename customer=name`, a label and nothing else: the filter, the grouping and the sort by header still name the header's columns; `or`, `not` and parentheses are there in a filter (a mix of `and` and `or` at one level is refused with both readings, never guessed; a typed cell is read only when its condition is reached, so `c = '' or c:int > 5` keeps the empty cells and `c:int > 5 or c = ''` refuses the first one).

The rest of joins is on the [backlog](docs/backlog.md), in rough order. Nothing there is promised.

## How fast

Supporting evidence, not the point: the predictability costs little speed. A *core* is one of the independent workers inside a processor. By default `table` uses one; `--threads 16` uses sixteen. [DuckDB](https://duckdb.org) is a full database engine and a popular, fast way to query a CSV, so it is a fair yardstick. On these four questions one core of `table` is about as fast as, or faster than, DuckDB on all sixteen. With many distinct keys in a group-by the answer depends on which DuckDB time you compare with: see "Where it is slower" below.

Time to answer on the same 1,000,000-row, 32 MB CSV, in seconds (lower is better):

| question | table, 1 core | table, 16 cores | csvtk | DuckDB, 1 core | DuckDB, 16 cores |
|---|---:|---:|---:|---:|---:|
| filter rows | 0.046 | **0.0087** | 0.293 | 0.170 | 0.075 |
| count by a key | 0.057 | **0.0099** | 0.181 | 0.132 | 0.065 |
| sum by a key | 0.062 | **0.011** | 0.395 | 0.141 | 0.067 |
| pick 2 columns | 0.050 | **0.011** | 0.188 | 0.190 | 0.078 |

Apple-silicon Mac, 16 cores. Best of five runs, output thrown away, every answer checked against a Python answer first. csvtk 0.38.0 on one core (its filter is `filter` piped to `grep`); DuckDB 1.5.6; DuckDB's 16-core times for filter and pick-2-columns are from an earlier run on the same machine. Miller is not installed on the Mac; on a different machine (Linux, 6 shared cores) it took 0.300 s to filter, 0.438 s to count and 0.649 s to sum, against `table`'s 0.074, 0.128 and 0.140 s there.

**Where it is slower, and what it costs.** Four changes were merged after the table above was measured; each number below has its conditions in the [benchmarks](https://alpibrusl.github.io/cancho-table/benchmarks.html#changes).

* **Group-by with many distinct keys.** Against DuckDB's *unsorted* time on Linux at 6 threads (three physical cores, load average 1.1 to 1.4, minimum of 5, 1,000,000 rows) `table` takes 1.77 and 1.86 times as long for a count and a sum over 1,000,000 keys and 1.46 times for `distinct` over unique values; at 100,000 keys, 1.10 and 1.07 times. Against DuckDB's *ordered* time (its groups sorted by the key, which is what `table` returns) it is level on the million-key count and sum (1.00 and 1.01 times). On the Mac at 16 threads it is ahead of DuckDB's unsorted time on all five cases (0.35 to 0.52 of its time). Before this change it was 3.4 times slower than DuckDB on one Mac core on the million-key count and 9.4 times slower than DuckDB on 16 ([table](https://alpibrusl.github.io/cancho-table/benchmarks.html#groups)).
* **Sorting.** A whole sort written as CSV with `--threads 16` takes 0.064 s on a text key and 0.053 s on a whole number (1,000,000 rows of 40 bytes, Mac, load average 6.6 to 8.4, minimum of 5), against DuckDB's default at 0.139 s and 0.120 s. On Linux at 6 threads it is level with DuckDB on one key (0.287 s against 0.293 s) and behind it on two keys (0.459 s against 0.385 s). At 10,000,000 rows (an earlier Mac run) DuckDB's default, 0.61 s, was ahead of the integrated sort, 0.81 s. Pages, `--top` and JSON output still sort on one core ([table](https://alpibrusl.github.io/cancho-table/benchmarks.html#psort)).
* **Quoted fields with newlines.** On a 114 MB file of 1 to 10 KB fields with newlines inside, `--threads` now helps: 0.183 s on one thread and 0.051, 0.032 and 0.024 s on 4, 8 and 16 (Mac, load average 3.8 to 6.1, minimum of 5); 0.174 s, 0.069 s and 0.060 s on 1, 3 and 6 threads on Linux. A file whose quoted lines are themselves valid records of the same width gets no speed-up. The 1 GB group-by gains little: 0.88 of the old time at 4 threads and 0.84 at 16 on the Mac, and no gain is established on Linux ([table](https://alpibrusl.github.io/cancho-table/benchmarks.html#speculation)).
* **Memory.** A refused threaded grouping peaks higher in resident memory than before: 325 to 471 MB at one byte short of the limit and 181 to 360 MB with `--max-state-bytes` at 2,000,000 (million-key count, Mac, 16 threads). `--max-state-bytes` counts accounted bytes, not resident memory, and no multiple of it is claimed as a bound on resident memory.
* **Instructions.** Cells that do not group retire 0.8 to 0.9 percent more instructions at 4 threads on the Mac (+14 million of 1,629 million); the two-decimal float filter retires 0.3 percent more on Linux.

All the tables, the harder cases and how to rerun them: [docs/benchmarks.html](https://alpibrusl.github.io/cancho-table/benchmarks.html).

## Learn more

| | |
|---|---|
| [project page](https://alpibrusl.github.io/cancho-table/) | the flow, the agent view and the examples, in pages |
| [docs/refusals.md](docs/refusals.md) | the refusal and repair protocol: `{code, rule, message, hint, repair, detail}`, what each repair kind means, every rule |
| [docs/architecture.md](docs/architecture.md) | the pieces, and the capability model: what the authority row says and why each label is there |
| [docs/select.md](docs/select.md), [docs/filter.md](docs/filter.md) | how `--select`, `--where`, `--group` and `--agg` behave |
| [docs/parallel.md](docs/parallel.md) | `--threads`: how it gives the one-core answer |
| [benchmarks](https://alpibrusl.github.io/cancho-table/benchmarks.html) | the latest timings, with conditions, and how to rerun them |
| [docs/matrix-benchmark.md](docs/matrix-benchmark.md) | a design and a harness for a matrix benchmark (tasks x contenders, eight kinds of cell); no matrix has been published and no time of it has been run |
| [docs/backlog.md](docs/backlog.md) | what is not done yet |
| [docs/reference.md](docs/reference.md) | the long description of every flag and of the layout |
| [docs/history.md](docs/history.md), [docs/adversarial.md](docs/adversarial.md) | for contributors: what was measured and changed, and the harder cases |

## Contributing

Every change goes through what CI runs: `cancho fmt --check tools generated`, `cancho build`, `scripts/schemas.py --check`, `scripts/manifest.py --check` (also `--against` the contract sources), `scripts/mcp.py --check`, `--check` of every mutation script (that each mutant still applies), the conformance tests, `scripts/site.py --check`, and a small run of `scripts/bench.py`. Design before code, in `docs/`; the gates are fixed before the build; new code gets mutants (`scripts/*_mutants.py`, not run in CI); claims are measured, with the conditions next to the number, and a false claim is corrected in place. After a change to the program, `python3 scripts/site.py` rewrites the generated parts of this file and of the pages.

## Licence

[EUPL-1.2](LICENSE).
