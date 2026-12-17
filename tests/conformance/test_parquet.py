"""`--input-format parquet` (docs/parquet.md): a Parquet file is the table that the CSV file of the same cells is, with the types its columns have written in the plan.

The oracle is the CSV reader, which the rest of this suite holds to Python's: PyArrow writes a table, Python writes its cells as CSV, and every plan has to answer the same bytes over both, the CSV's
with each column that is named without a type given the type the file says it has (`typed`). What has no CSV to be compared with (a null, a damaged file, a column that is not read, the memory) is
stated here.
"""

import csv
import datetime as dt
import io
import json
import os
import random
import re
import struct
import unittest

import pyarrow as pa
import pyarrow.parquet as pq

from harness import Scratch, TRAPS, binary, run, run_argv

PQ = ["--input-format", "parquet"]
TEXTS = ["", "a", "b,c", 'say "x"', "two\nlines", "cr\rhere", "ünï", "semi;colon", "tab\there", "#3", "x" * 300, " lead"]
PLANS = [
    [], ["--rows"], ["--select", "t"], ["--select", "n,t,n"], ["--select", "#3,#1"], ["--select", "s.in,d"],
    ["--where", "n:int > 40"], ["--where", "t contains , or t = a"], ["--where", "t = 'say \"x\"'", "--select", "n"], ["--where", "not (f:float < 0.5) and b = true", "--select", "n,f"],
    ["--group", "t", "--agg", "count,sum:n:int"], ["--group", "t,b", "--agg", "count,min:d:dec(2),max:f:float", "--sort", "-count"], ["--agg", "count"], ["--agg", "count,distinct:t,mean:n:int"],
    ["--group", "day:date@month", "--agg", "count"], ["--group", "t", "--agg", "count", "--where", "n:int < 100", "--top", "3"],
    ["--order-by", "-n:int"], ["--order-by", "t,-n:int", "--select", "t,n"], ["--order-by", "f:float", "--top", "7", "--select", "f,t"], ["--order-by", "t", "--where", "b = false"],
    ["--select", "n", "--limit", "5"], ["--select", "n,t", "--from", "17", "--limit", "9"], ["--where", "b = true", "--select", "n", "--limit", "4"], ["--select", "t", "--max-rows", "50"], ["--max-rows", "50"],
    ["--select", "n", "--rename", "n=id"], ["--select", "nope"], ["--where", "t:int > 3"], ["--agg", "sum:t:int"], ["--group", "n", "--agg", "count", "--max-groups", "5"], ["--select", "t", "--max-bytes", "200"],
    ["--query", "select t, count(*) from '%s' group by t order by count(*) desc limit 4"],
    # a column named with no type takes the file's (docs/parquet.md section 1): n int64, f double, d decimal(9, 2), day date32; t, b and s.in stay text
    ["--where", "n > 40"], ["--where", "f < 0.5 or n >= 100", "--select", "n,f"], ["--where", "day >= 2022-03-01", "--select", "day,t"], ["--where", "d > 10.5", "--select", "d,n"],
    ["--where", "n in (1, 2, 3, -7)", "--select", "n"], ["--where", "n contains 1", "--select", "n"], ["--where", "#1 > 0 and #3 <= 1", "--select", "#1,#3"], ["--where", "n:dec(1) > 4.5", "--select", "n"],
    ["--where", "n <= (#1) and d >= (#5)", "--select", "n,d"], ["--order-by", "-n"], ["--order-by", "d,f", "--select", "d,f,n"], ["--order-by", "day,-#1", "--top", "5", "--select", "day,n"],
    ["--group", "n", "--agg", "count"], ["--group", "d", "--agg", "count,sum:d,mean:d"], ["--group", "t", "--agg", "min:f,max:day,sum:n,distinct:n"], ["--group", "day", "--agg", "count,min:d"],
    ("--query", "select n, f from '%s' where n > 100 and f >= 0 order by n desc", "select n, f from '%s' where n::int > 100 and f::float >= 0 order by n::int desc"),
]
TYPES = {"n": ":int", "f": ":float", "d": ":dec(2)", "day": ":date", "#1": ":int", "#3": ":float", "#5": ":dec(2)", "#6": ":date"}
FUNCTIONS = ("sum", "min", "max", "distinct", "mean")


def typed(plan):
    """The plan for the CSV file of the same cells: each mention of a column that has no type of its own given the one the Parquet file says it has. A `contains` compares text, and a
    `--query` is given as a pair, the call over the Parquet file and the one over the CSV file."""
    if isinstance(plan, tuple):
        return [plan[0], plan[2]]
    out = list(plan)
    for i in range(len(out) - 1):
        flag, value = out[i], out[i + 1]
        if flag == "--where":
            names = "|".join(re.escape(k) for k in TYPES)
            value = re.sub(r"(^|[\s(])(%s)(?=\s*(?:!=|<=|>=|=|<|>|in\b|not\s+in\b))" % names, lambda m: m.group(1) + m.group(2) + TYPES[m.group(2)], value)
            value = re.sub(r"(\(\s*)(%s)(\s*\))" % names, lambda m: m.group(1) + m.group(2) + TYPES[m.group(2)] + m.group(3), value)
        elif flag in ("--group", "--order-by"):
            value = ",".join(("-" if x.startswith("-") else "") + x.lstrip("-") + TYPES.get(x.lstrip("-"), "") if ":" not in x and "@" not in x else x for x in value.split(","))
        elif flag == "--agg":
            items = []
            for x in value.split(","):
                parts = x.split(":")
                items.append(x + TYPES[parts[1]] if len(parts) == 2 and parts[0] in FUNCTIONS and parts[1] in TYPES else x)
            value = ",".join(items)
        else:
            continue
        out[i + 1] = value
    return out

SHAPES = [[], ["--format", "csv"], ["--format", "jsonl"], ["--format", "csv", "--delimiter", "tab"], ["--format", "csv", "--delimiter", ";"]]


