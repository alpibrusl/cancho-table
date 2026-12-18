"""The reference front end of `--query` (docs/query.md): the grammar of section 2 made executable, in Python, independent of the cancho parser.

It is the oracle of tests/conformance/test_query.py: for any query it says whether `table --query` must accept it, and if so the flags it translates to
(`translate`), and if not the refusal (`QueryError`: kind, byte offset, what was expected or the feature). It shares no code with `tools/table/qparse.cho`;
two parsers that disagree are the alarm. It was the spike `scripts/spikes/query_proto.py` of the design, kept in step with the decisions recorded in
docs/query.md section 14 (the build's readings of what the design left open).

A query is TRANSLATED to the argv of flags the tool already has (`--select`, `--where`, `--group`, `--agg`, `--sort`, `--order-by`, `--limit`, `--from`,
`--rows`, and the source), never to a second plan. Offsets are bytes of the query: the text is handled as Latin-1 so that one character is one byte.

    python3 query_ref.py 'select a, count(*) from "x.csv" group by a'      prints the translation as JSON
"""
import json
import re
import sys

MAX_QUERY = 4096
MAX_CONDITIONS = 64
MAX_VALUES = 1024
MAX_DIGITS = 18

# The one table the lexer and the documentation read (in the tool: a static string of the module).
CLAUSE_WORDS = ["select", "from", "where", "group", "order", "limit", "offset", "by"]
OPERATOR_WORDS = ["and", "in", "contains", "asc", "desc", "as", "cast"]
RESERVED = set(CLAUSE_WORDS + OPERATOR_WORDS)     # a bare identifier may not be one of these: write it "like this"
# Words of the grammar's future (joins, having, patterns, null, case, set operations): refused as bare identifiers NOW, so that a later
# version can use them without breaking a query that is valid today.
FUTURE = {"join", "inner", "left", "right", "full", "cross", "on", "using", "having", "union", "intersect", "except", "like", "ilike", "between",
          "is", "not", "or", "case", "when", "then", "else", "end", "null", "true", "false", "distinct", "over", "with", "all", "any", "exists"}
AGG_FUNCS = ["count", "sum", "min", "max", "mean"]  # reserved only before "("; `count(distinct x)` has the word distinct inside
TYPES = ["int", "dec", "float", "date", "datetime", "timestamp"]                     # only after `as` or `::`
SOURCE_WORDS = ["stdin"]                            # `from stdin`; a file is `from 'name'`

IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
DIGITS = re.compile(r"[0-9]+")

WHAT_COLUMN = "a column"
WHAT_ITEM = "a column, *, or an aggregate: count(*), sum(x), min(x), max(x), mean(x), count(distinct x)"
WHAT_KEYWORD = ' (a name that is a keyword is written "like this")'
WHAT_ALIAS = "a name after as" + WHAT_KEYWORD
WHAT_ALIAS_AMBIGUOUS = "an order by name that is the alias of one column of the answer only"
WHAT_SORT_AMBIGUOUS = "an order by name that no earlier column of the answer has"
WHAT_HAVING_AMBIGUOUS = "a having name that is the alias of one column of the answer only"
WHAT_HAVING_GROUPED = "a group by, or an aggregate in the select list: having keeps or drops groups"
WHAT_CEILING = "fewer conditions or values: the ceiling is 64 conditions and 1024 values"
WHAT_DEPTH = "fewer nested parentheses: the ceiling is 8"
MAX_DEPTH = 8
LIKE_BETWEEN = True       # whether `like` and `between` are read (docs/query.md section 17); before_q17 reads as the grammar did before them, which the compat tests of the earlier slices use
LIKE_AFFIX = True         # whether `like 'x%'` and `like '%x'` are read, as starts_with and ends_with (section 18); before_q18 reads as section 17 did
HAVING = True             # whether `having` is read (section 19); before_q17 and before_q18 read as their grammars did, which refused it
EXPRESSIONS = True        # whether `+ - /` are tokens and `select *, EXPR as NAME` is read (section 20); before_q17 and before_q18 read as their grammars did
IS_NULL = True            # whether `c is [not] null` is read, as c = '' and c != '' (section 21); before_q17 and before_q18 read as their grammars did
H_IS_NULL = "is takes null and not null: c is null is the empty cell (c = ''); there is no boolean type and no is distinct from"

# the expressions of the select list (docs/query.md section 20)
W_AS_NAME = "as NAME after an expression: the name of its column"
W_DIVISION = "round(a / b, N) for a division, the quotient rounded half to even to N fractional digits: a division is nowhere else"
W_NUMBER = "a number of an expression: digits, a point and digits, no exponent"
W_TYPED = "::int or ::dec(S) after the column: an expression reads it as an exact number"
W_OPERAND = "a typed column (c::int, c::dec(S)), a number, -, ( or round("
W_EXPRESSIONS = "at most 8 expressions after *"
W_ROUND_N = "a comma, then the fractional digits round keeps: 0 to 18"
W_LEVELS = "at most 4 levels of parentheses in an expression (a round is one)"
H_EXPRESSION = "an expression is a column of select *, EXPR as NAME, which --compute writes (+ - * of typed columns and numbers, round(a / b, N)), beside no where, group by, having, order by or join: give its csv to a second call for those"


class before_q17:
    """`with before_q17():` reads as the grammar did before docs/query.md section 17: `like` and `between` are refused as unsupported, with the hints they had."""

    def __enter__(self):
        global LIKE_BETWEEN, LIKE_AFFIX, HAVING, EXPRESSIONS, IS_NULL
        self.was, LIKE_BETWEEN, LIKE_AFFIX, HAVING, EXPRESSIONS, IS_NULL = (LIKE_BETWEEN, LIKE_AFFIX, HAVING, EXPRESSIONS, IS_NULL), False, False, False, False, False

    def __exit__(self, *exc):
        global LIKE_BETWEEN, LIKE_AFFIX, HAVING, EXPRESSIONS, IS_NULL
        LIKE_BETWEEN, LIKE_AFFIX, HAVING, EXPRESSIONS, IS_NULL = self.was


def where_words():
    """The words a column is quoted for in --where: the expression's own (section 18 added starts_with and ends_with)."""
    return ("and", "in", "contains") + (("starts_with", "ends_with") if LIKE_AFFIX else ())


class before_q18:
    """`with before_q18():` reads as the grammar did after section 17 and before section 18: `like 'x%'` and `like '%x'` are refused, with the hint they had."""

    def __enter__(self):
        global LIKE_AFFIX, HAVING, EXPRESSIONS, IS_NULL
        self.was, LIKE_AFFIX, HAVING, EXPRESSIONS, IS_NULL = (LIKE_AFFIX, HAVING, EXPRESSIONS, IS_NULL), False, False, False, False

    def __exit__(self, *exc):
        global LIKE_AFFIX, HAVING, EXPRESSIONS, IS_NULL
        LIKE_AFFIX, HAVING, EXPRESSIONS, IS_NULL = self.was
MAX_PAIRS = 8

