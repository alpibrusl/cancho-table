"""`--input-format parquet` (docs/parquet.md): a Parquet file is the table that the CSV file of the same cells is.

The oracle is the CSV reader, which the rest of this suite holds to Python's: PyArrow writes a table, Python writes its cells as CSV, and every plan has to answer the same bytes over both. What has no
CSV to be compared with (a null, a damaged file, a column that is not read, the memory) is stated here.
"""

import csv
import io
import json
import os
import random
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
]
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
            for plan in PLANS:
                for shape in SHAPES:
                    if plan in ([], ["--max-rows", "50"]) and shape:
                        continue
                    every = not plan or plan[0] in ("--rows", "--max-rows", "--order-by", "--where") and "--select" not in plan
                    name = "f.parquet" if every else "l.parquet"
                    asked = [a % name if "%s" in a else a for a in plan] + shape
                    want = [a % "f.csv" if "%s" in a else a for a in plan] + shape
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

    def test_what_is_not_read_is_refused_by_name(self):
        self.write("f.parquet", pa.table({"a": [1], "l": [[1]]}))
        self.write("z.parquet", pa.table({"a": [1]}), compression="zstd")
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
        self.assertEqual(src["work"]["threads"], {"requested": 4, "effective": 1, "reason": "a Parquet file is read on one core"})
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
