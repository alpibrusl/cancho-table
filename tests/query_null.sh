#!/bin/sh
# `is null` in --query (docs/query.md section 21): `c is null` answers what `c = ''` answers and `c is not null` what `c != ''` does, byte for byte, in csv and in json, in a where, an on and a
# having; what `is` cannot say is refused where it stands; and a left join's `where b.k is null` keeps the rows anti keeps, but for an empty key. With duckdb at hand (which reads an empty cell
# as NULL), the rows it keeps are compared with its own.
#
#     sh tests/query_null.sh build/table
table=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
d="$(mktemp -d)"
trap 'rm -rf "$d"' EXIT
cd "$d" || exit 2
failed=0
held() { # <what> <0 if it holds>
    if [ "$2" = 0 ]; then echo "ok    $1"; else echo "FAILS $1"; failed=1; fi
}

# 3,000 rows: an integer empty in every 7th row, a text empty in every 5th, a group of 4 (empty in every 9th row), a column named "and"
awk 'BEGIN {
    print "id,qty,name,city,and";
    for (r = 1; r <= 3000; r++) {
        q = (r % 7 == 0) ? "" : (r * 7) % 23 - 11;
        n = (r % 5 == 0) ? "" : "n" r % 37;
        c = (r % 9 == 0) ? "" : "c" r % 4;
        printf "%d,%s,%s,%s,%s\n", r, q, n, c, (r % 3 == 0) ? "" : "x"
    }
}' > f.csv

same() { # <what> <query> <flags...>: the query and the flags answer the same bytes, an answer of at least one row
    what=$1; q=$2; shift 2
    for fmt in csv json; do
        a=$("$table" --query "$q" --format "$fmt" 2>&1; echo "status $?")
        b=$("$table" "$@" --format "$fmt" f.csv 2>&1; echo "status $?")
        [ "$a" = "$b" ] && echo "$a" | grep -q '^status 0$' && { [ "$(echo "$a" | wc -l)" -gt 2 ] || echo "$a" | grep -q '"rows":\[\['; }
        held "$what ($fmt)" $?
    done
}

same "is null" "select id, qty from 'f.csv' where qty is null" --select id,qty --where "qty = ''"
same "is not null" "select id, name from 'f.csv' where name is not null limit 50" --select id,name --where "name != ''" --limit 50
same "a typed column: the guard" "select id, qty from 'f.csv' where qty::int is not null and qty::int > 5" --select id,qty --where "qty != '' and qty:int > 5"
same "cast: the type dropped" "select id from 'f.csv' where cast(qty as int) is null" --select id --where "qty = ''"
same "not before it" "select id from 'f.csv' where not name is null and not (city is null)" --select id --where "not (name = '') and not (city = '')"
same "or and parentheses" "select id from 'f.csv' where (name is null or city is null) and qty is not null" --select id --where "(name = '' or city = '') and qty != ''"
same "a position" "select id from 'f.csv' where #2 is null" --select id --where "#2 = ''"
same "a keyword column" "select id from 'f.csv' where \"and\" is null" --select id --where "'and' = ''"
same "a group column in a having" "select city, count(*) from 'f.csv' group by city having city is null" --group city --agg count --having "#1 = ''"
same "is not null in a having, an as name of a group column" "select city as c, count(*) from 'f.csv' group by city having c is not null order by city" --group city --agg count --rename '#1=c' --having "#1 != ''" --sort c
same "count(distinct) beside it" "select city, count(distinct name) from 'f.csv' where name is not null group by city" --where "name != ''" --group city --agg distinct:name

# a join: where on the second table, and its on
awk 'BEGIN { print "k,tier"; for (r = 1; r <= 3000; r += 2) printf "%d,%s\n", r, (r % 3 == 0) ? "" : "t" r % 5; print ",blank" }' > g.csv
printf 'id,v\n1,a\n,b\n2,c\n3,d\n' > p.csv
printf 'k,w\n1,x\n,y\n' > q.csv
a=$("$table" --format csv --query "select a.id, b.tier from 'f.csv' as a left join 'g.csv' as b on a.id = b.k where b.k is null")
b=$("$table" --format csv --join g.csv --on id=k --join-type left --join-prefix b. --select id,b.tier --where "b.k = ''" f.csv)
[ "$a" = "$b" ] && [ "$(echo "$a" | wc -l)" -eq 1501 ]
held "a left join's where b.k is null: the 1,500 rows with no match" $?
c=$("$table" --format csv --query "select a.id from 'f.csv' as a anti join 'g.csv' as b on a.id = b.k")
[ "$(echo "$a" | cut -d, -f1)" = "$c" ]
held "the same rows as anti" $?
a=$("$table" --format csv --query "select a.id, b.tier from 'f.csv' as a left join 'g.csv' as b on a.id = b.k and b.tier is not null limit 30")
b=$("$table" --format csv --join g.csv --on id=k --join-type left --join-prefix b. --join-where "tier != ''" --select id,b.tier --limit 30 f.csv)
[ "$a" = "$b" ] && echo "$a" | grep -q '^3,$' && echo "$a" | grep -q '^1,t1$'
held "is not null in an on: --join-where, the row padded" $?
a=$("$table" --format csv --query "select a.v from 'p.csv' as a left join 'q.csv' as b on a.id = b.k where b.k is null")
c=$("$table" --format csv --query "select a.v from 'p.csv' as a anti join 'q.csv' as b on a.id = b.k")
[ "$a" = "$(printf 'v\nb\nc\nd')" ] && [ "$c" = "$(printf 'v\nc\nd')" ]
held "an empty key matches an empty key: is null keeps that row, anti does not" $?

