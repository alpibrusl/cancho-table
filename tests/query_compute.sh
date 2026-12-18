#!/bin/sh
# The expressions of --query (docs/query.md section 20): `select *, EXPR as NAME` answers what the --compute it stands for answers, byte for byte, in csv and in json; what an
# expression cannot say is refused where it stands, in the query, and so is a refusal of --compute's own (an unknown column, a name the input has, a zero divisor); and the
# statement --explain writes for a --compute runs to the same bytes. With duckdb at hand, a few columns are compared with its own.
#
#     sh tests/query_compute.sh build/table
table=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
d="$(mktemp -d)"
trap 'rm -rf "$d"' EXIT
cd "$d" || exit 2
failed=0
held() { # <what> <0 if it holds>
    if [ "$2" = 0 ]; then echo "ok    $1"; else echo "FAILS $1"; failed=1; fi
}

# 3,000 rows: an integer from -11 to 11 (zero in some rows), a decimal of 2 digits, an integer in a column whose name has a space, a name (one with a quote in it)
awk 'BEGIN {
    print "id,qty,price,x y,name";
    for (r = 1; r <= 3000; r++) {
        n = "n" r % 37;
        if (r % 37 == 5) { n = "it'"'"'s" }
        printf "%d,%d,%d.%02d,%d,%s\n", r, (r * 7) % 23 - 11, r % 90, (r * 13) % 100, r % 11 - 5, n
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

same "a product of an int and a decimal" "select *, qty::int * price::dec(2) as total from 'f.csv'" --compute 'total=qty:int*price:dec(2)'
same "a division, rounded to 3 digits" "select *, round(price::dec(2) / (qty::int + 12), 3) as per from 'f.csv'" --compute 'per=price:dec(2)/(qty:int+12)@3'
same "minus, a negative number, parentheses" "select *, -qty::int - -3 + (price::dec(2) - 1.5) * 2 as v from 'f.csv'" --compute 'v=-qty:int--3+(price:dec(2)-1.5)*2'
same "round of a product" "select *, round(price::dec(2) * 1.5, 1) as r from 'f.csv'" --compute 'r=round(price:dec(2)*1.5,1)'
same "cast, a position" "select *, cast(qty as int) * #3::dec(2) as t from 'f.csv'" --compute 't=qty:int*#3:dec(2)'
same "quoted names" "select *, \"x y\"::int + 1 as \"a b\", qty::int as \"it's\" from 'f.csv'" --compute "'a b'='x y':int+1;'it''s'=qty:int"
same "a division in a product, after it and before it" "select *, round(price::dec(2) / 4, 2) * 2 as a1, 2 * round(price::dec(2) / 4, 2) as a2 from 'f.csv'" --compute 'a1=price:dec(2)/4@2*2;a2=2*(price:dec(2)/4@2)'
same "a division of a division" "select *, round(round(price::dec(2) / 3, 4) / 7, 2) as q from 'f.csv'" --compute 'q=price:dec(2)/3@4/7@2'
same "eight expressions" "select *, qty::int as e1, qty::int + 1 as e2, qty::int + 2 as e3, qty::int + 3 as e4, qty::int + 4 as e5, qty::int + 5 as e6, qty::int + 6 as e7, .5 * qty::int as e8 from 'f.csv'" --compute 'e1=qty:int;e2=qty:int+1;e3=qty:int+2;e4=qty:int+3;e5=qty:int+4;e6=qty:int+5;e7=qty:int+6;e8=.5*qty:int'
same "numbers with a sign, after a round" "select *, +2 * qty::int + -1 as t, round(price::dec(2) / 4, 2) +3 as u from 'f.csv'" --compute 't=2*qty:int+-1;u=price:dec(2)/4@2+3'
same "limit and offset" "select *, qty::int * 2 as d from 'f.csv' limit 5 offset 10" --compute 'd=qty:int*2' --limit 5 --from 10
a=$("$table" --query "select *, qty::int * 2 as d from stdin" --format csv < f.csv)
b=$("$table" --compute 'd=qty:int*2' --format csv f.csv)
[ "$a" = "$b" ] && [ "$(echo "$a" | wc -l)" -eq 3001 ]
held "from stdin" $?
a=$("$table" --query "select *, qty::int * 2 as d from 'f.csv'" --format json | head -c 160)
case $a in *'"columns":["id","qty","price","x y","name","d"]'*) r=0 ;; *) r=1 ;; esac
held "the computed column after every column of the input" $r