def made(rng, rows):
    """A table, and its cells as text."""
    n = [rng.randrange(-200, 200) for _ in range(rows)]
    t = [rng.choice(TEXTS) for _ in range(rows)]
    f = [rng.randrange(-8, 8) / 4 for _ in range(rows)]
    b = [rng.random() < 0.5 for _ in range(rows)]
    cents = [rng.randrange(-5000, 5000) for _ in range(rows)]
    days = [rng.randrange(19000, 19400) for _ in range(rows)]
    inner = ["i%d" % rng.randrange(4) for _ in range(rows)]
    import datetime
    import decimal
    day = [datetime.date(1970, 1, 1) + datetime.timedelta(days=d) for d in days]
    table = pa.table({"n": pa.array(n, pa.int64()), "t": pa.array(t), "f": pa.array(f, pa.float64()), "b": pa.array(b), "d": pa.array([decimal.Decimal(c).scaleb(-2) for c in cents], pa.decimal128(9, 2)),
                      "day": pa.array(day, pa.date32()), "s": pa.array([{"in": i} for i in inner], pa.struct([("in", pa.string())])), "l": pa.array([[1, 2]] * rows)})
    cells = [[str(n[i]), t[i], repr(f[i]), "true" if b[i] else "false", "%s%d.%02d" % ("-" if cents[i] < 0 else "", abs(cents[i]) // 100, abs(cents[i]) % 100), day[i].isoformat(), inner[i]] for i in range(rows)]
    return table, ["n", "t", "f", "b", "d", "day", "s.in"], cells


def as_csv(names, cells):
    out = io.StringIO(newline="")
    w = csv.writer(out, lineterminator="\n")
    w.writerow(names)
    w.writerows(cells)
    return out.getvalue().encode()


def same(r):
    """What is compared: the status and the answer, without the file's name and without the physical line, which a Parquet file does not have (its row is said for it)."""
    def walk(v):
        if isinstance(v, dict):
            return {k: walk(x) for k, x in v.items() if k not in ("line", "path", "argv", "reason")}
        if isinstance(v, list):
            return [walk(x) for x in v]
        return v
    if r.stdout.startswith(b'{"ok":'):
        return r.status, walk(json.loads(r.stdout))
    said = "\n".join(l for l in r.stderr.splitlines() if not l.startswith("  ")) if isinstance(r.stderr, str) else b"\n".join(l for l in r.stderr.splitlines() if not l.startswith(b"  "))
    return r.status, r.stdout, said


class Parquet(unittest.TestCase):
    def setUp(self):
        self.s = Scratch()
        self.root = ["--root", str(self.s.dir)]

    def tearDown(self):
        self.s.cleanup()

    def write(self, name, table, **how):
        pq.write_table(table, str(self.s.dir / name), **how)

    def go(self, *args):
        return run(*self.root, *PQ, *args)

    def test_every_plan_answers_what_the_csv_of_the_cells_answers(self):
        rng = random.Random(20261213)
        hows = [dict(compression="snappy"), dict(compression="gzip", data_page_version="2.0"), dict(compression="none", use_dictionary=False, data_page_size=500, write_batch_size=7, row_group_size=61),
                dict(compression="snappy", data_page_size=900, write_batch_size=13, row_group_size=3000)]
        for how, rows in zip(hows, (0, 1, 230, 2600)):
            table, names, cells = made(rng, rows)
            # (the list is in the file and in no plan: a column that cannot be read is in nobody's way. `--rows` and the shape name every column, so they have a file without it)
            self.write("l.parquet", table, **how)
            self.write("f.parquet", table.drop(["l"]), **how)
            self.s.write("f.csv", as_csv(names, cells))
            for given in PLANS:
                plan = list(given[:2]) if isinstance(given, tuple) else given
                for shape in SHAPES:
                    if plan in ([], ["--max-rows", "50"]) and shape:
                        continue
                    every = not plan or plan[0] in ("--rows", "--max-rows", "--order-by", "--where") and "--select" not in plan
                    name = "f.parquet" if every else "l.parquet"
                    asked = [a % name if "%s" in a else a for a in plan] + shape
                    want = [a % "f.csv" if "%s" in a else a for a in typed(given)] + shape
                    with self.subTest(rows=rows, plan=asked):
                        a = self.go(*asked, *([] if "--query" in plan else [name]))
                        b = run(*self.root, *want, *([] if "--query" in plan else ["f.csv"]))
                        x, y = same(a), same(b)
                        if "nope" in plan:
                            x, y = x[0], y[0]
                        if "--delimiter" in shape:
                            # (`--delimiter` is also what the CSV file is read with: the reference is the comma's answer, written again)
                            c = run(*self.root, *plan_of(want), *([] if "--query" in plan else ["f.csv"]))
                            if c.status == 0:
                                d = {"tab": "\t"}.get(shape[-1], shape[-1])
                                self.assertEqual(list(csv.reader(io.StringIO(a.stdout.decode(), newline=""), delimiter=d)), list(csv.reader(io.StringIO(c.stdout.decode(), newline=""))))
                            continue
                        self.assertEqual(x, y)

    def test_a_column_named_with_no_type_takes_the_files(self):
        import datetime
        import decimal
        when = datetime.datetime(2026, 1, 2, 3, 4, 5, 678000)
        self.write("f.parquet", pa.table({
            "i64": pa.array([5, 40, 300], pa.int64()), "i32": pa.array([5, 40, 300], pa.int32()), "u8": pa.array([5, 40, 200], pa.uint8()), "u64": pa.array([5, 40, 300], pa.uint64()),
            "f64": pa.array([0.5, 4.0, 30.25]), "f32": pa.array([0.5, 4.0, 30.25], pa.float32()), "d2": pa.array([decimal.Decimal("0.50"), decimal.Decimal("4.00"), decimal.Decimal("30.25")], pa.decimal128(9, 2)),
            "d38": pa.array([decimal.Decimal("1.25")] * 3, pa.decimal128(38, 2)), "d20": pa.array([decimal.Decimal(1)] * 3, pa.decimal128(38, 20)), "day": pa.array([datetime.date(2026, 1, d) for d in (9, 10, 11)]),
            "utc": pa.array([when] * 3, pa.timestamp("ms", tz="UTC")), "wall": pa.array([when] * 3, pa.timestamp("us")), "nano": pa.array([when] * 3, pa.timestamp("ns", tz="UTC")),
            "t": ["5", "40", "300"], "b": [True, False, True], "nulls": pa.array([None] * 3, pa.null())}))
        want = {"i64": "int", "i32": "int", "u8": "int", "u64": "text", "f64": "float", "f32": "float", "d2": "dec(2)", "d38": "dec(2)", "d20": "text", "day": "date", "utc": "timestamp",
                "wall": "datetime", "nano": "text", "t": "text", "b": "text", "nulls": "text"}
        for column, kind in want.items():
            with self.subTest(column):
                plan = self.go("--explain", "--order-by", column, "--select", column, "f.parquet").data()["explain"]["plan"]
                self.assertEqual(plan["order_by"][0]["type"], kind)
        # the question that was wrong: 5 is not more than 100, though "5" is after "100"
        self.assertEqual(self.go("--where", "i64 > 100", "--select", "i64", "f.parquet").data()["rows"], [["300"]])
        self.assertEqual(self.go("--where", "t > 100", "--select", "t", "f.parquet").data()["rows"], [["5"], ["40"], ["300"]])
        self.assertEqual(self.go("--order-by", "-i32", "--select", "i32", "f.parquet").data()["rows"], [["300"], ["40"], ["5"]])
        self.assertEqual(self.go("--group", "b", "--agg", "sum:d2,max:f64,min:day", "--format", "csv", "f.parquet").stdout, b"b,sum:d2,max:f64,min:day\nfalse,4.00,4.0,2026-01-10\ntrue,30.75,30.25,2026-01-09\n")
        # a type written wins, `contains` compares text, and two columns of a comparison have one type
        self.assertEqual(self.go("--where", "i64:dec(1) > 39.5", "--select", "i64", "f.parquet").data()["rows"], [["40"], ["300"]])
        self.assertEqual(self.go("--where", "i64 contains 0", "--select", "i64", "f.parquet").data()["rows"], [["40"], ["300"]])
        r = self.go("--where", "i64 < (f64)", "f.parquet")
        self.assertEqual((r.status, r.first_rule()), (2, "where.syntax"))
        self.assertIn("same type", r.error()["detail"]["expected"])
        # the statement --explain shows asks the same, and is shown for a group on a column the file types
        sql = self.go("--explain", "--where", "i64 > 100", "--group", "i32", "--agg", "count", "f.parquet").data()["explain"]["sql"]
        self.assertEqual(sql, "select i32, count(*) from 'f.parquet' where i64::int > 100 group by i32")
        self.assertEqual(self.go("--query", sql, "--format", "csv").stdout, self.go("--where", "i64 > 100", "--group", "i32", "--agg", "count", "--format", "csv", "f.parquet").stdout)
        # a column of nulls alone (PyArrow's empty text) is text, and an empty file keeps a plan on it whole
        self.write("e.parquet", pa.table({"n": pa.array([], pa.int64()), "t": pa.array([], pa.null())}))
        self.assertEqual(self.go("--where", "t = x and n > 1", "--select", "n", "e.parquet").data()["rows"], [])

    def test_a_name_twice_in_the_header_is_refused_whatever_its_type(self):
        self.write("f.parquet", pa.table([pa.array([5, 40, 300]), pa.array([5, 40, 300])], names=["n", "n"]))
        for argv in (["--where", "n > 100"], ["--order-by", "n", "--select", "#1"], ["--group", "n", "--agg", "count"], ["--agg", "sum:n"]):
            with self.subTest(argv):
                r = self.go(*argv, "f.parquet")
                self.assertNotEqual(r.status, 0, r)
                self.assertEqual(r.error()["rule"], "column.ambiguous")
        r = self.go("--where", "#1 > 100", "--select", "#2", "f.parquet")
        self.assertEqual(r.status, 0, r)
        self.assertEqual(r.data()["rows"], [["300"]])

    def test_a_sort_that_reads_one_column_of_many(self):
        # a sorted row is made a CSV record, which moves every field; the next row's columns that the plan does not read were left there, past the end of its batch (a trap, before)
        self.write("f.parquet", pa.table({"a": pa.array([5, 40, 300], pa.int64()), "b": pa.array([5, 40, 300], pa.int32()), "c": pa.array([5, 40, 200], pa.uint8()), "d": pa.array([5, 40, 300], pa.uint64()),
                                          "e": [0.5, 4.0, 30.25], "f": pa.array([0.5, 4.0, 30.25], pa.float32())}))
        for key, want in (("-b", ["300", "40", "5"]), ("c", ["5", "40", "200"]), ("d", ["300", "40", "5"]), ("-a", ["300", "40", "5"])):
            with self.subTest(key):
                r = self.go("--order-by", key, "--select", key.lstrip("-"), "f.parquet")
                self.assertEqual(r.status, 0, r)
                self.assertEqual([x[0] for x in r.data()["rows"]], want)

    def test_the_report_of_types(self):
        table, names, cells = made(random.Random(5), 300)
        self.write("f.parquet", table.drop(["l"]))
        self.s.write("f.csv", as_csv(names, cells))
        a, b = self.go("--report", "types", "f.parquet").data(), run(*self.root, "--report", "types", "f.csv").data()
        keep = [i for i, c in enumerate(b["columns"]) if not c.endswith("_line")]
        self.assertEqual(a["columns"], b["columns"])
        self.assertEqual([[r[i] for i in keep] for r in a["rows"]], [[r[i] for i in keep] for r in b["rows"]])

    def test_a_null_is_refused_and_the_repair_runs(self):
        self.write("f.parquet", pa.table({"a": [1, 2, 3], "b": ["x", None, ""]}))
        self.assertEqual(self.go("--select", "a", "f.parquet").status, 0)
        for form in (["--select", "a,b"], ["--where", "b = x"], ["--group", "b", "--agg", "count"], ["--order-by", "b"], ["--report", "types"], ["--rows"]):
            with self.subTest(form):
                r = self.go(*form, "f.parquet")
                self.assertEqual((r.status, r.first_rule()), (8, "parse.parquet-null"))
                self.assertEqual(r.error()["detail"], {"path": "f.parquet", "row": 2, "column": "b"})
                again = run_argv([binary()] + r.error()["repair"]["argv"][1:])
                self.assertEqual(again.status, 0, again)
        r = self.go("--select", "a,b", "--absent", "refuse", "f.parquet")
        self.assertIn("empty", r.error()["repair"]["argv"])
        self.assertEqual(self.go("--select", "a,b", "--absent", "empty", "f.parquet").data()["rows"], [["1", "x"], ["2", ""], ["3", ""]])

    def test_an_integer_read_without_its_text_answers_what_its_text_answers(self):
        # a plan of groups reads a key or an aggregate of the file's own type as the integer, with no text (docs/parquet.md section 3): every
        # width, signed and not, and a decimal stored as INT32, INT64 or bytes, held to the CSV of the same cells. A column a plan gives another type, a
        # `distinct` and a `--where` read the text; a UINT64 is text.
        import decimal
        rng = random.Random(20261215)
        rows = 700
        def ints(lo, hi, edges):
            return [rng.choice(edges) if rng.random() < 0.1 else rng.randrange(lo, hi) for _ in range(rows)]
        cols = {
            "g": (pa.int8(), ints(-3, 3, [-128, 127]), ":int"), "h": (pa.int16(), ints(-2, 2, [-32768, 32767]), ":int"), "i": (pa.int32(), ints(-9, 9, [-2 ** 31, 2 ** 31 - 1]), ":int"),
            "j": (pa.int64(), ints(-50, 50, [-2 ** 62, 2 ** 62, -2 ** 63 + 1]), ":int"), "u": (pa.uint8(), ints(0, 4, [255]), ":int"), "w": (pa.uint32(), ints(0, 4, [2 ** 32 - 1]), ":int"),
            "x": (pa.uint64(), ints(0, 4, [2 ** 64 - 1]), ""), "p": (pa.decimal128(9, 2), ints(-300, 300, [-999999999, 999999999]), ":dec(2)"),
            "q": (pa.decimal128(18, 4), ints(-9, 9, [-10 ** 18 + 1, 10 ** 18 - 1]), ":dec(4)")}
        arrays, cells = {}, []
        for name, (t, vs, _) in cols.items():
            if pa.types.is_decimal(t):
                arrays[name] = pa.array([decimal.Decimal(v).scaleb(-t.scale) for v in vs], t)
            else:
                arrays[name] = pa.array(vs, t)
        # a text with a comma or a line feed makes the row a CSV record again (jrec.csv_record), and the integers have to be there after
        arrays["t"] = pa.array([rng.choice(["a", "b,c", "two\nlines", 'say "x"']) for _ in range(rows)])
        table = pa.table(arrays)
        names = list(arrays)
        for r in range(rows):
            cells.append([str(arrays[n][r].as_py()) for n in names])
        self.s.write("f.csv", as_csv(names, cells))
        typed = {n: c[2] for n, c in cols.items()}
        typed["t"] = ""
        plans = [["--group", k, "--agg", "count"] for k in names] + [
            ["--group", "g", "--agg", "count,sum:j,min:j,max:j,mean:i@2,sum:p,mean:q,min:u,max:w"], ["--group", "g,h,u", "--agg", "count,sum:i,max:p"],
            ["--group", "p,q", "--agg", "count,sum:g"], ["--group", "j", "--agg", "count,sum:j", "--sort", "-count", "--top", "4"], ["--group", "u,x", "--agg", "count,sum:w"],
            ["--group", "g:dec(1)", "--agg", "count,sum:g:dec(1),sum:p:dec(3)"], ["--group", "h:dec(2),p:dec(3)", "--agg", "count,sum:i"], ["--group", "h", "--agg", "sum:i:dec(2),max:g:dec(1),min:p:dec(3)"], ["--group", "h", "--agg", "count,distinct:g,sum:g"], ["--group", "i", "--agg", "sum:j", "--where", "g > 0"],
            ["--agg", "count,sum:i,min:q,max:p,mean:j@1"], ["--group", "t", "--agg", "count,sum:j,max:p"], ["--group", "t,g", "--agg", "count,min:q"], ["--group", "g,h,i,u,w,p,q,j", "--agg", "count", "--top", "5"]]
        for how in (dict(compression="snappy", store_decimal_as_integer=True), dict(compression="none", use_dictionary=False, data_page_size=600, row_group_size=200, store_decimal_as_integer=True),
                    dict(compression="gzip", data_page_version="2.0", row_group_size=333)):
            self.write("f.parquet", table, **how)
            for plan in plans:
                want = list(plan)
                for k in range(1, len(plan)):
                    items = plan[k].split(",")
                    if plan[k - 1] == "--group":
                        items = [x + typed[x] if x in typed else x for x in items]
                    elif plan[k - 1] == "--agg":
                        items = [x + typed[x.split(":")[1]] if x.count(":") == 1 and "@" not in x and x.split(":")[1] in typed else x for x in items]
                    elif plan[k - 1] == "--where":
                        items = [re.sub(r"^(\w+) ", lambda m: m.group(1) + typed[m.group(1)] + " ", x) for x in items]
                    want[k] = ",".join(items)
                with self.subTest(how=how, plan=plan):
                    for shape in (["--format", "csv"], ["--format", "jsonl"]):
                        a = self.go(*plan, *shape, "f.parquet")
                        b = run(*self.root, *want, *shape, "f.csv")
                        self.assertEqual(same(a), same(b), want)
                        self.assertEqual(a.status, 0, a)
        # a null in a column read so is the refusal it is in the text
        self.write("n.parquet", pa.table({"g": pa.array([1, None, 2], pa.int32()), "v": pa.array([5, 6, None], pa.int64())}))
        for plan, column, row in ((["--group", "g", "--agg", "count"], "g", 2), (["--group", "g", "--agg", "sum:v"], "g", 2), (["--agg", "count,sum:v"], "v", 3)):
            with self.subTest(plan):
                r = self.go(*plan, "n.parquet")
                self.assertEqual((r.status, r.first_rule(), r.error()["detail"]), (8, "parse.parquet-null", {"path": "n.parquet", "row": row, "column": column}))

    def test_a_text_key_grouped_by_its_dictionary_index_answers_what_its_text_answers(self):
        # a plan of one text group column and aggregates of integers counts a row group's rows by the key's dictionary index and adds
        # them to their groups once an index (docs/parquet.md section 3): many row groups, batches and dictionary sizes, a dictionary that
        # is given up for plain pages, keys with a comma or a line feed, and the bounds, held to the CSV of the same cells
        import decimal
        rng = random.Random(20261216)
        rows = 9000
        words = ["k%d" % i for i in range(300)] + ["a,b", "two\nlines", 'say "x"', ""]
        def key(r):
            # few keys in the first row groups and more after, so the counts are made larger as the file is read
            return rng.choice(words[:5] if r < 2500 else words)
        arrays = {"c": pa.array([key(r) for r in range(rows)]), "v": pa.array([rng.randrange(-2 ** 40, 2 ** 40) for _ in range(rows)], pa.int64()),
                  "w": pa.array([rng.randrange(-90, 90) for _ in range(rows)], pa.int16()), "p": pa.array([decimal.Decimal(rng.randrange(-9999, 9999)).scaleb(-2) for _ in range(rows)], pa.decimal128(9, 2))}
        table = pa.table(arrays)
        cells = [[table.column(n)[r].as_py() for n in ("c", "v", "w")] + [str(table.column("p")[r].as_py())] for r in range(rows)]
        self.s.write("f.csv", as_csv(["c", "v", "w", "p"], [[str(x) for x in row] for row in cells]))
        plans = [["--group", "c", "--agg", "count"], ["--group", "c", "--agg", "count,sum:v,min:v,max:v,mean:w@1,sum:p,max:p,min:w"], ["--group", "c", "--agg", "sum:v", "--sort", "-sum:v", "--top", "4"],
                 ["--group", "c", "--agg", "count", "--max-groups", "200"], ["--group", "c", "--agg", "count,sum:w", "--max-rows", "6000"], ["--group", "c", "--agg", "count,min:c"],
                 ["--group", "c", "--agg", "count,sum:v:dec(1)"], ["--group", "c", "--agg", "count,distinct:w"]]
        typed = {"v": ":int", "w": ":int", "p": ":dec(2)", "c": ""}
        for how in (dict(compression="snappy", row_group_size=700), dict(compression="none", row_group_size=4000, data_page_size=300, write_batch_size=50),
                    dict(compression="gzip", row_group_size=3000, dictionary_pagesize_limit=600, write_batch_size=20, data_page_version="2.0"), dict(compression="snappy", use_dictionary=False, row_group_size=2000)):
            self.write("f.parquet", table, store_decimal_as_integer=True, **how)
            for plan in plans:
                want = list(plan)
                k = plan.index("--agg") + 1
                want[k] = ",".join(x + typed[x.split(":")[1]] if x.count(":") == 1 and "@" not in x and x.split(":")[0] != "distinct" else x for x in plan[k].split(","))
                if "mean:w@1" in want[k]:
                    want[k] = want[k].replace("mean:w@1", "mean:w:int@1")
                for shape in (["--format", "csv"], ["--format", "jsonl"], []):
                    with self.subTest(how=how, plan=plan, shape=shape):
                        a = self.go(*plan, *shape, "f.parquet")
                        b = run(*self.root, *want, *shape, "f.csv")
                        self.assertEqual(same(a), same(b), want)
        # a null in the key or in an aggregate is the refusal it is row by row, at its row
        t = pa.table({"c": pa.array(["a"] * 1500 + [None] + ["b"] * 10), "v": pa.array(list(range(1511)), pa.int64())})
        self.write("n.parquet", t, row_group_size=1000)
        r = self.go("--group", "c", "--agg", "count,sum:v", "n.parquet")
        self.assertEqual((r.status, r.first_rule(), r.error()["detail"]), (8, "parse.parquet-null", {"path": "n.parquet", "row": 1501, "column": "c"}))
        t = pa.table({"c": pa.array(["a", "b"] * 900), "v": pa.array([None if i == 1700 else i for i in range(1800)], pa.int64())})
        self.write("n.parquet", t, row_group_size=1000)
        r = self.go("--group", "c", "--agg", "count,sum:v", "n.parquet")
        self.assertEqual((r.status, r.first_rule(), r.error()["detail"]), (8, "parse.parquet-null", {"path": "n.parquet", "row": 1701, "column": "v"}))

    def test_an_integer_key_grouped_by_its_value_in_its_row_group_answers_what_its_text_answers(self):
        # a plan of one integer group column read as its integer counts a row group's rows by the key's value less the row group's least, when
        # its writer wrote a least and a most fewer than 65,536 apart, and adds them to their groups once a value (docs/parquet.md section 3):
        # widths, signs, a decimal key, row groups whose span is too wide or has no statistics, nulls, the bounds and threads, held to the CSV of
        # the same cells with the key typed
        import decimal
        rng = random.Random(20261219)
        rows = 9000
        def few(r):
            return rng.randrange(-3, 4) if r < 2500 else rng.randrange(-300, 300)
        arrays = {"k8": pa.array([few(r) // 3 for r in range(rows)], pa.int8()), "k32": pa.array([few(r) * 7 + 1000 for r in range(rows)], pa.int32()),
                  "u16": pa.array([few(r) + 300 for r in range(rows)], pa.uint16()),
                  # a span past 65,536 in the row groups after the first few: those are read row by row
                  "k64": pa.array([few(r) * (1 if r < 4000 else 10 ** 9) for r in range(rows)], pa.int64()),
                  "d": pa.array([decimal.Decimal(few(r)).scaleb(-2) for r in range(rows)], pa.decimal128(9, 2)),
                  "v": pa.array([rng.randrange(-2 ** 40, 2 ** 40) for _ in range(rows)], pa.int64()), "w": pa.array([rng.randrange(-90, 90) for _ in range(rows)], pa.int16())}
        table = pa.table(arrays)
        names = list(arrays)
        cells = [[str(table.column(n)[r].as_py()) for n in names] for r in range(rows)]
        self.s.write("f.csv", as_csv(names, cells))
        typed = {"k8": ":int", "k32": ":int", "u16": ":int", "k64": ":int", "d": ":dec(2)", "v": ":int", "w": ":int"}
        plans = []
        for key in ("k8", "k32", "u16", "k64", "d"):
            plans += [["--group", key, "--agg", "count"], ["--group", key, "--agg", "count,sum:v,min:v,max:v,mean:w@1,min:w"]]
        plans += [["--group", "k32", "--agg", "sum:v", "--sort", "-sum:v", "--top", "4"], ["--group", "k64", "--agg", "count", "--max-groups", "200"],
                  ["--group", "k32", "--agg", "count,sum:w", "--max-rows", "6000"], ["--group", "k32", "--agg", "count", "--max-state-bytes", "900"],
                  ["--group", "u16", "--agg", "count,sum:w", "--threads", "3", "--parallel-min-bytes", "0"], ["--group", "k8", "--agg", "count,distinct:w"],
                  # a key typed other than its file's is read as text, and grouped row by row
                  ["--group", "k32:dec(1)", "--agg", "count,sum:v"], ["--group", "k32:dec(1)", "--agg", "count,sum:v", "--threads", "3", "--parallel-min-bytes", "0"]]
        def written(plan):
            want = list(plan)
            g = plan.index("--group") + 1
            want[g] = plan[g] if ":" in plan[g] else plan[g] + typed[plan[g]]
            k = plan.index("--agg") + 1
            want[k] = ",".join(x + typed[x.split(":")[1]] if x.count(":") == 1 and "@" not in x and x.split(":")[0] != "distinct" else x for x in plan[k].split(","))
            want[k] = want[k].replace("mean:w@1", "mean:w:int@1")
            return want
        for how in (dict(compression="snappy", row_group_size=700), dict(compression="none", row_group_size=4000, data_page_size=300, write_batch_size=50),
                    dict(compression="gzip", row_group_size=3000, write_batch_size=20, data_page_version="2.0"), dict(compression="snappy", row_group_size=2000, write_statistics=False)):
            self.write("f.parquet", table, store_decimal_as_integer=True, **how)
            for plan in plans:
                want = written(plan)
                for shape in (["--format", "csv"], ["--format", "jsonl"], []):
                    with self.subTest(how=how, plan=plan, shape=shape):
                        self.assertEqual(same(self.go(*plan, *shape, "f.parquet")), same(run(*self.root, *want, *shape, "f.csv")), want)
        # a null in the key or in an aggregate is the refusal it is row by row, at its row
        t = pa.table({"k": pa.array([1] * 1500 + [None] + [2] * 10, pa.int32()), "v": pa.array(list(range(1511)), pa.int64())})
        self.write("n.parquet", t, row_group_size=1000)
        r = self.go("--group", "k", "--agg", "count,sum:v", "n.parquet")
        self.assertEqual((r.status, r.first_rule(), r.error()["detail"]), (8, "parse.parquet-null", {"path": "n.parquet", "row": 1501, "column": "k"}))
        t = pa.table({"k": pa.array([1, 2] * 900, pa.int32()), "v": pa.array([None if i == 1700 else i for i in range(1800)], pa.int64())})
        self.write("n.parquet", t, row_group_size=1000)
        r = self.go("--group", "k", "--agg", "count,sum:v", "n.parquet")
        self.assertEqual((r.status, r.first_rule(), r.error()["detail"]), (8, "parse.parquet-null", {"path": "n.parquet", "row": 1701, "column": "v"}))
        # the least and the most of a 64-bit key, whose span is past any integer: read row by row
        t = pa.table({"k": pa.array([-2 ** 63, 2 ** 63 - 1, 0] * 500, pa.int64())})
        self.write("e.parquet", t, row_group_size=700)
        self.assertEqual(self.go("--group", "k", "--agg", "count", "--format", "csv", "e.parquet").stdout, b"k,count\n-9223372036854775808,500\n0,500\n9223372036854775807,500\n")
        # and keys a few apart at each end, grouped by their value
        t = pa.table({"k": pa.array([2 ** 63 - 1, 2 ** 63 - 5, -2 ** 63, -2 ** 63 + 3] * 300, pa.int64())})
        self.write("e.parquet", t.sort_by("k"), row_group_size=500)
        self.assertEqual(self.go("--group", "k", "--agg", "count", "--format", "csv", "e.parquet").stdout,
                         b"k,count\n-9223372036854775808,300\n-9223372036854775805,300\n9223372036854775803,300\n9223372036854775807,300\n")

    def test_a_where_of_integers_read_as_their_integers_answers_what_its_text_answers(self):
        # a `--where` whose every condition is a comparison or `in` of a column of its file's integer or decimal type reads its columns as their
        # integers and keeps or drops a batch's rows by them before they are grouped (docs/parquet.md section 3): and, or, not, the key in the
        # `--where`, a text key, every bound and threads, held to the CSV of the same cells with every column typed; a null, a long row
        import decimal
        rng = random.Random(20261220)
        rows = 9000
        def few(r):
            return rng.randrange(-3, 4) if r < 2500 else rng.randrange(-300, 300)
        arrays = {"k": pa.array([few(r) * 7 + 1000 for r in range(rows)], pa.int32()), "c": pa.array(["c%d" % rng.randrange(40) for _ in range(rows)]),
                  "v": pa.array([rng.randrange(-2 ** 40, 2 ** 40) for _ in range(rows)], pa.int64()), "w": pa.array([rng.randrange(-90, 90) for _ in range(rows)], pa.int16()),
                  "d": pa.array([decimal.Decimal(rng.randrange(-9999, 9999)).scaleb(-2) for _ in range(rows)], pa.decimal128(9, 2)),
                  "t": pa.array([rng.choice(TEXTS) for _ in range(rows)])}
        table = pa.table(arrays)
        names = list(arrays)
        cells = [[str(table.column(n)[r].as_py()) for n in names] for r in range(rows)]
        self.s.write("f.csv", as_csv(names, cells))
        typed = {"k": ":int", "v": ":int", "w": ":int", "d": ":dec(2)"}
        wheres = ["w > 0", "w >= 0 and v < 0", "w < -80 or w > 80", "not (w in (1, 2, 3))", "k = 1007", "k != 1007", "k in (993, 1000, 1014) and w <= 10",
                  "d >= 12.5", "d < 0 or w = 0", "v >= -1099511627776", "w > 1000", "k < 1000 or (w > 0 and not (d > 0))", "w >= -90 and w <= 89", "k = 1000000",
                  # `!=` on a column read after the first, at the rows the conditions before it kept (`kept_by` over sel)
                  "w >= 0 and k != 1007", "c = c3 and w != 5"]
        plans = []
        for where in wheres:
            plans += [["--where", where, "--group", "k", "--agg", "count,sum:v"], ["--where", where, "--group", "c", "--agg", "count,min:w,max:w"]]
        plans += [["--where", "w > 0", "--group", "k", "--agg", "count,sum:v", "--threads", "3", "--parallel-min-bytes", "0"],
                  ["--where", "k = 1007 or w < 0", "--group", "c", "--agg", "count", "--threads", "3", "--parallel-min-bytes", "0"],
                  ["--where", "w > 0", "--group", "k", "--agg", "count", "--max-rows", "6000"], ["--where", "w > 0", "--group", "k", "--agg", "count", "--max-groups", "20"],
                  ["--where", "w > 0", "--group", "k", "--agg", "count,sum:v", "--max-state-bytes", "900"], ["--where", "w > 0", "--group", "k", "--agg", "count,mean:v@2"],
                  ["--where", "w > 0 and t contains a", "--group", "k", "--agg", "count"], ["--where", "w:dec(1) > 0.5", "--group", "k", "--agg", "count"],
                  ["--where", "w > (k)", "--group", "k", "--agg", "count"]]
        def written(plan):
            want = list(plan)
            for flag in ("--where", "--group"):
                i = plan.index(flag) + 1
                for n in typed:
                    want[i] = re.sub(r"\b%s\b(?!:)" % n, n + typed[n], want[i])
            k = plan.index("--agg") + 1
            want[k] = ",".join(x + typed[x.split(":")[1]] if x.count(":") == 1 and "@" not in x and x.split(":")[1] in typed else x for x in plan[k].split(","))
            want[k] = want[k].replace("mean:v@2", "mean:v:int@2")
            return want
        for how in (dict(compression="snappy", row_group_size=700), dict(compression="none", row_group_size=4000, data_page_size=300, write_batch_size=50),
                    dict(compression="snappy", row_group_size=2000, write_statistics=False)):
            self.write("f.parquet", table, store_decimal_as_integer=True, **how)
            for plan in plans:
                want = written(plan)
                for shape in (["--format", "csv"], []):
                    with self.subTest(how=how, plan=plan, shape=shape):
                        self.assertEqual(same(self.go(*plan, *shape, "f.parquet")), same(run(*self.root, *want, *shape, "f.csv")), want)
        # a row longer than `--max-line-bytes` is refused where it is when every column is read as text (`:dec(0)`): a cell read bare is as long as its text
        # (`bare_width`), in every row, on the index path too
        t = pa.table({"k": pa.array([7] * 600 + [-7] * 600, pa.int32()), "w": pa.array([5] * 1100 + [-2 ** 31 + 1] + [9] * 99, pa.int64()),
                      "v": pa.array([3] * 900 + [-(10 ** 17 - 1)] + [1] * 299, pa.int64()), "d": pa.array([decimal.Decimal(-5 if r == 1150 else 5).scaleb(-4) for r in range(1200)], pa.decimal128(9, 4))})
        self.write("l.parquet", t, row_group_size=500, store_decimal_as_integer=True)
        for cap in map(str, range(1, 41)):
            for plan, text in ((["--group", "k", "--agg", "count,sum:v"], ["--group", "k:dec(0)", "--agg", "count,sum:v:dec(0)"]),
                               (["--where", "w > 0", "--group", "k", "--agg", "count,sum:v"], ["--where", "w:dec(0) > 0", "--group", "k:dec(0)", "--agg", "count,sum:v:dec(0)"]),
                               (["--where", "w != 0 or v = 1", "--group", "k", "--agg", "count"], ["--where", "w:dec(0) != 0 or v:dec(0) = 1", "--group", "k:dec(0)", "--agg", "count"]),
                               (["--where", "d > 0", "--group", "k", "--agg", "count,sum:w"], ["--where", "d:dec(5) > 0", "--group", "k:dec(0)", "--agg", "count,sum:w:dec(0)"])):
                with self.subTest(cap=cap, plan=plan):
                    self.assertEqual(same(self.go(*plan, "--max-line-bytes", cap, "--format", "csv", "l.parquet")), same(self.go(*text, "--max-line-bytes", cap, "--format", "csv", "l.parquet")))
        # the widest 64-bit integers: the least is 20 bytes of text, the most 19 (and the key 1)
        for v, fits in ((-2 ** 63, 21), (2 ** 63 - 1, 20), (-10 ** 18, 21), (10 ** 18 - 1, 19), (-1, 3), (0, 2)):
            t = pa.table({"k": pa.array([1] * 50, pa.int32()), "v": pa.array([v] * 50, pa.int64())})
            self.write("x.parquet", t)
            for plan in (["--group", "k", "--agg", "min:v"], ["--where", "v != 7", "--group", "k", "--agg", "count"]):
                with self.subTest(v=v, plan=plan):
                    self.assertEqual(self.go(*plan, "--max-line-bytes", str(fits), "x.parquet").status, 0)
                    self.assertEqual(self.go(*plan, "--max-line-bytes", str(fits - 1), "x.parquet").first_rule(), "limit.record-too-large")
        # a null in a column of the `--where` is the refusal it is row by row, at its row, kept or dropped
        for where in ("w > 0", "w < 0", "k = 5 or w > 0"):
            t = pa.table({"k": pa.array([1, 2] * 900, pa.int32()), "w": pa.array([None if i == 1700 else i % 7 - 3 for i in range(1800)], pa.int64())})
            self.write("n.parquet", t, row_group_size=1000)
            r = self.go("--where", where, "--group", "k", "--agg", "count", "n.parquet")
            with self.subTest(where=where):
                self.assertEqual((r.status, r.first_rule(), r.error()["detail"]), (8, "parse.parquet-null", {"path": "n.parquet", "row": 1701, "column": "w"}))

    def test_a_where_of_text_decided_once_a_dictionary_index_answers_what_the_csv_answers(self):
        # a condition of the `--where` on a column of text read with its dictionary indexes is decided once an index of a row group, and the batch's rows
        # kept or dropped by it before they are grouped (docs/parquet.md section 3): =, !=, <, in, contains, not, or, a typed condition on text, the key in
        # the `--where`, plain pages, a dictionary given up mid-chunk, nulls, threads and every bound, held to the CSV of the same cells
        rng = random.Random(20261221)
        rows = 9000
        words = ["c%d" % i for i in range(60)] + TEXTS + ["12", "-7", "007", "oops"]
        arrays = {"k": pa.array([rng.randrange(-3, 4) for _ in range(rows)], pa.int32()),
                  "c": pa.array([rng.choice(words[:8] if r < 3000 else words) for r in range(rows)]),
                  # many words after the first row groups: a writer gives its dictionary up there, and the pages after are plain
                  "u": pa.array([("u%d" % rng.randrange(40)) if r < 4000 else ("w%d-%s" % (r, "z" * rng.randrange(60))) for r in range(rows)]),
                  "n": pa.array([str(rng.randrange(-50, 50)) for _ in range(rows)]),
                  "v": pa.array([rng.randrange(-2 ** 40, 2 ** 40) for _ in range(rows)], pa.int64()), "w": pa.array([rng.randrange(-90, 90) for _ in range(rows)], pa.int16())}
        table = pa.table(arrays)
        names = list(arrays)
        cells = [[str(table.column(x)[r].as_py()) for x in names] for r in range(rows)]
        self.s.write("f.csv", as_csv(names, cells))
        typed = {"k": ":int", "v": ":int", "w": ":int"}
        wheres = ["c = c1", "c != c1", "c < c3", "c >= c50", "c in (c1, c2, 'b,c', '')", "c contains 1", "c not contains c", "not (c in (c4, c5))",
                  "c = c1 or w > 80", "c = c2 and k = 1", "u = u3", "u contains z", "u in (u1, u2) or c = c7", "n:int > 10", "n:int < 0 and c contains 3",
                  "c:int > 3", "c = 'say \"x\"'", "c = nothing", "k in (1, 2) and not (c = c0 or u < u2)"]
        plans = []
        for where in wheres:
            plans += [["--where", where, "--group", "k", "--agg", "count,sum:v"], ["--where", where, "--group", "c", "--agg", "count,min:w"]]
        plans += [["--where", "c = c1 or u = u5", "--group", "k", "--agg", "count,sum:v", "--threads", "3", "--parallel-min-bytes", "0"],
                  ["--where", "c contains 2", "--group", "c", "--agg", "count", "--threads", "3", "--parallel-min-bytes", "0"],
                  ["--where", "c != c1", "--group", "k", "--agg", "count", "--max-rows", "6000"], ["--where", "c != c1", "--group", "c", "--agg", "count", "--max-groups", "20"],
                  ["--where", "c != c1", "--group", "k", "--agg", "count,sum:v", "--max-state-bytes", "900"], ["--where", "c < (u)", "--group", "k", "--agg", "count"]]
        def written(plan):
            want = list(plan)
            for flag in ("--where", "--group"):
                i = plan.index(flag) + 1
                for x in typed:
                    want[i] = re.sub(r"\b%s\b(?![:\w])" % x, x + typed[x], want[i])
            j = plan.index("--agg") + 1
            want[j] = ",".join(x + typed[x.split(":")[1]] if x.count(":") == 1 and x.split(":")[1] in typed else x for x in plan[j].split(","))
            return want
        for how in (dict(compression="snappy", row_group_size=700), dict(compression="none", row_group_size=4000, data_page_size=300, write_batch_size=50, dictionary_pagesize_limit=600),
                    dict(compression="snappy", row_group_size=2000, use_dictionary=["c", "n"])):
            self.write("f.parquet", table, **how)
            for plan in plans:
                want = written(plan)
                for shape in (["--format", "csv"], []):
                    with self.subTest(how=how, plan=plan, shape=shape):
                        self.assertEqual(same(self.go(*plan, *shape, "f.parquet")), same(run(*self.root, *want, *shape, "f.csv")), want)
            # a row is refused when the text of the columns the plan reads is longer than `--max-line-bytes`, at the first such row, whether or not the
            # `--where` keeps it; else it answers what the CSV answers
            for cap in range(1, 61):
                for where, read in (("c != c1", ("k", "c", "v")), ("u contains z and c != c2", ("k", "c", "u", "v"))):
                    plan = ["--where", where, "--group", "k", "--agg", "count,sum:v", "--format", "csv"]
                    first = next((r + 1 for r in range(rows) if sum(len(cells[r][names.index(x)].encode()) for x in read) > cap), None)
                    r = self.go(*plan[:-2], "--max-line-bytes", str(cap), "f.parquet")
                    with self.subTest(how=how, cap=cap, where=where):
                        if first is None:
                            self.assertEqual(same(self.go(*plan, "--max-line-bytes", str(cap), "f.parquet")), same(run(*self.root, *written(plan), "f.csv")))
                        else:
                            self.assertEqual((r.status, r.first_rule(), r.error()["detail"].get("line")), (8, "limit.record-too-large", first))
        # a typed condition on text whose cell is not of its type is the refusal it is row by row, at its row, after many of its indexes are known
        t = pa.table({"k": pa.array([1, 2] * 900, pa.int32()), "n": pa.array([str(i % 40) for i in range(1799)] + ["oops"])})
        self.write("n.parquet", t, row_group_size=1000)
        for where in ("n:int > 10", "k = 1 or n:int < 5"):
            r = self.go("--where", where, "--group", "k", "--agg", "count", "n.parquet")
            with self.subTest(where=where):
                self.assertEqual((r.status, r.first_rule(), r.error()["detail"]["row"]), (8, "value.not-integer", 1800))
        # a row group whose dictionary has more words than are remembered (`memo_size`), and two conditions: each is decided by its own text
        q = ["q%05d" % ((i * 7919) % 20000) for i in range(20000)]
        t = pa.table({"k": pa.array([i % 3 for i in range(20000)], pa.int32()), "q": pa.array(q), "r": pa.array(list(reversed(q)))})
        self.write("q.parquet", t, row_group_size=20000, dictionary_pagesize_limit=10 ** 7)
        self.s.write("q.csv", as_csv(["k", "q", "r"], [[str(i % 3), q[i], q[19999 - i]] for i in range(20000)]))
        for where in ("q >= q19990 or r < q00004", "q = q16390 or r = q16390", "q > q16383 and r > q16383"):
            with self.subTest(where=where):
                self.assertEqual(same(self.go("--where", where, "--group", "k", "--agg", "count", "--format", "csv", "q.parquet")),
                                 same(run(*self.root, "--where", where, "--group", "k:int", "--agg", "count", "--format", "csv", "q.csv")))
        # a column compared with another, and read with its indexes for a condition of its own: the batch is read row by row
        for where in ("q = q00001 or q < (r)", "q < (r) and q != q00002"):
            with self.subTest(where=where):
                self.assertEqual(same(self.go("--where", where, "--group", "k", "--agg", "count", "--format", "csv", "q.parquet")),
                                 same(run(*self.root, "--where", where, "--group", "k:int", "--agg", "count", "--format", "csv", "q.csv")))
        # a null in a column of text of the `--where` is the refusal it is row by row, at its row
        for where in ("c = a", "c != a", "k = 5 or c contains a"):
            t = pa.table({"k": pa.array([1, 2] * 900, pa.int32()), "c": pa.array([None if i == 1700 else "ab"[i % 2] for i in range(1800)])})
            self.write("n.parquet", t, row_group_size=1000)
            r = self.go("--where", where, "--group", "k", "--agg", "count", "n.parquet")
            with self.subTest(where=where):
                self.assertEqual((r.status, r.first_rule(), r.error()["detail"]), (8, "parse.parquet-null", {"path": "n.parquet", "row": 1701, "column": "c"}))

    def test_a_grouping_on_threads_answers_what_one_core_answers(self):
        # `--threads N` reads a grouping's row groups on up to N threads and adds their groups in the file's order (docs/parquet.md section 3); a thread that meets a
        # refusal, a bound or a note, or a merge that could answer otherwise, and the file is read on one core: so every answer and every refusal is one core's
        import decimal
        rng = random.Random(20261217)
        rows = 9000
        words = ["k%d" % i for i in range(300)] + ["a,b", "two\nlines", 'say "x"', ""]
        table = pa.table({"c": pa.array([rng.choice(words[:5] if r < 2500 else words) for r in range(rows)]), "v": pa.array([rng.randrange(-2 ** 40, 2 ** 40) for _ in range(rows)], pa.int64()),
                          "w": pa.array([rng.randrange(-90, 90) for _ in range(rows)], pa.int16()), "p": pa.array([decimal.Decimal(rng.randrange(-9999, 9999)).scaleb(-2) for _ in range(rows)], pa.decimal128(9, 2)),
                          "f": pa.array([rng.randrange(-8, 8) / 3 for _ in range(rows)]), "t": pa.array([rng.choice(TEXTS) for _ in range(rows)]),
                          # 180 keys, 50 rows each: a run of row groups holds few of them, the whole file all
                          "g": pa.array(["g%d" % (r // 50) for r in range(rows)]), "z": pa.array([None if r == 7000 else r for r in range(rows)], pa.int64())})
        plans = [["--group", "c", "--agg", "count"], ["--group", "c", "--agg", "count,sum:v,min:v,max:v,mean:w@1,sum:p,max:p,min:w"], ["--group", "w", "--agg", "count,sum:v,max:p"],
                 ["--group", "c,w", "--agg", "count"], ["--group", "c", "--agg", "count,distinct:w"], ["--group", "w", "--agg", "sum:f,mean:f@3"], ["--group", "c", "--agg", "count", "--where", "v > 0"],
                 ["--group", "t", "--agg", "count,sum:w"], ["--agg", "count,sum:v,min:p"], ["--group", "c", "--agg", "sum:v", "--sort", "-sum:v", "--top", "4"],
                 ["--group", "g", "--agg", "count", "--max-groups", "100"], ["--group", "c", "--agg", "count,sum:w", "--max-rows", "6000"], ["--group", "t", "--agg", "count", "--max-line-bytes", "120"],
                 ["--group", "g", "--agg", "count", "--max-state-bytes", "600"], ["--group", "c", "--agg", "count", "--max-groups", "200"], ["--group", "c", "--agg", "sum:z"],
                 ["--group", "c", "--agg", "sum:z", "--absent", "empty", "--where", "z:int >= 0"], ["--group", "c", "--agg", "count,sum:w", "--out", "o.csv"], ["--report", "types"],
                 ["--report", "types", "--select", "c,w", "--absent", "empty"]]
        for how in (dict(compression="snappy", row_group_size=700), dict(compression="gzip", row_group_size=3000, dictionary_pagesize_limit=600, write_batch_size=20, data_page_version="2.0"),
                    dict(compression="snappy", use_dictionary=False, row_group_size=900), dict(compression="none", row_group_size=rows)):
            self.write("f.parquet", table, store_decimal_as_integer=True, **how)
            def answer(*args):
                # (with --out, what is written too: the file is made again each time)
                out = self.s.dir / "o.csv"
                if out.exists():
                    out.unlink()
                r = self.go(*args, "f.parquet")
                return same(r), out.read_bytes() if out.exists() else None
            for plan in plans:
                for shape in (["--format", "csv"], ["--format", "jsonl"], []):
                    one = answer(*plan, *shape)
                    for threads in ("2", "3", "64"):
                        with self.subTest(how=how, plan=plan, shape=shape, threads=threads):
                            self.assertEqual(answer("--threads", threads, "--parallel-min-bytes", "0", *plan, *shape), one)
        self.assertEqual(self.go("--group", "g", "--agg", "count", "--max-groups", "100", "f.parquet").first_rule(), "limit.too-many-groups")
        # a thread whose groups do not fit its room (8 MiB) is not taken, and the file is read on one core
        keys = ["%040d" % (r * 7919 % 300007) for r in range(300000)]
        self.write("k.parquet", pa.table({"k": keys, "v": pa.array(range(300000), pa.int64())}), row_group_size=50000)
        for plan in (["--group", "k", "--agg", "count,sum:v", "--max-groups", "1000000", "--top", "3"], ["--group", "k", "--agg", "count", "--max-groups", "1000000", "--sort", "-k", "--top", "2"]):
            self.assertEqual(same(self.go("--threads", "2", "--parallel-min-bytes", "0", *plan, "k.parquet")), same(self.go(*plan, "k.parquet")))
        # a file of no rows, and a file under --parallel-min-bytes
        self.write("e.parquet", table.slice(0, 0))
        for plan in (["--group", "c", "--agg", "count,sum:v"], ["--agg", "count"]):
            for extra in (["--parallel-min-bytes", "0"], []):
                self.assertEqual(same(self.go("--threads", "4", *extra, *plan, "e.parquet")), same(self.go(*plan, "e.parquet")))
        # what --explain says is what the read does
        work = self.go("--explain", "--threads", "4", "--parallel-min-bytes", "0", "--group", "c", "--agg", "count", "f.parquet").data()["explain"]["work"]
        self.assertEqual(work["threads"], {"requested": 4, "effective": 4, "reason": None})

    def test_a_row_group_passed_over_by_its_statistics_changes_no_answer(self):
        # a `--where` whose conditions no row of a row group can hold, by the least and the most value its writer wrote, passes over the row group (docs/parquet.md
        # section 3): every answer and every refusal is the one of the same file without statistics, which is read whole
        import decimal
        rng = random.Random(20261218)
        rows = 6000
        day0 = dt.date(2026, 1, 1)
        table = pa.table({"id": pa.array(range(rows), pa.int64()), "s": pa.array([r // 3 - 900 for r in range(rows)], pa.int32()),
                          "c": pa.array(["k%d" % (r % 40) for r in range(rows)]), "u": pa.array([r % 250 for r in range(rows)], pa.uint8()),
                          "p": pa.array([decimal.Decimal(r - 3000).scaleb(-2) for r in range(rows)], pa.decimal128(9, 2)),
                          "d": pa.array([day0 + dt.timedelta(days=r // 20) for r in range(rows)], pa.date32()),
                          "ts": pa.array([dt.datetime(2026, 1, 1) + dt.timedelta(seconds=37 * r) for r in range(rows)], pa.timestamp("ms")),
                          "tu": pa.array([dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc) + dt.timedelta(microseconds=999 * r) for r in range(rows)], pa.timestamp("us", tz="UTC")),
                          "f": pa.array([float("nan") if r == 3000 else r / 7 for r in range(rows)]), "q": pa.array([decimal.Decimal(r * 10 ** 20 + 7).scaleb(-3) for r in range(rows)], pa.decimal128(30, 3)),
                          # digits, but for one cell: a condition on it as an integer refuses that cell
                          "n": pa.array(["oops" if r == 3000 else str(r) for r in range(rows)]),
                          # a null in one row group, and a text far longer than the rest in another
                          "z": pa.array([None if r == 4321 else r for r in range(rows)], pa.int64()), "t": pa.array(["x" * 900 if r == 1500 else "t%d" % (r % 9) for r in range(rows)]),
                          "b": pa.array([bytes([r % 256]) * 3 for r in range(rows)], pa.binary())})
        wheres = ["id < 700", "id >= 5200", "id = 3999", "id in (5, 4400)", "id != 2", "id > 6000", "s <= -850", "s:int > 1000", "s:dec(2) > 1000", "u = 249",
                  "p > 25.5", "p:dec(2) < -29.9", "d >= 2026-10-01", "d:date < 2026-01-04", "ts >= 2026-01-03T00:00:00", "tu < 2026-01-01T00:00:00.5Z",
                  "f > 800", "f:float > 800", "c = k3", "c contains 9", "id < 700 and c = k3", "id < 700 or id > 5800", "not (id < 3000)", "id not in (1, 2)",
                  "id < (s:int)", "z >= 4000", "z:int < 1000", "id < 1000 and t contains x", "id between 3 and 9", "f:float > 0 and id < 700", "n:int >= 0 and id < 700",
                  "id < (f:float) and id < 700", "id >= 5200 and n < (s:int)", "id < (n:int) and id < 700",
                  # a row group passed over between two read by one thread
                  "id in (5, 1600)", "id in (5, 1600, 2400)",
                  # with --max-rows 2500 and 5999: a thread that passes over row groups before rows past the bound (the last thread: a later one would meet the bound)
                  "id >= 2500", "id >= 2400", "id >= 5500"]
        plans = [["--group", "c", "--agg", "count,sum:u"], ["--agg", "count,sum:id,min:p,max:d"], ["--select", "id,c,p,d,ts"], ["--select", "id,b"], ["--group", "u", "--agg", "count", "--threads", "3", "--parallel-min-bytes", "0"], ["--group", "u", "--agg", "count", "--threads", "3", "--parallel-min-bytes", "0", "--max-rows", "2500"], ["--group", "u", "--agg", "count", "--threads", "3", "--parallel-min-bytes", "0", "--max-rows", "5999"],
                 ["--select", "id", "--from", "3", "--limit", "5"], ["--group", "c", "--agg", "count", "--max-rows", "2500"], ["--select", "t,id", "--max-line-bytes", "200"],
                 ["--group", "c", "--agg", "sum:z", "--absent", "empty"], ["--select", "z"], ["--report", "types"], ["--agg", "count", "--out", "o.csv"], ["--select", "id,q,tu"]]
        every = len(wheres)
        # each comparison at each row group's first and last value, and one either side: a row group is passed over only when no row of it can hold
        edges = sorted({e + d for size in (500, 1000, 777) for g in range(1, 8) for e in (g * size - 1, g * size) for d in (-1, 0, 1)})
        for op in ("=", "!=", "<", "<=", ">", ">="):
            wheres += ["id %s %d" % (op, e) for e in edges[::3]] + ["id %s %d" % (op, e) for e in (499, 500, 501, 776, 777, 778)]
        wheres += ["id in (%d, 2)" % e for e in (499, 500, 777)] + ["s %s %d" % (op, e) for op in ("<", ">=") for e in (-734, -733, -567)]
        seen = 0
        for how in (dict(row_group_size=500), dict(row_group_size=1000, use_dictionary=False, compression="gzip"), dict(row_group_size=777, data_page_version="2.0", data_page_size=300, write_batch_size=11)):
            for name, stats in (("s.parquet", True), ("n.parquet", False)):
                self.write(name, table, store_decimal_as_integer=True, write_statistics=stats, **how)
            def answer(name, *args):
                out = self.s.dir / "o.csv"
                if out.exists():
                    out.unlink()
                return same(self.go(*args, name)), out.read_bytes() if out.exists() else None
            for where in wheres:
                for plan in (plans if wheres.index(where) < every else plans[:2]):
                    for shape in (["--format", "csv"], ["--format", "jsonl"]):
                        with self.subTest(how=how, where=where, plan=plan, shape=shape):
                            one = answer("n.parquet", "--where", where, *plan, *shape)
                            self.assertEqual(answer("s.parquet", "--where", where, *plan, *shape), one)
                            seen += one[0][0] == 0
        self.assertGreater(seen, 500)
        # a row group passed over is not read: its pages, damaged here, are not seen
        self.write("s.parquet", table, row_group_size=1000, compression="none")
        at = pq.ParquetFile(str(self.s.dir / "s.parquet")).metadata.row_group(0).column(2)
        data = bytearray((self.s.dir / "s.parquet").read_bytes())
        data[at.data_page_offset + 30] ^= 255
        (self.s.dir / "s.parquet").write_bytes(data)
        self.assertEqual(self.go("--where", "id >= 1000", "--group", "c", "--agg", "count", "--format", "csv", "s.parquet").stdout,
                         self.go("--where", "id >= 1000", "--group", "c", "--agg", "count", "--format", "csv", "n.parquet").stdout)
        self.assertEqual(self.go("--where", "id >= 999", "--group", "c", "--agg", "count", "s.parquet").first_rule(), "parse.parquet-damaged")

    def test_only_the_columns_of_the_plan_are_read(self):
        table = pa.table({"a": list(range(500)), "b": ["v%d" % i for i in range(500)]})
        self.write("f.parquet", table, compression="none", write_page_checksum=True)
        at = pq.ParquetFile(str(self.s.dir / "f.parquet")).metadata.row_group(0).column(1)
        data = bytearray((self.s.dir / "f.parquet").read_bytes())
        data[at.data_page_offset + at.total_compressed_size // 2 % 200 + 40] ^= 255
        (self.s.dir / "f.parquet").write_bytes(data)
        self.assertEqual(self.go("--agg", "count,sum:a:int", "f.parquet").data()["rows"], [["500", "124750"]])
        self.assertEqual(self.go("f.parquet").data()["row_count"], 500)
        r = self.go("--select", "b", "f.parquet")
        self.assertEqual((r.status, r.first_rule()), (8, "parse.parquet-damaged"))
        self.assertEqual((r.error()["detail"]["column"], r.error()["detail"]["reason"]), ("b", "checksum"))

    def test_a_zstandard_file_is_read_as_its_uncompressed_twin(self):
        table = pa.table({"k": ["k%d" % (i % 7) for i in range(5000)], "v": [i * 3 - 2000 for i in range(5000)], "s": ["w%d" % (i * 13 % 101) for i in range(5000)]})
        self.write("z.parquet", table, compression="zstd", row_group_size=1200)
        self.write("n.parquet", table, compression="none", row_group_size=1200)
        for plan in (["--group", "k", "--agg", "count,sum:v:int,distinct:s"], ["--where", "v>=1000", "--select", "k,v,s"], ["--rows"]):
            for threads in ("1", "4"):
                with self.subTest(plan=plan, threads=threads):
                    z, n = self.go("--threads", threads, *plan, "z.parquet").data(), self.go("--threads", threads, *plan, "n.parquet").data()
                    self.assertEqual(z, n)
                    self.assertTrue(z.get("rows") or z.get("row_count"))

    def test_what_is_not_read_is_refused_by_name(self):
        self.write("f.parquet", pa.table({"a": [1], "l": [[1]]}))
        self.write("z.parquet", pa.table({"a": [1]}), compression="brotli")
        self.s.write("not.parquet", "a,b\n1,2\n1,2\n1,2\n")
        self.s.write("small.parquet", "PAR1")
        for name, plan, rule, reason, column in (
                ("f.parquet", ["--rows"], "parse.parquet-unsupported", "nested-column", "l.list.element"), ("z.parquet", ["--select", "a"], "parse.parquet-unsupported", "unsupported-codec", "a"),
                ("not.parquet", [], "parse.parquet-damaged", "not-parquet", None), ("small.parquet", ["--select", "a"], "parse.parquet-damaged", "not-parquet", None), ("not.parquet", ["--explain"], "parse.parquet-damaged", "not-parquet", None)):
            with self.subTest(name=name, plan=plan):
                r = self.go(*plan, name)
                self.assertEqual((r.status, r.first_rule()), (8, rule), r)
                self.assertEqual((r.error()["detail"]["reason"], r.error()["detail"].get("column")), (reason, column))
        self.assertEqual(self.go("--select", "a", "f.parquet").data()["rows"], [["1"]])

    def test_what_it_does_not_go_with(self):
        self.write("f.parquet", pa.table({"a": [1]}))
        self.s.write("b.csv", "a,c\n1,2\n")
        for extra in (["--fields", "a", "--select", "a"], ["--discover"], ["--max-json-nodes", "9", "--select", "a"], ["--join", "b.csv", "--on", "a"], ["--compute", "x=a:int*2", "--format", "csv"], ["--skip-lines", "1", "--select", "a"],
                      ["--na", "x", "--select", "a"], ["--decimal", ",", "--select", "a"]):
            with self.subTest(extra):
                r = self.go(*extra, "f.parquet")
                self.assertEqual(r.status, 2, r)
        for stdin in ([], ["-"]):
            r = run(*self.root, *PQ, "--select", "a", *stdin, stdin=b"PAR1")
            self.assertEqual((r.status, r.first_rule()), (2, "args.conflict"), r)

    def test_explain_reads_the_footer(self):
        self.write("f.parquet", pa.table({"a": [1], "b": [2]}))
        size = (self.s.dir / "f.parquet").stat().st_size
        foot = struct.unpack("<I", (self.s.dir / "f.parquet").read_bytes()[-8:-4])[0]
        src = self.go("--explain", "--select", "b", "--threads", "4", "f.parquet").data()["explain"]
        self.assertEqual(src["source"], {"kind": "file", "path": "f.parquet", "reader": "file", "block_bytes": 65536, "format": "parquet", "delimiter": None, "absent": "refuse", "size": size, "header_read": True,
                                         "columns": 2, "bytes_read": foot + 8})
        self.assertEqual(src["work"]["threads"], {"requested": 4, "effective": 1, "reason": "a Parquet file is read on one core, except a grouping"})
        self.assertIn("parse.parquet-null", src["refusals"]["possible"])
        self.assertEqual(self.go("--explain", "--select", "nope", "f.parquet").first_rule(), "select.unknown-column")

    def test_a_row_past_max_line_bytes(self):
        self.write("f.parquet", pa.table({"a": ["x" * 40, "x" * 60], "b": ["y" * 40] * 2}))
        self.assertEqual(self.go("--rows", "--max-line-bytes", "100", "f.parquet").status, 0)
        r = self.go("--rows", "--max-line-bytes", "99", "f.parquet")
        self.assertEqual((r.status, r.first_rule()), (8, "limit.record-too-large"))
        self.assertEqual(self.go("--select", "a", "--max-line-bytes", "60", "f.parquet").status, 0)

    def test_out_is_the_answer(self):
        self.write("f.parquet", pa.table({"a": list(range(3000))}))
        want = self.go("--rows", "--format", "csv", "f.parquet").stdout
        self.assertEqual(self.go("--rows", "--format", "csv", "--out", "o.csv", "f.parquet").status, 0)
        self.assertEqual((self.s.dir / "o.csv").read_bytes(), want)

    def test_a_damaged_file_is_a_refusal_or_an_answer_and_never_a_trap(self):
        rng = random.Random(7)
        table, _, _ = made(rng, 120)
        tries = int(os.environ.get("PARQUET_TRIES", "250"))
        for how in (dict(compression="snappy"), dict(compression="none", use_dictionary=False)):
            self.write("f.parquet", table.drop(["l"]), **how)
            whole = (self.s.dir / "f.parquet").read_bytes()
            for _ in range(tries):
                data = bytearray(whole)
                for _ in range(rng.choice((1, 1, 2, 8))):
                    data[rng.randrange(len(data))] = rng.randrange(256)
                if rng.random() < 0.1:
                    data = data[:rng.randrange(len(data))]
                (self.s.dir / "g.parquet").write_bytes(data)
                for plan in ([], ["--rows"], ["--group", "t", "--agg", "count"]):
                    r = self.go(*plan, "--absent", "empty", "g.parquet")
                    self.assertNotIn(r.status, TRAPS, (plan, data.hex()))
                    r.doc()


def plan_of(args):
    """The call without its `--delimiter`."""
    i = args.index("--delimiter")
    return args[:i] + args[i + 2:]


if __name__ == "__main__":
    unittest.main()