# the join (docs/joins.md sections 2.3 and 20): what is expected, and the features the language leaves out
WHAT_FILE2 = "a 'file name' in quotes (the second table of a join is a file)"
WHAT_AS_TABLE = "as and a name for the table: every table of a join is named"
WHAT_ALIAS_SAME = "a name that the first table does not have"
WHAT_ON = "on and the key equalities: a.k = b.k"
WHAT_FIRST_EQ = "a key equality first: alias.column = alias.column, one column of each table"
WHAT_EQ_SIDES = "one column of each table in a key equality"
WHAT_EQ_TYPES = "the same type on both columns of a key equality"
WHAT_PAIRS = "at most 8 key equalities"
WHAT_EQ_LATE = "the key equalities before the conditions on the right table"
WHAT_QUALIFIED = "a column of a join is written alias.column"
WHAT_UNKNOWN_ALIAS = "the name of one of the two tables of the join"
WHAT_JOIN_WORD = "join"
WHAT_AFTER_DOT = "a column name after the table name and the dot"
H_SUBQUERY = "one input; there are no subqueries"
H_JOIN = "a join names both tables and their key: from 'a.csv' as a join 'b.csv' as b on a.k = b.k"
F_POSITION, H_POSITION = "column-position-in-join", "name the column, alias.column: a position is not a name of one table of a join"
F_STAR, H_STAR = "table-star", "name the columns, or select * for every column of the join"
F_LEFT_IN_ON, H_LEFT_IN_ON = "a condition on the left table in on", "put it in where, which filters the left rows"
F_RIGHT_OF_SEMI, H_RIGHT_OF_SEMI = "a column of the right table of a semi or anti join", "a semi or anti join gives the columns of the left table only: test the right table in on, on a.k = b.k and b.x = 1"
F_RIGHT, H_RIGHT = "right join", "swap the two files and write left join"
F_FULL, H_FULL = "full outer join", "write full join"
F_CROSS, H_CROSS = "cross join", "a join needs its key: on a.k = b.k"
F_OUTER, H_OUTER = "left outer join", "write left join"
F_MORE, H_MORE = "more than one join", "pipe the first join's --format csv into the second: table ... | table --join c.csv ..."
F_STDIN_BUILD, H_STDIN_BUILD = "standard input as the build side", "the build side is a file: pipe the other table into the first source, from stdin as a"
F_OR_ON, H_OR_ON = "or in on", "a key is equalities joined by and; put alternatives on the right table in parentheses after and: on a.k = b.k and (b.x = 1 or b.x = 2)"


class QueryError(Exception):
    """kind: syntax | unsupported | group-mismatch | too-long | mixed (and with or at one level, at the connective). offset: byte offset in the query."""

    def __init__(self, kind, offset, expected=None, feature=None, hint=None):
        super().__init__("%s at %s: %s" % (kind, offset, expected or feature))
        self.kind, self.offset, self.expected, self.feature, self.hint = kind, offset, expected, feature, hint


# ---- lexer -------------------------------------------------------------------------------------------------------------------

def mentions_join(q):
    """Whether a bare word of a join (join, inner, left, right, full, cross) is in the query outside its quotes (the lexer reads a `.` only then; any other query is refused at the dot, as it always was). It stops at a quote that never closes."""
    i, n = 0, len(q)
    while i < n:
        c = q[i]
        if c in "'\"":
            j = i + 1
            while True:
                if j >= n:
                    return False
                if q[j] == c:
                    if j + 1 < n and q[j + 1] == c:
                        j += 2
                        continue
                    break
                j += 1
            i = j + 1
        elif c.isascii() and (c.isalnum() or c == "_"):
            j = i
            while j < n and q[j].isascii() and (q[j].isalnum() or q[j] == "_"):
                j += 1
            if q[i:j].lower() in ("join", "inner", "left", "right", "full", "cross"):
                return True
            i = j
        else:
            i += 1
    return False


def lex(q):
    if len(q) > MAX_QUERY:
        raise QueryError("too-long", MAX_QUERY, expected="a query of at most %d bytes" % MAX_QUERY)
    toks, i, n = [], 0, len(q)
    while i < n:
        c = q[i]
        if c in " \t\r\n":
            i += 1
        elif q.startswith("--", i) or q.startswith("/*", i):
            raise QueryError("syntax", i, expected="no comments: a query is one statement of words, names and values")
        elif c == "'":
            j, out = i + 1, []
            while True:
                if j >= n:
                    raise QueryError("syntax", i, expected="the closing ' of a string")
                if q[j] == "'":
                    if j + 1 < n and q[j + 1] == "'":
                        out.append("'")
                        j += 2
                        continue
                    break
                out.append(q[j])
                j += 1
            toks.append(("STR", "".join(out), i))
            i = j + 1
        elif c == '"':
            j, out = i + 1, []
            while True:
                if j >= n:
                    raise QueryError("syntax", i, expected='the closing " of a name')
                if q[j] == '"':
                    if j + 1 < n and q[j + 1] == '"':
                        out.append('"')
                        j += 2
                        continue
                    break
                out.append(q[j])
                j += 1
            if not out:
                raise QueryError("unsupported", i, feature="empty-name", hint="a column with an empty name is written by its position, #N")
            toks.append(("QID", "".join(out), i))
            i = j + 1
        elif c == "#":
            m = DIGITS.match(q, i + 1)
            if not m:
                raise QueryError("syntax", i, expected="digits after #, a column position")
            toks.append(("POS", m.group(), i))
            i = m.end()
        elif c in "0123456789" or (c in "+-." and NUMBER.match(q, i)):
            m = NUMBER.match(q, i)
            toks.append(("NUM", m.group(), i))
            i = m.end()
        elif IDENT.match(q, i):
            m = IDENT.match(q, i)
            toks.append(("ID", m.group(), i))
            i = m.end()
        elif q.startswith("!=", i) or q.startswith("<>", i) or q.startswith("<=", i) or q.startswith(">=", i) or q.startswith("::", i):
            toks.append(("SYM", q[i:i + 2], i))
            i += 2
        elif c in ",()*=<>;":
            toks.append(("SYM", c, i))
            i += 1
        elif c in "+-/" and EXPRESSIONS:
            toks.append(("SYM", c, i))
            i += 1
        elif c in "|+/%-":
            raise QueryError("unsupported", i, feature="expression", hint=H_EXPRESSION if EXPRESSIONS else "no arithmetic or concatenation: a column is a column")
        elif c == "." and mentions_join(q):
            toks.append(("SYM", ".", i))
            i += 1
        else:
            raise QueryError("syntax", i, expected="a column, a keyword, a string or a number")
    toks.append(("END", None, n))
    return toks


# ---- parser ------------------------------------------------------------------------------------------------------------------

def alias_ok(tok):
    """A name a table of a join may have: a bare word that is no keyword, or a "quoted" one."""
    return tok[0] == "QID" or tok[0] == "ID" and tok[1].lower() not in RESERVED and tok[1].lower() not in FUTURE


