"""The shared half of the mutation scripts (select_mutants, filter_mutants, parallel_mutants, cellcost_mutants).

A mutant is (name, file, the text replaced, its replacement) against a source file of tools/table; an optional fifth element is a list of
further (file, text, replacement) edits applied with it (a defect that only shows under a build that is not the default, as the carry
threshold lowered for the exact float sum: scripts/float_sum_mutants.py). Two things this
module is for, after the scripts had gone stale without anyone being told:

* `--check` (no compiler, no build, no tests: it is cheap enough for CI) verifies that every mutant's text occurs
  exactly once in its file, and exits 1, naming each one that does not ("mutant X: pattern not found in F"),
  otherwise;
* a run does that check first, for every mutant, before building anything: a mutant that cannot apply is a failure,
  never a skip, and the same goes for a named subset (`NAME ...` selects among mutants that all apply).

    python3 scripts/X_mutants.py --check
    python3 scripts/X_mutants.py [name-substring ...]

A run needs a compiler (`cancho` on PATH, or CANCHO; CANCHO_ARGS="--ignore-compiler-rev" for a compiler of
another revision), restores the sources after every mutant whatever happens, stops a mutant's tests at the first
failure (killed), and exits 1 if one survives. The binary left in build/ is the last mutant's: rebuild after a run.
Do not edit tools/table while it runs.
"""
import os
import pathlib
import signal
import procs as subprocess  # every child in a group that is reaped: tests/conformance/procs.py
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "tools" / "table"


STREAM_BEGIN = "// BEGIN read_stream:"
STREAM_END = "// END read_stream\n"

# The regions of a source file that a pattern is not counted in, and not applied to, unless the mutant names the region (`file#stream`, `file#merge`): a stretch of code that repeats code of the file for another
# purpose (the loop for standard input is made from the loop for a file, as the loop for the files of a pattern is (scripts/files.cho); the merge join of `jnrun` repeats the groups' set-up and the build's refusals), so that the mutants written before it keep their patterns.
REGIONS = {"stream": (STREAM_BEGIN, STREAM_END), "merge": ("// BEGIN merge:", "// END merge\n"),
           "fileopt": ("// BEGIN read_file_opt:", "// END read_file_opt\n"), "streamopt": ("// BEGIN read_stream_opt:", "// END read_stream_opt\n"),
           "files": ("// BEGIN read_files:", "// END read_files\n")}


def region(text, name="stream"):
    """The region `name` of a source (`stream`: the loop that scripts/stream.py makes; `merge`: the merge join's block of jnrun), or None."""
    begin, end = REGIONS[name]
    a = text.find(begin)
    if a < 0:
        return None
    return a, text.index(end, a) + len(end)


def segments(text):
    """The text as [(region name or None, text)] in order."""
    spans = []
    for name in REGIONS:
        r = region(text, name)
        if r:
            spans.append((r[0], r[1], name))
    spans.sort()
    out = []
    at = 0
    for a, b, name in spans:
        out.append((None, text[at:a]))
        out.append((name, text[a:b]))
        at = b
    out.append((None, text[at:]))
    return out


def counted_text(text):
    """The source as a pattern is counted in it: without the regions (the loop for standard input is a copy of the loop for a file, so each of the loop's patterns occurs in both; a mutant is applied to the
    first occurrence outside the regions, which is `read_file`'s, and the copy is the business of scripts/stdin_mutants.py and of the differential of tests/conformance/test_stdin.py)."""
    return "".join(t for name, t in segments(text) if name is None)


