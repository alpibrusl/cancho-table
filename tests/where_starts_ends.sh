#!/bin/sh
# `starts_with` and `ends_with` in --where, and `like 'x%'` and `like '%x'` in --query (docs/filter.md, docs/query.md section 18): which rows each keeps is checked against
# awk's own substr over every cell of a and b up to four bytes; then the same tests on a join, on threads, on a Parquet file, through the repair and the
# statement --explain writes, and what is refused, where.
#
#     sh tests/where_starts_ends.sh build/table [<csv2pq of cancho-parquet>]
abs() { echo "$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"; }
table=$(abs "$1")
csv2pq=""
[ -n "$2" ] && csv2pq=$(abs "$2")
d="$(mktemp -d)"
trap 'rm -rf "$d"' EXIT
cd "$d" || exit 2
failed=0
held() { # <what> <0 if it holds>
    if [ "$2" = 0 ]; then echo "ok    $1"; else echo "FAILS $1"; failed=1; fi
}

# every word of a and b of 0 to 4 bytes (31 of them), each 20 times, in an order that is not theirs
awk 'BEGIN {
    n = 0; w[n++] = "";
    for (l = 1; l <= 4; l++) for (i = 0; i < 2 ^ l; i++) { s = ""; for (b = l - 1; b >= 0; b--) s = s (int(i / 2 ^ b) % 2 ? "b" : "a"); w[n++] = s }
    print "id,s,k";
    for (r = 0; r < 20 * n; r++) printf "%d,%s,%d\n", r + 1, w[(r * 7) % n], r % 5
}' > f.csv

# the ids awk keeps: <starts|ends> <needle> <0 or 1 for not>
oracle() {
    awk -F, -v how="$1" -v n="$2" -v neg="$3" 'NR > 1 {
        if (how == "starts") yes = substr($2, 1, length(n)) == n;
        else yes = length($2) >= length(n) && substr($2, length($2) - length(n) + 1) == n;
        if (neg) yes = !yes;
        if (yes) print $1
    }' f.csv
}
mine() { # <where> [more flags]: the ids table keeps
    w=$1; shift
    "$table" --where "$w" --select id --format csv "$@" f.csv | tail -n +2
}

for n in "" a b ab ba aab bba abab aaaa aaaaa; do
    for how in starts ends; do
        for neg in 0 1; do
            op="${how}_with"
            [ "$neg" = 1 ] && op="not $op"
            want=$(oracle "$how" "$n" "$neg")
            got=$(mine "s $op '$n'")
            kept=$(echo "$want" | grep -c .)
            [ "$got" = "$want" ]
            held "s $op '$n' keeps the rows awk does ($kept of 620)" $?
        done
    done
done

# what a test says of a row is what `and`, `or` and `not ( )` make of it, as of any condition
want=$( (oracle starts ab 0; oracle ends ba 0) | sort -n | uniq)
held "or of the two" "$( [ "$(mine "s starts_with ab or s ends_with ba")" = "$want" ]; echo $?)"
want=$(oracle starts ab 0 > s1; oracle ends ba 0 > s2; grep -xF -f s1 s2)
held "and of the two" "$( [ "$(mine "s starts_with ab and s ends_with ba")" = "$want" ]; echo $?)"
held "not ( ) is not starts_with" "$( [ "$(mine "not (s starts_with ab)")" = "$(mine "s not starts_with ab")" ]; echo $?)"
held "on 4 threads in small chunks" "$( [ "$(mine "s ends_with ab or k = 3" --threads 4 --chunk-bytes 4096 --parallel-min-bytes 0)" = "$(mine "s ends_with ab or k = 3")" ]; echo $?)"

# a group, a count: the rows a test keeps are the rows the rest of the plan reads
a=$("$table" --where "s starts_with b" --group k --agg count --format csv f.csv)
b=$(awk -F, 'NR > 1 && substr($2, 1, 1) == "b" { c[$3]++ } END { for (k = 0; k < 5; k++) if (k in c) print k "," c[k] }' f.csv)
held "grouped, the counts awk counts" "$( [ "$a" = "$(printf 'k,count\n%s' "$b")" ]; echo $?)"

