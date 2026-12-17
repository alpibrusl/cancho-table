#!/usr/bin/env python3
"""Regenerate the parts of the README and of the project pages that are program
output, from the built binary, so that they cannot drift from it.

    python3 scripts/site.py            # rewrite the generated regions
    python3 scripts/site.py --check    # change nothing; exit 1 if a file differs
    python3 scripts/site.py --bin build/table

A generated region is a pair of comment lines in a file,

    <!-- gen:NAME -->
    ...whatever the script writes...
    <!-- /gen:NAME -->

and nothing outside a pair is touched: **the prose of README.md, docs/index.html
and docs/benchmarks.html is hand-written, and so are the benchmark numbers** (they
come from machines this script cannot reach; each is copied from the document it
cites, next to its conditions). What is generated:

    t-NAME        README.md, index.html   the example for one task: the command and
                                          what the built binary prints for it
    flow          README.md, index.html   one complete flow: a command, a refusal with
                                          its repair, the repair run (on the page it is
                                          the terminal that the script of the page replays,
                                          one element per line)
    qs            README.md, index.html   the quick start's commands and output
    c-NAME        index.html              the small example on one card of "What it does now"
    agentio       index.html              excerpts of `table introspect`
    skill         index.html              the first lines of `table skill`
    exit-codes, rules, examples   docs/refusals.md   the refusal protocol, from introspect
                                          and from real refusals
    authority     index.html              the row of manifests/table.authority.json
                                          (checked against `table introspect`, and
                                          for net, ffi and clock)
    limits        index.html              the limits `table introspect` lists
    rules         index.html              the rules `table introspect` lists
    demofacts     index.html              the sentence under the video: its length (from the MP4), the commit and the day it
                                          was recorded (from the cast's header)
    demo          index.html              the transcript under the video: the scenes' captions and the commands and output of
                                          scripts/demo/expected.txt (the file that tests/conformance/test_demo.py holds equal
                                          to what the build prints), so the text cannot drift from the video
    sbsline       README.md, index.html   the sentence about DuckDB's DOUBLE sum in the float paragraphs, from the same JSON
    sbs           index.html, benchmarks.html   the side-by-side of `table` and DuckDB at 1 to 16
                                          threads, written from docs/assets/threads-vs-duckdb.json
                                          (and -linux.json), the output of scripts/threads_vs_duckdb.py:
                                          every number and every sentence about the values comes
                                          from that file, so the page cannot drift from the data

Two whole files are also written (and checked) from the list of pages below, so that
the pages and the sitemap cannot disagree: docs/sitemap.xml and docs/robots.txt. The
site's base address is the one the README already links (GitHub Pages of the repository).

The commands run in a temporary directory on a fixed fixture, as `table` found on
PATH (so a repair that names the tool says `table`). Standard output and standard
error are one stream, as in a terminal. Needs the standard library and the built
binary.
"""

import argparse
import difflib
import html
import json
import os
import shlex
import procs as subprocess  # every child in a group that is reaped: tests/conformance/procs.py
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

FIXTURE = """id,customer,status,bytes
1,"Doe, Jane",200,512
2,Acme,404,
3,"Doe, Jane",200,2048
4,Acme,500,128
5,Zed,200,64
"""

# A second small file, for the decimal examples
PRICES = """item,category,price
pen,office,1.50
book,office,12.50
lamp,home,12.5
cup,home,3.2
"""

# A third small file, for the float examples
READINGS = """sensor,temp
a,21.5
b,19.25
c,21.50
d,2.15e1
e,-3.4
f,NaN
"""

# Two more small files, for the exact float sums
DRIFT = "g,x\n" + "a,1e16\na,1\na,1\na,-1e16\n" + "h,0.1\n" * 10
BIG = "g,x\na,1e308\na,1e308\n"

# A column of one number written four ways, and a fifth value
SPELL = "level\n1.5\n1.50\n01.5\n+1.5\n2.25\n"

# A file with three dirty cells late in a column each
DIRTY = "item,price,bytes,cents\na,1.50,10,100\nb,12.25,20,200\nc,3.00,30,300\nd,n/a,1e3,\n"

# A second file, for the join: the customers of orders.csv, one of them twice
CUSTOMERS = """name,tier\n"Doe, Jane",gold\nAcme,silver\nZed,bronze\nAcme,reseller\n"""

# A third, for the left, semi and anti joins and the shared-name key: some of the customers of orders.csv have a tier here, some do not
TIERS = """customer,tier\nAcme,silver\nZed,bronze\n"""

# JSON lines, for the card of the JSON lines reader
EVENTS = """{"user":{"name":"Ana"},"bytes":512}\n{"user":{"name":"Bo"},"bytes":128}\n{"user":{"name":"Ana"},"bytes":64}\n"""

# A Parquet file, for its card and task: written by PyArrow (as CI installs it), each column with the type the file gives it, a date, text and a decimal(10,2)
SALES = [("2026-03-01", "north", "120.50"), ("2026-03-01", "south", "9.75"), ("2026-03-02", "north", "80.25"), ("2026-03-02", "south", "310.00"), ("2026-03-03", "north", "15.00")]


def write_sales(path):
    try:
        import datetime
        import decimal
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError:
        sys.exit("site.py: the Parquet examples need pyarrow (pip install pyarrow==24.0.0)")
    pq.write_table(pa.table({"day": pa.array([datetime.date.fromisoformat(r[0]) for r in SALES]), "region": [r[1] for r in SALES],
                             "total": pa.array([decimal.Decimal(r[2]) for r in SALES], pa.decimal128(10, 2))}), str(path))


