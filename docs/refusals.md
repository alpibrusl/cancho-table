# Refusals: the protocol for an agent

Every way `table` can say no is a **rule**. A refusal is never a sentence to be parsed: it is a stable tag, an exit status, the facts, and, where one exists, a repair. This page is for the program (or person) that reads them. The tables are generated from `table introspect` by `scripts/site.py`, and CI checks they are current.

## The shape

With the default `--format json`, standard output is one JSON line against the schema `table.v2` (`schemas/table.v2.json`, also in `table introspect`). `ok` is false exactly when `errors` is present, and `error` is its first element:

```
{"ok":false, "command":"table", "schema":"table.v2", "error":{...}, "errors":[{...}], "meta":{...}}
```

An error has six members, all always present:

| member | what it is |
|---|---|
| `code` | the class, one of `GENERAL_ERROR`, `INVALID_ARGS`, `NOT_FOUND`, `PERMISSION_DENIED`, `CONFLICT`, `PRECONDITION_FAILED`; it fixes the exit status (below) |
| `rule` | the tag, `area.name`: **match on this**, it does not change |
| `message` | a sentence for a person; may be reworded |
| `hint` | what to do about it, in a sentence. Every rule a fixture of `tests/conformance/test_rules.py` reaches in JSON has one, the operating-system ones since the contract package was pinned at cancho-tools `d3fed0c` (`io.not-a-directory`, `io.permission-denied`, `io.read-failed`; `docs/architecture.md`, "The pin"). `io.write-failed` is the exception that is not a null: its refusal is written when standard output is what failed, so it is the line `table: io.write-failed: ...` on standard error, which has no hint. A path in a query (`from`, `join`) or the file of `--join` that is empty or longer than 4096 bytes says the same hint as an operand does |
| `repair` | `null`, or one of the three kinds below |
| `detail` | an object of the facts the rule names: the flag, the column, the row, the line, the limit, the value |

With `--format csv` standard output is only CSV and the verdict is standard error (`table: RULE: message`) and the exit status; rows written before a refusal stand, so a non-zero exit means the output is a prefix.

## Exit status

<!-- gen:exit-codes -->
| exit | `code` | meaning |
|---:|---|---|
| 0 | `SUCCESS` | what was asked was done; zero matches is success |
| 1 | `GENERAL_ERROR` | the operating system failed mid-operation, or the tool caught a bug in itself |
| 2 | `INVALID_ARGS` | the invocation is malformed or names something of the wrong kind; nothing was read |
| 3 | `NOT_FOUND` | a named input does not exist |
| 4 | `PERMISSION_DENIED` | the operating system refused, or the tool's own confinement did |
| 8 | `PRECONDITION_FAILED` | the answer is no, or a limit was reached |
<!-- /gen:exit-codes -->

## Repair kinds

| `repair.kind` | what it holds | what to do |
|---|---|---|
| `retry` | `argv`: a whole command | run it. It is the same request with the one thing that was wrong changed (a limit raised, a path made relative) |
| `choose` | `options`: a list of `{argv}` | the request named something that is not there, and these are the nearest valid requests; pick one, or ask whoever asked, then run its `argv` |
| `none` | `reason` | there is no safe automatic fix: read `hint` and `detail`, change the request or the data |

The `argv` starts with the name the tool was invoked as. In the column "a repair?" below, `always` means the rule always carries a repair, `sometimes` that it does when the tool can name one, and `never` that it never does.

Three real refusals, one of each kind (the output is generated from the built binary):

<!-- gen:examples -->
```console
$ table --max-line-bytes 10 orders.csv          # exit status 8
{"code": "PRECONDITION_FAILED", "rule": "limit.line-too-long", "message": "a line is longer than --max-line-bytes; the file was not read past it", "hint": "raise --max-line-bytes, up to the ceiling introspect names", "repair": {"kind": "retry", "argv": ["table", "--max-line-bytes", "24", "orders.csv"]}, "detail": {"path": "orders.csv", "lines": 1, "first_line": 1, "longest": 24, "limit": 10}}
```

```console
$ table --where "status = 200" --select Customer,bytes orders.csv          # exit status 3
{"code": "NOT_FOUND", "rule": "select.unknown-column", "message": "--select names a column the header does not have", "hint": "pick from detail.available", "repair": {"kind": "choose", "options": [{"argv": ["table", "--where", "status = 200", "--select", "customer,bytes", "orders.csv"]}]}, "detail": {"path": "orders.csv", "flag": "--select", "name": "Customer", "columns": 4, "available": ["id", "customer", "status", "bytes"], "available_truncated": false}}
```

