#!/bin/sh
# `union all` in --query (docs/query.md section 22): the branches' files read one after another as one table, as the files of a pattern are (docs/readers.md section 14),
# so a union all answers what one file of the first one's header and every branch's records answers, byte for byte, in csv and json, its order by, limit and offset over
# the whole; each branch is the first one with only its path changed, and anything else is refused at its byte with the feature named; a refusal of a file names
# that file. With duckdb at hand, its own union all of the same files is compared.
#
#     sh tests/query_union.sh build/table
table=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
d="$(mktemp -d)"
trap 'rm -rf "$d"' EXIT
cd "$d" || exit 2
failed=0
held() { # <what> <0 if it holds>
    if [ "$2" = 0 ]; then echo "ok    $1"; else echo "FAILS $1"; failed=1; fi
}

# Three files: a quoted field across two lines in every 11th record, a comma in a quoted field in every 13th, an empty cell in every 7th note. u-2 ends its lines with
# CR LF, and the last record of u-3 is a quoted field across lines with no line feed after it. one/all.csv is the header and every file's records; more/ holds u-2 and u-3.
mkdir one more
for f in 1 2 3; do
    awk -v f="$f" 'BEGIN {
        n = 4000 + f * 1500;
        printf "id,city,qty,note\n";
        for (r = 1; r <= n; r++) {
            note = (r % 11 == 0) ? "\"two\nlines\"" : (r % 13 == 0) ? "\"a, b\"" : (r % 7 == 0) ? "" : "n" r % 17;
            if (f == 3 && r == n) note = "\"last\nline\"";
            qty = (r * 31 + f) % 997 - 300;
            eol = (f == 2) ? "\r\n" : "\n";
            if (f == 3 && r == n) eol = "";
            printf "%d,c%d,%s,%s%s", f * 100000 + r, (r + f) % 6, qty, note, eol
        }
    }' > "u-$f.csv"
done
printf 'id,city,qty,note\n' > one/all.csv
for f in 1 2 3; do
    tail -n +2 "u-$f.csv" >> one/all.csv
    if [ -n "$(tail -c 1 "u-$f.csv")" ]; then printf '\n' >> one/all.csv; fi
done
cp u-2.csv more/u-2.csv
printf "id,city,qty,note\n1,c0,5,quoted name\n" > "it's.csv"
cp u-3.csv more/u-3.csv

# <what> <head> <tail>: `HEAD from 'u-1.csv' TAIL union all HEAD from 'u-2.csv' TAIL union all HEAD from 'u-3.csv' TAIL ORDER` and `HEAD from 'all.csv' TAIL ORDER`
# answer the same bytes, at least one row, in csv and json
same() {
    what=$1; head=$2; tail=$3; order=$4
    for fmt in csv json; do
        a=$("$table" --format "$fmt" --query "$head from 'u-1.csv' $tail union all $head from 'u-2.csv' $tail union all $head from 'u-3.csv' $tail $order" 2>&1; echo "status $?")
        b=$(cd one && "$table" --format "$fmt" --query "$head from 'all.csv' $tail $order" 2>&1; echo "status $?")
        [ "$a" = "$b" ] && echo "$a" | grep -q '^status 0$' && { [ "$(echo "$a" | wc -l)" -gt 2 ] || echo "$a" | grep -q '"rows":\[\['; }
        held "$what ($fmt)" $?
    done
}

same "every record" "select *" "" ""
same "a select list and a condition" "select id, note" "where qty::int < 0 and note contains 'two'" ""
same "or, parentheses, like, between and is null" "select id, city" "where (city = 'c1' or city like 'c2%') and qty::int between -100 and 100 and note is not null" ""
same "an as name" "select city as town, id" "where note = ''" ""
same "an order by over the whole" "select id, qty" "" "order by qty::int desc limit 40"
same "an order by of an as name" "select id, qty as q" "where qty::int > 600" "order by q::int"
same "a page across the first file's end" "select id, note" "" "limit 25 offset 5490"
same "a page across the second file's end" "select id, note" "" "limit 25 offset 12490"

