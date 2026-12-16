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
    ("a row is as long as it likes", "pqread.cho", "if shape < 70 && size > cap {\n                                            shape = 7;", "if shape < 70 && size > cap + 1 {\n                                            shape = 7;"),
    ("a column that is not read is found when its page is", "pqread.cho", "                        let why = reader.readable(m, wanted_columns[i]);", "                        let why = 0;"),
    ("the shape has no bound", "pqread.cho", "            if a[engine.k_records()] > most {", "            if false {"),
    ("the first row of a batch is every row's", "pqread.cho", "    let first = 3 * row * n;\n    var shape = 0;", "    let first = 0;\n    var shape = 0;"),
    ("a held row is not split again", "pqread.cho", "(sorting || shape == 1) {", "(shape == 1) {"),
    ("the footer is not counted", "pqread.cho", "    return 8 + n;", "    return n;"),
    ("a damaged footer is an empty table", "pqread.cho", "        if broken != 0 {", "        if broken == 99 {"),
    ("an encrypted or unread thing is called damage", "pqread.cho", "why == fault.repeated() || ", ""),
    ("the refusal does not name the column", "finish.cho", "    if c.err_col >= 0 {\n        w = fail.detail_text(heap, w, \"column\"", "    if c.err_col >= 999 {\n        w = fail.detail_text(heap, w, \"column\""),
    ("standard input is taken", "jflags.cho", "    if stdin {\n        e = flags.problem(heap, e, \"args.conflict\", \"a Parquet file", "    if false {\n        e = flags.problem(heap, e, \"args.conflict\", \"a Parquet file"),
    ("--fields is ignored", "jflags.cho", "if has_fields || has_nodes || has_discover || has_lines || has_paths {\n            e = flags.problem(heap, e, \"args.conflict\", \"a Parquet", "if has_nodes || has_discover || has_lines || has_paths {\n            e = flags.problem(heap, e, \"args.conflict\", \"a Parquet"),
    ("--explain does not say it is read on one core", "explain.cho", "        } else if as_json && pqread.is_it(args, parsed) && mode != 2 {\n            why =", "        } else if false {\n            why ="),
    # a column named with no type takes the file's (docs/parquet.md section 1)
    ("the file's types are not read", "table.cho", "    if inp.jsonl && pqread.is_it(args, parsed) {\n        // a Parquet file says", "    if false {\n        // a Parquet file says"),
    ("--where takes no type from the file", "expr.cho", "    if written == 0 && kind != 1 {", "    if false {"),
    ("contains takes the file's type", "expr.cho", "    if written == 0 && kind != 1 {", "    if written == 0 {"),
    ("the right column of a comparison takes no type from the file", "expr.cho", "            if written2 == 0 {", "            if false {"),
    ("--group takes no type from the file", "flags.cho", "                if t == 0 {\n                    // a column with no type", "                if false {\n                    // a column with no type"),
    ("--order-by takes no type from the file", "flags.cho", "            if f / 2 == 0 {", "            if false {"),
    ("--agg takes no type from the file", "agg.cho", "                if kind == 0 {\n                    // a column with no type", "                if false {\n                    // a column with no type"),
    ("a written type loses to the file's", "flags.cho", "            if f / 2 == 0 {", "            if true {"),
    ("a place names the column before it", "query.cho", "            return vec.get(q.dtypes, 2 * (position - 1) + 1);", "            return vec.get(q.dtypes, 2 * position + 1);"),
    # (a name twice in the header taking a type is not a mutant: such a name is refused, column.ambiguous, before a type is used; tests/conformance/test_parquet.py checks the refusal)
    ("an unsigned 64-bit integer is :int", "pqread.cho", "    if kind == meta.unsigned() && meta.of(m, c, 7) < 64 {", "    if kind == meta.unsigned() {"),
    ("a decimal is a scale off", "pqread.cho", "        return 2 + meta.of(m, c, 7);", "        return 3 + meta.of(m, c, 7);"),
    ("a decimal past scale 18 is typed", "pqread.cho", "meta.of(m, c, 7) >= 0 && meta.of(m, c, 7) <= 18 {", "meta.of(m, c, 7) >= 0 {"),
    ("a timestamp not in UTC is :timestamp", "pqread.cho", "        if meta.of(m, c, 8) == 1 {\n            return 23;", "        if true {\n            return 23;"),
    ("a timestamp in nanoseconds is typed", "pqread.cho", "if kind == meta.stamp() && meta.of(m, c, 7) <= 1000000 {", "if kind == meta.stamp() {"),
    ("a column of nulls alone is typed", "pqread.cho", "    if kind != meta.stamp() && meta.of(m, c, 8) == 1 {", "    if false {"),
    ("a float is text", "pqread.cho", "    if kind == meta.floating() {\n        return 21;", "    if kind == meta.floating() {\n        return 0;"),
    ("the statement of --explain reads the where without the types", "qsql.cho", "orparse.read_tree(heap, query.copy_defaults(heap, query.empty(heap), tree), ", "orparse.read_tree(heap, query.empty(heap), "),
    ("a group the file types has no statement", "qsql.cho", " && query.gkind_raw_at(tree, j) != query.default_at(tree, query.group_base(tree) + j) {", " {"),
    # a sorted row moves every field (jrec.csv_record): the columns the plan does not read must be 0, 0, 0 again
    ("the fields a sorted row moved are kept", "pqread.cho", "                                        if rebuilt {\n", "                                        if false {\n"),
    # an integer of the file's own type read with no text (docs/parquet.md section 3): the choice (pqread.bare_of), the cells, and agg's reads of them
    # (not mutants, because each is held twice and the answer is the same without one: a `distinct` makes `fast_ok` false, so no column is
    # read bare; `reader.open_bare` asks `bare_kind` again; and a plan with a `--where` reads bare only the columns it does not compare,
    # whose cells `agg.add` reads through `typed_cell`)
    ("a group key of another type is read bare", "pqread.cho", "                    ok = ok && query.gkind_raw_at(tree, k - base) == kind;", "                    ok = ok;"),
    ("an aggregate of another type is read bare", "pqread.cho", "                            if function == 4 || query.agg_at(tree, a, 2) != kind {", "                            if function == 4 {"),
    ("a bare value is one more", "pqread.cho", "            cell[c] = vals[row * n + k];", "            cell[c] = vals[row * n + k] + 1;"),
    ("a bare value is the next column's", "pqread.cho", "            cell[c] = vals[row * n + k];", "            cell[c] = vals[row * n + (k + 1) % n];"),
    ("a row made a CSV record again loses its bare values", "pqread.cho", "            cell[c + 2] = 2;\n        }\n        q = q + 1;", "            cell[c + 2] = 0;\n        }\n        q = q + 1;"),
    ("a bare key is one more on the fast path", "agg.cho", "            contents(g.memo)[memo_size() + 7 + j] = first;", "            contents(g.memo)[memo_size() + 7 + j] = first + 1;"),
    ("a bare aggregate is one more on the fast path", "agg.cho", "                    v = cells[3 * column];\n                    bad = 0;", "                    v = cells[3 * column] + 1;\n                    bad = 0;"),
    ("a bare cell is read as its text where a group begins", "agg.cho", "    if quoted == 2 {\n        return (first, 0, scr);", "    if quoted == 99 {\n        return (first, 0, scr);"),
    # a text key grouped by its dictionary index (pqread.by_index, index_scan, index_add, index_flush; agg.add_more, has_room)
    ("the rows after an index's first are counted once more", "pqread.cho", "agg.add_more(groups, tree, entries[k], seen[k] - 1,", "agg.add_more(groups, tree, entries[k], seen[k],"),
    ("the low half of a sum loses a bit", "pqread.cho", "part[q] = part[q] + (v & 0xffffffff);", "part[q] = part[q] + (v & 0xfffffff);"),
    ("the least of an index is its most", "pqread.cho", "                    if v < part[q + 2] {", "                    if v > part[q + 2] {"),
    ("the new indexes of a batch are those since the row group began", "pqread.cho", "                                    met_before = met;\n", ""),
    ("a key with no index is grouped by index", "pqread.cho", "        if k < 0 {\n            return 0 - 1;\n        }\n        if k + 1 > most {", "        if k + 1 > most {"),
    ("a null aggregate cell is grouped by index", "pqread.cho", "            if aggs[g] >= 0 && at[3 * (row * n + aggs[g]) + 2] != 2 {", "            if false {"),
    ("a new row group keeps the counts of the last", "pqread.cho", "                            if place >= 0 && going && count > 0 && rr.group != in_group {", "                            if false {"),
    ("larger arrays forget what was counted", "pqread.cho", "                                    // larger arrays: what the row group counted so far is added first, and its rows are counted again from here\n                                    if a[engine.k_abort()] == 0 {", "                                    // larger arrays: what the row group counted so far is added first, and its rows are counted again from here\n                                    if false {"),
    ("a row added later is not counted as read", "pqread.cho", "                                    a[engine.k_records()] = a[engine.k_records()] + 1;\n                                } else {", "                                    a[engine.k_records()] = a[engine.k_records()] + 0;\n                                } else {"),
    ("the high half of a sum is not added", "agg.cho", "vec.get(g.acc, at + 1 + na + k) + part[4 * k + 1]);", "vec.get(g.acc, at + 1 + na + k) + 0);"),
    ("the most of the rest is their least", "agg.cho", "        } else if function == 3 && part[4 * k + 3] > now {\n            vec.set(g.acc, at + 1 + k, part[4 * k + 3]);", "        } else if function == 3 && part[4 * k + 2] > now {\n            vec.set(g.acc, at + 1 + k, part[4 * k + 2]);"),
    # a grouping on threads (pqread.threaded, pfan, pwork): each is noticed by test_a_grouping_on_threads_answers_what_one_core_answers. (Not mutants, because the
    # answer is the same without them: the size of the file against --parallel-min-bytes; a thread asked to add in place, `engine.fast_ok`, which only makes it faster;
    # and `--order-by` and `--report`, which are refused with a grouping, args.conflict.)
    ("a thread counts its rows from none", "pqread.cho", "                t[engine.k_records()] = base;", "                t[engine.k_records()] = 0;"),
    ("a merge that could answer otherwise is taken", "pqread.cho", "                if refused != 0 {\n                    ok = false;", "                if false {\n                    ok = false;"),
    ("a thread that met a refusal is taken", "pqread.cho", "if t[engine.k_abort()] == 0 && t[engine.k_stop()] == 0 && ", "if t[engine.k_stop()] == 0 && "),
    ("a thread past --max-rows is taken", "pqread.cho", " && t[engine.k_capped()] == 0 && t[engine.k_more()]", " && t[engine.k_more()]"),
    ("a thread whose groups did not fit is taken", "pqread.cho", "            if made < 0 {\n                clean = 0;", "            if false {\n                clean = 0;"),
    ("the first row group is read by none", "pqread.cho", "            let first = ng * k / n;", "            let first = ng * k / n + 1;"),
    ("the last row group is not read", "pqread.cho", "        p[2 * n] = ng;", "        p[2 * n] = ng - 1;"),
    ("a thread is not told of the --where", "pqread.cho", "                            if filtering {\n                                p[15] = 1;", "                            if false {\n                                p[15] = 1;"),
    ("a thread's counts by index are not added when its row group ends", "pqread.cho", "                            met = 0;\n                            in_group = rr.group;", "                            in_group = rr.group;"),
    ("a thread's counts by index are dropped when its arrays grow", "pqread.cho", "                                met = 0;\n                                unbox_slice(w.heap, seen);", "                                unbox_slice(w.heap, seen);"),
    ("a thread with a null is taken as it is", "pqread.cho", "                                if shape > 1 {\n                                    t[engine.k_abort()] = shape;", "                                if shape > 99 {\n                                    t[engine.k_abort()] = shape;"),
    ("--explain says a grouping is read on one core", "explain.cho", "pqread.is_it(args, parsed) && mode != 2 {", "pqread.is_it(args, parsed) {"),
    # an integer key grouped by its value less its row group's least (`key_range`, `index_scan`): each is noticed by the integer key's test
    ("a key not read as its integer is grouped by its value", "pqread.cho", " || !text && bare[place] != 1 {", " {"),
    ("an integer key is read as a dictionary's index", "pqread.cho", "                        if place >= 0 && query.gkind_raw_at(tree, 0) == 0 {\n                            borrow mut bare as &!bw in {", "                        if place >= 0 {\n                            borrow mut bare as &!bw in {"),
    ("an integer key is taken for a text key", "pqread.cho", "                    let ints = place >= 0 && query.gkind_raw_at(tree, 0) != 0;", "                    let ints = false;"),
    ("a thread takes an integer key for a text key", "pqread.cho", "    let ints = place >= 0 && contents(w.bare)[place] == 1;", "    let ints = false;"),
    ("a null key is grouped by its value", "pqread.cho", "            if at[3 * (row * n + place) + 2] != 2 || k < lo || k > lo + (span - 1) {", "            if k < lo || k > lo + (span - 1) {"),
    ("a key is not shifted by its row group's least", "pqread.cho", "            if span >= 0 {\n                k = k - lo;\n            }", "            if false {\n                k = k - lo;\n            }"),
    ("an integer key's group is looked up as text", "pqread.cho", "        if span >= 0 {\n            let (g2, entry) = agg.entry_of_int", "        if false {\n            let (g2, entry) = agg.entry_of_int"),
    ("the span is subtracted before it is compared", "pqread.cho", "    if hi < lo || lo <= 9223372036854775807 - 65536 && hi > lo + 65535 {", "    if hi < lo || hi - lo > 65535 {"),
    ("the end of a bare cell less its value is taken", "agg.cho", "            let first = cells[3 * column];\n            if cells[3 * column + 2] == 2 {", "            let first = cells[3 * column];\n            let n0 = cells[3 * column + 1] - first;\n            if cells[3 * column + 2] == 2 {"),
    # (not mutated: whether the least and most were written, and the bound of 65,536: an index is checked against them row by row, so they bound the time and
    # memory of the read and not its answer)
    # a `--where` of integers read as their integers (`holds_value`, `kept_rows`), and a cell read bare as long as its text (`bare_width`, `too_long`): each is
    # noticed by the test of a `--where` of integers
    ("a value is compared as another operator", "expr.cho", "    return against(plan, query.cond_at(plan, k, 0), query.cond_at(plan, k, 2),", "    return against(plan, query.cond_at(plan, k, 0), 0,"),
    ("an in holds of its first value only", "expr.cho", "query.cond_at(plan, k, 4), query.cond_at(plan, k, 5), v);", "query.cond_at(plan, k, 4), 1, v);"),
    ("a bare cell is compared as text", "expr.cho", "        if cells[3 * column + 2] == 2 {\n            verdict = holds_value(plan, k, first);\n        } else if cells[3 * column + 2] == 1 && index_of_byte(record[first..last], byte_of(34)) >= 0 {\n            borrow mut scr as &!sw in {\n                buffer.clear(sw);\n            }\n            scr = query.unquote(heap, scr, record[first..last]);\n            borrow scr as &sr in {\n                verdict = holds(plan, k, buffer.bytes(sr));\n            }\n        } else {\n            verdict = holds(plan, k, record[first..last]);\n        }\n        if verdict != 1 {", "        if cells[3 * column + 2] == 1 && index_of_byte(record[first..last], byte_of(34)) >= 0 {\n            borrow mut scr as &!sw in {\n                buffer.clear(sw);\n            }\n            scr = query.unquote(heap, scr, record[first..last]);\n            borrow scr as &sr in {\n                verdict = holds(plan, k, buffer.bytes(sr));\n            }\n        } else {\n            verdict = holds(plan, k, record[first..last]);\n        }\n        if verdict != 1 {"),
    ("a condition of any type is read bare", "pqread.cho", " && (ck == 0 || ck == 2) && query.cond_at(tree, cond, 1) == kind;", " && (ck == 0 || ck == 2);"),
    ("a comparison of two columns reads the first bare", "pqread.cho", " && (ck == 0 || ck == 2) && query.cond_at(tree, cond, 1) == kind;", " && query.cond_at(tree, cond, 1) == kind;"),
    ("a null in a --where's column is taken as its value", "pqread.cho", "                if at[3 * cell + 2] == 2 {\n                    said = expr.holds_value", "                if at[3 * cell + 2] == 2 || bare[place[c]] == 1 {\n                    said = expr.holds_value"),
    ("a branch program is read as and", "pqread.cho", "        let flowed = query.flowed(tree);", "        let flowed = false;"),
    ("a row the --where drops is added", "pqread.cho", "        if masked && keep[row] == 0 {", "        if false && keep[row] == 0 {"),
    ("a thread keeps every row", "pqread.cho", "contents(kr2), filtering);\n                                                }", "contents(kr2), false);\n                                                }"),
    ("a bare cell has no bytes", "pqread.cho", "            size = size + bare_width(vals[row * n + k], scale_of(m, wanted_columns[k]));", "            size = size + 0;"),
    ("a row on the index path is not measured", "pqread.cho", "        if !room && too_long(at, vals, row, n, which, m, cap, room) {\n            return 0 - 1;", "        if false {\n            return 0 - 1;"),
    ("every batch is roomy", "pqread.cho", "    return len(batch) + 24 * n <= cap;", "    return len(batch) <= cap;"),
    ("a row is measured at the most a bare cell can be", "pqread.cho", "    if text + 24 * bares <= cap {\n        return false;\n    }\n    i = 0;", "    if text + 24 * bares <= cap {\n        return false;\n    }\n    i = n;"),
    ("a negative value has no sign", "pqread.cho", "        // (the magnitude less one, which every 64-bit integer has)\n        sign = 1;", "        // (the magnitude less one, which every 64-bit integer has)\n        sign = 0;"),
    ("a power of ten less one is its digits", "pqread.cho", "    if v < 0 && d < 19 && u == p - 1 {", "    if false && d < 19 && u == p - 1 {"),
    ("a decimal has no point", "pqread.cho", "            d = scale + 1;\n        }\n        d = d + 1;", "            d = scale + 1;\n        }"),
    ("a decimal less than one has no zero", "pqread.cho", "        if d <= scale {\n            d = scale + 1;\n        }", "        if d < scale {\n            d = scale;\n        }"),
    ("a decimal's scale is not read", "pqread.cho", "    if meta.of(m, c, 6) == meta.decimal() {\n        return meta.of(m, c, 7);", "    if false {\n        return meta.of(m, c, 7);"),
    # a `--where` of `and` alone decided a condition at a time over the batch (`kept_rows`): each is noticed by the tests of a `--where` of integers and of text
    ("a batch's rows start dropped", "pqread.cho", "            while row < count {\n                keep[row] = 1;", "            while row < count {\n                keep[row] = 0;"),
    ("a row an earlier condition dropped is asked again", "pqread.cho", "                    if keep[row] == 1 {\n                        var said = 0;", "                    if true {\n                        var said = 0;"),
    ("a condition reads the next column's cell", "pqread.cho", "                    cell = cell + n;\n                    row = row + 1;", "                    cell = cell + 1;\n                    row = row + 1;"),
    ("only the first condition is asked", "pqread.cho", "                c = c + 1;\n            }\n            return true;", "                c = nc;\n            }\n            return true;"),
    ("a null in a column of an and is taken as its value", "pqread.cho", "                        if at[3 * cell + 2] == 2 {\n                            let v = vals[cell];", "                        if at[3 * cell + 2] == 2 || bare[pc] == 1 {\n                            let v = vals[cell];"),
    ("a condition is compared with another value", "pqread.cho", "                    w = query.lit_at(tree, query.cond_at(tree, c, 4), 2);", "                    w = query.lit_at(tree, query.cond_at(tree, c, 4), 2) + 1;"),
    # (not mutated: that an `in` of one value is compared as `=`, which `expr.against` also does: the parser gives every `in` the operator 0, so the line is held
    # by nothing but the operator's other readers)
    ("an in of many values holds of its first", "pqread.cho", "                            if many != 1 {\n                                said = expr.holds_value(tree, c, v);", "                            if false {\n                                said = expr.holds_value(tree, c, v);"),
    ("= is <=", "pqread.cho", "                                said = ones(v == w);", "                                said = ones(v <= w);"),
    ("!= is <", "pqread.cho", "                                said = ones(v != w);", "                                said = ones(v < w);"),
    ("< is <=", "pqread.cho", "                                said = ones(v < w);", "                                said = ones(v <= w);"),
    ("<= is <", "pqread.cho", "                                said = ones(v <= w);", "                                said = ones(v < w);"),
    ("> is >=", "pqread.cho", "                                said = ones(v > w);", "                                said = ones(v >= w);"),
    (">= is >", "pqread.cho", "                                said = ones(v >= w);", "                                said = ones(v > w);"),
    ("true is 0", "pqread.cho", "    if yes {\n        return 1;", "    if yes {\n        return 0;"),
    # (not mutated: that a key named in the `--where` is grouped by index, and that a `--where` not of bare columns does not try to, which only the time
    # notices: `kept_rows` reads such a batch row by row; that a condition's name is its own, which is the order the plan writes them in)
    # (not mutated: the 24 of `too_long`'s bound and `roomy`, which is past the longest a bare cell can be: a smaller bound is not noticed by any row that has
    # its cells' most; the 19 of `bare_width`, which only 10 to the 19th could pass)
    # a `--where` of text decided once a dictionary index of a row group (`text_bare`, `kept_rows`, `memo`): each is noticed by the test of a `--where` of text
    ("a condition's answer is not remembered by its row group", "pqread.cho", "memo[slot] / 4 == g + 1 {", "memo[slot] / 4 >= 1 {"),
    ("a condition's answer is remembered for every condition at once", "pqread.cho", "    let slot = c * memo_size() + x;", "    let slot = x;"),
    ("a cell with no index is decided by index -1", "pqread.cho", "    if x < 0 {\n        return 0 - 1;\n    }\n    let slot", "    let slot"),
    ("a refusal of a typed condition on text is an answer", "pqread.cho", "    if said >= 2 {\n        return 0 - 1;\n    }\n    if x < memo_size()", "    if x < memo_size()"),
    ("an index past the memo is not decided", "pqread.cho", "    if x < memo_size() && memo[slot] / 4 == g + 1 {", "    if memo[slot] / 4 == g + 1 {"),
    # (not mutated: which columns of text are read with their indexes, and how many indexes are remembered, which only the time notices: a column read so
    # still has its text, `index_kind` takes no integer, a batch whose condition's column has no index is read row by row, and an index past the memo is
    # decided each time; that a plan with a comparison of two columns is not masked, and how a name of the --where is told from the right
    # column of such a comparison, are in scripts/column_mutants.py, whose tests hold them)
    # a row group passed over by its statistics (`passed_over`): each passes over one that a row could be read from, or one whose read would refuse
    ("an `or` or a `not` passes over", "pqread.cho", "query.count_of(tree, 1) == 0 || query.flowed(tree) || ", "query.count_of(tree, 1) == 0 || "),
    ("a float condition passes over", "pqread.cho", "        if ty != 0 && (ty == 21 || ty != default_kind", "        if ty != 0 && (ty != default_kind"),
    ("a type not the file's passes over", "pqread.cho", " || ty != default_kind(m, cols[query.cond_at(tree, k, 3)])) {", ") {"),
    ("= passes over at the least", "pqread.cho", "        return w < lo || w > hi;", "        return w <= lo || w > hi;"),
    ("!= passes over when one end is it", "pqread.cho", "        return lo == w && hi == w;", "        return lo == w || hi == w;"),
    ("< passes over one too many", "pqread.cho", "        return lo >= w;", "        return lo >= w - 1;"),
    ("<= passes over one too many", "pqread.cho", "        return lo > w;", "        return lo >= w;"),
    ("> passes over one too many", "pqread.cho", "        return hi <= w;", "        return hi <= w + 1;"),
    (">= passes over one too many", "pqread.cho", "    return hi < w;\n}", "    return hi <= w;\n}"),
    ("in passes over at the least", "pqread.cho", "            if w >= lo && w <= hi {", "            if w > lo && w <= hi {"),
    ("a timestamp's unit is not its plan's", "pqread.cho", "        let per = 1000000 / meta.of(m, c, 7);", "        let per = 1;"),
    ("a null is passed over", "pqread.cho", "                if meta.chunk(m, g, c, 7) != 0 {", "                if false {"),
    ("text of no known length is passed over", "pqread.cho", "                    if l < 0 {\n                        some = false;", "                    if false {\n                        some = false;"),
    ("a row longer than --max-line-bytes is passed over", "pqread.cho", "            if some && size <= cap {", "            if some {"),
    ("a row group past --max-rows is passed over", "pqread.cho", "            while before + rows <= most && !some", "            while !some"),
    ("the rows passed over before the first run are not counted", "pqread.cho", "                                a[engine.k_records()] = a[engine.k_records()] + rows_of(m, 0, r0);", "                                a[engine.k_records()] = a[engine.k_records()];"),
    ("the rows passed over between runs are not counted", "pqread.cho", "                                a[engine.k_records()] = a[engine.k_records()] + rows_of(m, run_end, a2);", "                                a[engine.k_records()] = a[engine.k_records()];"),
    ("the run after a row group passed over is not read", "pqread.cho", "                                if a2 < meta.group_count(m) {\n                                    reader.drop(heap, rd);", "                                if false {\n                                    reader.drop(heap, rd);"),
    ("a thread counts no row passed over before its first run", "pqread.cho", "                t[engine.k_records()] = t[engine.k_records()] + rows_of(m, from_g, r0);", "                t[engine.k_records()] = t[engine.k_records()];"),
    ("a thread reads no run after a row group passed over", "pqread.cho", "                        if a2 < to_g {", "                        if false {"),
    # (not mutated: `meta.chunk(m, g, c, 4) != 1`, a least and most not written: a writer that writes none writes no nulls either, and a null not known passes over nothing)
    # (a mutant that passes over fewer row groups is not one: the answer is the same, only slower; the damaged page of the test shows that one is passed over)
]

if __name__ == "__main__":
    sys.exit(mutlib.main(MUTANTS, TESTS, sys.argv[1:]))