# What is shown is what is typed; the argv run is shlex.split of it.
DEMOS = {
    "shape": "table orders.csv",
    "select": "table --select customer,bytes --format csv orders.csv",
    "where": """table --where "bytes != '' and bytes:int > 100" --select id,customer --format csv orders.csv""",
    "group": """table --where "bytes != ''" --group customer --agg count,sum:bytes --sort -sum:bytes --format csv orders.csv""",
    "having": """table --where "bytes != ''" --group customer --agg count,sum:bytes --having "count >= 2 or sum:bytes > 100" --format csv orders.csv""",
    "page1": "table --select id,customer --limit 2 orders.csv",
    "page2": "table --select id,customer --limit 2 --from 2 orders.csv",
    "csv": """table --where "status = 200" --format csv orders.csv""",
    "dec": """table --where "price:dec(2) >= 12.50" --format csv prices.csv""",
    "dec_agg": """table --group category --agg "sum:price:dec(2),mean:price:dec(2)@3" --format csv prices.csv""",
    "dec_minmax": """table --agg "min:price:dec(2),max:price:dec(2),distinct:price:dec(2)" --format csv prices.csv""",
    "float": """table --where "temp != 'NaN' and temp:float >= 21.5" --format csv readings.csv""",
    "floatagg": """table --where "temp != 'NaN'" --agg "min:temp:float,max:temp:float,distinct:temp:float" --format csv readings.csv""",
    "float_sum": """table --group g --agg "sum:x:float,mean:x:float" --format csv drift.csv""",
    "float_over": "table --group g --agg sum:x:float big.csv",
    "group_text": "table --group level --agg count --format csv spell.csv",
    "group_dec": """table --group "level:dec(2)" --agg count --format csv spell.csv""",
    "order_text": "table --order-by -price --limit 3 --select item,price --format csv prices.csv",
    "order_dec": """table --order-by "-price:dec(2)" --limit 3 --select item,price --format csv prices.csv""",
    "report": "table --report types --select price,bytes,cents --format csv dirty.csv",
    "float_bad": """table --where "temp:float >= 21.5" readings.csv""",
    "dec_bad": """table --where "price:dec(1) >= 12.5" prices.csv""",
    "sort": """table --where "bytes != ''" --order-by -bytes:int,status --limit 3 --select id,customer,bytes --format csv orders.csv""",
    "cores": "table --threads 4 --group status --agg count --format csv orders.csv",
    "notint": """table --where "bytes:int > 100" --select id orders.csv""",
    "flow_bad": """table --where "status = 200" --select Customer,bytes orders.csv""",
    "retry_bad": "table --max-line-bytes 10 orders.csv",
    "query": """table --query "select customer, count(*), sum(bytes) from 'orders.csv' where bytes != '' group by customer order by sum(bytes) desc limit 2" --format csv""",
    "explain": "table --explain --threads 4 --where \"bytes:int > 100\" --group customer --agg count,sum:bytes --sort -sum:bytes --limit 2 orders.csv",
    "query_join": """table --query "select o.id, o.customer, t.tier from 'orders.csv' as o left join 'tiers.csv' as t on o.customer = t.customer and t.tier != 'bronze' where o.bytes != '' order by o.id" --format csv""",
    "query_join_bare": "table --query \"select id, t.tier from 'orders.csv' as o join 'tiers.csv' as t on o.customer = t.customer\"",
    "query_typo": "table --query \"select customer form 'orders.csv'\"",
    "rename": """table --where "bytes != ''" --group customer --agg count,sum:bytes --rename customer=name,sum:bytes=total --sort -total --format csv orders.csv""",
    "rename_query": """table --query "select customer as name, sum(bytes) as total from 'orders.csv' where bytes != '' group by customer order by total desc" --format csv""",
    "join": """table --join customers.csv --on customer=name --join-prefix c_ --select id,customer,bytes,c_tier --format csv orders.csv""",
    "join_collision": "table --join orders.csv --on id=id orders.csv",
    "join_left": """table --join tiers.csv --on customer --join-type left --select id,customer,tier --format csv orders.csv""",
    "join_anti": """table --join tiers.csv --on customer --join-type anti --format csv orders.csv""",
    "join_typed": """table --join tiers.csv --on customer --join-type left --where "tier:int > 1" orders.csv""",
    "join_where": """table --join tiers.csv --on customer --join-type left --join-where "tier != 'silver'" --select id,customer,tier --format csv orders.csv""",
    "join_group": """table --join customers.csv --on customer=name --join-prefix c_ --where "bytes != ''" --group c_tier --agg count,sum:bytes --sort -sum:bytes --format csv orders.csv""",
    "parquet": """table --input-format parquet --where "total > 50" --group region --agg count,sum:total --sort -sum:total --format csv sales.parquet""",
    "parquet_order": "table --input-format parquet --order-by -total --limit 3 --select day,region,total --format csv sales.parquet",
    "jsonl": """table --input-format jsonl --fields user.name,bytes --where "bytes:int > 100" --format jsonl events.jsonl""",
    "stdin": """table --where "status = 200" --select id,bytes --format csv -""",
    "where_or": """table --where "(status = 404 or status = 500) and bytes != '' and bytes:int > 100" --select id,status,bytes --format csv orders.csv""",
    "query_or": "table --query \"select id from 'orders.csv' where status = 404 or status = 500 and bytes != ''\"",
}
# demos whose input is the contents of a fixture file, sent on standard input: shown as `cat FILE | ...`
STDIN = {"stdin": "orders.csv"}
# demos shown as the members of the JSON line that matter, since the line is long
SUMMARY = {"float_over": ["rule", "hint", "repair", "detail"], "float_bad": ["rule", "hint", "repair", "detail"], "dec_bad": ["rule", "hint", "repair"], "flow_bad": ["rule", "hint", "repair"], "notint": ["rule", "hint", "detail"], "retry_bad": ["rule", "hint", "repair"], "query_typo": ["rule", "hint", "repair", "detail"], "query_join_bare": ["rule", "hint", "repair", "detail"], "query_or": ["rule", "hint", "repair", "detail"], "join_collision": ["rule", "hint", "repair"], "join_typed": ["rule", "hint", "detail"]}
# task name -> the demos shown for it
TASKS = {
    "select": ["select"], "filter": ["where", "where_or"], "decimal": ["dec", "dec_bad"], "decagg": ["dec_agg", "dec_minmax"], "float": ["float", "floatagg", "float_bad"], "floatsum": ["float_sum", "float_over"], "typedkeys": ["group_text", "group_dec", "order_text", "order_dec"], "report": ["report"], "sort": ["sort"], "group": ["group", "having"], "rename": ["rename", "rename_query"], "join": ["join", "join_collision", "join_left", "join_anti", "join_typed", "join_where", "join_group"], "query": ["query", "query_typo", "query_or", "query_join", "query_join_bare"], "explain": ["explain"], "page": ["page1", "page2"],
    "csv": ["csv"], "cores": ["cores"], "refuse": ["notint"], "parquet": ["parquet", "parquet_order"],
}
QS = ["shape", "select", "group"]
FORBIDDEN = {"ffi", "net_out", "net_in", "clock"}