a=$("$table" --format csv --query "select * from 'u-1.csv' union all select * from 'more/*.csv'")
b=$(cd one && "$table" --format csv --query "select * from 'all.csv'")
[ "$a" = "$b" ] && [ -n "$a" ]
held "a branch's path may be a pattern, its files in the order of their names" $?
a=$("$table" --format csv --query "select id, note from 'u-1.csv' union all select id, note from 'u-2.csv' union all select id, note from 'u-3.csv'")
b=$("$table" --format csv --query "select id, note from 'u-*.csv'")
[ "$a" = "$b" ] && [ -n "$a" ]
held "a union all of the files of a pattern is the pattern" $?
n=$("$table" --format csv --query "select id from 'u-1.csv' union all select id from 'u-1.csv'" | wc -l)
[ "$n" -eq 11001 ]
held "a file named twice is read twice" $?
a=$("$table" --format csv --threads 4 --query "select id from 'u-1.csv' union all select id from 'u-2.csv' where city = 'c3'" 2>&1)
echo "$a" | grep -q 'query.unsupported'
held "a where in one branch only is refused" $?
a=$("$table" --format csv --threads 4 --query "select id from 'u-1.csv' where city = 'c3' union all select id from 'u-2.csv' where city = 'c3' union all select id from 'u-3.csv' where city = 'c3'")
b=$(cd one && "$table" --format csv --query "select id from 'all.csv' where city = 'c3'")
[ "$a" = "$b" ] && [ -n "$a" ]
held "--threads 4 reads the files on one thread, the same rows" $?
a=$("$table" --format csv --query "select note from 'u-1.csv' where id = '1' union all select note from 'it''s.csv' where id = '1'")
[ "$a" = "$(printf 'note\nquoted name')" ]
held "a path with a doubled quote" $?
f1=$(printf 'b\001c.csv')
cp u-1.csv "$f1"
a=$("$table" --format csv --query "select id from 'u-2.csv' where id = '100002' union all select id from '$f1' where id = '100002' union all select id from 'u-3.csv' where id = '100002'")
[ "$a" = "$(printf 'id\n100002')" ]
held "a path with a byte 1 in it" $?
a=$("$table" --format csv --query "select note from 'u-1.csv' where id = '100001' UNION ALL select note from 'u-2.csv' where id = '100001'")
[ "$a" = "$(printf 'note\nn1')" ]
held "union all is not case sensitive" $?

