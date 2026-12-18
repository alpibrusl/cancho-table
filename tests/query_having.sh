#!/bin/sh
# `having` in --query (docs/query.md section 19): each query answers what the flags it stands for answer, byte for byte, in csv and in json; what a having cannot say is
# refused where it stands; and the statement --explain writes for a --having runs to the same bytes. With duckdb at hand, a few answers are compared with its own.
#
#     sh tests/query_having.sh build/table
table=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
d="$(mktemp -d)"
trap 'rm -rf "$d"' EXIT
cd "$d" || exit 2
failed=0
held() { # <what> <0 if it holds>
    if [ "$2" = 0 ]; then echo "ok    $1"; else echo "FAILS $1"; failed=1; fi
}

# 6,000 rows: a city of 4 (857 rows in c0, 1,714 or 1,715 in the others), a name of 37 (one with a quote in it; 162 or 163 rows), an integer whose sum by name is from -11 to 12, a decimal
awk 'BEGIN {
    print "id,qty,price,name,city";
    for (r = 1; r <= 6000; r++) {
        n = "n" r % 37;
        if (r % 37 == 5) { n = "it'"'"'s" }
        printf "%d,%d,%d.%02d,%s,c%d\n", r, (r * 7) % 23 - 11, r % 90, (r * 13) % 100, n, (r * r) % 7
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

same "a count" "select city, count(*) from 'f.csv' group by city having count(*) > 857" --group city --agg count --having '#2 > 857'
same "a sum, typed as the select list types it" "select name, sum(qty::int) from 'f.csv' group by name having sum(qty::int) < -7" --group name --agg sum:qty:int --having '#2 < -7'
same "a decimal sum" "select city, sum(price::dec(2)) from 'f.csv' group by city having sum(price::dec(2)) >= 76852.59" --group city --agg 'sum:price:dec(2)' --having '#2 >= 76852.59'
same "a mean at 2 digits" "select name, mean(qty::int, 2) from 'f.csv' group by name having mean(qty::int, 2) > 0.05" --group name --agg 'mean:qty:int@2' --having '#2 > 0.05'
same "count(distinct)" "select name, count(distinct city) from 'f.csv' where city != 'c0' or name != 'n1' group by name having count(distinct city) < 4" --where "city != 'c0' or name != 'n1'" --group name --agg distinct:city --having '#2 < 4'
same "min and max" "select city, min(qty::int), max(qty::int) from 'f.csv' group by city having min(qty::int) = -11 and max(qty::int) = 11" --group city --agg min:qty:int,max:qty:int --having '#2 = -11 and #3 = 11'
same "the group column" "select name, count(*) from 'f.csv' group by name having name in ('n1', 'n2', 'it''s')" --group name --agg count --having "#1 in ('n1', 'n2', 'it''s')"
same "like, the group column" "select name, count(*) from 'f.csv' group by name having name like 'n1%'" --group name --agg count --having "#1 starts_with 'n1'"
same "an as name" "select city, count(*) as n from 'f.csv' group by city having n > 857" --group city --agg count --rename '#2=n' --having '#2 > 857'
same "an as name that is another column's label" "select city as count, count(*) from 'f.csv' group by city having count(*) > 857 and count != 'c0'" --group city --agg count --rename '#1=count' --having "#2 > 857 and #1 != 'c0'"
same "or, not and parentheses" "select city, count(*) from 'f.csv' group by city having not (count(*) > 857) or (city = 'c1' or city = 'c2')" --group city --agg count --having "not (#2 > 857) or (#1 = 'c1' or #1 = 'c2')"
same "not before a condition" "select city, count(*) from 'f.csv' group by city having not count(*) > 857" --group city --agg count --having 'not (#2 > 857)'
same "between" "select name, count(*) from 'f.csv' group by name having count(*) between 162 and 162" --group name --agg count --having '(#2 >= 162 and #2 <= 162)'
same "not between" "select name, count(*) from 'f.csv' group by name having count(*) not between 162 and 162" --group name --agg count --having 'not (#2 >= 162 and #2 <= 162)'
same "an aggregate the select list holds twice" "select city, count(*), count(*) from 'f.csv' group by city having count(*) > 857" --group city --agg count,count --having '#2 > 857'
same "a position in the aggregate" "select city, sum(#2::int) from 'f.csv' group by city having sum(#2::int) > 0" --group city --agg 'sum:#2:int' --having '#2 > 0'
same "no group by" "select count(*), sum(qty::int) from 'f.csv' having count(*) > 5" --agg count,sum:qty:int --having '#1 > 5'
same "where, having, order by, limit" "select name, count(*) from 'f.csv' where city != 'c0' group by name having count(*) > 120 order by count(*) desc limit 5" --where "city != 'c0'" --group name --agg count --having '#2 > 120' --sort -count --limit 5
a=$("$table" --format csv --top 3 --query "select name, count(*) from 'f.csv' group by name having count(*) > 162 order by name")
b=$("$table" --format csv --group name --agg count --having '#2 > 162' --sort name --top 3 f.csv)
[ "$a" = "$b" ] && [ "$(echo "$a" | wc -l)" -eq 4 ]
held "with --top beside it: the top 3 of the 6 kept" $?

# none kept: the answer is the header alone, and the group count says 0
a=$("$table" --format csv --query "select city, count(*) from 'f.csv' group by city having count(*) > 6000")
[ "$a" = "city,count" ]
held "no group kept: the header alone" $?
"$table" --query "select city, count(*) from 'f.csv' group by city having count(*) > 857" | grep -q '"group_count":3}'
held "group_count counts the kept groups" $?

# a join: an aggregate, and a group column written alias.column
awk 'BEGIN { print "city,region"; for (c = 0; c < 7; c++) printf "c%d,r%d\n", c, c % 3 }' > g.csv
a=$("$table" --format csv --query "select b.region, count(*) from 'f.csv' as a join 'g.csv' as b on a.city = b.city group by b.region having count(*) > 2000 and b.region != 'r2'")
b=$("$table" --format csv --join g.csv --on city=city --join-prefix b. --group b.region --agg count --having "#2 > 2000 and #1 != 'r2'" f.csv)
[ "$a" = "$b" ] && [ "$(echo "$a" | wc -l)" -ge 2 ]
held "a join's having" $?

refused() { # <what> <query> <rule> <where in the query: the text the offset is the first byte of, after the word having when the query has one> [<text the detail has>]
    out=$("$table" --query "$2" 2>&1)
    status=$?
    at=$(printf '%s' "$2" | awk -v m="$4" '{ h = index($0, "having"); s = substr($0, h + 1); i = index(s, m); if (h == 0 || i == 0) { h = 0; i = index($0, m) } print h + i - 1 }')
    [ "$status" = 2 ] && echo "$out" | grep -q "\"rule\":\"$3\"" && echo "$out" | grep -q "\"offset\":$at[,}]" && { [ -z "$5" ] || echo "$out" | grep -qF "$5"; }
    held "refused: $1" $?
}
refused "an aggregate the select list does not hold" "select city, count(*) from 'f.csv' group by city having sum(qty::int) > 1" query.group-mismatch "sum(" '"reason":"a having says the answer'"'"'s columns: which column was meant, or whether to select the aggregate it names, is not known"'
refused "the same aggregate of another type" "select city, sum(qty::int) from 'f.csv' group by city having sum(qty) > 1" query.group-mismatch "sum(qty)" '"expected":"an aggregate that is in the select list"'
refused "a column that is no group column" "select city, count(*) from 'f.csv' group by city having name = 'n1'" query.group-mismatch "name" '"expected":"a group by column or an aggregate of the select list"'
refused "a typed group column" "select city, count(*) from 'f.csv' group by city having city::int = 1" query.group-mismatch "city::"
refused "an as name of two columns" "select city as x, count(*) as x from 'f.csv' group by city having x > 1" query.group-mismatch "x >" '"expected":"a having name that is the alias of one column of the answer only"'
refused "a having with no grouping" "select id from 'f.csv' having count(*) > 1" query.group-mismatch "having" 'having keeps or drops groups'
refused "and mixed with or, no repair" "select city, count(*) from 'f.csv' group by city having count(*) > 1 and city = 'c1' or city = 'c2'" query.mixed-and-or "or" '"repair":{"kind":"none"'
refused "a decimal for a count" "select city, count(*) from 'f.csv' group by city having count(*) > 1.5" query.syntax "1.5" '"column":"count","type":"int","value":"1.5"'
refused "a text for a sum, in a list" "select city, sum(qty::int) from 'f.csv' group by city having city = 'c1' or sum(qty::int) in (1, 'x')" query.syntax "'x'" '"type":"int","value":"'"'x'"'"'
refused "a column compared with a column" "select city, count(*) from 'f.csv' group by city having count(*) > city" query.unsupported "city" '"feature":"column-comparison"'
refused "a having after the order by" "select city, count(*) from 'f.csv' group by city order by city having count(*) > 1" query.syntax "having"
refused "an aggregate in where" "select city, count(*) from 'f.csv' where count(*) > 1 group by city" query.syntax "(*) > 1"
refused "a mean at another scale" "select city, mean(qty::int, 2) from 'f.csv' group by city having mean(qty::int, 3) > 0" query.group-mismatch "mean(" '"expected":"an aggregate that is in the select list"'
refused "a decimal for a count, in a join whose on has a value too" "select b.region, count(*) from 'f.csv' as a join 'g.csv' as b on a.city = b.city and b.region != 'r9' group by b.region having count(*) > 1.5" query.syntax "1.5" '"column":"count","type":"int","value":"1.5"'
# the repair of and mixed with or in the where: both readings, each with the having as --having (and the join's flags, in a join)
out=$("$table" --query "select city, count(*) from 'f.csv' where city = 'c1' or city = 'c2' and qty = 1 group by city having count(*) > 1" 2>&1)
echo "$out" | grep -qF '"--where","city = '"'c1'"' or (city = '"'c2'"' and qty = 1)","--having","#2 > 1","f.csv"' && echo "$out" | grep -qF '"--where","(city = '"'c1'"' or city = '"'c2'"') and qty = 1","--having","#2 > 1","f.csv"'
held "the repair of a mixed where carries the having" $?
out=$("$table" --query "select b.region, count(*) from 'f.csv' as a join 'g.csv' as b on a.city = b.city and b.region != 'r9' where a.city = 'c1' or a.city = 'c2' and a.qty = '1' group by b.region having count(*) > 1" 2>&1)
[ "$(echo "$out" | grep -oF '"--join","g.csv","--on","city=city","--join-type","inner","--join-prefix","b.","--join-where","region != '"'r9'"'","--group","b.region"' | wc -l)" -ge 2 ] && [ "$(echo "$out" | grep -oF '"--having","#2 > 1","f.csv"' | wc -l)" -ge 2 ]
held "the repair of a mixed where in a join: the join's flags and the having" $?
out=$("$table" --query "select city, count(*) from 'f.csv' group by city having count(*) > 1" --having 'count > 1' f.csv 2>&1)
[ $? = 2 ] && echo "$out" | grep -q '"rule":"args.conflict"' && echo "$out" | grep -q -- '--query --having'
held "refused: --having beside a query that says the plan" $?

# --explain of a --having: the plan's own statement, which --query runs to the same bytes; one the dialect cannot say has the note sql.having
roundtrip() { # <what> <flags...>
    what=$1; shift
    sql=$("$table" --explain "$@" f.csv | python3 -c 'import json, sys; print(json.load(sys.stdin)["data"]["explain"]["sql"])')
    a=$("$table" --format csv "$@" f.csv)
    b=$("$table" --format csv --query "$sql")
    [ "$a" = "$b" ] && [ "$(echo "$a" | wc -l)" -ge 2 ] && echo "$sql" | grep -q ' having '
    held "explain writes a having that runs to the same bytes: $what" $?
}
roundtrip "names" --group city --agg count,sum:qty:int --having "count > 857 and 'sum:qty' < 100"
roundtrip "a position, and text" --group name --agg count --having "#2 >= 162 or name = 'it''s'"
roundtrip "a mean, a distinct, not" --group city --agg 'mean:qty:int@2,distinct:name' --having "not (mean:qty > 0.05) and distinct:name = 37"
roundtrip "starts_with and ends_with" --group name --agg count --having "name starts_with 'n1' or name ends_with 's'"
roundtrip "no group" --agg count --having 'count > 5'
"$table" --explain --group city --agg count,sum:qty:int --having "'sum:qty' > ('count')" f.csv | grep -q '"notes":\["sql.having: '
held "explain: two columns compared has no statement, the note says so" $?

# duckdb, when it is at hand (CI installs it): the same groups kept
if python3 -c 'import duckdb' 2>/dev/null; then
    for pair in "count(*) > 857|city, count(*)|city" "sum(qty::int) < -7|name, sum(qty::int)|name" "count(*) between 162 and 162 and name like 'n1%'|name, count(*)|name"; do
        hv=${pair%%|*}; rest=${pair#*|}; sel=${rest%%|*}; key=${rest#*|}
        a=$("$table" --format csv --query "select $sel from 'f.csv' group by $key having $hv order by $key" | tail -n +2)
        b=$(python3 -c "
import duckdb, sys
q = sys.argv[1].replace('::int', '::bigint')
for row in duckdb.sql(q).fetchall():
    print(','.join(str(v) for v in row))
" "select $sel from read_csv('f.csv', all_varchar=true) group by $key having $hv order by $key")
        [ "$a" = "$b" ] && [ -n "$a" ]
        held "duckdb keeps the same groups: $hv" $?
    done
else
    echo "skip  duckdb is not at hand"
fi

exit $failed
