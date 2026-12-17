#!/bin/sh
# `between` and `like` in --query (docs/query.md sections 17 and 18): each query answers what the flags it stands for answer, byte for byte, in csv and in json; and what is
# still refused is refused where it stands.
#
#     sh tests/query_like_between.sh build/table
table=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
d="$(mktemp -d)"
trap 'rm -rf "$d"' EXIT
cd "$d" || exit 2
failed=0
held() { # <what> <0 if it holds>
    if [ "$2" = 0 ]; then echo "ok    $1"; else echo "FAILS $1"; failed=1; fi
}

# 600 rows: an integer, a decimal, a text, and names with a quote, a percent sign and an underscore in them
awk 'BEGIN {
    print "id,qty,price,name,city";
    for (r = 1; r <= 600; r++) {
        n = "n" r % 37;
        if (r % 41 == 0) { n = "it'"'"'s" }
        if (r % 43 == 0) { n = "50%off" }
        if (r % 47 == 0) { n = "a_b" }
        if (r % 53 == 0) { n = "" }
        printf "%d,%d,%d.%02d,%s,c%d\n", r, (r % 23) - 11, r % 90, r % 100, n, r % 7
    }
}' > f.csv

same() { # <what> <query> <flags...>: the query and the flags answer the same bytes
    what=$1; q=$2; shift 2
    for fmt in csv json; do
        a=$("$table" --query "$q" --format "$fmt" 2>&1; echo "status $?")
        b=$("$table" "$@" --format "$fmt" f.csv 2>&1; echo "status $?")
        # the same bytes, an answer, and not an empty one (a csv header and a row, or a json row)
        [ "$a" = "$b" ] && echo "$a" | grep -q '^status 0$' && { [ "$(echo "$a" | wc -l)" -gt 3 ] || echo "$a" | grep -q '"rows":\[\['; }
        held "$what ($fmt)" $?
    done
}

same "between, typed" "select id, qty from 'f.csv' where qty::int between -3 and 4" --select id,qty --where "qty:int >= -3 and qty:int <= 4"
same "not between, typed" "select id, qty from 'f.csv' where qty::int not between -3 and 4" --select id,qty --where "qty:int < -3 or qty:int > 4"
same "between of a decimal" "select id, price from 'f.csv' where price::dec(2) between 10.5 and 20" --select id,price --where "price:dec(2) >= 10.5 and price:dec(2) <= 20"
same "between of text, by bytes" "select id, name from 'f.csv' where name between 'n1' and 'n2'" --select id,name --where "name >= 'n1' and name <= 'n2'"
same "between in an or" "select id from 'f.csv' where city = 'c3' or qty::int between 9 and 11" --select id --where "city = 'c3' or (qty:int >= 9 and qty:int <= 11)"
same "not before between" "select id from 'f.csv' where not qty::int between -10 and 10" --select id --where "not (qty:int >= -10 and qty:int <= 10)"
same "between in a group" "select city, count(*) from 'f.csv' where qty::int between 0 and 5 group by city" --group city --agg count --where "qty:int >= 0 and qty:int <= 5"
same "like with no wildcard is =" "select id from 'f.csv' where name like 'n5'" --select id --where "name = 'n5'"
same "not like with no wildcard is !=" "select id from 'f.csv' where name not like 'n5'" --select id --where "name != 'n5'"
same "like '%text%' is contains" "select id, name from 'f.csv' where name like '%1%'" --select id,name --where "name contains '1'"
same "not like '%text%' is not contains" "select id from 'f.csv' where name not like '%1%'" --select id --where "name not contains '1'"
same "like with a quote" "select id from 'f.csv' where name like '%''s%'" --select id --where "name contains '''s'"
same "like '' is the empty cell" "select id from 'f.csv' where name like ''" --select id --where "name = ''"
same "like 'n1%' is starts_with (section 18)" "select id, name from 'f.csv' where name like 'n1%'" --select id,name --where "name starts_with n1"
same "like '%off' is ends_with (section 18)" "select id, name from 'f.csv' where name like '%off'" --select id,name --where "name ends_with off"
same "like '%%' is every cell" "select id from 'f.csv' where name like '%%'" --select id --where "name contains ''"
same "like and between together" "select id from 'f.csv' where (name like '%3%' or city = 'c1') and qty::int between 1 and 3" --select id --where "(name contains '3' or city = 'c1') and (qty:int >= 1 and qty:int <= 3)"