# --explain writes the union all back, and it runs to the same bytes
q="select id, city from 'u-1.csv' where qty::int > 500 union all select id, city from 'u-2.csv' where qty::int > 500 order by city"
sql=$("$table" --explain --query "$q" | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"]["explain"]["sql"])')
[ "$sql" = "select id, city from 'u-1.csv' where qty::int > 500 union all select id, city from 'u-2.csv' where qty::int > 500 order by city" ]
held "--explain writes the union all" $?
[ "$("$table" --format csv --query "$sql")" = "$("$table" --format csv --query "$q")" ]
held "and the statement it writes answers the same bytes" $?
"$table" --explain --query "$q" | grep -qF '"path":"u-1.csv, u-2.csv"'
held "--explain names the files one after another" $?
q="select note from 'u-1.csv' where id = '1' union all select note from 'it''s.csv' where id = '1'"
sql=$("$table" --explain --query "$q" | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"]["explain"]["sql"])')
[ "$sql" = "$q" ] && [ "$("$table" --format csv --query "$sql")" = "$(printf 'note\nquoted name')" ]
held "--explain doubles the quote of a later branch's path" $?

# refusals of the grammar: <what> <query> <rule> <the text the refusal is at, its first or, after a |, its last occurrence> <feature, or what was expected>
refused() {
    case "$4" in
        \|*) at=$(awk -v q="$2" -v m="${4#|}" 'BEGIN { n = 0; i = index(q, m); while (i > 0) { n += i; i = index(substr(q, n + 1), m) } print n - 1 }') ;;
        *) at=$(awk -v q="$2" -v m="$4" 'BEGIN { print index(q, m) - 1 }') ;;
    esac
    got=$("$table" --format json --query "$2" 2>&1)
    echo "$got" | grep -qF "\"rule\":\"$3\"" && echo "$got" | grep -qF "\"offset\":$at," && echo "$got" | grep -qF "$5" && ! echo "$got" | grep -q '"rows"'
    held "$1" $?
}
refused_end() { # <what> <query> <rule> <what was expected>: the refusal is at the end of the query
    got=$("$table" --format json --query "$2" 2>&1)
    echo "$got" | grep -qF "\"rule\":\"$3\"" && echo "$got" | grep -qF "\"offset\":${#2}," && echo "$got" | grep -qF "$4"
    held "$1" $?
}
refused "union without all" "select id from 'u-1.csv' union select id from 'u-2.csv'" query.unsupported "union" '"feature":"union"'
refused "a later union without all" "select id from 'u-1.csv' union all select id from 'u-2.csv' union select id from 'u-3.csv'" query.unsupported "|union" '"feature":"union"'
refused "intersect" "select id from 'u-1.csv' intersect select id from 'u-2.csv'" query.unsupported "intersect" '"feature":"union"'
refused "except" "select id from 'u-1.csv' except select id from 'u-2.csv'" query.unsupported "except" '"feature":"union"'
refused "an aggregate in a branch" "select count(*) from 'u-1.csv' union all select count(*) from 'u-2.csv'" query.unsupported "union" '"feature":"grouping in a union all branch"'
refused "a group by in a branch" "select city from 'u-1.csv' group by city union all select city from 'u-2.csv' group by city" query.unsupported "union" '"feature":"grouping in a union all branch"'
refused "a having in a branch" "select city from 'u-1.csv' group by city having city = 'c1' union all select city from 'u-2.csv' group by city having city = 'c1'" query.unsupported "union" '"feature":"grouping in a union all branch"'
refused "a having with no group by in a branch" "select city from 'u-1.csv' having city = 'c1' union all select city from 'u-2.csv' having city = 'c1'" query.unsupported "union" '"feature":"grouping in a union all branch"'
refused "a name that begins with the first branch's" "select id from 'u-1.csv' union all select idx from 'u-2.csv'" query.unsupported "idx" '"feature":"union all branches that differ"'
refused "an order by before union all" "select id from 'u-1.csv' order by id union all select id from 'u-2.csv'" query.unsupported "union" '"feature":"order by before union all"'
refused "a limit before union all" "select id from 'u-1.csv' limit 5 union all select id from 'u-2.csv'" query.unsupported "union" '"feature":"order by before union all"'
refused "another select list" "select id from 'u-1.csv' union all select city from 'u-2.csv'" query.unsupported "city" '"feature":"union all branches that differ"'
refused "a where the first branch has not" "select id from 'u-1.csv' union all select id from 'u-2.csv' where id = '1'" query.unsupported "where" '"feature":"union all branches that differ"'
refused "a value that differs" "select id from 'u-1.csv' where id = '1' union all select id from 'u-2.csv' where id = '2'" query.unsupported "|'2'" '"feature":"union all branches that differ"'
refused "a keyword written otherwise" "select id from 'u-1.csv' union all SELECT id from 'u-2.csv'" query.syntax "SELECT" '"expected":"select"'
refused "standard input as the first branch" "select id from stdin union all select id from 'u-2.csv'" query.unsupported "union" '"feature":"a union all branch with stdin, a join or an expression"'
refused "standard input as a later branch" "select id from 'u-1.csv' union all select id from stdin" query.unsupported "stdin" '"feature":"a union all branch with stdin, a join or an expression"'
refused "no from" "select id union all select id" query.unsupported "union" '"feature":"a union all branch with stdin, a join or an expression"'
refused "an expression" "select *, qty::int + 1 as q from 'u-1.csv' union all select *, qty::int + 1 as q from 'u-2.csv'" query.unsupported "union" '"feature":"a union all branch with stdin, a join or an expression"'
refused "a join" "select a.id from 'u-1.csv' as a join 'u-2.csv' as b on a.id = b.id union all select a.id from 'u-1.csv' as a join 'u-2.csv' as b on a.id = b.id" query.unsupported "union" '"feature":"a union all branch with stdin, a join or an expression"'
refused_end "union all with no branch after it" "select id from 'u-1.csv' union all" query.syntax '"expected":"select"'
refused_end "a branch with no path" "select id from 'u-1.csv' union all select id from" query.syntax "\"expected\":\"a 'file name' in quotes, or stdin\""
refused "a branch with a name for a path" "select id from 'u-1.csv' union all select id from u2" query.syntax "u2" "\"expected\":\"a 'file name' in quotes, or stdin\""
got=$("$table" --query "select id from 'u-1.csv' where qty::int > 1 or qty::int < 0 and city = 'c1' union all select id from 'u-2.csv' where qty::int > 1 or qty::int < 0 and city = 'c1'")
echo "$got" | grep -qF '"rule":"query.mixed-and-or"' && echo "$got" | grep -qF '"repair":{"kind":"none"'
held "and mixed with or is refused with no repair: a repair would drop the branches" $?
got=$("$table" --query "select id from 'u-1.csv' whre id = '1' union all select id from 'u-2.csv' whre id = '1'")
echo "$got" | grep -qF '"rule":"query.syntax"' && ! echo "$got" | grep -qF '"kind":"choose"'
held "a misspelt word is refused with no corrected command" $?
got=$("$table" --query "select id from 'u-1.csv' union all selct id from 'u-2.csv'")
echo "$got" | grep -qF '"expected":"select"' && echo "$got" | grep -qF '"repair":{"kind":"none"'
held "a misspelt select of a branch is refused with no corrected command, which would be read as one file" $?