class P:
    def __init__(self, q):
        self.q, self.t, self.k = q, lex(q), 0
        self.mix = None
        self.conds, self.wh = [], []
        # the join (docs/joins.md 20): `join` is set when the statement has the head `from SRC as A` and a join word after it; then every column is qualified
        self.join = None
        self.pending = None      # the first refusal that does not stop the parse (a column that is not written alias.column, an alias that is not a table's): the earliest one is told
        self.dry = False         # a look-ahead: nothing is noted
        self.in_on = False
        self.in_conds = False
        self.mix_on = False
        self.jconds, self.jwh = [], []
        self.bare_names = ()      # the `as` names of the select list, which an order by may use bare
        self.in_having = False    # a condition of a having may begin with an aggregate (docs/query.md section 19)
        self.in_expr = False      # an expression of the select list is being read: a syntax error there is its own, not an operator out of place (section 20)
        self.computed = []        # the expressions after `select *,`: (first token, token after, name token, start)
        self.marks = {}           # a round of a division: its word 1 (in parentheses) or 3 (bare), its comma "@", its closing parenthesis "bare"; any other round's word 2
        self.scan_head()

    def tok(self, i):
        return self.t[min(i, len(self.t) - 1)]

    def scan_head(self):
        t = self.t
        i = next((n for n, x in enumerate(t) if x[0] == "ID" and x[1].lower() == "from"), None)
        if i is None:
            return
        src, as_, al, jw = self.tok(i + 1), self.tok(i + 2), self.tok(i + 3), self.tok(i + 4)
        if not (src[0] == "STR" or src[0] == "ID" and src[1].lower() == "stdin"):
            return
        if not (as_[0] == "ID" and as_[1].lower() == "as" and alias_ok(al)):
            return
        w = jw[1].lower() if jw[0] == "ID" else None
        jt, jpos = None, None
        if w == "join":
            jt, jpos = "inner", i + 4
        elif w in ("inner", "left", "right", "full", "cross"):
            jt = w
            n1 = self.tok(i + 5)
            if n1[0] == "ID" and n1[1].lower() == "join":
                jpos = i + 5
            elif w in ("left", "full") and n1[0] == "ID" and n1[1].lower() == "outer" and self.tok(i + 6)[0] == "ID" and self.tok(i + 6)[1].lower() == "join":
                jpos = i + 6
        elif w in ("semi", "anti"):
            n1 = self.tok(i + 5)
            if not (n1[0] == "ID" and n1[1].lower() == "join"):
                return
            jt, jpos = w, i + 5
        else:
            return
        b = None
        if jpos is not None:
            s2, a2, b2 = self.tok(jpos + 1), self.tok(jpos + 2), self.tok(jpos + 3)
            if s2[0] == "STR" and a2[0] == "ID" and a2[1].lower() == "as" and alias_ok(b2):
                b = b2[1]
        self.join = {"a": al[1], "a_at": al[2], "b": b, "type": jt}

    def operator(self, e):
        """A syntax error at a `+ - /` where no expression is read is refused as the lexer refused the byte before expressions were read (docs/query.md section 20)."""
        if e.kind == "syntax" and not self.in_expr and any(t[0] == "SYM" and t[1] in "+-/" and t[2] == e.offset for t in self.t):
            return QueryError("unsupported", e.offset, feature="expression", hint=H_EXPRESSION)
        return e

    # ---- the expressions of the select list (docs/query.md section 20)

    def signed_number(self):
        t = self.peek()
        return t[0] == "NUM" and t[1][0] in "+-"

    def cfactor(self, depth, first):
        if self.eat_sym("-"):
            return self.cfactor(depth, False)
        t = self.peek()
        at = t[2]
        if t[0] == "NUM":
            if "e" in t[1].lower() or t[1].endswith("."):
                raise QueryError("syntax", at, expected=W_NUMBER)
            self.k += 1
            return
        if t[:2] == ("SYM", "("):
            if depth >= 4:
                raise QueryError("syntax", at, expected=W_LEVELS)
            self.k += 1
            self.cexpr(depth + 1, False)
            self.expect_sym(")", ")")
            return
        if self.word() == "round" and self.peek(1)[:2] == ("SYM", "("):
            if depth >= 4:
                raise QueryError("syntax", at, expected=W_LEVELS)
            word = self.k
            self.k += 2
            slash = self.cexpr(depth + 1, True)
            comma = self.k
            if not self.eat_sym(","):
                raise QueryError("syntax", self.peek()[2], expected=W_ROUND_N)
            self.number(W_ROUND_N, 18)
            close = self.k
            self.expect_sym(")", ")")
            if slash is not None:
                self.marks[word], self.marks[comma] = 1, "@"
                if first:
                    self.marks[word], self.marks[close] = 3, "bare"
            else:
                self.marks[word] = 2
            return
        cast = self.word() == "cast" and self.peek(1)[:2] == ("SYM", "(")
        if not cast and t[0] in ("ID", "QID", "POS"):
            if self.peek(1)[:2] == ("SYM", "("):
                raise QueryError("syntax", at, expected=W_OPERAND)
        elif not cast:
            raise QueryError("syntax", at, expected=W_OPERAND)
        c, ty = self.expr(W_OPERAND)
        if ty is None or ty[0] not in ("int", "dec"):
            raise QueryError("syntax", at, expected=W_TYPED)

    def cterm(self, depth, div):
        """factors joined by *, and, as the argument of a round only and as its last operation, one /: answers where the / is."""
        self.cfactor(depth, True)
        slash = None
        while self.peek()[:2] in (("SYM", "*"), ("SYM", "/")):
            here = self.peek()[2]
            if slash is not None:
                raise QueryError("syntax", slash, expected=W_DIVISION)
            if self.peek()[1] == "/":
                if not div:
                    raise QueryError("syntax", here, expected=W_DIVISION)
                slash = here
            self.k += 1
            self.cfactor(depth, False)
        return slash

    def cexpr(self, depth, div):
        slash = self.cterm(depth, div)
        while self.peek()[:2] in (("SYM", "+"), ("SYM", "-")) or self.signed_number():
            if slash is not None:
                raise QueryError("syntax", slash, expected=W_DIVISION)
            if not self.signed_number():
                self.k += 1
            self.cterm(depth, False)
        return slash

    def computed_items(self):
        while True:
            if len(self.computed) == 8:
                raise QueryError("syntax", self.peek()[2], expected=W_EXPRESSIONS)
            start, at = self.k, self.peek()[2]
            self.in_expr = True
            self.cexpr(0, False)
            self.in_expr = False
            end = self.k
            if not self.eat_word("as"):
                raise QueryError("syntax", self.peek()[2], expected=W_AS_NAME)
            t = self.peek()
            if t[0] == "ID" and (t[1].lower() in RESERVED or t[1].lower() in FUTURE) or t[0] not in ("ID", "QID"):
                raise QueryError("syntax", t[2], expected=WHAT_ALIAS)
            self.k += 1
            self.computed.append((start, end, t, at))
            if not self.eat_sym(","):
                return

    def note(self, err):
        if self.pending is None and not self.dry:
            self.pending = err

    def peek(self, d=0):
        return self.t[min(self.k + d, len(self.t) - 1)]

    def word(self, d=0):
        t = self.peek(d)
        return t[1].lower() if t[0] == "ID" else None

    def take(self):
        t = self.t[self.k]
        self.k += 1
        return t

    def eat_word(self, w):
        if self.word() == w:
            self.k += 1
            return True
        return False

    def expect_word(self, w, what=None):
        if not self.eat_word(w):
            raise QueryError("syntax", self.peek()[2], expected=what or w)

    def eat_sym(self, s):
        t = self.peek()
        if t[0] == "SYM" and t[1] == s:
            self.k += 1
            return True
        return False

    def expect_sym(self, s, what=None):
        if not self.eat_sym(s):
            raise QueryError("syntax", self.peek()[2], expected=what or s)

    # column := IDENT | "QID" | #N      (an IDENT may not be a reserved word); in a join, alias . IDENT | alias . "QID"
    def column(self, what=WHAT_COLUMN):
        t = self.peek()
        if t[0] == "ID":
            if t[1].lower() in RESERVED or t[1].lower() in FUTURE:
                raise QueryError("syntax", t[2], expected=what + WHAT_KEYWORD)
            self.k += 1
            return self.after_name(t, what)
        if t[0] == "QID":
            self.k += 1
            return self.after_name(t, what)
        if t[0] == "POS":
            self.k += 1
            if self.join:
                self.note(QueryError("unsupported", t[2], feature=F_POSITION, hint=H_POSITION))
            return ("pos", t[1])
        raise QueryError("syntax", t[2], expected=what)

    def after_name(self, t, what):
        j = self.join
        if not j:
            return ("name", t[1])
        if self.peek()[:2] != ("SYM", "."):
            self.note(QueryError("syntax", t[2], expected=WHAT_QUALIFIED))
            return ("name", t[1])
        self.k += 1
        n = self.peek()
        if n[0] == "ID":
            if n[1].lower() in RESERVED or n[1].lower() in FUTURE:
                raise QueryError("syntax", n[2], expected=what + WHAT_KEYWORD)
        elif n[0] == "POS":
            self.k += 1
            self.note(QueryError("unsupported", n[2], feature=F_POSITION, hint=H_POSITION))
            return ("pos", n[1])
        elif n[0] == "SYM" and n[1] == "*":
            raise QueryError("unsupported", n[2], feature=F_STAR, hint=H_STAR)
        elif n[0] != "QID":
            raise QueryError("syntax", n[2], expected=WHAT_AFTER_DOT)
        self.k += 1
        side = "a" if t[1] == j["a"] else ("b" if j["b"] is not None and t[1] == j["b"] else None)
        if side is None and j["b"] is not None:
            self.note(QueryError("syntax", t[2], expected=WHAT_UNKNOWN_ALIAS))
        if side == "a" and self.in_conds:
            self.note(QueryError("unsupported", t[2], feature=F_LEFT_IN_ON, hint=H_LEFT_IN_ON))
        if side == "b" and j["type"] in ("semi", "anti") and not self.in_on:
            self.note(QueryError("unsupported", t[2], feature=F_RIGHT_OF_SEMI, hint=H_RIGHT_OF_SEMI))
        return ("name", (j["b"] + "." + n[1]) if side == "b" else n[1], n[1], side)

    def typ(self):
        w = self.word()
        if w in ("int", "float", "date", "datetime", "timestamp"):
            self.k += 1
            return (w, None)
        if w == "dec":
            self.k += 1
            self.expect_sym("(", "( and the scale of dec(N)")
            t = self.take()
            if t[0] != "NUM" or not DIGITS.fullmatch(t[1]) or len(t[1]) > 3 or int(t[1]) > 18:
                raise QueryError("syntax", t[2], expected="a scale from 0 to 18")
            self.expect_sym(")", ")")
            return ("dec", int(t[1]))
        raise QueryError("syntax", self.peek()[2], expected="a type: int, dec(N), float, date, datetime or timestamp")

    # expr := column [ "::" type ] | cast ( column as type )
    def expr(self, what=WHAT_COLUMN):
        if self.word() == "cast" and self.peek(1)[:2] == ("SYM", "("):
            self.k += 2
            c = self.column()
            self.expect_word("as", "as and a type")
            ty = self.typ()
            self.expect_sym(")", ")")
            return (c, ty)
        c = self.column(what)
        if self.eat_sym("::"):
            return (c, self.typ())
        return (c, None)

    def number(self, what="a non-negative integer", limit=None):
        t = self.take()
        if t[0] != "NUM" or not DIGITS.fullmatch(t[1]):
            raise QueryError("syntax", t[2], expected=what)
        if limit is not None and (len(t[1]) > 3 or int(t[1]) > limit):
            raise QueryError("syntax", t[2], expected=what)
        if len(t[1]) > MAX_DIGITS:
            raise QueryError("syntax", t[2], expected="a non-negative integer of at most 18 digits")
        return int(t[1])

    def literal(self):
        t = self.peek()
        if t[0] == "STR":
            self.k += 1
            return ("str", t[1], t[2])
        if t[0] == "NUM":
            self.k += 1
            return ("num", t[1], t[2])
        if t[0] == "ID" and t[1].lower() in ("null", "true", "false"):
            raise QueryError("unsupported", t[2], feature="null" if t[1].lower() == "null" else "boolean",
                             hint="there is no null (an empty cell is the empty text: = '') and no boolean type")
        raise QueryError("syntax", t[2], expected="a value: a number or a 'quoted string'")

    def agg_call(self):
        """count(*) | count(distinct expr) | sum|min|max(expr) | mean(expr [, N]); the current token is the function word."""
        fn = self.word()
        at = self.peek()[2]
        self.k += 2        # the word and (
        if fn == "count":
            if self.eat_sym("*"):
                self.expect_sym(")", ")")
                return {"fn": "count", "at": at}
            if self.eat_word("distinct"):
                e = self.expr()
                self.expect_sym(")", ")")
                return {"fn": "distinct", "arg": e, "at": at}
            raise QueryError("unsupported", self.peek()[2], feature="count-column",
                             hint="count(*) counts rows and count(distinct col) counts values; count(col) would count the empty cells too, so it is not offered")
        e = self.expr()
        scale = None
        if fn == "mean" and self.eat_sym(","):
            scale = self.number("a scale from 0 to 18", 18)
        self.expect_sym(")", ")" if fn != "mean" else ", N or )")
        return {"fn": fn, "arg": e, "scale": scale, "at": at}

    def is_call(self):
        return self.word() in AGG_FUNCS and self.peek(1)[:2] == ("SYM", "(")

    def items(self):
        if self.eat_sym("*"):
            if EXPRESSIONS and self.eat_sym(","):
                self.computed_items()
            return [("star",)]
        out = []
        while True:
            if self.is_call():
                out.append(("agg", self.agg_call()))
            else:
                at = self.peek()[2]
                e = self.expr(WHAT_ITEM)
                if e[1] is not None and EXPRESSIONS and (self.peek()[:2] in (("SYM", "+"), ("SYM", "-"), ("SYM", "*"), ("SYM", "/")) or self.signed_number()):
                    raise QueryError("unsupported", self.peek()[2], feature="expression", hint=H_EXPRESSION)
                if e[1] is not None:
                    raise QueryError("unsupported", at, feature="cast-in-select",
                                     hint="a type is part of how a column is read in a condition, a sort or an aggregate; selecting a column returns its text")
                out.append(("col", e[0], at, None))
            if self.word() == "as":
                self.k += 1
                t = self.peek()
                if t[0] == "ID" and (t[1].lower() in RESERVED or t[1].lower() in FUTURE) or t[0] not in ("ID", "QID"):
                    raise QueryError("syntax", t[2], expected=WHAT_ALIAS)
                self.k += 1
                if out[-1][0] == "agg":
                    out[-1][1]["alias"] = t[1]
                else:
                    out[-1] = out[-1][:3] + (t[1],)
            if not self.eat_sym(","):
                return out

    def between(self, e, at, word_at, negated, depth):
        """`x [not] between a and b`: the parenthesised `x >= a and x <= b` (`not (...)`), its parenthesis a level of the ceiling of depth."""
        if depth >= MAX_DEPTH:
            raise QueryError("syntax", word_at, expected=WHAT_DEPTH)
        if len(self.conds) + 2 > MAX_CONDITIONS:
            raise QueryError("syntax", word_at, expected=WHAT_CEILING)
        low = {"col": e, "op": ">=", "vals": [self.literal()], "at": at}
        if self.word() != "and":
            raise QueryError("syntax", self.peek()[2], expected="and, then the upper bound of between")
        self.k += 1
        high = {"col": e, "op": "<=", "vals": [self.literal()], "at": at}
        self.conds += [low, high]
        self.wh += (["not"] if negated else []) + ["(", low, "and", high, ")"]

    def like(self, e, word_at, negated):
        """`x [not] like 'p'`: with no wildcard `=` (`!=`), and '%text%' with no other wildcard `contains 'text'` (`not contains`)."""
        if e[1] is not None:
            raise QueryError("syntax", word_at, expected="a typed column is compared with = != < <= > >= or in, not contains")
        t = self.peek()
        hint = "like takes 'text' (the same as =), '%text%' (contains), 'text%' (starts_with) or '%text' (ends_with), with no other % and no _; there is no ilike"
        if not LIKE_AFFIX:
            hint = "like takes 'text' (the same as =) or '%text%' (the same as contains), with no other % and no _; there is no ilike"
        if t[0] != "STR":
            raise QueryError("unsupported", word_at, feature="like", hint=hint)
        p = t[1]
        if "%" not in p and "_" not in p:
            op, v = ("!=" if negated else "="), p
        elif len(p) >= 2 and p[0] == "%" and p[-1] == "%" and "%" not in p[1:-1] and "_" not in p[1:-1]:
            op, v = ("not contains" if negated else "contains"), p[1:-1]
        elif LIKE_AFFIX and p.endswith("%") and "%" not in p[:-1] and "_" not in p[:-1]:
            op, v = ("not starts_with" if negated else "starts_with"), p[:-1]
        elif LIKE_AFFIX and p.startswith("%") and "%" not in p[1:] and "_" not in p[1:]:
            op, v = ("not ends_with" if negated else "ends_with"), p[1:]
        else:
            raise QueryError("unsupported", word_at, feature="like", hint=hint)
        self.k += 1
        return op, ("str", v, t[2])

    def leaf(self, at, depth=0):
        """One condition, appended to self.conds (the leaves) and to self.items (the where clause in order)."""
        if self.in_having and self.is_call():
            e = (("agg", self.agg_call()), None)
        else:
            e = self.expr(WHAT_COLUMN)
        w = self.word()
        t = self.peek()
        if t[0] == "SYM" and t[1] in ("=", "!=", "<>", "<", "<=", ">", ">="):
            self.k += 1
            op = "!=" if t[1] == "<>" else t[1]
            nxt = self.peek()
            if nxt[0] in ("QID", "POS") or (nxt[0] == "ID" and nxt[1].lower() not in ("null", "true", "false")):
                raise QueryError("unsupported", nxt[2], feature="column-comparison", hint="a condition compares a column with a value, not with another column")
            self.conds.append({"col": e, "op": op, "vals": [self.literal()], "at": at})
        elif w == "contains":
            self.k += 1
            if e[1] is not None:
                raise QueryError("syntax", t[2], expected="a typed column is compared with = != < <= > >= or in, not contains")
            self.conds.append({"col": e, "op": "contains", "vals": [self.literal()], "at": at})
        elif w == "in":
            self.k += 1
            self.expect_sym("(", "( and a list of values")
            vals = [self.literal()]
            while self.eat_sym(","):
                if len(vals) >= MAX_VALUES:
                    raise QueryError("syntax", self.peek()[2], expected=WHAT_CEILING)
                vals.append(self.literal())
            self.expect_sym(")", ", or )")
            self.conds.append({"col": e, "op": "in", "vals": vals, "at": at})
        elif w == "not":
            # COLUMN not in (...) and COLUMN not contains V (docs/or-and-columns.md section 3.4); anything else after `not` is a refusal at the word after it
            nt = self.peek(1)
            nw = nt[1].lower() if nt[0] == "ID" else None
            if nw == "in":
                self.k += 2
                self.expect_sym("(", "( and a list of values")
                vals = [self.literal()]
                while self.eat_sym(","):
                    if len(vals) >= MAX_VALUES:
                        raise QueryError("syntax", self.peek()[2], expected=WHAT_CEILING)
                    vals.append(self.literal())
                self.expect_sym(")", ", or )")
                self.conds.append({"col": e, "op": "not in", "vals": vals, "at": at})
            elif nw == "contains":
                self.k += 2
                if e[1] is not None:
                    raise QueryError("syntax", nt[2], expected="a typed column is compared with = != < <= > >= or in, not contains")
                self.conds.append({"col": e, "op": "not contains", "vals": [self.literal()], "at": at})
            elif not LIKE_BETWEEN and nw in ("like", "ilike", "between"):
                raise QueryError("unsupported", nt[2], feature="between" if nw == "between" else "like",
                                 hint="write two conditions: x >= a and x <= b" if nw == "between" else "contains 'text' finds a substring; there are no patterns")
            elif nw == "like":
                self.k += 2
                op, v = self.like(e, nt[2], True)
                self.conds.append({"col": e, "op": op, "vals": [v], "at": at})
            elif nw == "ilike":
                raise QueryError("unsupported", nt[2], feature="like", hint="like takes 'text' (the same as =) or '%text%' (the same as contains), with no other % and no _; there is no ilike")
            elif nw == "between":
                self.k += 2
                return self.between(e, at, nt[2], True, depth)
            else:
                raise QueryError("syntax", nt[2], expected="in or contains after not")
        elif not LIKE_BETWEEN and w in ("like", "ilike", "between"):
            raise QueryError("unsupported", t[2], feature="between" if w == "between" else "like",
                             hint="write two conditions: x >= a and x <= b" if w == "between" else "contains 'text' finds a substring; there are no patterns")
        elif w == "like":
            self.k += 1
            op, v = self.like(e, t[2], False)
            self.conds.append({"col": e, "op": op, "vals": [v], "at": at})
        elif w == "between":
            self.k += 1
            return self.between(e, at, t[2], False, depth)
        elif w == "is" and IS_NULL:
            # `c is null` is c = '' and `c is not null` c != '' (section 21): the type is dropped (an empty cell is the empty text), an aggregate keeps its own
            self.k += 1
            negated = self.word() == "not"
            if negated:
                self.k += 1
            if self.word() != "null":
                raise QueryError("unsupported", t[2], feature="is-null", hint=H_IS_NULL)
            self.k += 1
            col, ty = e
            self.conds.append({"col": (col, ty if col[0] == "agg" else None), "op": "!=" if negated else "=", "vals": [("str", "", None)], "at": at})
        elif w in ("ilike", "is"):
            feat = {"ilike": "like", "is": "is-null"}[w]
            hints = {"like": "like takes 'text' (the same as =) or '%text%' (the same as contains), with no other % and no _; there is no ilike",
                     "is-null": "there is no null: an empty cell is the empty text, x = ''"}
            raise QueryError("unsupported", t[2], feature=feat, hint=hints[feat])
        else:
            raise QueryError("syntax", t[2], expected="= != <> < <= > >= contains in")
        self.wh.append(self.conds[-1])

    def unit(self, depth):
        at = self.peek()[2]
        if len(self.conds) >= MAX_CONDITIONS:
            raise QueryError("syntax", at, expected=WHAT_CEILING)
        if self.word() == "not":
            # `not UNIT` (section 3.4): `not` binds a condition, a group or another `not`. The flag form has `not (` only, so the translation writes `not (cond)` for a condition, and the parenthesis
            # it adds is a level of the ceiling of 8, like one the query wrote; `not (group)` is written as it stands.
            self.k += 1
            self.wh.append("not")
            if self.peek()[:2] == ("SYM", "("):
                self.unit(depth)
            else:
                if depth >= MAX_DEPTH:
                    raise QueryError("syntax", at, expected=WHAT_DEPTH)
                self.wh.append("(")
                self.unit(depth + 1)
                self.wh.append(")")
        elif self.peek()[:2] == ("SYM", "("):
            if depth >= MAX_DEPTH:
                raise QueryError("syntax", at, expected=WHAT_DEPTH)
            self.k += 1
            self.wh.append("(")
            self.level(depth + 1)
            self.expect_sym(")", ")")
            self.wh.append(")")
        else:
            self.leaf(at, depth)

    def level(self, depth):
        kind = None
        while True:
            self.unit(depth)
            here = self.peek()[2]
            c = self.word()
            if c not in ("and", "or"):
                return
            self.k += 1
            if kind is None:
                kind = c
            elif kind != c and self.mix is None:
                self.mix = here
            self.wh.append(c)

    def cond(self):
        self.conds, self.wh = [], []
        self.level(0)
        return self.conds

    def pick(self, e):
        """The refusal told: the earliest of the one that stopped the parse and the first noted one (a tie is the noted one)."""
        if self.pending is not None and self.pending.offset <= e.offset:
            return self.pending
        return e

    def parse(self):
        try:
            q = self.statement()
        except QueryError as e:
            if self.mix is not None:
                raise QueryError("mixed", self.mix)
            raise self.pick(self.operator(e))
        if self.mix is not None:
            raise QueryError("mixed", self.mix)
        if self.pending is not None:
            raise self.pending
        q["items"] = q["items"]
        q["where"] = self.wh
        return q

    # ---- the join (docs/joins.md 2.3 and 20)

    def looks_eq(self):
        """Whether the tokens from here are `column = column` with the second one written alias.column: a look-ahead, nothing is kept."""
        save = (self.k, self.dry)
        self.dry = True
        try:
            self.expr()
            ok = self.eat_sym("=")
            if ok:
                n1, n2 = self.peek(), self.peek(1)
                ok = (n1[0] in ("ID", "QID") and n2[:2] == ("SYM", ".")) or (n1[0] == "ID" and n1[1].lower() == "cast" and n2[:2] == ("SYM", "("))
        except QueryError:
            ok = False
        self.k, self.dry = save
        return ok

    def eq(self):
        l, lty = self.expr()
        self.expect_sym("=")
        at2 = self.peek()[2]
        r, rty = self.expr()
        ls = l[3] if l[0] == "name" and len(l) == 4 else None
        rs = r[3] if r[0] == "name" and len(r) == 4 else None
        if ls is not None and ls == rs:
            raise QueryError("syntax", at2, expected=WHAT_EQ_SIDES)
        if lty != rty:
            raise QueryError("syntax", at2, expected=WHAT_EQ_TYPES)
        if rs == "a" or ls == "b":
            l, r = r, l
        own = lambda c: c[2] if c[0] == "name" and len(c) == 4 else (c[1] if c[0] == "name" else "#" + c[1])
        return (own(l), own(r), lty)

    def on_clause(self):
        self.in_on = True
        pairs, conds, started, eqs = [], [], False, True
        keep = (self.conds, self.wh, self.mix)
        self.conds, self.wh = [], []
        while True:
            start = self.peek()[2]
            if eqs and self.looks_eq():
                if len(pairs) >= MAX_PAIRS:
                    raise QueryError("syntax", start, expected=WHAT_PAIRS)
                pairs.append(self.eq())
            elif not eqs and self.looks_eq():
                raise QueryError("syntax", start, expected=WHAT_EQ_LATE)
            else:
                if not pairs:
                    raise QueryError("syntax", start, expected=WHAT_FIRST_EQ)
                eqs = False
                if started:
                    self.wh.append("and")
                self.in_conds = True
                before = self.mix
                self.unit(0)
                self.in_conds = False
                if before is None and self.mix is not None:
                    self.mix_on = True
                started = True
            w = self.word()
            if w == "and":
                self.k += 1
                continue
            if w == "or":
                raise QueryError("unsupported", self.peek()[2], feature=F_OR_ON, hint=H_OR_ON)
            break
        self.jconds, self.jwh = self.conds, self.wh
        self.conds, self.wh = keep[0], keep[1]
        self.in_on = False
        return pairs

    def join_head(self):
        """After `from SRC`: `as A [jtype] join 'path' as B on ...`. The scan found the shape; this reads it and says what is wrong with the rest of it."""
        self.expect_word("as")
        self.take()
        at = self.peek()[2]
        w = self.word()
        if w == "right":
            raise QueryError("unsupported", at, feature=F_RIGHT, hint=H_RIGHT)
        if w == "cross":
            raise QueryError("unsupported", at, feature=F_CROSS, hint=H_CROSS)
        if w in ("inner", "left", "full", "semi", "anti"):
            self.k += 1
            if w == "left" and self.word() == "outer":
                raise QueryError("unsupported", self.peek()[2], feature=F_OUTER, hint=H_OUTER)
            if w == "full" and self.word() == "outer":
                raise QueryError("unsupported", self.peek()[2], feature=F_FULL, hint=H_FULL)
        if not self.eat_word("join"):
            raise QueryError("syntax", self.peek()[2], expected=WHAT_JOIN_WORD)
        t = self.take()
        if t[0] == "STR":
            path = t[1]
        elif t[0] == "ID" and t[1].lower() == "stdin":
            raise QueryError("unsupported", t[2], feature=F_STDIN_BUILD, hint=H_STDIN_BUILD)
        else:
            raise QueryError("syntax", t[2], expected=WHAT_FILE2)
        if not self.eat_word("as"):
            raise QueryError("syntax", self.peek()[2], expected=WHAT_AS_TABLE)
        tb = self.peek()
        if not alias_ok(tb):
            raise QueryError("syntax", tb[2], expected=WHAT_ALIAS)
        self.k += 1
        if tb[1] == self.join["a"]:
            raise QueryError("syntax", tb[2], expected=WHAT_ALIAS_SAME)
        if not self.eat_word("on"):
            raise QueryError("syntax", self.peek()[2], expected=WHAT_ON)
        pairs = self.on_clause()
        w = self.word()
        if w in ("join", "inner", "left", "right", "full", "cross") or w in ("semi", "anti") and self.word(1) == "join":
            raise QueryError("unsupported", self.peek()[2], feature=F_MORE, hint=H_MORE)
        self.join.update({"path": path, "pairs": pairs, "jconds": self.jconds, "jwh": self.jwh})

    def statement(self):
        if not self.join:
            # a dot is read only when the query is a join (the word `join` is in it); a query that is not the head of one is refused at its first dot as it always was
            for tk in self.t:
                if tk[:2] == ("SYM", "."):
                    raise QueryError("syntax", tk[2], expected="a column, a keyword, a string or a number")
        self.expect_word("select", "select")
        items_at = self.peek()[2]
        items = self.items()
        items_end = self.peek()[2]
        self.bare_names = [alias_of(i) for i in items if alias_of(i) is not None]
        q = {"join": self.join, "items": items, "items_at": items_at, "items_end": items_end, "group_end": None, "source": None, "conds": [], "group": [], "group_at": None, "order": [], "limit": None, "offset": None}
        if self.eat_word("from"):
            t = self.take()
            if t[0] == "STR":
                q["source"] = ("file", t[1])
            elif t[0] == "ID" and t[1].lower() == "stdin":
                q["source"] = ("stdin", None)
            elif t[0] == "ID" and t[1].lower() in ("select", "join", "left", "inner", "cross"):
                raise QueryError("unsupported", t[2], feature="subquery" if t[1].lower() == "select" else "join", hint=H_SUBQUERY if t[1].lower() == "select" else H_JOIN)
            else:
                raise QueryError("syntax", t[2], expected="a 'file name' in quotes, or stdin")
            if self.computed and self.join:
                raise QueryError("unsupported", self.peek()[2], feature="expression", hint=H_EXPRESSION)
            if self.join:
                self.join_head()
            elif self.word() in ("join", "left", "inner", "cross", "full"):
                raise QueryError("unsupported", self.peek()[2], feature="join", hint=H_JOIN)
        if self.computed and self.word() in ("where", "group", "having", "order"):
            raise QueryError("unsupported", self.peek()[2], feature="expression", hint=H_EXPRESSION)
        q["computed"], q["tokens"], q["marks"] = self.computed, self.t, self.marks
        if self.eat_word("where"):
            q["conds"] = self.cond()
        if self.eat_word("group"):
            self.expect_word("by", "by")
            q["group_at"] = self.peek()[2]
            while True:
                at = self.peek()[2]
                e = self.expr()
                if e[1] is not None:
                    raise QueryError("unsupported", at, feature="cast-in-group",
                                     hint="the grammar groups by the text of a column; a grouping by value is the flag --group x:int, x:dec(N) or x:float; a period of a date, a timestamp or a datetime is --group ts:timestamp@day (or @hour, @month, @year)")
                q["group"].append(e[0])
                if not self.eat_sym(","):
                    break
            q["group_end"] = self.peek()[2]
        if self.word() == "having" and not HAVING:
            raise QueryError("unsupported", self.peek()[2], feature="having", hint="there is no having; filter the groups' rows with where, or order and limit the groups")
        if self.word() == "having":
            # conditions as where's on the answer's columns; a mix of and and or in it has no repair, as one in an on has none
            q["having_at"] = self.peek()[2]
            self.k += 1
            kept, before = (self.conds, self.wh), self.mix
            self.conds, self.wh, self.in_having = [], [], True
            self.level(0)
            q["having"] = self.wh
            self.in_having = False
            if before is None and self.mix is not None:
                self.mix_on = True
            self.conds, self.wh = kept
        if self.eat_word("order"):
            self.expect_word("by", "by")
            while True:
                at = self.peek()[2]
                t0, t1 = self.peek(), self.peek(1)
                if self.is_call():
                    k = ("agg", self.agg_call())
                elif self.join and t0[0] in ("ID", "QID") and t0[1] in self.bare_names and alias_ok(t0) and t1[:2] not in (("SYM", "."), ("SYM", "::")):
                    # a bare name in a join is an `as` name of the select list (the only unqualified name a join query has)
                    self.k += 1
                    k = ("col", (("name", t0[1]), None))
                else:
                    k = ("col", self.expr())
                d = False
                if self.eat_word("desc"):
                    d = True
                else:
                    self.eat_word("asc")
                q["order"].append((k, d, at))
                if not self.eat_sym(","):
                    break
        if self.eat_word("limit"):
            q["limit"] = self.number()
            if self.eat_word("offset"):
                q["offset"] = self.number()
        elif self.eat_word("offset"):
            q["offset"] = self.number()
        self.eat_sym(";")
        t = self.peek()
        if t[0] != "END":
            if t[0] == "ID" and t[1].lower() in ("union", "intersect", "except"):
                raise QueryError("unsupported", t[2], feature="union", hint="one statement")
            raise QueryError("syntax", t[2], expected="the end of the query (one statement)")
        return q


