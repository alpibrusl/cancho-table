# Backlog and ideas

What `table` does not do yet, in rough order of how soon it would be taken, and the reasoning that should survive
between sessions. Nothing here is promised; each item says what would have to be true to build it. Measured claims
are marked with where they were measured; everything else is a judgement.

## Where we stand against DuckDB (measured once, on one machine)

DuckDB 1.5.6 (Homebrew), Apple-silicon Mac with 16 cores at load about 2, the 1,000,000-row 31.7 MB generated file
(`scripts/bench.py`'s generator), minimum of 5 interleaved runs, CSV output to `/dev/null`, `read_csv` with type
detection. Start-up of `duckdb -c "select 1"` is 0.013 s, so it does not explain the gaps.

| question | `table` (1 thread) | `duckdb` 1 thread | `duckdb` default (16 threads) |
|---|---:|---:|---:|
| filter `status=404 and bytes>50000` | **0.048 s** | 0.166 s | 0.070 s |
| group-count by status | 0.105 s | 0.122 s | **0.059 s** |
| group sum of bytes by status | 0.115 s | 0.131 s | **0.061 s** |
| `cut` status,bytes as CSV | **0.054 s** | 0.178 s | 0.074 s |

* That first table compared only the group-count answers. The later one below checks every contender's answer
  against one computed in Python before timing.
* DuckDB infers column types and `table` does not (it reports a suggested declaration with `--report types` and
  never coerces silently), so it does more work. One file shape, one machine, no Linux run (a soak was running
  there).
* So per core `table` is level with or ahead of DuckDB on these CSV questions, and DuckDB's threads win the
  groupings by about 1.8x. Neither says anything about the rest of what DuckDB is.
* cancho's own scan primitives were measured level with DuckDB's single thread on 50 million `int64`
  (cancho `docs/parallelism.md` §3.3).

**What DuckDB has that `table` is far from:** SQL with a planner (`table --query` is a subset, `docs/query.md`),
window functions, spill-to-disk for large sorts and aggregations, vectorised execution, nested types, Parquet with lists,
silent CSV type inference, a storage format with transactions, extensions.

**Corrected (2026-10-22).** This paragraph used to list joins, date and timestamp types and a JSON reader as things
`table` lacks. `table` now has: hash joins (`inner`, `left`, `semi`, `anti`; typed and composite keys; a bounded
build; the swap repair; a partitioned build with `--threads`) and a merge join over sorted files (`--join-sorted`),
`docs/joins.md`; `:date`, `:timestamp` and `:datetime` columns, period buckets and join keys, `docs/datetime.md`;
`:dec(S)` decimals; and JSON lines in and out. What it does not have, of those: a join over more than two files in
one plan, a threaded probe (J6), and `--report` over a join. No quiet-machine and no Linux comparison with
DuckDB on joins has been run. `docs/joins.md` sections 12, 16.5, 17.4 and 18.4 hold join timings against DuckDB and
csvtk from the Mac under load (section 16.5: load 8.5 to 9.4), which are not publishable. NOT RUN: the quiet-machine
suite (`docs/named-benchmarks.md` section 19 builds it, and its DuckDB side is parked until a quiet machine).

**Why that is not the target.** `table` is bounded, deterministic and refuses instead of guessing; every limit has a
rule and a repair. An engine that is those things and still SQL-complete is a different, much larger project. The use
of DuckDB here is as a yardstick for the per-core speed of the questions `table` does answer, and as a source of
ideas (below).

**With `--threads` (`docs/parallel.md`, one machine: the same Mac, minimum of 5 interleaved, every answer checked
first), seconds:**

| question | `table` 1 / 4 / 16 threads | `duckdb` 1 / 4 / default |
|---|---|---|
| filter | 0.051 / 0.020 / **0.012** | 0.176 / 0.074 / 0.075 |
| `cut` | 0.058 / 0.021 / **0.011** | 0.187 / 0.079 / 0.078 |
| group-count | 0.110 / 0.033 / **0.015** | 0.129 / 0.062 / 0.062 |
| group sum | 0.121 / 0.037 / **0.018** | 0.135 / 0.064 / 0.063 |

So with threads `table` is ahead of DuckDB's default on all four, **on this file and these questions only**
(low-cardinality group key, 5 columns, 31 MB). DuckDB stops improving at 4 threads here; it does type inference,
planning and everything in the list below, and `table` does none of it. The adversarial round
(`docs/adversarial.md`) is where this claim is tested against shapes that are not kind to `table`.

**After the cell-cost round** (`docs/history.md`; the same Mac, `scripts/bench_parallel.py`, the same file and questions,
minimum of 5 interleaved, answers checked first), seconds:

| question | `table` 1 / 4 / 16 threads | `duckdb` 1 / default |
|---|---|---|
| filter | 0.046 / 0.017 / **0.0087** | 0.170 / (not taken) |
| `cut` | 0.050 / 0.020 / **0.011** | 0.190 / (not taken) |
| group-count | 0.057 / 0.019 / **0.0099** | 0.132 / 0.065 |
| group sum | 0.062 / 0.021 / **0.011** | 0.141 / 0.067 |

Group-count and group-sum were level with DuckDB per core (0.105 against 0.122, 0.115 against 0.131); they are now
2.3 times faster at one thread. On the shapes that are not kind to `table` the picture is in `docs/adversarial.md`:
the groupings with many keys are still 3x behind DuckDB at one thread.

## From the adversarial round (`docs/adversarial.md`), with the cause of each

Each is a measured loss or a missing thing; the cause is from a profile where one was possible (`sample`, Mac) and
otherwise said to be inferred.

* ~~**A row sort (text and integer).**~~ (done: `--order-by`, `docs/sort.md`. 1M rows by a text key 0.47 s on the Mac against csvtk's
  0.81, DuckDB's 0.48 at one thread and 0.13 at its default; by an integer 0.44 against 1.8, 0.41 and 0.12; the first 1000
  in 0.064 s and 2 MB.)
* **A third case in the read's loop costs the other two 15 percent** (found while building the row sort; `docs/sort.md`): a
  branch that is never taken, at the place where a counted row is written or grouped, made `--select` and `--where` that much
  slower, and the same branch elsewhere did nothing. Until it is understood (a look at the code the compiler writes for the
  loop would settle whether it is the specialisation of the loop on the mode), a new thing to do with a row goes in a
  callee behind a case the loop already has, as the sort does. The cost of the by-value call for the groups is the other
  half of the same fact: the in-place paths (`group_plain`, `group_fast`) exist because moving the 40-word `Groups` per row
  cost a quarter of a group-count.
* **The row sort is sequential.** (Since #33 a whole sort written as CSV, `--order-by` with `--format csv` and no `--top`, `--limit` or
  `--from`, is sorted by `--threads` in parallel with the same bytes, `psort.cho`, `docs/gap-sort.md`; pages, `--top` and JSON output are still the
  sequential sort. The figures in this item are from before #33.) `--threads` with the other forms runs the sequential read and gives the same bytes. DuckDB's
  default is 3.4x to 3.9x ahead of it on 1M rows (the shell's `sort` on Linux uses its cores too). The design that fits:
  each range keeps its rows sorted (the bounded top-N already does that for a page), the parent merges the runs in file
  order (equal keys: the earlier range first, which is the stable order), the way the groups are merged now. It needs a
  serialised form of a held row, which the groups' blob has the pieces of. Worth it only with the hash-partitioned merge
  of the groupings, which needs the same plumbing.
* **A sort by two keys whose first has few values is twice a sort by one** (`--order-by s,v:int`: 0.87 s, against 0.44):
  most comparisons tie on the first key's prefix words and take the full comparison, through `vec.get` and `key_bytes`.
  A prefix of the *pair* (the second key's integer, when the first has settled to ties) would make them integer compares.
* **Writing the rows out in sorted order reads the file's records at random**: the same file already in order sorts in 0.20 s,
  the random one in 0.44 to 0.50. An external-memory layout (the keys and a pointer, the records read again in order) is
  no better; storing the records in sorted blocks is what a column store does. Not tried.
* **No external sort**: past `--max-sort-rows` or `--max-state-bytes` the answer is the refusal (`limit.too-many-sort-rows`,
  `limit.state-too-large`), by design (`docs/sort.md`). A merge of sorted spill files would lift it; it is not worth
  building before someone has a file that does not fit.
* **The end-phase sort of a million groups: `compare_keys` is still two thirds of B3's profile** after the prefix
  sort of round 4, because keys share their first bytes. Next steps in order of cost: an MSD radix or a longer prefix
  (skip the shared leading bytes of the whole key set, which is one pass); store the key hash-map in insertion order
  and sort only the output when `--sort`/the key order is wanted (it is always wanted today, as bytewise order is the
  documented output order, so this is a change of contract, not an optimisation).
* **High cardinality does not parallelise** (before #35, which partitions the group-by by key range; the figures in this item are from before it and are superseded by the benchmarks page, "A range-partitioned group-by"): B3/B4/I1 at `--threads 8` are 0 to 14 percent slower than at 1 and use
  8 times the state (327 MB against 183). Cause (read from the code and the 8-thread RSS; not profiled): each thread
  builds its own map of up to a million keys and the parent merges them one by one. Options: a hash-partitioned
  merge (threads own key ranges); or a pre-sample that declines threads when the first wave's groups are more than
  a fraction of its rows. Until then `--threads` should not be used for a high-cardinality grouping.
* ~~**`csv_value` does four `memchr`s per cell**~~ (done, `docs/history.md` "Cell cost": the per-row and per-cell work
  was profiled and cut in rounds: group-count 110 to 52 ns a row, select 56 to 46, filter 50 to 43; the 1 GB
  group-count on the Mac is now 1.23x *faster* than DuckDB's default at 8 threads, where it was 1.59x slower.)
* **The field search is the largest item left, 40 to 48% of every scan** (`reader.fields`, after the cell-cost round):
  a byte loop at about 0.5 ns a byte that LLVM does not vectorise, three integers stored per cell. Ideas, none tried:
  stop at the last column the plan needs and count the delimiters of the rest with `count_byte` when the rest has
  no quote (one `memchr` for the quote decides); skip storing the cells nobody reads; a SWAR word-at-a-time delimiter
  test needs a way to load eight bytes as an int, which the language has no way to say yet. Unrolling by hand was
  tried and was slower (round 11).
* **A new group costs what it cost**: the groups are moved by value to be added (the map grows by value), and the key is
  hashed twice (`find`, then `put`). A 1M-key grouping is 3x DuckDB at one thread and the cell-cost round did not touch
  it (B3 1.0x of `main`). A `std.map` with an `insert` that reports whether the key was new, working through `&!`, would
  take both; that is cancho's, not this tool's.
* **Long fields (1-10 KB) do not scale with threads, and the cause is now known (E1/E2)** (before #34, which looks ahead to guess whether a range starts inside a quoted field; the figures in this item are from before it, and the benchmarks page, "Newlines inside quoted fields scale with cores", has the newer ones). With no newline inside the
  quoted fields the same file scales 2x at eight threads (0.017 to 0.0086 s); with newlines every 17 bytes it does not
  (0.172 to 0.170 s), because the speculation "this range starts outside quotes" is wrong about as often as a boundary
  is inside a quoted field, and a wrong guess is a re-read by the parent; and each embedded newline is a line the
  reader handles (six million of them in that file). To do: let a worker that finds its guess wrong say where the first
  record start after an *even* count of quotes is, which needs the range's whole quote parity (a pass of `count_byte`).
  Real files with 1-10 KB fields and few newlines already scale. The single-thread time ties csvtk and Miller.
* **100k-key grouping is 1.09-1.11x DuckDB's default at 8 threads (B1/B2), and wins at one thread (1.37-1.39x faster)**
  after the in-place add and the cache of hot groups (it was 1.07-1.17x slower).
* ~~**`select_mutants.py` and `filter_mutants.py` are stale**~~ (done, `docs/history.md` "The mutation scripts"): 24 sites
  re-pointed, a mutant that cannot apply now fails the script, and CI checks that every mutant still applies.
* **Peak memory of a threaded grouping has no stated total bound.** `--max-state-bytes` counts accounted bytes of each state, not
  resident memory, and no multiple of it is claimed as a bound on resident memory (a `(2T + 3) x` statement was withdrawn in #38 and not
  replaced); the measured peaks are on the benchmarks page, under "What changed: four merged pull requests" (a range-partitioned group-by, #35: "What it costs: memory when a grouping is refused").

## Ideas, roughly in order

1. ~~**Parallel scan**~~ (done: `--threads N`, byte-identical to the sequential engine, `docs/parallel.md`).
2. ~~**JSON lines** as a second reader behind a record-reader interface~~ **Built** (stage R2 of `docs/readers.md`, section 12): `--input-format jsonl` with the columns declared by `--fields` (dotted paths), from a file (by ranges, `--threads`) or standard input, on `std.json.parse_with` (cancho #363) with one tape per reader; a non-scalar in a cell, a missing key, a key twice and a line that is not strict JSON are tagged refusals; `--discover` reports what the first lines hold; a JSON array or a pretty-printed document is refused with a pointer to `jq -c`. `--format jsonl` (R3, the output) is built too (section 13); a typed group key is a JSON number there, as a typed aggregate is (N32, 2026-10-14, which supersedes N18; the cells of a selection stay strings). Still ahead from that design: `--format md` (not before someone asks), and the flat-object scanner (R2b, section 12.9: the reader is parse-bound).
3. ~~**`--query`**~~, the string front end to the same plan (done, stage Q1 of `docs/query.md`: a small subset of SQL translated to the
   flags, the typed-flags form equal to it byte for byte on the corpus and on random plans; `--rows` with it), and **`--explain`** (done, stage Q2: the plan said and not run,
   one JSON line, `docs/query.md` section 15). Still ahead from that design: the text form of
   `--explain` and a `plan.flags` that is the flags' argv (section 15.1), and the `grammar` object of `introspect`.
4. ~~**`mean`**~~ (done: `mean:COL[@N]`, exact, rounded half to even, `docs/numbers.md` 3.6) and **`describe`**: per-column
   count/empty/distinct/min/max. Not built; `--report types` (item 7) counts what the cells are and nothing else.
5. ~~**Decimals and floats**~~ (done, `docs/numbers.md` stages N0p to N6: `:dec(S)` and `:float` in `--where`, `--agg`, `--group` and `--order-by`; exact `sum` and `mean` of both; `agg.float-overflow`; the exact float reader, #32).
6. ~~**A second sort key**~~ (done: `--order-by a,-b:int`, `docs/sort.md`), and **`or` in `--where`** (built: slices A0, A1 and A2, `or`, `not` and parentheses in `--where` and `--query`, `and` beside `or` at one level refused with both readings, `not COND` refused in the flag form with its opposite as the repair; designed, its recommendations accepted by the maintainer, see [`docs/or-and-columns.md`](or-and-columns.md), with parentheses and `not`, a branch-program plan that leaves the AND-only path as it is, and the gates fixed before the code). The same document designs **renamed output columns** (built: slice B1, `--rename TARGET=NEW` and `select a as b`, the labels of the csv header, the JSON `columns` and the JSON-lines keys, and nothing else) and argues that **computed columns** do not belong in `table` (not proposed, with the conditions to reopen).
7. ~~**Type inference** as a *report*~~ never as a silent coercion (done: `--report types`, `docs/numbers.md` 5.2 and N6).
8. ~~**stdin** as an input.~~ **Built** (stage R1 of `docs/readers.md`, section 11): `table -` and `table` with no file, one pass on one core, read with `read_bytes` (cancho #363, merged), a pipe within a few percent of the file's time on one core.
9. **Joins**, a hash join with the build side bounded by `--max-state-bytes` and a refusal past it. This is the first
   feature where DuckDB's shape is the model; it needs its own design, the memory bound is the whole difficulty.
   **Designed; eight slices are built, and what remains is J6 (the threaded probe) (status table: docs/joins.md section 19, as of J3b; J5 is section 21, J7 section 22, J9 section 23, J8 section 24) (J1: text keys, inner, rows out, one core; J2: left, semi and anti, typed keys, composite keys, the shared-name key, padding; J3: `--join-where`, the split of `--where`, groups, sorts and pages over the joined row with one `--max-state-bytes`, the guard of an empty typed key; J3b: the join in `--query`, `from 'a.csv' as a join 'b.csv' as b on a.k = b.k`; J5: JSON lines on either side, `--join-input-format jsonl --join-fields PATHS` for the `--join` file and `--input-format jsonl --fields PATHS` for FILE, and `--join-delimiter` for a csv `--join` file with a delimiter of its own; J7: the build holds only the columns the plan names, and `limit.state-too-large` of the build offers the call with the two files exchanged when that gives the same rows and the other file fits; J9: `--join-sorted`, the merge join over two files declared sorted by the key, which holds one key of the `--join` file at a time and refuses the first key out of order, `join.not-sorted`; J8: with `--threads` at least 2 a csv `--join` file of at least `--parallel-min-bytes` of data is built by threads in partitions and put together into the one table, with the same bytes): [docs/joins.md](joins.md)** (the surface, the key equality, the accounted bytes of the build side against
   `--max-state-bytes`, the defined output order, the threads question, the gates and the slices J0 to J9, a measured baseline against
   DuckDB and csvtk on the Mac; its open questions are in section 13).
10. ~~**Parquet, a read-only subset**~~ **Built** (`docs/parquet.md`): plain, dictionary and run-length encodings, Snappy, gzip, Zstandard and none, each other one a tagged refusal. The decoder is a package of its own
    (cancho-parquet) and the engine is the row engine: the gain is that only the plan's columns are decoded. Not built: lists and `--compute` over it; a join reads it as the csv text of the columns its plan names (`docs/joins.md` section 25), and a grouped join by the key's dictionary index where it can (section 26).
11. **Cheap paging**: `--from N` re-reads the file from the start, so paging a huge file is quadratic. An index file
    or a seekable cursor would fix it and is out of scope until someone pages a large file.
12. **Externally comparable named benchmarks** (the H2O/DuckDB-Labs `db-benchmark` groupby and join, the 1 Billion Row Challenge, ClickBench, taxi-style queries,
    simdjson's files as a correctness corpus; TPC-H and TPC-DS out of scope). **Designed and adopted by the maintainer; NB1 (the groupby generator, reference and gates), NB2 (the timing driver with the answer gate, one 1e6 smoke step on a shared VM) and NB3 (the join suite) are built, nothing is published and no speed is claimed [corrected in NB2: this said "nothing is built or measured"; corrected 2026-10-22: NB3 was not listed]. A matrix view of the same harness (tasks x contenders, eight kinds of cell, a falsification table for the "analytics over files" thesis) is designed and its harness built, not run on a quiet machine, nothing published: [`docs/matrix-benchmark.md`](matrix-benchmark.md).**
    [`docs/named-benchmarks.md`](named-benchmarks.md) has the sources, the question-by-question mapping to `table` commands, the questions `table` cannot express and what blocks each
    (for example the median and standard deviation, a difference of two aggregates, per-group top-k, the six-key grouping above the 1,000,000 group ceiling, text `min`/`max`, a year or a
    length of a column, `not contains`), the method and gates, the scale ladder and the stages NB1 to NB8.
13a. **A condition between two columns** (`bid:int > (t_bid:int)`): **C0 built** ([`docs/column-comparison.md`](column-comparison.md)): the flag form for rows and groups, refused in `--join-where`; `--query` (C1) and JSON lines (C2) are not. The recorded use (the daily report of cancho-consulting) works without it by reading the joined rows; the document says what justifies keeping it.
13. **Dates and timestamps** (`:date`, `:timestamp`, `:datetime`; today an ISO 8601 column is text, compared and sorted by bytes, so an offset, a mixed shape or `2026-02-30` gives a wrong or unrefused answer, and, before T2, there was no way to group by day or month). **Accepted; T0, T1, T2 and T3 are built** (`:date`, `:timestamp` and `:datetime` in `--where`, `--group`, `--agg` for `min`, `max`, `distinct` and `count`, and `--order-by`, the seven refusals and the gates; the period of a group key, `--group ts:timestamp@day`, units `hour`, `day`, `month`, `year`; [`docs/datetime.md`](datetime.md), sections 18 and 19 say what was built and each narrow reading). `--query` (`cast(x as date)`), joins on the types and `--report dates` are T3 (section 20). **Not built:** `@week` (open question 6: deferred, refused with a tag), a period in `--query` or in a join key, and date columns in `--report types` (the report is `--report dates`).
14. **Cleaning transforms** (`--trim`, `--lower COL`, `--dedupe`, `--clip COL=lo:hi`, `--sentinel COL=9999999`, date parts such as `year(signup)`; slice 4 of #101, issue #111). **Decided 2026-11-09 by the maintainer: option 2.** `table` stays a query tool. What belongs in it is the **read-time rules**, the ones that say how a file is read and change no value after it is read: `--na` (markers that read as an empty cell), `--skip-lines`/`--skip-prefix`, `--decimal` and `--thousands` for the typed readers (issue #109), and a reader option for trimming spaces if one is wanted there. The rest (`--lower`, `--clip`, `--dedupe`, `--sentinel` as a value rewrite, date parts) is **not built in `table`**: it is a separate tool in the package, sharing the reader and the refusal rules, with `table --out` (issue #108, `docs/out.md`) as the glue between them. The reason is the one in `docs/query.md` section 0: `--query` has no expressions or functions, and `--explain` and the equivalence gates assume one plan from flags or query; a transform changes the data the plan is about, which is a different kind of tool. The evidence for the gap (in the #101 evaluation every cancho-arm run wrote a Python cleaning script first, n=3 per arm, one task) shows where agents leave the tool and not that all of the list belongs in `table`.
    **Amended 2026-11-15 by the maintainer:** a *derived column* is in `table`, an *in-place rewrite* is out. Functions that make a new column from old ones belong in the `--compute` stage, under the invariants of [`docs/functions.md`](functions.md) (typed, bounded, deterministic, the existing paths unchanged); `--lower COL`, `--clip`, `--sentinel` as a rewrite and `--dedupe` stay out of `table`. The three reasons above are answered in that document's section 0; the paragraph above is kept as the record.

## Friction in the contract package (cancho-tools), from building this

Found while building. **Closed and adopted:** `extra_rules` (cancho-tools#28); `fail.choose_*` and `fail.detail_*`
(#29: the hand-built `choose` repair of `plan.cho` and the key/value ladders of every error are one call each,
48 lines fewer, the conformance suite unchanged); #42 and #43 with the move of the pin to `af73b1b` (a hint on `args.bad-value`, `args.missing-value`, `path.empty` and `path.too-long`, the four it gave a sentence to; the flag lookups linear in the table; `docs/architecture.md`, "The pin"); `table`'s own `path.empty` and `path.too-long` (`qpath.cho`) with the package's hint, and the MCP `title` of #42 in `scripts/mcp.py`, as follow-ups of that move; cancho-tools#53 with the move of the pin to `d3fed0c` (a hint on `io.not-a-directory`, `io.permission-denied` and `io.read-failed`, the three the package still wrote empty; `io.write-failed` has one in the package and `table` cannot deliver it; `docs/architecture.md`, "The pin"). Still open:

* `describe.Tool` allows one `schema` string, so a tool with several documents shares one `oneOf`.
* A flag value cannot be empty, and a flag table cannot hold `;` or `|` (not even in help text).
* No `Buffer` truncate/undo (a cancho `std` gap), so bounded JSON paging builds each row in a scratch buffer.
* A large `res` struct is copied when passed to a per-row call, and `buffer.append` consumes and returns, which pushes
  tools toward that pattern (it cost one measured regression, `docs/history.md`).
* `toolbox.sort` (#29) was not adopted in `agg.cho`: its comparator is a captureless function over one of three
  concrete contexts (a `[int]`, or a `Map[int]`), and the groups' order needs the map **and** the accumulator
  array **and** the stride, the number of key fields, the column sorted by and its direction. Copying all of that
  into one context per mode would be more code than the merge sort it replaces.
* Atomics and channels do not exist in cancho yet (design: cancho `docs/atomics.md`); until they do, a work queue
  between threads is not available and workers are shared-nothing, merged in order.