```console
$ table --where "bytes:int > 100" --select id orders.csv          # exit status 8
{"code": "PRECONDITION_FAILED", "rule": "value.not-integer", "message": "a cell is not an exact integer: an optional sign and digits, nothing else (an empty cell is not one)", "hint": "keep out the rows with such a cell with --where, or do not ask for an integer of this column (a cell with a point is a decimal: declare the column :dec(N))", "repair": {"kind": "choose", "options": [{"argv": ["table", "--where", "bytes != '' and (bytes:int > 100)", "--select", "id", "orders.csv"]}]}, "detail": {"path": "orders.csv", "context": "where", "column": "bytes", "row": 2, "line": 3, "value": "", "value_truncated": false}}
```
<!-- /gen:examples -->

## How to act on a refusal

1. Check the exit status and `ok`. Zero with `ok: true` is an answer, and zero matches is still success.
2. Switch on `rule`, never on `message`.
3. If `repair.kind` is `retry`, run `argv`. If it is `choose`, pick an option and run it. If it is `none`, do not retry unchanged: use `hint` and `detail` to change the request, or report the data problem.
4. A refusal about data (`value.not-integer`, `parse.csv-ragged-row`) names the row, line and column in `detail`. It says what the file contains, not what it should: only the owner of the data can fix it, or the request can say which rows it means (`--where "bytes != ''"`).
5. A limit rule (`limit.*`) says which limit and its ceiling in `table introspect`. Raise it only if the larger answer is wanted.
6. A refusal of a `--query` (`query.syntax`, `query.unsupported`, `query.group-mismatch`, `query.too-long`) points at the query: `detail.offset` is a byte of `detail.query`, and `detail.expected` or `detail.feature` says what the language takes there or leaves out. Its repair, when there is one, is the invocation as it was given with the query replaced by the flags the corrected query stands for (join an `argv` into a shell string only after quoting it). A refusal of the plan the query stands for (an unknown column, a cell that is not an integer) is the flags' own refusal, naming the flag the query was translated to (`--select`, `--where`), and offers no invocation back: there is no flag in the call to rewrite. A literal that does not fit the type its column is read as is a `query.syntax` at that literal, with `detail.column`, `detail.type` and `detail.value`.

## Every rule