class Drift(Exception):
    pass


def e(s):
    return html.escape(s, quote=False)


# --- running things ----------------------------------------------------------


def run_words(words, binary, tmp, stdin=None):
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LC_ALL": "C"}
    r = subprocess.run(words, executable=str(binary), cwd=tmp, env=env, input=stdin,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return r.stdout.decode("utf-8"), r.returncode


def introspect(binary, tmp):
    r = subprocess.run(["table", "introspect"], executable=str(binary), cwd=tmp,
                       stdout=subprocess.PIPE, check=True)
    return json.loads(r.stdout)


def item(ctx, key):
    """(typed command, what is printed, status, note). A refusal is shown as the
    members of its JSON line that matter."""
    words = shlex.split(DEMOS[key])
    if key in STDIN:
        out, status = ctx["run"](words, (ctx["tmp"] / STDIN[key]).read_bytes())
        return "cat %s | %s" % (STDIN[key], DEMOS[key]), out, status, None
    out, status = ctx["run"](words)
    if key in SUMMARY:
        doc = json.loads(out)
        if doc["ok"] or status == 0:
            raise Drift("the demo %s no longer refuses" % key)
        err = doc["error"]
        out = json.dumps({k: err[k] for k in SUMMARY[key]}, ensure_ascii=False)
        return DEMOS[key], out, status, "the %s of the JSON line it prints" % ", ".join(SUMMARY[key])
    return DEMOS[key], out, status, None


def flow_items(ctx):
    """Ask, be refused with a repair, run the repair."""
    first = item(ctx, "flow_bad")
    out, status = ctx["run"](shlex.split(DEMOS["flow_bad"]))
    repair = json.loads(out)["error"]["repair"]
    if repair is None or repair["kind"] != "choose":
        raise Drift("the flow's refusal no longer carries a choose repair")
    argv = repair["options"][0]["argv"]
    out2, status2 = ctx["run"](argv)
    if status2 != 0:
        raise Drift("the repair of the flow does not run")
    return [("# Ask: the customer and bytes of the orders with status 200", None, 0, None),
            first,
            ("# The tool offered the corrected command. Run it:", None, 0, None),
            (shlex.join(argv), out2, status2, None)]


def render(items, html_mode):
    out = []
    for display, text, status, note in items:
        if text is None:
            out.append(('<span class="c">%s</span>' % e(display)) if html_mode else display)
            continue
        if html_mode:
            out.append('<span class="c">$</span> ' + e(display))
            out.append(e(text.rstrip("\n")))
            if status != 0:
                out.append('<span class="r"># exit status %d%s</span>' % (status, "; " + e(note) if note else ""))
        else:
            out.append("$ " + display)
            out.append(text.rstrip("\n"))
            if status != 0:
                out.append("# exit status %d%s" % (status, "; " + note if note else ""))
    return "\n".join(out)


def md_block(items):
    return "```console\n" + render(items, False) + "\n```"


def html_pre(items):
    return '<pre class="code" tabindex="0">' + render(items, True) + "</pre>"


def task_items(ctx, task):
    return [item(ctx, k) for k in TASKS[task]]


def term_pre(items):
    """The terminal of the page: a pre whose every line is an element of its own,
    so that the script of the page can replay it line by line. Without the script
    the whole text is there; a command is `.ln.p` (its text in `.t`), a comment
    `.ln.c`, what a command prints `.ln.o` (`.ln.x` when it refused), the exit
    status `.ln.r`."""
    out = []
    for display, text, status, note in items:
        if text is None:
            out.append('<span class="ln c">%s</span>' % e(display))
            continue
        out.append('<span class="ln p"><span class="pr">$ </span><span class="t">%s</span></span>' % e(display))
        for line in text.rstrip("\n").split("\n"):
            out.append('<span class="ln %s">%s</span>' % ("x" if status != 0 else "o", e(line)))
        if status != 0:
            out.append('<span class="ln r"># exit status %d%s</span>' % (status, "; " + e(note) if note else ""))
    return ('<pre id="screen" class="screen" tabindex="0" aria-label="The text of the flow: a command, a refusal with its repair, the repair run, and the exact answer">'
            + "".join(out) + "</pre>")


# card name -> (demo, the longest line shown). A longer line is cut, and a comment says so.
CARDS = {"csv": ("select", None), "jsonl": ("jsonl", None), "parquet": ("parquet", None), "stdin": ("stdin", None), "query": ("query", None),
         "join": ("join_left", None), "or": ("where_or", None), "rename": ("rename", None), "explain": ("explain", 150)}


def card(ctx, name):
    key, clip = CARDS[name]
    display, text, status, note = item(ctx, key)
    if clip is not None and any(len(l) > clip for l in text.splitlines()):
        text = "\n".join(cut(l, clip) for l in text.rstrip("\n").split("\n"))
        return '<pre class="code" tabindex="0">' + render([(display, text, status, None)], True) + '\n<span class="c"># long lines cut here; the whole line is under "Every example"</span></pre>'
    return html_pre([(display, text, status, note)])


def qs_items(ctx):
    return [item(ctx, k) for k in QS] + [item(ctx, "flow_bad")]


def authority(ctx):
    manifest = json.loads((ROOT / "manifests" / "table.authority.json").read_text())
    if manifest != ctx["introspect"]["authority"]:
        raise Drift("manifests/table.authority.json is not what `table introspect` says: run scripts/manifest.py")
    names = []
    for lab in manifest["labels"]:
        names.append(lab["name"] + ('("%s")' % lab["argument"] if lab["argument"] is not None else ""))
    effects = {lab["name"] for lab in manifest["labels"]}
    if not manifest["bounded"] or manifest["foreign_symbols"] or effects & FORBIDDEN:
        raise Drift("the authority has a forbidden label, a foreign symbol, or is unbounded")
    return ('<pre class="code" tabindex="0"><span class="c"># manifests/table.authority.json</span>\n'
            'table    %s\n<span class="c"># bounded: %s; foreign symbols: none; net_out, net_in, ffi, clock: absent</span></pre>'
            % (e(", ".join(names)), str(manifest["bounded"]).lower()))


def limits(ctx):
    rows = "".join("<tr><th><code>--%s</code></th><td class=\"num\">%s</td><td class=\"num\">%s</td></tr>"
                   % (e(l["name"]), format(l["default"], ","), format(l["ceiling"], ","))
                   for l in ctx["introspect"]["limits"])
    return ('<div class="fitwrap"><table class="fit"><thead><tr><th>limit</th><th>default</th><th>ceiling</th></tr></thead><tbody>'
            + rows + "</tbody></table></div>")


def rules_html(ctx):
    rs = ctx["introspect"]["rules"]
    rows = "".join("<tr><th><code>%s</code></th><td class=\"num\">%d</td><td>%s</td><td>%s</td></tr>"
                   % (e(r["rule"]), r["exit"], e(r["repairable"]), e(r["summary"])) for r in rs)
    return ('<div class="fitwrap"><table class="fit"><thead><tr><th>rule</th><th>exit</th><th>a repair?</th><th>what it refuses</th></tr></thead><tbody>%s</tbody></table></div>'
            % rows)


def nrules(ctx):
    return str(len(ctx["introspect"]["rules"]))


def cut(s, n):
    return s if len(s) <= n else s[: n - 1] + "\u2026"


SAMPLE_RULES = ["args.unknown-flag", "select.unknown-column", "value.not-integer", "limit.line-too-long", "limit.too-many-groups", "limit.too-many-sort-rows"]
SAMPLE_FLAGS = ["--root", "--select", "--where", "--order-by", "--group", "--agg", "--threads"]


def agentio(ctx):
    d = ctx["introspect"]
    flags = {f["name"]: f for f in d["flags"]}
    rules = {r["rule"]: r for r in d["rules"]}
    lim = {l["name"]: l for l in d["limits"]}
    try:
        L = ["$ table introspect          # one JSON document; excerpts, long lines cut", "",
             "tool        %s %s   (compiler %s)" % (d["tool"], d["version"], d["compiler"][:8]),
             "flags       %d, for example" % len(d["flags"])]
        for n in SAMPLE_FLAGS:
            f = flags[n]
            L.append("  %-10s %-5s %s" % (n, f["kind"], cut(f["help"], 62)))
        L.append("limits      %d, for example" % len(d["limits"]))
        for n in ("max-rows", "max-groups", "max-sort-rows", "max-state-bytes", "threads"):
            L.append("  --%-16s default %-12s ceiling %s" % (n, format(lim[n]["default"], ","), format(lim[n]["ceiling"], ",")))
        L.append("rules       %d, for example" % len(d["rules"]))
        for n in SAMPLE_RULES:
            r = rules[n]
            L.append("  %-24s exit %d   a repair: %s" % (n, r["exit"], r["repairable"]))
        g = d["guarantees"]
        L += ["guarantees  deterministic: %s   bounded memory: %s   read-only" % (str(g["deterministic"]).lower(), str(g["bounded_memory"]).lower()),
              "            reads environment: %s   reads clock: %s   integers only: %s"
              % (str(d["reads_environment"]).lower(), str(d["reads_clock"]).lower(), str(d["integers_only"]).lower()),
              "authority   " + ", ".join(l["name"] + ('("%s")' % l["argument"] if l["argument"] is not None else "") for l in d["authority"]["labels"]),
              "            bounded: %s   foreign symbols: %d" % (str(d["authority"]["bounded"]).lower(), len(d["authority"]["foreign_symbols"]))]
    except KeyError as exc:
        raise Drift("`table introspect` no longer lists %s" % exc)
    return '<pre class="code" tabindex="0">' + e("\n".join(L)) + "</pre>"


def skill(ctx):
    out, status = ctx["run"](["table", "skill"])
    if status != 0:
        raise Drift("`table skill` failed")
    head = out.splitlines()[:16]
    return ('<pre class="code" tabindex="0">' + e("$ table skill          # a guide in Markdown; the first lines, long lines cut\n"
            + "\n".join(cut(l, 110) for l in head)) + "</pre>")


def exit_codes(ctx):
    rows = "".join("| %d | `%s` | %s |\n" % (c["code"], c["name"], c["meaning"]) for c in ctx["introspect"]["exit_codes"])
    return "| exit | `code` | meaning |\n|---:|---|---|\n" + rows.rstrip("\n")


def rules_md(ctx):
    rows = "".join("| `%s` | %d | %s | %s |\n" % (r["rule"], r["exit"], r["repairable"], r["summary"]) for r in ctx["introspect"]["rules"])
    return "| `rule` | exit | repair | what it refuses |\n|---|---:|---|---|\n" + rows.rstrip("\n")


def examples(ctx):
    blocks = []
    for key, kind in (("retry_bad", "retry"), ("flow_bad", "choose"), ("notint", "choose")):
        out, status = ctx["run"](shlex.split(DEMOS[key]))
        err = json.loads(out)["error"]
        if (err["repair"] or {}).get("kind") != kind:
            raise Drift("the %s example no longer has a %s repair" % (key, kind))
        text = "$ %s          # exit status %d\n%s" % (DEMOS[key], status, json.dumps(err, ensure_ascii=False))
        blocks.append("```console\n" + text + "\n```")
    return "\n\n".join(blocks)


# --- the side by side of table and DuckDB at several thread counts ---------------

SBS_SCRIPT = "https://github.com/alpibrusl/cancho-table/blob/main/scripts/threads_vs_duckdb.py"
SBS_FILES = [("docs/assets/threads-vs-duckdb.json", "threads-vs-duckdb.json"), ("docs/assets/threads-vs-duckdb-linux.json", "threads-vs-duckdb-linux.json")]


def sbs_load(rel):
    path = ROOT / rel
    if not path.exists():
        return None
    return json.loads(path.read_text())


def sbs_join(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def sbs_machine(doc):
    m = doc["machine"]
    return "%s, %s" % (m["cpu"], m["os"])


def sbs_threads(t):
    return "%d thread%s" % (t, "" if t == 1 else "s")


def sbs_roles(html_text):
    """Explicit table roles, so that the stacked layout (display: block on the table parts, on a phone) keeps its table semantics for assistive technology."""
    for old, new in (("<table ", '<table role="table" '), ("<thead>", '<thead role="rowgroup">'), ("<tbody>", '<tbody role="rowgroup">'), ("<tr>", '<tr role="row">'),
                     ('<th scope="col"', '<th role="columnheader" scope="col"'), ('<th scope="row"', '<th role="rowheader" scope="row"'), ("<td ", '<td role="cell" '), ("<td>", '<td role="cell">')):
        html_text = html_text.replace(old, new)
    return html_text


def sbs_values(vals, exact):
    return "".join('<span class="v%s">%s%s</span>' % (" same" if float(v) == float(exact) else "", e(v), " (= exact)" if float(v) == float(exact) else "") for v in vals)


def sbs_block(doc, jsonname, heading, level, anchor=False):
    """One machine's side by side, from the dict that threads_vs_duckdb.py wrote."""
    f, m, v, n = doc["file"], doc["machine"], doc["versions"], doc["runs"]
    ex, ths = doc["exact_sum"], doc["threads"]
    duck = doc["duckdb"]
    if not duck:
        raise Drift("%s has no DuckDB values" % jsonname)
    eq = lambda x: float(x) == float(ex)
    ds = duck["sum"]
    allv = [x for t in ths for x in ds[str(t)]]
    changed = [str(t) for t in ths if len(set(ds[str(t)])) > 1]
    n_eq = sum(eq(x) for x in allv)
    tab_ok = all(eq(x) for t in ths for x in doc["table"][str(t)])
    if not tab_ok:
        raise Drift("%s: table is not equal to the exact sum at every thread count: the data is not publishable" % jsonname)
    ks, dc = duck["kahan_sum"], duck["decimal"]
    kall = [x for t in ths for x in ks[str(t)]]
    dvals = sorted({x for t in ths for x in dc[str(t)]})
    dec_stable = len(dvals) == 1
    dec_ex = doc["exact_sum_for_decimal_contender"]
    short = v["table_commit"].split(" ")[0][:7]
    out = []
    out.append('<h%d%s>%s</h%d>' % (level, ' id="sbs"' if anchor else "", e(heading), level))
    out.append('<p class="sbs-exact">The exact sum of the %s values in this file, rounded once: <code>%s</code></p>' % (format(f["rows"], ","), e(ex)))
    cap = "Sum of x over %s rows at %s: the value each tool printed, in each of %d runs" % (format(f["rows"], ","), sbs_join("%d" % t for t in ths) + " threads", n)
    rows = []
    for t in ths:
        tv, dv = doc["table"][str(t)], ds[str(t)]
        rows.append('<tr><th scope="row">%s</th><td class="num" data-label="table">%s</td><td class="num" data-label="DuckDB sum(x), one run per line">%s</td><td>table: %s<br>DuckDB: %d of %d runs</td></tr>' % (
                        sbs_threads(t), sbs_values(sorted(set(tv), key=tv.index), ex), sbs_values(dv, ex),
                        "yes, %d of %d runs" % (sum(eq(x) for x in tv), len(tv)) if all(eq(x) for x in tv) else "no", sum(eq(x) for x in dv), len(dv)))
    out.append('<div class="fitwrap" tabindex="0" role="region" aria-label="%s: table and DuckDB, thread by thread"><table class="fit sbs"><caption>%s</caption>'
               '<thead><tr><th scope="col">Threads</th><th scope="col" class="num">table</th><th scope="col" class="num">DuckDB <code>sum(x)</code></th>'
               '<th scope="col">Equal to the exact sum?</th></tr></thead><tbody>%s</tbody></table></div>' % (
                   e(heading), e(cap), "".join(rows)))
    if changed:
        chg = "at %s threads the value changed between runs" % sbs_join(changed)
    else:
        chg = "at no thread count did the value change between runs, but it changed with the thread count (%d different values over %d thread counts)" % (len(set(allv)), len(ths))
    out.append('<p class="sbs-says">In this run <code>table</code> printed the exact sum at every thread count in all %d runs. DuckDB&rsquo;s <code>sum</code> printed %d different values over the %d runs; '
               '%d of them equalled the exact sum. DuckDB values are from these runs: %s.</p>' % (n, len(set(allv)), len(allv), n_eq, e(chg)))
    out.append('<p class="sbs-says">Adding doubles is order-dependent, and a threaded sum adds them in an order that depends on how the work was split, so a plain double sum can give a different answer for a different number of threads. '
               '<code>table</code> adds every cell without rounding and rounds the total once. DuckDB has other ways to add, shown below.</p>')
    rows = []
    for t in ths:
        k, d = ks[str(t)], dc[str(t)]
        rows.append('<tr><th scope="row">%s</th><td class="num" data-label="kahan_sum, one run per line">%s</td><td data-label="kahan_sum equal to the exact sum">%d of %d runs</td>'
                    '<td class="num" data-label="DECIMAL(38,12) sum, one run per line">%s</td><td data-label="DECIMAL value the same in every run">%s</td></tr>' % (
                        sbs_threads(t), sbs_values(k, ex), sum(eq(x) for x in k), len(k), "".join('<span class="v">%s</span>' % e(x) for x in d), "yes" if len(set(d)) == 1 else "no"))
    kn = sum(eq(x) for x in kall)
    more = ('<details class="sbs-more"><summary>DuckDB&rsquo;s <code>kahan_sum</code> and a DECIMAL sum, on the same file</summary>'
            '<div class="fitwrap" tabindex="0" role="region" aria-label="%s: DuckDB kahan_sum and DECIMAL sum"><table class="fit sbs"><caption>DuckDB <code>kahan_sum(x)</code> with x as DOUBLE (also spelled <code>fsum</code>), and <code>sum(x)</code> with x read as DECIMAL(38,12)</caption>'
            '<thead><tr><th scope="col">Threads</th><th scope="col" class="num"><code>kahan_sum</code></th><th scope="col"><code>kahan_sum</code> equal to the exact sum?</th>'
            '<th scope="col" class="num">DECIMAL(38,12) <code>sum</code></th><th scope="col">DECIMAL value the same in every run?</th></tr></thead><tbody>%s</tbody></table></div>'
            '<p class="sbs-says">In this run <code>kahan_sum</code>, DuckDB&rsquo;s compensated sum, was equal to the exact sum in %d of %d runs, and printed %d different values over the %d runs. '
            'The DECIMAL sum printed %s over the %d thread counts and %d runs. It adds the file&rsquo;s values after rounding each to %d decimal places, so it answers a slightly different question: '
            'the exact sum of the rounded values is <code>%s</code>%s.</p></details>' % (
                e(heading), "".join(rows), kn, len(kall), len(set(kall)), len(kall),
                ("one value, <code>%s</code>," % e(dvals[0])) if dec_stable else "%d different values" % len(dvals), len(ths), n, 12,
                e(dec_ex), (" and that is what DuckDB printed" if dec_stable and dvals[0] == dec_ex else "; DuckDB printed what the table shows")))
    out.append(more)
    load = m["load_average_before"][0]
    out.append('<p class="fine sbs-cond"><strong>Conditions.</strong> %s, %s cores%s, load average %s (1 minute) at the start and %s at the end. DuckDB %s; <code>table</code> at <code>%s</code> with <code>--agg sum:x:float</code>; Python %s. '
               'DuckDB aggregates: <code>sum(x)</code> on a DOUBLE column (plain double addition), <code>kahan_sum(x)</code> on a DOUBLE column, and <code>sum(x)</code> on DECIMAL(38,12), at <code>SET threads=N</code>. '
               'File: %s rows, %s bytes, seed %d, sha256 <code>%s</code>, written under a temporary directory by the script. %d runs at each thread count; every value is as printed, no timings are reported. '
               'Re-run it: <code>python3 scripts/threads_vs_duckdb.py</code> (<a href="%s">the script</a>, <a href="assets/%s">every value as JSON</a>).</p>' % (
                   e(sbs_machine(doc)), m["cores"], (" (%d usable by the script)" % m["cores_usable"]) if m["cores_usable"] != m["cores"] else "", load, m["load_average_after"][0], e(v["duckdb"]), e(short), e(v["python"]),
                   format(f["rows"], ","), format(f["bytes"], ","), f["seed"], e(f["sha256"]), n, SBS_SCRIPT, jsonname))
    return sbs_roles("\n".join(out))


def sbs_index(_ctx=None):
    rel, name = SBS_FILES[0]
    doc = sbs_load(rel)
    if doc is None:
        raise Drift("%s is missing: run scripts/threads_vs_duckdb.py --json %s" % (rel, rel))
    return sbs_block(doc, name, "On %s" % sbs_machine(doc), 3) + '\n<p class="fine">The benchmarks page has this on every machine it was run on, and the questions where DuckDB is ahead: <a href="benchmarks.html#floats">benchmarks, floats</a>.</p>'


def sbs_bench(_ctx=None):
    out = []
    for rel, name in SBS_FILES:
        doc = sbs_load(rel)
        if doc is None:
            if rel == SBS_FILES[0][0]:
                raise Drift("%s is missing" % rel)
            continue
        out.append(sbs_block(doc, name, "Same file, same question, any number of cores: %s" % sbs_machine(doc), 3, anchor=not out))
    return "\n".join(out)


def sbs_line(md):
    """The one sentence of the float paragraphs about DuckDB's DOUBLE sum, from both JSON files."""
    parts, eqs = [], []
    for rel, name in SBS_FILES:
        doc = sbs_load(rel)
        if doc is None:
            raise Drift("%s is missing" % rel)
        ths, ds = doc["threads"], doc["duckdb"]["sum"]
        who = "the Mac" if doc["machine"]["os"].startswith("macOS") else "Linux"
        changed = [str(t) for t in ths if len(set(ds[str(t)])) > 1]
        allv = [x for t in ths for x in ds[str(t)]]
        if len({tuple(sorted(set(ds[str(t)]))) for t in ths}) < 2:
            raise Drift("%s: DuckDB's sum did not differ with the thread count: the sentence about it no longer holds" % rel)
        parts.append("on %s %s" % (who, ("at %s threads" % sbs_join(changed)) if changed else "at no thread count"))
        eqs.append("%d of %d runs on %s" % (sum(float(x) == float(doc["exact_sum"]) for x in allv), len(allv), who))
    code = (lambda t: "`%s`" % t) if md else (lambda t: "<code>%s</code>" % t)
    link = ("[side by side](https://github.com/alpibrusl/cancho-table/blob/main/docs/assets/threads-vs-duckdb.json)" if md
            else '<a href="benchmarks.html#sbs">side by side</a>')
    text = ("On a file of 2,000,000 doubles (the committed runs of scripts/threads_vs_duckdb.py) DuckDB&rsquo;s DOUBLE %s printed a different value for different thread counts and, for different runs of the same command (%s); "
            "it equalled the exact sum in %s. Its %s and a DECIMAL sum are in the %s too. An earlier measurement, on a million rows, gave a different answer at 1, 4 and 16 threads, none equal to the exact one (see the benchmarks)."
            % (code("sum"), "; ".join(parts), " and ".join(eqs), code("kahan_sum"), link))
    return text.replace("&rsquo;", "'") if md else text


DEMO = ROOT / "scripts" / "demo"
DEMO_DIR = ROOT / "docs" / "assets" / "demo"


def mp4_seconds(path):
    """The length of an MP4 from its movie header (the 'mvhd' box), with the standard library."""
    data = Path(path).read_bytes()
    i = data.find(b"mvhd")
    if i < 0:
        raise Drift("%s has no mvhd box" % path)
    version = data[i + 4]
    if version == 1:
        scale, dur = int.from_bytes(data[i + 24:i + 28], "big"), int.from_bytes(data[i + 28:i + 36], "big")
    else:
        scale, dur = int.from_bytes(data[i + 16:i + 20], "big"), int.from_bytes(data[i + 20:i + 24], "big")
    return dur / scale


def cast_header():
    return json.loads((DEMO_DIR / "table-demo.cast").read_text().split("\n", 1)[0])


def demo_facts(_ctx=None):
    import datetime
    head = cast_header()
    commit = head["env"]["TABLE_COMMIT"]
    when = datetime.datetime.fromtimestamp(head["timestamp"], datetime.timezone.utc)
    secs = round(mp4_seconds(DEMO_DIR / "table-demo.mp4"))
    return ('%d min %d s, no sound, and it does not play by itself. The typing is simulated (each character is written with a small delay) and the output is real: '
            'every command was run for real with the program built from commit <a href="https://github.com/alpibrusl/cancho-table/commit/%s"><code>%s</code></a>, '
            'on small files the script writes, on %d %s %d (UTC), and nothing was edited afterwards. The recording, the script and the golden transcript '
            'are in <a href="https://github.com/alpibrusl/cancho-table/tree/main/scripts/demo">scripts/demo</a>.'
            % (secs // 60, secs % 60, commit, commit[:7], when.day, when.strftime("%B"), when.year))


def demo_transcript(_ctx=None):
    """Each scene of the storyboard: its caption, then its commands with the output and status of expected.txt."""
    sys.path.insert(0, str(DEMO))
    import storyboard
    text = (DEMO / "expected.txt").read_text()
    at = 0
    blocks = []
    for scene, caption, cmds in storyboard.SCENES:
        shown = []
        for c in cmds:
            head = "$ %s\n" % c["cmd"]
            if not text.startswith(head, at):
                raise Drift("scripts/demo/expected.txt does not follow the storyboard at %r" % c["cmd"])
            end = text.index("\n[exit ", at + len(head) - 1) + 1
            out = text[at + len(head):end]
            tail = text.index("]\n", end) + 2
            status = text[end:tail - 1]
            at = tail + (1 if text.startswith("\n", tail) else 0)
            lines = ['<span class="c">$</span> ' + e(c["cmd"].split("\n", 1)[0])] + [e(l) for l in c["cmd"].split("\n")[1:]]
            body = "\n".join(lines) + "\n" + e(out) + '<span class="c">%s</span>' % e(status)
            shown.append(body)
        blocks.append('<p class="scene"><strong>%d. %s:</strong> %s</p>\n<pre class="code" tabindex="0" aria-label="Scene %d: %s">%s</pre>'
                      % (len(blocks) + 1, e(scene), e(" ".join(caption)), len(blocks) + 1, e(scene), "\n\n".join(shown)))
    if at != len(text):
        raise Drift("scripts/demo/expected.txt has text after the storyboard's last command")
    return '<div class="transcript">\n' + "\n".join(blocks) + "\n</div>"



REGIONS = {
    "README.md": dict({"t-" + t: (lambda c, t=t: md_block(task_items(c, t))) for t in TASKS},
                      flow=lambda c: md_block(flow_items(c)), qs=lambda c: md_block(qs_items(c)),
                      sbsline=lambda c: sbs_line(True)),
    "docs/index.html": dict({"t-" + t: (lambda c, t=t: html_pre(task_items(c, t))) for t in TASKS},
                            flow=lambda c: term_pre(flow_items(c)), qs=lambda c: html_pre(qs_items(c)),
                            **{"c-" + n: (lambda c, n=n: card(c, n)) for n in CARDS},
                            agentio=agentio, skill=skill, authority=authority, limits=limits,
                            rules=rules_html, nrules=nrules, demofacts=demo_facts, demo=demo_transcript, sbs=sbs_index, sbsline=lambda c: sbs_line(False)),
    "docs/benchmarks.html": {"sbs": sbs_bench},
    "docs/refusals.md": {"exit-codes": exit_codes, "rules": rules_md, "examples": examples},
}


SITE_BASE = "https://alpibrusl.github.io/cancho-table/"
# the pages that are meant to be found; docs/evidence.html only redirects, and is left out
PAGES = ["", "benchmarks.html"]


def sitemap(_ctx=None):
    urls = "".join("  <url><loc>%s%s</loc></url>\n" % (SITE_BASE, p) for p in PAGES)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + urls + "</urlset>\n")


def robots(_ctx=None):
    return "User-agent: *\nAllow: /\n\nSitemap: %ssitemap.xml\n" % SITE_BASE


WHOLE_FILES = {"docs/sitemap.xml": sitemap, "docs/robots.txt": robots}


def splice(text, name, body):
    start = "<!-- gen:%s -->\n" % name
    end = "<!-- /gen:%s -->" % name
    i = text.find(start)
    j = text.find(end, i + 1)
    if i < 0 or j < 0:
        raise Drift("no <!-- gen:%s --> region in the file" % name)
    return text[:i] + start + body + "\n" + text[j:]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--bin", default=str(ROOT / "build" / "table"))
    ap.add_argument("--check", action="store_true", help="change nothing; exit 1 if a file differs")
    args = ap.parse_args()
    binary = Path(args.bin).resolve()
    if not binary.exists():
        sys.exit("site.py: %s does not exist: run `cancho build` first" % binary)
    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "orders.csv").write_text(FIXTURE)
        (Path(tmp) / "prices.csv").write_text(PRICES)
        (Path(tmp) / "customers.csv").write_text(CUSTOMERS)
        (Path(tmp) / "tiers.csv").write_text(TIERS)
        (Path(tmp) / "readings.csv").write_text(READINGS)
        (Path(tmp) / "drift.csv").write_text(DRIFT)
        (Path(tmp) / "spell.csv").write_text(SPELL)
        (Path(tmp) / "dirty.csv").write_text(DIRTY)
        (Path(tmp) / "big.csv").write_text(BIG)
        (Path(tmp) / "events.jsonl").write_text(EVENTS)
        write_sales(Path(tmp) / "sales.parquet")
        ctx = {"run": lambda words, stdin=None: run_words(words, binary, tmp, stdin), "introspect": introspect(binary, tmp), "tmp": Path(tmp)}
        for rel, regions in REGIONS.items():
            path = ROOT / rel
            old = path.read_text()
            new = old
            for name, fn in regions.items():
                new = splice(new, name, fn(ctx))
            if new == old:
                continue
            if args.check:
                bad += 1
                sys.stderr.write("site.py: %s differs from what the binary produces; run `python3 scripts/site.py`\n" % rel)
                for k, line in enumerate(difflib.unified_diff(old.splitlines(), new.splitlines(), "committed", "generated", lineterm="", n=0)):
                    if k >= 30:
                        sys.stderr.write("...\n")
                        break
                    sys.stderr.write(line[:200] + "\n")
            else:
                path.write_text(new)
                print("wrote", rel)
    for rel, fn in WHOLE_FILES.items():
        path = ROOT / rel
        new = fn()
        old = path.read_text() if path.exists() else None
        if new == old:
            continue
        if args.check:
            bad += 1
            sys.stderr.write("site.py: %s differs from what the page list produces; run `python3 scripts/site.py`\n" % rel)
        else:
            path.write_text(new)
            print("wrote", rel)
    if args.check and not bad:
        print("site.py: generated regions are current")
    return 1 if bad else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Drift as exc:
        sys.exit("site.py: %s" % exc)