# a cell as the file writes it: quoted, with a comma and a doubled quote, and a needle with a quote and a backslash in it
printf 'id,s\n1,"ab,c"\n2,"it\047s ""a"""\n3,x\\y\n4,"c,ab"\n' > q.csv
held "a quoted cell is its text" "$( [ "$("$table" --where "s starts_with 'ab,'" --select id --format csv q.csv | tail -n +2)" = 1 ]; echo $?)"
held "a needle with a quote" "$( [ "$("$table" --where "s starts_with 'it''s'" --select id --format csv q.csv | tail -n +2)" = 2 ]; echo $?)"
held "a needle with a double quote" "$( [ "$("$table" --where "s ends_with '\"a\"'" --select id --format csv q.csv | tail -n +2)" = 2 ]; echo $?)"
held "a needle with a backslash" "$( [ "$("$table" --where 's ends_with x\\y' --select id --format csv q.csv | tail -n +2)" = 3 ]; echo $?)"
held "a comma at the start of the end" "$( [ "$("$table" --where "s ends_with ',ab'" --select id --format csv q.csv | tail -n +2)" = 4 ]; echo $?)"

# the words are operators only after a column: a column of those names, and `not` as a column before one
printf 'starts_with,not,ends_with\nab,ba,x\nba,ab,y\n' > w.csv
held "a column named starts_with" "$( [ "$("$table" --where "starts_with = ab" --select ends_with --format csv w.csv | tail -n +2)" = x ]; echo $?)"
held "not before starts_with is the column not" "$( [ "$("$table" --where "not starts_with a" --select ends_with --format csv w.csv | tail -n +2)" = y ]; echo $?)"
held "ends_with ends_with" "$( [ "$("$table" --where "ends_with ends_with y" --select starts_with --format csv w.csv | tail -n +2)" = ba ]; echo $?)"

# refused: a typed column, a word after not that is no operator, and a value missing; at the byte where it stands
refused() { # <what> <where> <offset> <text of expected>
    a=$("$table" --where "$2" f.csv 2>&1)
    echo "$a" | grep -q '"rule":"where.syntax"' && echo "$a" | grep -qF "\"offset\":$3," && echo "$a" | grep -qF "$4"
    held "$1" $?
}
refused "starts_with of an :int" "k:int starts_with 1" 6 "contains, starts_with and ends_with compare text"
refused "ends_with of a :date" "k:date ends_with 1" 7 ":date, :timestamp or :datetime"
refused "not startswith" "s not startswith a" 6 "in, contains, starts_with or ends_with after not"
refused "startswith is no operator" "s startswith a" 2 "an operator: = != < <= > >= contains starts_with ends_with in"
refused "starts_with and no value" "s starts_with" 13 "a value"

# the repair of `not COLUMN TEST VALUE` is the opposite test, and it answers
a=$("$table" --where "not s starts_with ab" --select id f.csv 2>&1)
echo "$a" | grep -qF '"--where","s not starts_with ab","--select"'
held "the repair of not s starts_with ab is s not starts_with ab" $?
a=$("$table" --where "not s not ends_with ab" --select id f.csv 2>&1)
echo "$a" | grep -qF '"--where","s ends_with ab","--select"'
held "the repair of not s not ends_with ab is s ends_with ab" $?
a=$("$table" --where "not s not starts_with ab" --select id f.csv 2>&1)
echo "$a" | grep -qF '"--where","s starts_with ab","--select"'
held "the repair of not s not starts_with ab is s starts_with ab" $?

# a join: the test on the probe side, on the build side (--join-where), and in --where after the join
awk -F, 'NR == 1 { print "js,tag"; next } NR <= 32 { print $2 ",t" NR }' f.csv > j.csv
a=$("$table" --join j.csv --on s=js --join-where "tag ends_with 1" --where "s starts_with a" --group s --agg count --format csv f.csv)
b=$(awk -F, 'NR == FNR { if (FNR > 1 && $2 ~ /1$/) t[$1]++; next } FNR > 1 && substr($2, 1, 1) == "a" && ($2 in t) { c[$2] += t[$2] } END { for (s in c) print s "," c[s] }' j.csv f.csv | sort)
held "a join: --join-where and --where both test" "$( [ "$(echo "$a" | tail -n +2 | sort)" = "$b" ] && [ -n "$b" ]; echo $?)"