# ---- translation to the flags the tool has ---------------------------------------------------------------------------------

def list_name(c):
    """a column as a word of a --select / --group list: a backslash before a comma, a backslash or a leading #."""
    if c[0] == "pos":
        return "#%s" % c[1]
    s = c[1].replace("\\", "\\\\").replace(",", "\\,")
    return "\\" + s if s.startswith("#") else s


def order_name(c):
    """a column in an --order-by key: a backslash before a comma, a backslash, a colon, and a leading # or - (an at-sign is NOT escapable here)."""
    if c[0] == "pos":
        return "#%s" % c[1]
    s = c[1].replace("\\", "\\\\").replace(",", "\\,").replace(":", "\\:")
    return "\\" + s if s[:1] in ("#", "-") else s


def agg_name(c):
    """a column inside an --agg item: as a list name, and a colon or an at-sign (a type or a scale suffix) is escaped too."""
    s = list_name(c)
    return s.replace(":", "\\:").replace("@", "\\@")


def type_suffix(ty):
    if ty is None:
        return ""
    return {"int": ":int", "float": ":float", "date": ":date", "datetime": ":datetime", "timestamp": ":timestamp"}.get(ty[0]) or ":dec(%d)" % ty[1]


def where_word(c):
    """a column in --where: bare when it is a plain identifier that is not one of the grammar's three words, else 'quoted' (never a position or a keyword)."""
    if c[0] == "pos":
        return "#%s" % c[1]
    if IDENT.fullmatch(c[1]) and c[1] not in where_words():
        return c[1]
    if len(c) == 4 and c[3] == "b":
        # a column of the second table of a join, alias.name, is one word of the grammar when both halves are plain words
        alias = c[1][:len(c[1]) - len(c[2]) - 1]
        if IDENT.fullmatch(alias) and IDENT.fullmatch(c[2]) and c[2] not in where_words():
            return c[1]
    return "'" + c[1].replace("'", "''") + "'"