refused() { # <what> <query> <rule> <the text the offset is the first byte of (its last occurrence)> [<text the detail has>]: exit 2, or for a refusal of the data 3 and 8 as --compute's
    out=$("$table" --query "$2" 2>&1)
    status=$?
    case $3 in compute.unknown-column) [ "$status" = 3 ] && status=2 ;; compute.divide-by-zero) [ "$status" = 8 ] && status=2 ;; esac
    at=$(printf '%s' "$2" | awk -v m="$4" '{ s = $0; at = -1; base = 0; while ((i = index(s, m)) > 0) { at = base + i - 1; base = base + i; s = substr(s, i + 1) } print at }')
    [ "$status" = 2 ] && echo "$out" | grep -q "\"rule\":\"$3\"" && echo "$out" | grep -q "\"offset\":$at[,}]" && { [ -z "$5" ] || echo "$out" | grep -qF "$5"; }
    held "refused: $1" $?
}
refused "a column with no type" "select *, qty * 2 as d from 'f.csv'" query.syntax "qty" '"expected":"::int or ::dec(S) after the column: an expression reads it as an exact number"'
refused "a float column" "select *, qty::float * 2 as d from 'f.csv'" query.syntax "qty"
refused "a division that no round holds" "select *, price::dec(2) / qty::int as d from 'f.csv'" query.syntax "/" '"expected":"round(a / b, N) for a division'
refused "a division that is not the last of its round" "select *, round(price::dec(2) / 3 * 2, 1) as d from 'f.csv'" query.syntax "/"
refused "no as" "select *, qty::int * 2 from 'f.csv'" query.syntax "from"
refused "a number with an exponent" "select *, qty::int * 1e3 as d from 'f.csv'" query.syntax "1e3"
refused "a ninth expression" "select *, qty::int as e1, qty::int as e2, qty::int as e3, qty::int as e4, qty::int as e5, qty::int as e6, qty::int as e7, qty::int as e8, qty::int as e9 from 'f.csv'" query.syntax "qty::int as e9" '"expected":"at most 8 expressions after *"'
refused "a division with something after it in its round" "select *, round(price::dec(2) / 3 + 1, 1) as d from 'f.csv'" query.syntax "/"
refused "five levels of parentheses" "select *, (((((qty::int))))) as d from 'f.csv'" query.syntax "(qty"
refused "a function other than round" "select *, abs(qty::int) as d from 'f.csv'" query.syntax "abs"
refused "where beside an expression" "select *, qty::int * 2 as d from 'f.csv' where qty = '1'" query.unsupported "where" '"feature":"expression"'
refused "a join beside an expression" "select *, a.qty::int * 2 as d from 'f.csv' as a join 'f.csv' as b on a.id = b.id" query.unsupported "as a join"
refused "order by beside an expression" "select *, qty::int * 2 as d from 'f.csv' order by id" query.unsupported "order"
refused "an expression without select *," "select id, qty::int * 2 as d from 'f.csv'" query.unsupported "*"
refused "an operator in a condition" "select id from 'f.csv' where qty - 1 = 2" query.unsupported "-"
refused "an unknown column, at the query's" "select *, qty::int * nope::int as d from 'f.csv'" compute.unknown-column "nope"
refused "a name the input has, at its as" "select *, qty::int * 2 as price from 'f.csv'" compute.duplicate-name "price"
refused "a zero divisor, at the name of the definition" "select *, qty::int as a, round(price::dec(2) / qty::int, 2) as per from 'f.csv'" compute.divide-by-zero "per" '"definition":1'
out=$("$table" --query "select *, qty::int * nope::int as d from 'f.csv'" --explain 2>&1)
[ $? = 3 ] && echo "$out" | grep -q '"rule":"compute.unknown-column"' && echo "$out" | grep -q '"offset":21[,}]'
held "refused: --explain tells an unknown column at the query's offset" $?
out=$("$table" --query "select *, qty::int * 2 as d from 'f.csv'" --top 3 2>&1)
[ $? = 2 ] && echo "$out" | grep -q '"rule":"compute.unsupported-combination"'
held "refused: --top beside an expression" $?
out=$("$table" --query "select * from 'f.csv'" --compute 'd=qty:int*2' 2>&1)
[ $? = 2 ] && echo "$out" | grep -q '"rule":"compute.unsupported-combination"'
held "refused: --compute beside --query" $?
out=$("$table" --query "select *, qty::int as e from 'f.csv'" --compute 'd=qty:int*2' 2>&1)
[ $? = 2 ] && echo "$out" | grep -q '"rule":"compute.unsupported-combination"'
held "refused: --compute beside a query's expressions" $?