<!-- gen:rules -->
| `rule` | exit | repair | what it refuses |
|---|---:|---|---|
| `args.unknown-flag` | 2 | sometimes | a flag that is not in the tool's table |
| `args.missing-value` | 2 | never | a flag that takes a value was given none |
| `args.bad-value` | 2 | never | a flag's value is not of the flag's kind |
| `args.duplicate-flag` | 2 | never | the same flag was given twice |
| `args.conflict` | 2 | never | two flags that exclude each other were both given |
| `args.required-flag` | 2 | never | a flag the tool needs was not given |
| `args.too-many-operands` | 2 | never | more operands than the tool takes |
| `path.empty` | 2 | never | an empty path |
| `path.dotdot` | 2 | sometimes | a path with a `..` component |
| `path.absolute` | 2 | always | an absolute path where one relative to --root is wanted |
| `path.outside-root` | 4 | never | an absolute path that is not under --root |
| `path.too-long` | 2 | never | a path longer than 4096 bytes |
| `path.symlink` | 4 | never | a path that runs through a symbolic link, which the tool does not follow |
| `io.not-found` | 3 | never | a named input does not exist |
| `io.not-a-directory` | 3 | never | a path runs through something that is not a directory |
| `io.is-a-directory` | 2 | never | a directory where a file is wanted |
| `io.permission-denied` | 4 | never | the operating system refused access |
| `io.read-failed` | 1 | never | the operating system failed a read |
| `io.write-failed` | 1 | never | the operating system failed a write, or a write was short |
| `limit.line-too-long` | 8 | sometimes | a line longer than --max-line-bytes |
| `limit.header-too-large` | 8 | never | the header record holds more than --max-line-bytes bytes. Hint: raise --max-line-bytes, up to the ceiling introspect names. Repair: none. |
| `limit.record-too-large` | 8 | never | a record read for --select, --where, --order-by or --group holds more than --max-line-bytes bytes. Hint: raise --max-line-bytes, up to the ceiling introspect names. Repair: none. |
| `limit.output-too-large` | 8 | never | the first row of a page is longer than --max-bytes. Hint: raise --max-bytes, up to the ceiling introspect names, or select fewer columns. Repair: none. |
| `limit.too-many-rows` | 8 | never | --format csv reached --max-rows with rows left unread. Hint: raise --max-rows, up to the ceiling introspect names, or page with --limit and --from. Repair: none. |
| `limit.too-many-sort-rows` | 8 | never | --order-by would hold more than --max-sort-rows rows to sort. Hint: ask for the first rows only with --top N or a smaller --limit (they are kept in bounded memory), keep fewer rows with --where, or raise --max-sort-rows, up to the ceiling introspect names. Repair: none. |
| `limit.too-many-groups` | 8 | never | more groups than --max-groups. Hint: raise --max-groups, up to the ceiling introspect names, or group by fewer or coarser columns. Repair: none. |
| `limit.too-many-distinct` | 8 | never | more distinct values than --max-distinct. Hint: raise --max-distinct, up to the ceiling introspect names. Repair: none. |
| `limit.state-too-large` | 8 | sometimes | the keys and values kept for groups, the rows kept to sort, or the --join file held whole in memory (detail.holder is join-build, and then the repair is choose when the call with the two files exchanged gives the same rows and the other file fits, or join-group, the rows of the one key of the --join file that --join-sorted holds at a time, when they alone pass the bound, or output, the csv or JSON-lines answer that --out holds until it is written), hold more than --max-state-bytes bytes. Hint: raise --max-state-bytes, up to the ceiling introspect names, or group by shorter values. Repair: none. |
| `parse.csv-ragged-row` | 8 | never | a row has a different number of fields than the header. Hint: make every row as wide as the header, quoting fields that hold the delimiter. Repair: none. |
| `parse.csv-bad-quote` | 8 | never | a closing quote is followed by something other than the delimiter or the end of the record. Hint: double a quote that is text, or put the delimiter after the closing quote. Repair: none. |
| `parse.csv-unterminated-quote` | 8 | never | a quoted field is still open at the end of the input. Hint: close the quote, or double the quotes that are text. Repair: none. |
| `parse.csv-columns-differ` | 8 | never | a file of a pattern of CSV files does not begin with the first file's header line, byte for byte. Hint: read the files whose header differs on their own, or write them with the first file's header. Repair: none. |
| `select.unknown-column` | 3 | sometimes | a name or position in --select that is not a column of the header. Hint: pick from detail.available. Repair: choose. |
| `select.ambiguous-column` | 8 | never | a name in --select that is the name of more than one column. Hint: name it by position, as #3 for the third column. Repair: none. |
| `column.unknown` | 3 | never | a name or position in --where, --group, --agg or --on that is not a column of the header (for --on, detail.input says which file). Hint: pick from detail.available. Repair: none. |
| `column.ambiguous` | 8 | never | a name in --where, --group, --agg or --on that is the name of more than one column. Hint: name it by position, as #3 for the third column. Repair: none. |
| `where.syntax` | 2 | sometimes | --where is not an expression of the grammar, at the offset the detail gives (a missing ) or an unclosed group, an or or an and with nothing after it, a not before a bare condition (not a = 1), more than 8 levels of parentheses, more than 64 conditions or 1024 values). Hint: the grammar is in the help of --where: COLUMN OP VALUE joined by and. Repair: choose. |
| `where.mixed-and-or` | 2 | sometimes | --where uses and and or at one level, without parentheses, at the offset the detail gives (a = 1 or b = 2 and c = 3). Hint: put parentheses round what goes first: (a = 1 or b = 2) and c = 3 is one question and a = 1 or (b = 2 and c = 3) another, and the tool does not choose between them, the repair offers both. Repair: choose. |
| `agg.bad-spec` | 2 | never | an item of --agg that is not count, sum:COL, min:COL, max:COL, mean:COL or distinct:COL, or whose :int, :dec(S) or @N is not one it takes. Hint: --agg count,sum:bytes,max:bytes,distinct:status, a mean of an integer column needs its scale, mean:bytes@2, a decimal column is declared sum:price:dec(2). Repair: none. |
| `sort.unknown-key` | 2 | never | --sort names no output column of the grouping. Hint: pick from detail.available, with a - before it to sort descending. Repair: none. |
| `value.not-integer` | 8 | sometimes | a cell of an :int column or of sum, min or max, or a key cell of a join pair typed :int (detail.context is join and detail.input says which file), is not an exact integer (an empty cell is not one, and detail.padded says the cell was the padding of a left join). For an empty cell the flags have a repair, the call with the guard COLUMN != '' in front of --where (none for a --query, a --join-where or a cell that is not empty). Hint: keep out the rows with such a cell with --where, or do not ask for an integer of this column (a cell with a point is a decimal: declare the column :dec(N)). Repair: choose. |
| `value.integer-overflow` | 8 | never | a cell of an :int column or of sum, min or max, or a key cell of a join pair typed :int, does not fit 64 bits. Hint: keep out the rows with such a cell with --where, or do not ask for an integer of this column (a cell with a point is a decimal: declare the column :dec(N)). Repair: none. |
| `value.not-decimal` | 8 | sometimes | a cell of a :dec(S) column, or a key cell of a join pair typed :dec(S), is not a decimal: an empty cell, an exponent, a space, a separator, a sign or a point alone. For an empty cell the flags have a repair, the call with the guard COLUMN != '' in front of --where (none for a --query, a --join-where or a cell that is not empty). Hint: keep out the rows with such a cell with --where first (a condition that decides the row stops the ones after it: before an and put a test that is false for such a cell, before an or one that is true), or do not ask for a decimal of this column. Repair: choose. |
| `value.decimal-scale` | 8 | sometimes | a cell of a :dec(S) column, or a key cell of a join pair typed :dec(S), has more fractional digits than S (it is never rounded). Hint: declare a larger scale, :dec(N) with N the most fractional digits the column holds. Repair: choose. |
| `value.decimal-too-wide` | 8 | never | a cell of a :dec(S) column, or a key cell of a join pair typed :dec(S), has 18 or more significant digits once scaled to S. Hint: declare a smaller scale, or compare the column as text. Repair: none. |
| `column.type-conflict` | 2 | never | the plan reads one column as two numeric types: :int, :float, or :dec with two scales, in --where, --group, --agg or --order-by. Hint: give the column one type: the same :int, :float or :dec(N), in every place it is named, --where, --group, --agg and --order-by. Repair: none. |
| `value.not-float` | 8 | sometimes | a cell of a :float column, or a key cell of a join pair typed :float, is not a number: an empty cell, a space, a separator, a hex form, a sign or a point alone. For an empty cell the flags have a repair, the call with the guard COLUMN != '' in front of --where (none for a --query, a --join-where or a cell that is not empty). Hint: keep out the rows with such a cell with --where first (a condition that decides the row stops the ones after it: before an and put a test that is false for such a cell, before an or one that is true), or do not ask for a float of this column. Repair: choose. |
| `value.not-finite` | 8 | never | a cell of a :float column, or a key cell of a join pair typed :float, is inf or nan (the repair is a condition that is false first: x != 'NaN' and x:float > 5). Hint: keep them out with --where first: x != 'NaN' and x:float > 5 never reads the NaN cell as a number. Repair: none. |
| `value.float-range` | 8 | never | a cell of a :float column, or a key cell of a join pair typed :float, is outside the range of a double, or a non-zero number that would read as zero (detail.direction says which). Hint: keep out the rows with such a cell with --where first, or compare the column as text. Repair: none. |
| `limit.number-too-long` | 8 | never | a cell of a :float column, or a key cell of a join pair typed :float, is longer than 1,100 bytes, the longest cell that can be a double. Hint: a number of this length is not a double, compare the column as text. Repair: none. |
| `agg.float-overflow` | 8 | never | the exact sum of a :float column in a group is beyond the largest double, about 1.8e308 (detail.group names the group). Hint: sum fewer rows with --where, group by more columns, or sum in a smaller unit (the mean of the same group is a number: mean:COL:float). Repair: none. |
| `value.not-date` | 8 | sometimes | a cell of a :date column is not a date: YYYY-MM-DD, a year from 0001, a month from 01 to 12 and a day the month has, nothing else (detail.reason is shape, year, month, day or time-part, and detail.offset the byte of the cell the fault is at). Hint: keep out the rows with such a cell with --where first (a condition that decides the row stops the ones after it: before an and put a test that is false for such a cell, before an or one that is true), or read the column as what its cells are: a cell with a time is a :timestamp or a :datetime. Repair: choose. |
| `value.not-timestamp` | 8 | sometimes | a cell of a :timestamp or :datetime column is not a date and a time of the strict form YYYY-MM-DDThh:mm:ss[.ffffff] (T, t or a space between them, hours 00 to 23, seconds 00 to 59, so 24:00 and a leap second :60 are refused) with the offset Z, z, +hh:mm or -hh:mm that a timestamp needs, and a date alone is not an instant (detail.reason is shape, year, month, day, hour, hour-24, minute, second, leap-second, offset-shape or date-only, and detail.offset the byte of the cell the fault is at). Hint: keep out the rows with such a cell with --where first (a condition that decides the row stops the ones after it: before an and put a test that is false for such a cell, before an or one that is true), or read the column as what its cells are: a cell with a date alone is a :date. Repair: choose. |
| `value.timestamp-precision` | 8 | never | a cell of a :timestamp or :datetime column has more than 6 fractional digits, even when the extra digits are zero (detail.digits): the finest unit is the microsecond, and a fraction is never rounded or cut. Hint: the finest unit is the microsecond: keep out the rows with such a cell with --where first, or compare the column as text. Repair: none. |
| `value.timestamp-range` | 8 | never | the instant of a :timestamp cell, once its offset is applied, is before 0001-01-01T00:00:00Z or after 9999-12-31T23:59:59.999999Z (detail.direction says which). Hint: keep out the rows with such a cell with --where first, or compare the column as text. Repair: none. |
| `value.timezone-missing` | 8 | sometimes | a cell of a :timestamp column has no offset (detail.reason is missing), or has the offset -00:00, which RFC 3339 says means that the offset is not known (unknown-offset): no zone is guessed. Hint: a wall-clock time with no offset is a :datetime, and the offset of an instant is written Z or +hh:mm: read the column as what its cells are. Repair: choose. |
| `value.timestamp-offset-present` | 8 | sometimes | a cell of a :datetime column has an offset: a datetime is a wall-clock time, and an offset would make it an instant. Hint: an instant has an offset and is a :timestamp: read the column as what its cells are. Repair: choose. |
| `value.timezone-unsupported` | 8 | never | a cell of a :timestamp or :datetime column ends in a zone name (Europe/Madrid, CET) or a bracketed suffix: this tool has no zone database. Hint: write the cell with its numeric offset (Z, +hh:mm or -hh:mm), or compare the column as text. Repair: none. |
| `query.syntax` | 2 | sometimes | a --query that is not a statement of the grammar (in a join, a column that is not written alias.column, an alias that is no table's, a key equality that is not one column of each table), or a literal that does not fit the type its column is read as, at the byte offset the detail gives. Hint: detail.expected says what was expected at detail.offset, and the grammar is in the help of --query. Repair: choose. |
| `query.mixed-and-or` | 2 | sometimes | a --query that uses and and or at one level of its where, without parentheses, at the offset the detail gives. Hint: put parentheses round what goes first: (a = 1 or b = 2) and c = 3 is one question and a = 1 or (b = 2 and c = 3) another, and the tool does not choose between them, the repair offers both. Repair: choose. |
| `query.unsupported` | 2 | sometimes | a --query that uses something the language leaves out: a like, a null, an expression, a right, full or cross join, a join with more than one, a condition on the left table in the on of a join, a typed group by column, an order the flags cannot say. Hint: detail.feature names it, and the hint says what to write instead. Repair: choose. |
| `query.group-mismatch` | 2 | sometimes | a --query whose select list is not its group by columns, in the same order, then at least one aggregate, or whose order by names something the select list does not hold. Hint: a grouping selects its group by columns first, in the same order, then aggregates, and has at least one: select a, count(*) from 'f.csv' group by a. Repair: choose. |
| `query.too-long` | 2 | never | a --query of more than 4096 bytes. Hint: ask the question in fewer bytes, the limit is detail.limit. Repair: none. |
| `input.fields-required` | 2 | sometimes | a plan on JSON lines (--input-format jsonl) with no --fields: JSON lines have no header, so the columns are declared. Hint: --fields id,status,user.name declares them, --discover reports what the first lines hold. Repair: retry. |
| `input.bad-fields` | 2 | never | --fields is not a list of paths: an empty item or segment, a backslash that escapes anything but a comma, a backslash, a # or a dot, a path of more than 8 segments, the same path twice, or more than 4096 paths (detail.item and detail.reason). Hint: paths are keys separated by dots, items are separated by commas, and a backslash escapes only a comma, a backslash, a # or a dot: --fields id,user.name,items.0.sku. Repair: none. |
| `parse.jsonl-syntax` | 8 | never | a line is not strict JSON (RFC 8259): detail.code and detail.reason say what the parser met, detail.offset where in the line and detail.near the bytes around it, and detail.looks_like is json-document when the first line begins like a document that is not JSON lines. Hint: one JSON object per line, and jq -c '.[]' makes lines of an array. Repair: none. |
| `parse.jsonl-not-object` | 8 | never | a line is JSON that is not an object (detail.kind). Hint: one JSON object per line, and jq -c '.[]' makes lines of an array. Repair: none. |
| `parse.jsonl-missing-field` | 8 | sometimes | a declared path has no value in a line: the key or index is not there, the value is null, or a step goes through something that is not an object or an array (detail.reason). Hint: --absent empty reads such a path as the empty cell. Repair: retry. |
| `parse.jsonl-not-scalar` | 8 | never | a declared path holds an object or an array (detail.kind). Hint: declare a deeper path: user.name, tags.0. Repair: none. |
| `parse.jsonl-duplicate-key` | 8 | never | a key occurs twice at a step of a declared path (detail.key), which parsers read differently. Hint: make the keys of the line unique. Repair: none. |
| `parse.parquet-damaged` | 8 | never | the file is not Parquet, or it was cut or damaged (detail.reason), a page with a checksum being held to it. Hint: write the file again from its source. Repair: none. |
| `parse.parquet-unsupported` | 8 | never | the file, or a column the plan reads, is made in a way that is not read: a list or a map, an encrypted file, another type, encoding or compression (detail.reason). Hint: read the other columns, or write the file with Snappy, gzip, Zstandard or no compression and the default encodings. Repair: none. |
| `parse.parquet-null` | 8 | sometimes | a column the plan reads has a null in a row, with --input-format parquet. Hint: --absent empty reads a null as the empty cell. Repair: retry. |
| `limit.parquet-too-large` | 8 | never | a page of a Parquet file is over 256 MiB, a footer over 64 MiB, a row over 256 MiB, or the pages of the columns read over 1 GiB together. Hint: read fewer columns, or write the file with smaller pages. Repair: none. |
| `limit.json-too-many-nodes` | 8 | never | a line holds more JSON nodes than --max-json-nodes. Hint: raise --max-json-nodes, up to the ceiling introspect names. Repair: none. |
| `output.duplicate-column` | 2 | never | two columns of the answer of --format jsonl have the same name, and an object whose key occurs twice is read differently by different parsers (detail.column, and detail.first and detail.second, the 1-based places in the answer). Hint: name each column once: select it once, and each aggregate once, or rename one with --rename. Repair: none. |
| `output.not-representable` | 2 | never | the name of a column of the answer of --format jsonl is not valid UTF-8, which cannot be the key of a JSON object (detail.column holds it as text_or_bytes does). Hint: write the answer as --format csv, which carries any bytes. Repair: none. |
| `join.column-collision` | 2 | sometimes | a column name is in both files of a join (detail.columns, after --join-prefix), so the joined row would have it twice and nothing is renamed on the way. Hint: give the --join file's columns a prefix with --join-prefix, or select and name them by position. Repair: choose. |
| `join.type-unsupported` | 2 | sometimes | --join-type is right, which is not built (a right join is a left join with the two files exchanged). Hint: a right join is a left join with the two files exchanged: the --join file as FILE and FILE as --join, each --on pair read the other way. The rows come in the other file's order and its columns first (add --select to put the columns back in the old order). Where the call allows it, the repair is that call. Repair: retry. |
| `limit.too-many-join-rows` | 8 | never | a join would produce more rows than --max-join-rows (detail.matches is how many build rows the probe row's key has). Hint: if detail.matches is large the --join file repeats this key: remove the duplicates, or make the other file the --join file, otherwise raise --max-join-rows, up to the ceiling introspect names, or page with --limit. Repair: none. |
| `join.not-sorted` | 8 | never | a file given to --join-sorted is not in ascending order of the join key: the row named by detail.input, detail.row and detail.line has a key below the key of the row before it (detail.key and detail.previous_key are the key cells as written, at most 64 bytes each, with detail.key_truncated when a cell was cut). Hint: sort both files by the key, which table --order-by KEY --format csv does bytewise for a text key and by value for a typed one, or run the join without --join-sorted, which does not need them in order. Repair: none. |
| `rename.syntax` | 2 | never | an item of --rename is not TARGET=NEW: it has no equals sign, an empty target or an empty new label, or a backslash before anything but a comma, a backslash, an equals sign or a # (detail.offset is the byte of the list and detail.expected what was expected there). Hint: --rename is items TARGET=NEW separated by commas, TARGET a label of the answer or #N and NEW at least one byte, with a backslash before a comma, a backslash, an equals sign or a # that is part of a name. Repair: none. |
| `rename.unknown-target` | 3 | sometimes | a label or position in --rename that is not an output column of the answer (the columns --select, --where, --group and --agg give, before any rename). Hint: pick from detail.available, or write the column as #N. Repair: choose. |
| `rename.ambiguous-target` | 8 | never | a label in --rename that is the label of more than one output column (detail.columns are their places in the answer). Hint: name the column by its position, as #3 for the third column. Repair: none. |
| `rename.repeated-target` | 2 | never | an output column that --rename renames twice (detail.item is the second item and detail.first the first). Hint: rename each column once. Repair: none. |
| `out.exists` | 2 | sometimes | the file --out names is already there, and --overwrite is not given (detail.path, detail.flag). Hint: give --overwrite to replace it, or name another file. Repair: choose. |
| `out.write-failed` | 1 | never | the answer could not be written to the file --out names, and the file is as it was (detail.path, detail.errno, detail.step: create-temporary, write, sync or rename): no space, no permission, a read-only directory, a rename the file system refuses. Hint: the answer was not lost, so the same command can be run again once the cause (space, permissions, a read-only directory) is gone. Repair: none. |
| `compute.syntax` | 2 | never | --compute is not NAME=EXPR items separated by semicolons: EXPR has + - * / and parentheses, columns written COLUMN:int or COLUMN:dec(S), and numbers. detail.offset is where in the text the reading stopped. Hint: write --compute 'total=price:dec(2)*qty:int'. Repair: none. |
| `compute.unknown-column` | 3 | never | a column written in --compute is not in the header (a position #N past the last column is one). detail.offset is where it is. Hint: name the column as the header has it, by position as #3, or by the name of an earlier definition of the same --compute (a definition sees only the ones before it). Repair: none. |
| `compute.ambiguous-column` | 8 | never | a column written in --compute is the name of more than one column. Hint: name it by position, as #3 for the third column. Repair: none. |
| `compute.duplicate-name` | 2 | never | the name of a computed column is a column of the file or the name of an earlier definition. Hint: choose a name that is not a column of the input. Repair: none. |
| `compute.untyped-operand` | 2 | never | a column written in --compute has no type: nothing is read as a number unless it says so. Hint: write COLUMN:int or COLUMN:dec(S), as --where does. Repair: none. |
| `compute.float-operand` | 2 | never | a column written in --compute is typed :float: a double is rounded by every operation, so the exactness this tool gives would be lost. Hint: use :int or :dec(S), or compute in a tool made for floats. Repair: none. |
| `compute.scale-too-large` | 2 | never | a product in --compute would have more than 18 fractional digits (the sum of the scales of its operands). Hint: use columns of a smaller scale, or compute the product in two steps with a rounding division between. Repair: none. |
| `compute.division-needs-scale` | 2 | never | a division in --compute has no scale: a quotient has no finite decimal. Hint: write it a / b @ 2, which rounds half to even to 2 fractional digits (0 to 18). Repair: none. |
| `compute.too-long` | 2 | never | --compute is beyond the bounds: 8 definitions of 256 bytes, 4 levels of parentheses and 10 operands at once, a name of an earlier definition counting as its whole expression written out. Hint: split the definitions between two calls, the second reading what the first wrote. Repair: none. |
| `compute.divide-by-zero` | 8 | never | a division in --compute has a divisor of zero in a row (detail.row, detail.definition). Hint: keep out the rows with a zero divisor in an earlier call. Repair: none. |
| `compute.overflow` | 8 | never | a result in --compute is 2^127 or more in a row (detail.row, detail.definition), and it is never wrapped or rounded. Hint: use columns of a smaller scale or magnitude. Repair: none. |
| `compute.unknown-function` | 2 | never | a call in --compute names a function that is not there (case matters, and the parenthesis is next to the name). Hint: the functions are abs, sign, greatest, least, round, floor, ceil, trunc, coalesce, if, lower, upper, trim, ltrim, rtrim, substr, concat, replace and len, in lower case, with the parenthesis next to the name. Repair: none. |
| `compute.arity` | 2 | never | a call in --compute has too few or too many arguments: abs and sign take one, greatest and least two to eight, round, floor, ceil, trunc and coalesce two, if three. Hint: abs and sign take one argument, greatest and least two to eight, round, floor, ceil, trunc and coalesce two, if three. Repair: none. |
| `compute.bad-literal` | 2 | never | a literal of a call in --compute is not what the function takes: the second argument of round, floor, ceil and trunc is an integer from 0 to 18, and the second of coalesce a number with no more fractional digits than its column. Hint: round, floor, ceil and trunc take an integer from 0 to 18 as their second argument, coalesce takes a number as its second, with no more fractional digits than its column. Repair: none. |
| `compute.type-mismatch` | 2 | never | a text and a number meet in --compute: the functions of text take a text (a column with no type, a string literal in double quotes or a call) and a number is never converted to a text or a text to a number. Hint: write a text as a column with no type, a string literal in double quotes or a call of a text function, and a number as the numbers are written: len(NAME) is the one way from a text to a number. Repair: none. |
| `compute.result-too-long` | 8 | never | a text computed by --compute is longer than --max-line-bytes in a row (detail.row, detail.definition), and it is never cut. Hint: raise --max-line-bytes, or make the text shorter. Repair: none. |
| `compute.not-utf8-boundary` | 8 | never | substr cuts a text between a byte and a continuation byte in a row (detail.row, detail.definition): a half of a character is not a text. Hint: cut at a character: start and count in bytes, at the first byte of a character. Repair: none. |
| `compute.date-out-of-range` | 8 | never | an add_days of --compute leaves the years 0001 to 9999 in a row: a date is never wrapped. Hint: keep out the rows whose date or count takes the result outside 0001-01-01 to 9999-12-31 in an earlier call. Repair: none. |
| `compute.mixed-and-or` | 2 | never | the condition of an if in --compute joins comparisons with both and and or. Hint: join the comparisons with and only or with or only, and nest a second if for the other: if(a < 1 or b < 2, X, Y) or if(a < 1, X, if(b < 2, X, Y)). Repair: none. |
| `compute.too-many-conditions` | 2 | never | the condition of an if in --compute has more than 4 comparisons. Hint: use at most 4 comparisons in one if, and nest another if for more. Repair: none. |
| `compute.unsupported-combination` | 2 | never | --compute is beside a flag that shapes rows or groups, or a reader option. Hint: compute first and write CSV, then give that to a second call with the flags. Repair: none. |
<!-- /gen:rules -->

The list is what `table introspect` prints under `rules`. `args.*`, `path.*` and `io.*` are the contract's, shared by the other cancho-tools; the rest are `table`'s own.

The `io.*` rules that carry an operating-system error say, in `hint`, what the contract package (cancho-tools `c7131fd`) writes for the errno; `detail.errno` is the code, and the catalogue above carries no hint for a package rule:

| rule | when | `hint` |
|---|---|---|
| `io.not-a-directory` | errno 20: a name in the path that has to be a directory is a file (`ok.csv/x`) | a name in the path that has to be a directory is a file; name a path whose directories are all directories |
| `io.permission-denied` | errno 13 or 1: the user running the tool may not read the path | the user running the tool lacks permission for this path; check the permissions of the path and of the directories above it |
| `io.read-failed` | any other errno of a read (`/proc/self/mem` is errno 5) | the operating system refused the operation (detail.errno is its code); check the path and the storage, then try again |
| `io.write-failed` | the write of the answer to standard output failed or was short | none in `table`: the refusal is the line `table: io.write-failed: ...` on standard error (the package would give the `io.read-failed` sentence) |

All carry `repair: null`.

A rule can hold several cases told apart by `detail.reason`. Two that belong to the period of a group key (`--group ts:timestamp@day`, `docs/datetime.md` section 19): an `args.bad-value` with `detail.flags` `--group` and `detail.item`, `detail.unit` and `detail.reason` `week-not-built` (`@week` is not built; group by `@day`, `@month` or `@year`), `finer-than-type` (`@hour` or `@day` of a `:date`: its cells have no hour, and its key is the day) or `unknown-unit` (`@minute`, `@second`, `@DAY`, an empty word or a second `@`: the units are `hour`, `day`, `month` and `year`, in lower case), refused before a row is read and with no repair; and an `agg.bad-spec` for a period in `--agg` (`min:ts:timestamp@day`: a period belongs to a group key, and the hint gives the flag). `--report` takes `types` or `dates` (`args.bad-value` for any other word) and `--report dates` has the refusals of `--report types`, worded for dates. A key cell of a join whose pair is `:date`, `:timestamp` or `:datetime` is refused with the rules of the types (`value.not-date`, `value.not-timestamp`, ...) with `detail.context` `join`, `detail.input` (`probe` or `build`) and `detail.pair`, and no repair. A cell that is not of the type is refused in a period key as in a plain one (`value.*`, `context` `group`), and its repair keeps the unit when the type it offers has it.