def where_value(v):
    return v[1] if v[0] == "num" else "'" + v[1].replace("'", "''") + "'"


def agg_label(a):
    """the output column an aggregate has (and what --sort names)."""
    if a["fn"] == "count":
        return "count"
    return "%s:%s" % (a["fn"], a["arg"][0][1] if a["arg"][0][0] == "name" else "#" + a["arg"][0][1])


def agg_item(a):
    if a["fn"] == "count":
        return "count"
    col, ty = a["arg"]
    s = "%s:%s%s" % (a["fn"], agg_name(col), type_suffix(ty))
    if a["fn"] == "mean" and a.get("scale") is not None:
        s += "@%d" % a["scale"]
    return s


def same_agg(a, b):
    return a["fn"] == b["fn"] and a.get("arg") == b.get("arg") and a.get("scale") == b.get("scale")


def alias_of(item):
    """the name an item of the select list is given by `as`, or None."""
    return item[3] if item[0] == "col" else (item[1].get("alias") if item[0] == "agg" else None)


def rename_new(name):
    """a new label as --rename's list writes it: a backslash before a comma, a backslash and a leading #."""
    s = name.replace("\\", "\\\\").replace(",", "\\,")
    return "\\" + s if s.startswith("#") else s


def item_label(item):
    """the label an item has before any rename (None when it is a position, whose header name the front end does not know)."""
    if item[0] == "col":
        return item[1][1] if item[1][0] == "name" else None
    a = item[1]
    if a["fn"] == "count":
        return "count"
    return None if a["arg"][0][0] == "pos" else agg_label(a)