# --explain: the statement of a --compute, run back, gives the bytes of the flags; one it cannot write is said in a note
roundtrip() { # <what> <flags...>
    what=$1; shift
    s=$("$table" "$@" --explain f.csv | sed -n 's/.*"sql":"\(.*\)","sql_flags".*/\1/p' | sed 's/\\"/"/g')
    a=$("$table" "$@" --format csv f.csv; echo "status $?")
    b=$("$table" --query "$s" --format csv; echo "status $?")
    [ -n "$s" ] && [ "$a" = "$b" ] && echo "$a" | grep -q '^status 0$'
    held "--explain writes it, and it runs to the same bytes: $what" $?
}
roundtrip "a product" --compute 'total=qty:int*price:dec(2)'
roundtrip "a division in a product" --compute "'a b'=-price:dec(2)/(qty:int+12)@3*2-'x y':int;r=round(#3:dec(2)*1.5,1)"
roundtrip "a minus before a negative number" --compute 'v=- -3*qty:int'
roundtrip "a division of a division, a page" --compute 'q=price:dec(2)/3@4/7@2' --limit 3 --from 2
s=$("$table" --query "select *, round(price::dec(2) / 4, 2) * 2 as a1, -qty::int - -3 as \"it's\" from 'f.csv' limit 2" --explain)
echo "$s" | grep -qF '"sql":"select *, round(price::dec(2) / 4, 2) * 2 as a1, -qty::int - -3 as \"it'"'"'s\" from '"'"'f.csv'"'"' limit 2"'
held "--explain of a query writes it as it was written" $?
s=$("$table" --compute 'd=abs(qty:int)' --explain f.csv)
echo "$s" | grep -q '"sql":null' && echo "$s" | grep -q '"notes":\["sql.compute: '
held "a function other than round has no statement, and a note says why" $?
s=$("$table" --compute 'd=coalesce(qty:int,0)' --explain f.csv)
echo "$s" | grep -q '"sql":null' && echo "$s" | grep -q '"notes":\["sql.compute: '
held "nor one of two arguments" $?
printf '{"qty":"2"}\n' > j.jsonl
s=$("$table" --compute 'd=qty:int*2' --input-format jsonl --fields qty --explain j.jsonl)
echo "$s" | grep -q '"sql":null' && echo "$s" | grep -q '"notes":\["sql.compute: '
held "JSON lines have no statement" $?

# duckdb, when it is at hand (CI installs it): the same values
if python3 -c 'import duckdb' 2>/dev/null; then
    for pair in "qty::int * price::dec(2)|qty::bigint * price::decimal(18,2)" "-qty::int - -3 + (price::dec(2) - 1.5) * 2|-qty::bigint - -3 + (price::decimal(18,2) - 1.5) * 2" "\"x y\"::int * qty::int - 7|\"x y\"::bigint * qty::bigint - 7"; do
        ours=${pair%%|*}; theirs=${pair#*|}
        a=$("$table" --format csv --query "select *, $ours as v from 'f.csv'" | tail -n +2 | awk -F, '{ print $1 "," $NF }')
        b=$(python3 -c "
import duckdb, sys
for row in duckdb.sql(sys.argv[1]).fetchall():
    print(','.join(str(v) for v in row))
" "select id, $theirs from read_csv('f.csv', all_varchar=true) order by id::bigint")
        [ "$a" = "$b" ] && [ -n "$a" ]
        held "duckdb computes the same: $ours" $?
    done
else
    echo "skip  duckdb is not at hand"
fi

exit $failed
