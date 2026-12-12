"""--input-format episode (docs/episode.md): every row against the independent oracle (episode_ref.py) on generated episodes, the refusals, and the flags that do not
go with it. EPISODE_DIR, when set, is a directory of real `.EP` files from cancho-os, each read through the same differential."""

import csv
import io
import os
import pathlib
import unittest

from episode_ref import COLUMNS, decode, gen_episode
from harness import Scratch, run


def rows_of(result):
    assert result.status == 0, result
    got = list(csv.reader(io.StringIO(result.stdout.decode("latin-1"))))
    return got[0], got[1:]


class Episode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = Scratch()

    @classmethod
    def tearDownClass(cls):
        cls.s.cleanup()

    def ep(self, data, *flags):
        self.s.write("t.EP", data)
        return run("--root", self.s.dir, "--input-format", "episode", *flags, "t.EP")

    def same_as_oracle(self, data, label):
        want = decode(data)
        self.assertEqual(want[0], "ok", label)
        head, rows = rows_of(self.ep(data, "--rows", "--format", "csv"))
        self.assertEqual(head, COLUMNS, label)
        self.assertEqual(rows, want[1], label)
        shape = self.ep(data).data()
        self.assertEqual((shape["headers"], shape["row_count"]), (COLUMNS, len(want[1])), label)

    def test_generated_episodes_are_the_oracles(self):
        for seed in range(60):
            self.same_as_oracle(gen_episode(seed), seed)

    def test_real_episodes_when_given(self):
        where = os.environ.get("EPISODE_DIR")
        if not where:
            self.skipTest("EPISODE_DIR is not set")
        files = sorted(pathlib.Path(where).rglob("*.EP"))
        self.assertTrue(files)
        for f in files:
            self.same_as_oracle(f.read_bytes(), str(f))

    def test_the_first_lines_words_are_on_every_row(self):
        data = b"episode 1 plan P1.PLN sha256 ab requests 1 cycles 1\nbox 0 0 0 0 0 0 0 0 0 0\n1 5 14 33 -41 44 cycle 9250 2148 2248 2348 2448 2548 ok 2172 2247 2347 2448 2548\nend plan-end cycles 1 written 1 refused 0\n"
        head, rows = rows_of(self.ep(data, "--select", "kind,source,sha256,request,goal5", "--format", "csv"))
        self.assertEqual(rows, [["episode", "P1.PLN", "ab", "1", "2548"]])

    def test_a_refused_cycle_and_no_answer(self):
        data = (b"50 60 14 33 -41 44 cycle 12350 1955 2245 2346 2450 2548 refused collision.tower 0\n"
                b"51 60 14 33 -41 44 cycle 12400 no-answer 3 bus error 7\n")
        head, rows = rows_of(self.ep(data, "--select", "status,rule,joint,read1,goal1,error", "--format", "csv"))
        self.assertEqual(rows, [["refused", "collision.tower", "0", "1955", "", ""], ["no-answer", "", "3", "", "", "bus error 7"]])

    def test_typed_questions(self):
        data = gen_episode(7, cycles=200)
        rows = decode(data)[1]
        got = self.ep(data, "--group", "status", "--agg", "count", "--format", "csv")
        want = {}
        for r in rows:
            want[r[15]] = want.get(r[15], 0) + 1
        _, out = rows_of(got)
        self.assertEqual(dict((k, int(v)) for k, v in out), want)
        top = self.ep(data, "--order-by", "-ms:int", "--top", "1", "--select", "ms", "--format", "csv")
        self.assertEqual(rows_of(top)[1], [[str(max(int(r[9]) for r in rows))]])

    def test_threads_give_the_one_core_answer(self):
        data = gen_episode(3, cycles=250)
        one = self.ep(data, "--rows", "--format", "csv")
        four = self.ep(data, "--rows", "--format", "csv", "--threads", "4", "--parallel-min-bytes", "1048576")
        self.assertEqual(one.stdout, four.stdout)

    def test_refusals(self):
        cases = [
            (b"episode 1 plan P.PLN md5 x\n", "first-line", 1),
            (b"box 1 2\nwhatever 1\n", "unknown-line", 2),
            (b"1 2 3 4 5 6 cycle 7 1 2 3 4 5 ok 1 2 3 4\n", "cycle-shape", 1),
            (b"1 2 3 4 5 6 cycle 7 1 2 3 4 5 maybe 1 2 3 4 5\n", "cycle-shape", 1),
            (b"1 2 3 4 5 6  cycle 7 1 2 3 4 5 ok 1 2 3 4 5\n", "cycle-shape", 1),
            (b"1 2 3 4 5 6 cycle 7 no-answer 3\n", "cycle-shape", 1),
            (b"1 " + b"x " * 40 + b"\n", "too-many-words", 1),
        ]
        for data, reason, line in cases:
            want = decode(data)
            self.assertEqual(want[:3], ("refuse", reason, line), data)
            got = self.ep(data)
            d = got.error()["detail"]
            self.assertEqual((got.status, got.first_rule(), d["reason"], d["line"], d["row"]), (8, "parse.episode-line", reason, line, want[3]), data)
            self.assertEqual(d["near"], data.split(b"\n")[line - 1][:64].decode(), data)

    def test_flags_that_do_not_go_with_it(self):
        for flags in (["--fields", "a"], ["--absent", "empty"], ["--discover"], ["--compute", "x=ms:int+1"], ["--join", "t.EP", "--on", "ms"]):
            got = self.ep(b"box 1\n", *flags)
            self.assertEqual((got.status, got.first_rule()), (2, "args.conflict"), flags)

    def test_standard_input_is_the_files_answer(self):
        data = gen_episode(11)
        self.s.write("t.EP", data)
        a = run("--root", self.s.dir, "--input-format", "episode", "--rows", "--format", "csv", "t.EP")
        b = run("--input-format", "episode", "--rows", "--format", "csv", stdin=data)
        self.assertEqual(a.stdout, b.stdout)


if __name__ == "__main__":
    unittest.main()