def translate(q):
    """Return (argv, source): argv the flags, source ('file', name) or ('stdin', None) or None. `q` is str (Latin-1 view of the bytes) or bytes."""
    if isinstance(q, bytes):
        q = q.decode("latin-1")
    ast = P(q).parse()
    try:
        return _translate(ast)
    except QueryError as e:
        if e.kind == "group-mismatch":
            e.select = q[ast["items_at"]:ast["items_end"]].strip()
            e.group_by = q[ast["group_at"]:ast["group_end"]].strip() if ast["group_at"] is not None else ""
        raise


def translate_ignoring_mix(q):
    """The flags of a query that is whole but for `and` mixed with `or` at one level (the clause is written as it stands): what the repair of `query.mixed-and-or` starts from."""
    if isinstance(q, bytes):
        q = q.decode("latin-1")
    p = P(q)
    try:
        ast = p.statement()
    except QueryError as e:
        raise p.pick(p.operator(e))
    if p.pending is not None:
        raise p.pending
    if p.mix_on:
        raise QueryError("mixed", p.mix)      # the mix is inside the conditions of an on: the repair of a where clause does not read it
    ast["where"] = p.wh
    return _translate(ast)


def having_item(c, ast):
    """the place in the select list of the column a condition of the having is about (docs/query.md section 19)."""
    items = ast["items"]
    col, ty = c["col"]
    if col[0] == "agg":
        hits = [n for n, it in enumerate(items) if it[0] == "agg" and same_agg(it[1], col[1])]
        if not hits:
            raise QueryError("group-mismatch", c["at"], expected="an aggregate that is in the select list")
        return hits[0]
    if ty is None and col[0] == "name":
        hits = [n for n, it in enumerate(items) if alias_of(it) == col[1]]
        if len(hits) > 1:
            raise QueryError("group-mismatch", c["at"], expected=WHAT_HAVING_AMBIGUOUS)
        if hits:
            return hits[0]
    if ty is None and col in ast["group"]:
        return ast["group"].index(col)
    raise QueryError("group-mismatch", c["at"], expected="a group by column or an aggregate of the select list")