# JSON lines: a null and a missing key are the empty cell with --absent empty
printf '{"a":1,"b":null}\n{"a":2,"b":"x"}\n{"a":3}\n{"a":4,"b":""}\n' > j.jsonl
a=$("$table" --query "select a from 'j.jsonl' where b is null" --input-format jsonl --fields a,b --absent empty --format csv)
[ "$a" = "$(printf 'a\n1\n3\n4')" ]
held "JSON lines: a null, a missing key and an empty text" $?
a=$("$table" --query "select a from stdin where b is not null" --input-format jsonl --fields a,b --absent empty --format csv < j.jsonl)
[ "$a" = "$(printf 'a\n2')" ]
held "JSON lines from stdin: is not null" $?

refused() { # <what> <query> <rule> <the text the offset is the first byte of (its last occurrence)> [<text the answer has>]
    out=$("$table" --query "$2" 2>&1)
    status=$?
    at=$(printf '%s' "$2" | awk -v m="$4" '{ s = $0; at = -1; base = 0; while ((i = index(s, m)) > 0) { at = base + i - 1; base = base + i; s = substr(s, i + 1) } print at }')
    [ "$status" = 2 ] && echo "$out" | grep -q "\"rule\":\"$3\"" && echo "$out" | grep -q "\"offset\":$at[,}]" && { [ -z "$5" ] || echo "$out" | grep -qF "$5"; }
    held "refused: $1" $?
}
refused "is true" "select id from 'f.csv' where name is true" query.unsupported "is" '"feature":"is-null"'
refused "is not true" "select id from 'f.csv' where name is not true" query.unsupported "is" "is takes null and not null"
refused "is distinct from" "select id from 'f.csv' where name is distinct from 'x'" query.unsupported "is distinct"
refused "a bare is" "select id from 'f.csv' where name is" query.unsupported "is"
refused "= null" "select id from 'f.csv' where name = null" query.unsupported "null" '"feature":"null"'
refused "null is null" "select id from 'f.csv' where null is null" query.syntax "null is"
refused "is null twice" "select id from 'f.csv' where name is null null" query.syntax "null" '"expected":"the end of the query (one statement)"'
refused "an aggregate is never empty" "select city, count(*) from 'f.csv' group by city having count(*) is null" query.syntax "null" '"expected":"an integer, because the column is :int"'
refused "a typed aggregate, matched with its type" "select city, sum(qty::int) from 'f.csv' where qty != '' group by city having sum(qty::int) is null" query.syntax "null" '"column":"qty"'
refused "nor an as name of one" "select city, count(*) as n from 'f.csv' group by city having n is not null" query.syntax "null" '"type":"int"'
refused "a column that is not a group column" "select city, count(*) from 'f.csv' group by city having name is null" query.group-mismatch "name is"

# --explain: the statement of the flags it stands for, run back to the same bytes
for q in "select id, qty from 'f.csv' where qty::int is not null and qty::int > 5 limit 9" "select city, count(*) from 'f.csv' group by city having city is null"; do
    s=$("$table" --query "$q" --explain | sed -n 's/.*"sql":"\(.*\)","sql_flags".*/\1/p' | sed 's/\\"/"/g')
    a=$("$table" --query "$q" --format csv; echo "status $?")
    b=$("$table" --query "$s" --format csv; echo "status $?")
    [ -n "$s" ] && [ "$a" = "$b" ] && echo "$a" | grep -q '^status 0$' && echo "$s" | grep -qF "= ''"
    held "--explain writes = '' and it runs to the same bytes: $q" $?
done

# duckdb, when it is at hand (CI installs it): it reads an empty cell as NULL, so the same rows
if python3 -c 'import duckdb' 2>/dev/null; then
    for w in "qty is null" "name is not null and city is null" "not (qty is null or name is null)"; do
        a=$("$table" --format csv --query "select id from 'f.csv' where $w" | tail -n +2)
        b=$(python3 -c "
import duckdb, sys
for row in duckdb.sql(sys.argv[1]).fetchall():
    print(row[0])
" "select id from read_csv('f.csv', all_varchar=true) where $w order by id::bigint")
        [ "$a" = "$b" ] && [ -n "$a" ]
        held "duckdb keeps the same rows: $w" $?
    done
    a=$("$table" --format csv --query "select a.id from 'f.csv' as a left join 'g.csv' as b on a.id = b.k where b.k is null" | tail -n +2)
    b=$(python3 -c "
import duckdb, sys
for row in duckdb.sql(sys.argv[1]).fetchall():
    print(row[0])
" "select a.id from read_csv('f.csv', all_varchar=true) as a left join read_csv('g.csv', all_varchar=true) as b on a.id = b.k where b.k is null order by a.id::bigint")
    [ "$a" = "$b" ] && [ -n "$a" ]
    held "duckdb keeps the same rows: a left join's b.k is null" $?
else
    echo "skip  duckdb is not at hand"
fi

exit $failed