# refusals of the files
printf 'id,town,qty,note\n1,c0,5,x\n' > h.csv
got=$("$table" --format csv --query "select id from 'u-1.csv' union all select id from 'h.csv'" 2>&1)
echo "$got" | grep -q 'parse.csv-columns-differ' && echo "$got" | grep -qF '"path":"h.csv","line":1' && ! echo "$got" | grep -q '^100001$'
held "a file whose header differs is refused before a row is written, naming it" $?
printf 'id,city,qty,note\n7,c0,5,x\n8,c1,many,y\n' > bad.csv
got=$("$table" --format csv --query "select id from 'u-1.csv' where qty::int > 0 union all select id from 'bad.csv' where qty::int > 0" 2>&1 > /dev/null)
echo "$got" | grep -qF 'value.not-integer' && echo "$got" | grep -qF '"path":"bad.csv"' && echo "$got" | grep -qF '"line":3'
held "a cell refused in a later file names that file and its line" $?
got=$("$table" --query "select id from 'u-1.csv' union all select id from 'none.csv'" 2>&1)
echo "$got" | grep -qF '"rule":"io.not-found"' && echo "$got" | grep -qF '"path":"none.csv"'
held "a file that is not there is named" $?
got=$("$table" --query "select id from 'u-1.csv' union all select id from '../u-2.csv'" 2>&1)
echo "$got" | grep -qF '"rule":"path.dotdot"' && echo "$got" | grep -qF '"path":"../u-2.csv"' && [ -z "$("$table" --format csv --query "select id from 'u-1.csv' union all select id from '../u-2.csv'" 2>/dev/null)" ]
held "each branch's path is checked as a from's is" $?
got=$("$table" --root "$d/more" --query "select id from 'u-2.csv' union all select id from '/etc/hosts'" 2>&1)
echo "$got" | grep -qF '"rule":"path.outside-root"'
held "beneath --root" $?
got=$("$table" --input-format parquet --query "select id from 'u-1.csv' union all select id from 'u-2.csv'" 2>&1)
echo "$got" | grep -qF '"rule":"args.conflict"' && echo "$got" | grep -qF '"flags":"--input-format"'
held "a union all of Parquet files is refused, naming --input-format" $?
got=$("$table" --input-format jsonl --fields id --query "select id from 'u-1.csv' union all select id from 'u-2.csv'" 2>&1)
echo "$got" | grep -qF '"rule":"args.conflict"' && echo "$got" | grep -qF '"flags":"--input-format"'
held "a union all of JSON lines is refused, naming --input-format" $?
got=$("$table" --max-rows 6000 --format csv --query "select id from 'u-1.csv' union all select id from 'u-2.csv'" 2>&1 > /dev/null)
echo "$got" | grep -q 'limit.too-many-rows' && echo "$got" | grep -qF '"path":"u-1.csv, u-2.csv"'
held "--max-rows counts every file's records, and names the files" $?

if python3 -c "import duckdb" 2>/dev/null; then
    a=$("$table" --format csv --query "select id, city from 'u-1.csv' where qty::int < -250 union all select id, city from 'u-2.csv' where qty::int < -250 union all select id, city from 'u-3.csv' where qty::int < -250 order by id" | tail -n +2)
    b=$(python3 -c "
import duckdb, sys
for row in duckdb.sql(sys.argv[1]).fetchall():
    print(','.join(str(x) for x in row))
" "$(for f in 1 2 3; do printf "select id, city from read_csv('u-$f.csv', all_varchar=true, header=true, delim=',', quote='\"', escape='\"', strict_mode=false) where qty::int < -250"; [ $f -lt 3 ] && printf ' union all '; done; printf ' order by id')")
    [ "$a" = "$b" ] && [ -n "$a" ]
    held "duckdb's union all of the same files keeps the same rows" $?
else
    echo "skip  duckdb is not at hand"
fi

exit $failed