def having_text(wh, ast):
    """--having: the conditions with each column by its place in the answer."""
    text = ""
    for c in wh:
        if c in ("(", ")"):
            text += c
        elif c == "not":
            text += "not "
        elif isinstance(c, str):
            text += " %s " % c
        else:
            w = "#%d" % (having_item(c, ast) + 1)
            if c["op"] in ("in", "not in"):
                text += w + " %s (" % c["op"] + ", ".join(where_value(v) for v in c["vals"]) + ")"
            else:
                text += "%s %s %s" % (w, c["op"], where_value(c["vals"][0]))
    return text


def where_text(wh, own=False):
    """The text of a where clause (the leaves and the structure `unit` kept), a column by its name in the joined row, or by the name its own file gives it (`own`: --join-where)."""
    text = ""
    for c in wh:
        if c in ("(", ")"):
            text += c
        elif c == "not":
            text += "not "
        elif isinstance(c, str):
            text += " %s " % c
        else:
            col, ty = c["col"]
            if own and col[0] == "name" and len(col) == 4:
                col = ("name", col[2])
            w = where_word(col) + type_suffix(ty)
            if c["op"] in ("in", "not in"):
                text += w + " %s (" % c["op"] + ", ".join(where_value(v) for v in c["vals"]) + ")"
            else:
                text += "%s %s %s" % (w, c["op"], where_value(c["vals"][0]))
    return text