def check(mutants, src=None):
    """Problems (a list of strings): a pattern missing, occurring more than once, or a mutant that changes nothing."""
    src = SRC if src is None else src
    texts = {}
    problems = []
    names = set()
    for name, file, old, new, *more in mutants:
        file, _, part = file.partition("#")
        for mfile, mold, mnew in (more[0] if more else []):
            mpath = src / mfile
            mtext = mpath.read_text() if mpath.exists() else None
            if mtext is None or counted_text(mtext).count(mold) != 1:
                problems.append("mutant %s: its extra edit in %s does not match exactly once" % (name, mfile))
        if name in names:
            problems.append("mutant %s: named twice" % name)
        names.add(name)
        if file not in texts:
            path = src / file
            texts[file] = path.read_text() if path.exists() else None
        text = texts[file]
        if text is None:
            problems.append("mutant %s: no such file %s" % (name, file))
            continue
        if part in REGIONS:
            # a mutant of a region: its pattern is counted in that region only
            r = region(text, part)
            n = text[r[0]:r[1]].count(old) if r else 0
        else:
            n = counted_text(text).count(old)
        if n == 0:
            problems.append("mutant %s: pattern not found in %s" % (name, file))
        elif n > 1:
            problems.append("mutant %s: pattern occurs %d times in %s (it must be unique)" % (name, n, file))
        if old == new:
            problems.append("mutant %s: replacement equals the pattern" % name)
    return problems


def apply(text, part, old, new):
    """`text` with `old` replaced once: in the region `part` when the mutant names one, else in the text outside the regions."""
    out = []
    done = False
    for name, t in segments(text):
        if not done and name == (part if part in REGIONS else None) and old in t:
            t = t.replace(old, new, 1)
            done = True
        out.append(t)
    return "".join(out)


def build_and_test(tests, compiler, extra):
    b = subprocess.run([compiler, "build", "--bin", "table", *extra], cwd=ROOT, capture_output=True, text=True)
    if b.returncode:
        return "does not build", b.stderr.strip()[-140:]
    p = subprocess.run([sys.executable, "-W", "ignore", "-m", "unittest", "-f", *tests], cwd=ROOT / "tests" / "conformance",
                       capture_output=True, text=True, timeout=3600)
    failed = sorted({l.split(" ")[1] for l in (p.stdout + p.stderr).splitlines() if l.startswith(("FAIL:", "ERROR:"))})
    return ("killed" if p.returncode else "SURVIVED"), ", ".join(failed[:3])


def main(mutants, tests, argv=None):
    argv = sys.argv[1:] if argv is None else argv
    problems = check(mutants)
    for p in problems:
        print("!! " + p)
    if problems:
        print("%d of %d mutants cannot be applied" % (len(problems), len(mutants)))
        return 1
    if "--check" in argv:
        print("%d mutants: every pattern occurs exactly once" % len(mutants))
        return 0
    wanted = [a for a in argv if not a.startswith("--")]
    chosen = [m for m in mutants if not wanted or any(w in m[0] for w in wanted)]
    if wanted and not chosen:
        print("!! no mutant matches %r" % wanted)
        return 1
    compiler = os.environ.get("CANCHO", "cancho")
    extra = os.environ.get("CANCHO_ARGS", "").split()
    files = {n: (SRC / n).read_text() for n in {m[1].partition("#")[0] for m in mutants} | {e[0] for m in mutants for e in (m[4] if len(m) > 4 else [])}}

    def restore(*_):
        for n, text in files.items():
            (SRC / n).write_text(text)

    signal.signal(signal.SIGTERM, lambda *a: (subprocess.kill_all(), restore(), sys.exit(143)))
    verdict, why = build_and_test(tests, compiler, extra)
    print("unmutated:", "pass" if verdict == "SURVIVED" else "%s [%s]" % (verdict, why), flush=True)
    if verdict != "SURVIVED":
        return 1
    survivors = []
    for name, file, old, new, *more in chosen:
        try:
            (SRC / file.partition("#")[0]).write_text(apply(files[file.partition("#")[0]], file.partition("#")[2], old, new))
            for mfile, mold, mnew in (more[0] if more else []):
                (SRC / mfile).write_text((SRC / mfile).read_text().replace(mold, mnew, 1))
            verdict, why = build_and_test(tests, compiler, extra)
        finally:
            restore()
        print("%-14s %s  [%s]" % (verdict, name, why), flush=True)
        if verdict == "SURVIVED":
            survivors.append(name)
    for n, text in files.items():
        assert (SRC / n).read_text() == text
    print("%d of %d killed" % (len(chosen) - len(survivors), len(chosen)))
    return 1 if survivors else 0