# --query: like 'x%' and like '%x' are the tests, not like their opposites, and the statement --explain writes answers the same bytes
same() { # <what> <query> <flags...>
    what=$1; q=$2; shift 2
    for fmt in csv json; do
        a=$("$table" --query "$q" --format "$fmt" 2>&1; echo "status $?")
        b=$("$table" "$@" --format "$fmt" f.csv 2>&1; echo "status $?")
        [ "$a" = "$b" ] && echo "$a" | grep -q '^status 0$' && { [ "$(echo "$a" | wc -l)" -gt 3 ] || echo "$a" | grep -q '"rows":\[\['; }
        held "$what ($fmt)" $?
    done
}
same "like 'ab%'" "select id from 'f.csv' where s like 'ab%'" --select id --where "s starts_with ab"
same "like '%ba'" "select id from 'f.csv' where s like '%ba'" --select id --where "s ends_with ba"
same "not like 'ab%'" "select id from 'f.csv' where s not like 'ab%'" --select id --where "s not starts_with ab"
same "not like '%ba' in an or" "select id from 'f.csv' where k = '1' or s not like '%ba'" --select id --where "k = 1 or s not ends_with ba"
same "like '%' is every row" "select id from 'f.csv' where s like '%'" --select id
same "like 'b%' grouped" "select k, count(*) from 'f.csv' where s like 'b%' group by k" --where "s starts_with b" --group k --agg count
for w in "s starts_with ab" "s not ends_with 'ba'" "k = 2 or s ends_with b" "s not starts_with 'it''s'"; do
    sql=$("$table" --where "$w" --select id --explain f.csv | sed -n 's/.*"sql":"\(select[^"]*\)".*/\1/p')
    a=$("$table" --query "$sql" --format csv 2>&1)
    b=$(mine "$w")
    [ -n "$sql" ] && [ "$(echo "$a" | tail -n +2)" = "$b" ]
    held "--explain of $w writes a statement that answers it ($sql)" $?
done
for t in starts_with ends_with contains; do
    a=$("$table" --where "s $t ab" --select id --explain f.csv)
    echo "$a" | grep -qF "\"op\":\"$t\""
    held "--explain names the operator $t" $?
done
a=$("$table" --where "s starts_with '5%'" --select id --explain f.csv)
echo "$a" | grep -qF '"sql":null' && echo "$a" | grep -qF 'sql.value'
held "--explain writes no statement for a value with a % in it" $?

# still refused in --query, at the like: a _, a % inside, two of them
qrefused() { # <what> <pattern>
    q="select id from 'f.csv' where s like '$2'"
    a=$("$table" --query "$q" 2>&1)
    echo "$a" | grep -q '"rule":"query.unsupported"' && echo "$a" | grep -qF "\"offset\":31," && echo "$a" | grep -qF "'text%' (starts_with) or '%text' (ends_with)"
    held "$1" $?
}
qrefused "like 'a_'" "a_"
qrefused "like 'a%b'" "a%b"
qrefused "like '%a%b'" "%a%b"
qrefused "like 'a%%'" "a%%"
qrefused "like '%%a'" "%%a"

# a Parquet file of the same rows (csv2pq writes the empty cell as a null, which --absent empty reads back as the empty cell): the tests read its dictionary's words, as the text
if [ -n "$csv2pq" ]; then
    "$csv2pq" --types "id=int64,s=text,k=int64" f.csv > f.parquet
    for w in "s starts_with ab" "s not ends_with ba" "s ends_with '' and k = 2" "s starts_with b or k = 4"; do
        a=$("$table" --input-format parquet --absent empty --where "$w" --select id --format csv f.parquet | tail -n +2)
        held "Parquet: $w keeps the rows of the text" "$( [ "$a" = "$(mine "$w")" ] && [ -n "$a" ]; echo $?)"
        a=$("$table" --input-format parquet --absent empty --where "$w" --group k --agg count --format csv f.parquet)
        b=$("$table" --where "$w" --group k --agg count --format csv f.csv)
        held "Parquet: $w, grouped" "$( [ "$a" = "$b" ]; echo $?)"
    done
fi

[ "$failed" = 0 ] || { echo "FAILS: starts_with and ends_with"; exit 1; }
echo "starts_with and ends_with keep the rows their text says"