refused() { # <what> <query> <rule> <detail text> [<offset>]
    a=$("$table" --query "$2" 2>&1)
    echo "$a" | grep -q "\"rule\":\"$3\"" && echo "$a" | grep -qF "$4" && { [ -z "$5" ] || echo "$a" | grep -qF "\"offset\":$5,"; }
    held "$1" $?
}
at() { # <query> <word>: the byte offset of the last <word> in <query>
    printf '%s' "$1" | awk -v w="$2" '{ n = 0; s = $0; while ((i = index(s, w)) > 0) { n += i; s = substr(s, i + 1) } print n - 1 }'
}
refused "a prefix with a second % is not read" "select id from 'f.csv' where name like 'n1%%'" query.unsupported '"feature":"like"'
refused "a suffix with a second % is not read" "select id from 'f.csv' where name like '%%off'" query.unsupported '"feature":"like"'
refused "_ is not read" "select id from 'f.csv' where name like '%a_b%'" query.unsupported '"feature":"like"'
refused "a literal percent sign is not read" "select id from 'f.csv' where name like '%50%off%'" query.unsupported '"feature":"like"'
refused "ilike is not read" "select id from 'f.csv' where name ilike 'x'" query.unsupported '"feature":"like"'
refused "like of a number" "select id from 'f.csv' where name like 5" query.unsupported '"feature":"like"'
refused "like of a typed column" "select id from 'f.csv' where qty::int like '1'" query.syntax 'not contains'
refused "between with no and" "select id from 'f.csv' where qty::int between 1" query.syntax 'and, then the upper bound of between' 47
refused "between of a value the type refuses" "select id from 'f.csv' where qty::int between 1 and 'x'" query.syntax '"value":"'"'"'x'"'"'"'
# a between is two conditions of the 64 and a level of the 8
q="select id from 'f.csv' where id = '1'"; i=1
while [ $i -lt 62 ]; do q="$q and id = '1'"; i=$((i + 1)); done
a=$("$table" --query "$q and qty::int between 1 and 2" --format csv 2>&1); [ $? = 0 ]
held "62 conditions and a between are 64" $?
q2="$q and id = '1' and qty::int between 1 and 2"
refused "63 conditions and a between are past 64, at the between" "$q2" query.syntax 'ceiling' "$(at "$q2" between)"
# a between first and 62 conditions after it are 64; a 63rd is refused where it begins
q3="select id from 'f.csv' where qty::int between 1 and 2"; i=0
while [ $i -lt 62 ]; do q3="$q3 and id = '1'"; i=$((i + 1)); done
a=$("$table" --query "$q3" --format csv 2>&1); [ $? = 0 ]
held "a between and 62 conditions after it are 64" $?
refused "a between and 63 conditions after it are past 64, at the 63rd" "$q3 and id = '2'" query.syntax 'ceiling' "$(at "$q3 and id = '2'" "id = '2'")"
q4="select id from 'f.csv' where ((((((((qty::int between 1 and 2))))))))"
refused "a between in 8 parentheses is a 9th level, at the between" "$q4" query.syntax 'fewer nested parentheses' "$(at "$q4" between)"
a=$("$table" --query "select id from 'f.csv' where (((((((qty::int between 1 and 2)))))))" --format csv 2>&1); [ $? = 0 ]
held "a between in 7 parentheses is the 8th level" $?

# --explain shows the statement the flags are, and it is read back to the same plan
a=$("$table" --query "select id from 'f.csv' where name not like '%1%' or qty::int not between 1 and 2" --explain 2>&1)
echo "$a" | grep -qF "where name not contains '1' or not (qty::int >= 1 and qty::int <= 2)"
held "--explain writes the conditions a between and a like stand for" $?

if [ "$failed" = 0 ]; then echo "between and like in --query answer as the flags they stand for"; else echo "FAILS: between and like in --query"; exit 1; fi
