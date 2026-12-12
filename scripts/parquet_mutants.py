#!/usr/bin/env python3
"""Mutation check of the Parquet reader's loop and of what is said of it (docs/parquet.md), against tests/conformance/test_parquet.py. The decoding is cancho-parquet's, whose own mutants are there.

    python3 scripts/parquet_mutants.py [name-substring ...]
    python3 scripts/parquet_mutants.py --check        # every site still matches (no build)

A mutant is killed when a test fails or the build refuses it. See mutlib.py.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mutlib  # noqa: E402

TESTS = ["test_parquet"]

MUTANTS = [
    ("a null is read as an empty cell", "pqread.cho", "== 1 && absent == 0 && shape < 70 {", "== 1 && absent == 7 && shape < 70 {"),
    ("--absent empty refuses a null", "pqread.cho", "== 1 && absent == 0 && shape < 70 {", "== 1 && absent < 2 && shape < 70 {"),
    ("a cell with the delimiter in it is written bare", "pqread.cho", "if index_of_byte(text, byte_of(delim)) >= 0 || ", "if "),
    ("a cell with a line feed in it is written bare", "pqread.cho", " || index_of_byte(text, byte_of(10)) >= 0 {", " {"),
    ("every column is read", "pqread.cho", "        which[c] = 0;\n        c = c + 1;", "        which[c] = 1;\n        c = c + 1;"),
    ("the columns of a selection are not asked for", "pqread.cho", "            which[sel[k]] = 1;", "            which[sel[0]] = 1;"),
    ("a row is as long as it likes", "pqread.cho", "if shape < 70 && size > cap {", "if shape < 70 && size > cap + 1 {"),
    ("a column that is not read is found when its page is", "pqread.cho", "                        let why = reader.readable(m, wanted_columns[i]);", "                        let why = 0;"),
    ("the shape has no bound", "pqread.cho", "            if a[engine.k_records()] > most {", "            if false {"),
    ("the first row of a batch is every row's", "pqread.cho", "let first = 3 * row * n;", "let first = 0;"),
    ("a held row is not split again", "pqread.cho", "(sorting || shape == 1) {", "(shape == 1) {"),
    ("the footer is not counted", "pqread.cho", "    return 8 + n;", "    return n;"),
    ("a damaged footer is an empty table", "pqread.cho", "        if broken != 0 {", "        if broken == 99 {"),
    ("an encrypted or unread thing is called damage", "pqread.cho", "why == fault.repeated() || ", ""),
    ("the refusal does not name the column", "finish.cho", "    if c.err_col >= 0 {\n        w = fail.detail_text(heap, w, \"column\"", "    if c.err_col >= 999 {\n        w = fail.detail_text(heap, w, \"column\""),
    ("standard input is taken", "jflags.cho", "    if stdin {\n        e = flags.problem(heap, e, \"args.conflict\", \"a Parquet file", "    if false {\n        e = flags.problem(heap, e, \"args.conflict\", \"a Parquet file"),
    ("--fields is ignored", "jflags.cho", "if has_fields || has_nodes || has_discover || has_lines || has_paths {\n            e = flags.problem(heap, e, \"args.conflict\", \"a Parquet", "if has_nodes || has_discover || has_lines || has_paths {\n            e = flags.problem(heap, e, \"args.conflict\", \"a Parquet"),
    ("--explain does not say it is read on one core", "explain.cho", "        } else if as_json && pqread.is_it(args, parsed) {\n            why =", "        } else if false {\n            why ="),
]

if __name__ == "__main__":
    sys.exit(mutlib.main(MUTANTS, TESTS, sys.argv[1:]))