def on_name(name):
    """a column in --on: a backslash before a comma, a backslash, an equals sign, a colon, and a leading #."""
    s = name.replace("\\", "\\\\").replace(",", "\\,").replace("=", "\\=").replace(":", "\\:")
    return "\\" + s if s.startswith("#") else s


def join_flags(j):
    on = ",".join("%s=%s%s" % (on_name(p[0]), on_name(p[1]), type_suffix(p[2])) for p in j["pairs"])
    out = ["--join", j["path"], "--on", on, "--join-type", j["type"]]
    if j["type"] in ("inner", "left", "full"):
        out += ["--join-prefix", j["b"] + "."]
    if j["jwh"]:
        out += ["--join-where", where_text(j["jwh"], own=True)]
    return out


def compute_name(name):
    return "'" + name.replace("'", "''") + "'"


def compute_text(ast):
    """the expressions as --compute's definitions, NAME=EXPR;... (docs/query.md section 20)."""
    t, marks, out = ast["tokens"], ast["marks"], []
    for n, (s, e, name, at) in enumerate(ast["computed"]):
        if n:
            out.append(";")
        out.append(compute_name(name[1]) + "=")
        operand, i = False, s
        while i < e:
            k = t[i]
            if k[0] == "NUM":
                out.append(k[1][1:] if not operand and k[1].startswith("+") else k[1])
                operand, i = True, i + 1
            elif k[0] == "SYM":
                m = marks.get(i)
                if m == "@":
                    out.append("@")
                elif m != "bare":
                    out.append(k[1])
                operand, i = k[1] == ")", i + 1
            elif k[0] == "ID" and marks.get(i) in (1, 2, 3):
                out.append({1: "(", 2: "round(", 3: ""}[marks[i]])
                operand, i = False, i + 2
            else:
                cast = k[0] == "ID" and k[1].lower() == "cast" and t[i + 1][:2] == ("SYM", "(")
                c, ty = (i + 2, i + 4) if cast else (i, i + 2)
                out.append("#" + t[c][1] if t[c][0] == "POS" else compute_name(t[c][1]))
                if t[ty][1].lower() == "int":
                    out.append(":int")
                    after = ty + 1
                else:
                    out.append(":dec(%d)" % int(t[ty + 2][1]))
                    after = ty + 4
                operand, i = True, after + 1 if cast else after
    return "".join(out)


def _translate(ast):
    if ast.get("computed"):
        argv = ["--compute", compute_text(ast)]
        if ast["limit"] is not None:
            argv += ["--limit", str(ast["limit"])]
        if ast["offset"] is not None:
            argv += ["--from", str(ast["offset"])]
        return argv, ast["source"]
    items, argv = ast["items"], []
    aggs = [i[1] for i in items if i[0] == "agg"]
    cols = [i for i in items if i[0] == "col"]
    star = any(i[0] == "star" for i in items)
    grouped = bool(aggs) or bool(ast["group"])
    if grouped:
        gnames = ast["group"]
        # the select list is the group columns, in the group by order, then the aggregates (what the output is)
        if star:
            raise QueryError("group-mismatch", ast["items_at"], expected="the group columns then the aggregates, not *")
        order_ok = [i[0] for i in items] == ["col"] * len(cols) + ["agg"] * len(aggs)
        if not order_ok or [c[1] for c in cols] != gnames:
            raise QueryError("group-mismatch", cols[0][2] if cols else ast["items_at"],
                             expected="the select list is the group by columns in the same order, then the aggregates")
        if not aggs:
            raise QueryError("group-mismatch", ast["items_at"], expected="at least one aggregate, count(*) at least (a grouping always counts something)")
        if gnames:
            argv += ["--group", ",".join(list_name(c) for c in gnames)]
        argv += ["--agg", ",".join(agg_item(a) for a in aggs)]
    else:
        if not star:
            argv += ["--select", ",".join(list_name(c[1]) for c in cols)]
    if "having" in ast:
        if not grouped:
            raise QueryError("group-mismatch", ast["having_at"], expected=WHAT_HAVING_GROUPED)
        hv = having_text(ast["having"], ast)
    if ast["conds"]:
        argv += ["--where", where_text(ast["where"])]
    if ast["order"]:
        if grouped:
            if len(ast["order"]) != 1:
                raise QueryError("unsupported", ast["order"][1][2], feature="order-by-two-keys", hint="a grouping is ordered by one output column")
            (kind, k), desc, at = ast["order"][0][0], ast["order"][0][1], ast["order"][0][2]
            if kind == "agg":
                if not any(same_agg(k, a) for a in aggs):
                    raise QueryError("group-mismatch", at, expected="an aggregate that is in the select list")
                if k.get("arg") and k["arg"][0][0] == "pos":
                    raise QueryError("unsupported", at, feature="order-by-position", hint="--sort names output columns by their header name: name the column instead of its position")
                j = [n for n, it in enumerate(items) if it[0] == "agg" and same_agg(k, it[1])][0]
            else:
                hits = [n for n, it in enumerate(items) if k[1] is None and k[0][0] == "name" and alias_of(it) == k[0][1]]
                if len(hits) > 1:
                    raise QueryError("group-mismatch", at, expected=WHAT_ALIAS_AMBIGUOUS)
                if hits:
                    j = hits[0]
                else:
                    if k[1] is not None or k[0] not in ast["group"]:
                        raise QueryError("group-mismatch", at, expected="a group by column or an aggregate of the select list")
                    if k[0][0] == "pos":
                        raise QueryError("unsupported", at, feature="order-by-position", hint="--sort names output columns by their header name: name the column instead of its position")
                    j = ast["group"].index(k[0])
            key = alias_of(items[j]) or item_label(items[j])
            # (only when an alias is involved: two aggregates of one label and no alias are what main always sorted by the first of)
            if any((alias_of(it) or item_label(it)) == key and (alias_of(it) is not None or alias_of(items[j]) is not None) for it in items[:j]):
                raise QueryError("group-mismatch", at, expected=WHAT_SORT_AMBIGUOUS)
            if key.startswith("-"):
                raise QueryError("unsupported", at, feature="order-by-dash-name", hint="--sort has no escape for a name that starts with -")
            argv += ["--sort", ("-" if desc else "") + key]
        else:
            keys = []
            for (kind, k), desc, at in ast["order"]:
                if kind == "agg":
                    raise QueryError("group-mismatch", at, expected="a column (an aggregate needs a group by or an aggregate select list)")
                col, ty = k
                if col[0] == "name":
                    hits = [it for it in items if alias_of(it) == col[1]]
                    if len(hits) > 1:
                        raise QueryError("group-mismatch", at, expected=WHAT_ALIAS_AMBIGUOUS)
                    if hits:
                        col = hits[0][1]
                keys.append(("-" if desc else "") + order_name(col) + type_suffix(ty))
            argv += ["--order-by", ",".join(keys)]
    aliased = [(n, alias_of(it)) for n, it in enumerate(items) if alias_of(it) is not None]
    if aliased:
        argv += ["--rename", ",".join("#%d=%s" % (n + 1, rename_new(a)) for n, a in aliased)]
    if "having" in ast:
        argv += ["--having", hv]
    if ast["limit"] is not None:
        argv += ["--limit", str(ast["limit"])]
    if ast["offset"] is not None:
        argv += ["--from", str(ast["offset"])]
    if ast.get("join"):
        argv = join_flags(ast["join"]) + argv
    if star and not ast["conds"] and not ast["order"] and not grouped:
        argv = ["--rows"] + argv        # `select *` alone has no other flag form
    return argv, ast["source"]


if __name__ == "__main__":
    if len(sys.argv) > 1:
        try:
            argv, src = translate(sys.argv[1])
            print(json.dumps({"argv": argv, "source": src}))
        except QueryError as e:
            print(json.dumps({"error": e.kind, "offset": e.offset, "expected": e.expected, "feature": e.feature, "hint": e.hint}))
            sys.exit(2)
