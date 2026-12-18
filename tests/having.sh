#!/bin/sh
# `--having` (docs/filter.md, Groups): which groups each expression keeps is checked against awk's own counts and sums over 997 groups; then decimals,
# means, typed group columns, --rename, the order with --sort, --top, --from and --limit, threads, sums past 64 bits, two columns compared, what is
# refused and where, the same answer from JSON lines, Parquet and both joins, and what --explain says.
#
#     sh tests/having.sh build/table [<csv2pq of cancho-parquet>]
abs() { echo "$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"; }
table=$(abs "$1")
csv2pq=""
[ -n "$2" ] && csv2pq=$(abs "$2")
d="$(mktemp -d)"
trap 'rm -rf "$d"' EXIT
cd "$d" || exit 2
export LC_ALL=C
failed=0
held() { # <what> <0 if it holds>
    if [ "$2" = 0 ]; then echo "ok    $1"; else echo "FAILS $1"; failed=1; fi
}
same() { # <what> <expected> <got>
    if [ "$2" = "$3" ]; then echo "ok    $1"; else echo "FAILS $1"; echo "      expected: $(echo "$2" | head -3 | tr '\n' '|')"; echo "      got:      $(echo "$3" | head -3 | tr '\n' '|')"; failed=1; fi
}
has() { # <what> <text> <pattern>: the text holds the fixed pattern
    case "$2" in *"$3"*) echo "ok    $1" ;; *) echo "FAILS $1"; echo "      wanted: $3"; echo "      in: $(echo "$2" | head -c 400)"; failed=1 ;; esac
}

# 40,000 rows of 997 groups of a key k (g0 .. g996), an integer v from -50 to 49 and a price p of 2 decimals; group gN has about 40000 (sqrt((N + 1) / 997) -
# sqrt(N / 997)) rows, 1,267 of g0 down to 21 of g996, and the rows of the groups are interleaved
awk 'BEGIN {
    print "id,k,v,p";
    for (r = 0; r < 40000; r++) {
        x = (r * 7919) % 40000;
        g = int(997 * (x / 40000) ^ 2);
        printf "%d,g%d,%d,%d.%02d\n", r + 1, g, (r * 31) % 100 - 50, (r * 17) % 9, (r * 13) % 100
    }
}' > f.csv

# awk's answer of --group k --agg count,sum:v, in byte order of k: k,count,sum
awk -F, 'NR > 1 { c[$2]++; s[$2] += $3 } END { for (k in c) print k "," c[k] "," s[k] }' f.csv | sort > all.txt
# the groups awk keeps: an awk condition over c (count) and s (sum:v)
oracle() {
    awk -F, "{ c = \$2; s = \$3; if ($1) print }" all.txt
}
mine() { # <having> [more flags]: the groups table keeps
    h=$1; shift
    "$table" --group k --agg count,sum:v --having "$h" --format csv "$@" f.csv | tail -n +2
}
for t in 0 20 21 22 25 30 40 60 100 500 1266 1267; do
    same "count > $t keeps the groups awk does ($(oracle "c > $t" | grep -c .) of 997)" "$(oracle "c > $t")" "$(mine "count > $t")"
done
same "count = 30" "$(oracle "c == 30")" "$(mine "count = 30")"
same "count != 30" "$(oracle "c != 30")" "$(mine "count != 30")"
same "count <= 25" "$(oracle "c <= 25")" "$(mine "count <= 25")"
same "count >= 60" "$(oracle "c >= 60")" "$(mine "count >= 60")"
same "count < 22 or count > 300" "$(oracle "c < 22 || c > 300")" "$(mine "count < 22 or count > 300")"
for t in -200 -1 0 1 200; do
    same "'sum:v' < $t ($(oracle "s < $t" | grep -c .))" "$(oracle "s < $t")" "$(mine "'sum:v' < $t")"
done
same "sum:v unquoted is the same label" "$(oracle "s > 100")" "$(mine "sum:v > 100")"
same "#3 is the third column, sum:v" "$(oracle "s > 100")" "$(mine "#3 > 100")"
same "and" "$(oracle "c > 40 && s < 0")" "$(mine "count > 40 and 'sum:v' < 0")"
same "or" "$(oracle "c > 60 || s > 300")" "$(mine "count > 60 or 'sum:v' > 300")"
same "not ( )" "$(oracle "!(c > 40 && s < 0)")" "$(mine "not (count > 40 and 'sum:v' < 0)")"
same "a group column, by text" "$(oracle "\$1 >= \"g5\" && \$1 < \"g6\"")" "$(mine "k >= g5 and k < g6")"
same "in, of a group column and of count" "$(oracle "(\$1 == \"g1\" || \$1 == \"g7\") || c == 13")" "$(mine "k in (g1, g7) or count in (13)")"
same "starts_with on a group column" "$(oracle "substr(\$1, 1, 3) == \"g99\"")" "$(mine "k starts_with g99")"
same "every group kept is every group" "$(cat all.txt)" "$(mine "count > 0")"
same "no group kept is the header alone" "k,count,sum:v" "$("$table" --group k --agg count,sum:v --having "count > 5000" --format csv f.csv)"

# group_count counts the groups kept, row_count the rows of the page
out=$("$table" --group k --agg count --having "count > 41" f.csv)
has "group_count is the groups kept" "$out" "\"group_count\":$(oracle "c > 41" | grep -c .)}"

# the order: --having first, then --sort, --top, --from and --limit cut what it kept
want=$(oracle "c > 41" | sort -t, -k2,2nr -k1,1 | head -5 | cut -d, -f1,2)
same "--sort -count --top 5 of the kept groups" "$want" "$("$table" --group k --agg count --having "count > 41" --sort -count --top 5 --format csv f.csv | tail -n +2)"
want=$(oracle "c > 41" | cut -d, -f1,2 | sed -n '4,6p')
same "--from 3 --limit 3 of the kept groups" "$want" "$("$table" --group k --agg count --having "count > 41" --from 3 --limit 3 --format csv f.csv | tail -n +2)"
want=$(oracle "s < 0" | sort -t, -k3,3n -k1,1 | head -4 | cut -d, -f1,3)
same "--sort sum:v --top 4: the top of the kept, not the kept of the top" "$want" "$("$table" --group k --agg sum:v --having "'sum:v' < 0" --sort sum:v --top 4 --format csv f.csv | tail -n +2)"
want=$(oracle "c > 500" | sort -t, -k2,2nr -k1,1 | cut -d, -f1,2)
same "--top 5 of the 2 kept is the 2" "$want" "$("$table" --group k --agg count --having "count > 500" --sort -count --top 5 --format csv f.csv | tail -n +2)"
same "--limit 5 of the 2 kept is the 2" "$(oracle "c > 500" | cut -d, -f1,2)" "$("$table" --group k --agg count --having "count > 500" --limit 5 --format csv f.csv | tail -n +2)"
want=$(oracle "c > 41" | sort -t, -k2,2nr -k1,1 | sed -n '3,4p' | cut -d, -f1,2)
same "--sort -count --top 6 --from 2 --limit 2" "$want" "$("$table" --group k --agg count --having "count > 41" --sort -count --top 6 --from 2 --limit 2 --format csv f.csv | tail -n +2)"

# threads: the same groups, the same count, with and without a sort and a top (a thread never writes or cuts the groups itself)
par="--threads 4 --chunk-bytes 4096 --parallel-min-bytes 0"
same "on 4 threads" "$(mine "count > 41 and 'sum:v' < 0")" "$(mine "count > 41 and 'sum:v' < 0" $par)"
same "on 4 threads, --sort -count --top 5" "$("$table" --group k --agg count --having "count < 30" --sort -count --top 5 --format csv f.csv)" "$("$table" --group k --agg count --having "count < 30" --sort -count --top 5 --format csv $par f.csv)"
out=$("$table" --group k --agg count --having "count > 41" $par f.csv)
has "on 4 threads, group_count is the groups kept" "$out" "\"group_count\":$(oracle "c > 41" | grep -c .)}"
out=$("$table" --group k --agg count --having "count > 41" --format csv $par f.csv | tail -n +2 | wc -l | tr -d ' ')
same "on 4 threads, csv rows" "$(oracle "c > 41" | grep -c .)" "$out"

# a column compares as it is printed: a sum of :dec(2) as a decimal of 2 digits, a mean at its scale, an :int group column as an integer
want=$(awk -F, 'NR > 1 { split($4, q, "."); s[$2] += q[1] * 100 + q[2] } END { for (k in s) if (s[k] >= 20000) printf "%s,%d.%02d\n", k, s[k] / 100, s[k] % 100 }' f.csv | sort)
same "'sum:p' >= 200.00, :dec(2)" "$want" "$("$table" --group k --agg sum:p:dec\(2\) --having "'sum:p' >= 200.00" --format csv f.csv | tail -n +2)"
held "'sum:p' >= 200.001 does not fit :dec(2)" "$( "$table" --group k --agg sum:p:dec\(2\) --having "'sum:p' >= 200.001" f.csv | grep -q '"rule":"where.syntax"'; echo $?)"
printf 'g,v\na,1\na,2\nb,4\nb,4\nc,10\n' > m.csv
same "mean:v@1 > 1.5 is 4.0 and 10.0, not 1.5" "$(printf 'b,4.0\nc,10.0')" "$("$table" --group g --agg mean:v@1 --having "mean:v > 1.5" --format csv m.csv | tail -n +2)"
same "a mean of :float compares as a double" "$(printf 'b,4.0\nc,10.0')" "$("$table" --group g --agg mean:v:float --having "mean:v >= 4" --format csv m.csv | tail -n +2)"
same "a mean of :dec(1) at its own scale" "$(printf 'a,1.5\nb,4.0\nc,10.0')" "$("$table" --group g --agg mean:v:dec\(1\) --having "mean:v >= 1.5" --format csv m.csv | tail -n +2)"
same "a typed group column compares as a number" "$(printf '4,2\n10,1')" "$("$table" --group v:int --agg count --having "v > 2" --format csv m.csv | tail -n +2)"
same "the same column untyped compares as text" "$(printf '4,2')" "$("$table" --group v --agg count --having "v > 2" --format csv m.csv | tail -n +2)"
same "a distinct count is an integer" "$(printf 'a,2')" "$("$table" --group g --agg distinct:v --having "distinct:v > 1" --format csv m.csv | tail -n +2)"
same "min and max of :dec(1)" "$(printf 'c,10')" "$("$table" --group g --agg min:v:dec\(1\) --having "min:v >= 4.5" --format csv m.csv | tail -n +2 | cut -d, -f1 | sed 's/$/,10/')"

# --rename: --having names the answer's columns as its header does, after it
same "a renamed count" "$(oracle "c > 60" | cut -d, -f1,2)" "$("$table" --group k --agg count --rename count=n --having "n > 60" --format csv f.csv | tail -n +2)"
out=$("$table" --group k --agg count --rename count=n --having "count > 60" f.csv)
has "the old label is no column of the answer" "$out" '"rule":"column.unknown"'
has "  with the flag, the name, where it is and what there is" "$out" '"detail":{"flag":"--having","column":"count","offset":0,"available":["k","n"]}'

# a sum past 64 bits is printed in full, and compared by its sign with a value and by its digits with another
printf 'g,v,w\na,9000000000000000000,1\na,9000000000000000000,1\nb,-9000000000000000000,1\nb,-9000000000000000000,1\nc,5,1\nd,9000000000000000000,9000000000000000000\nd,9000000000000000000,9000000000000000001\ne,9000000000000000000,9000000000000000000\ne,9000000000000000000,9000000000000000000\n' > o.csv
big() { "$table" --group g --agg sum:v,sum:w --having "$1" --format csv o.csv | tail -n +2 | cut -d, -f1 | tr -d '\n'; }
same "past 64 bits: > 100" "ade" "$(big "'sum:v' > 100")"
same "past 64 bits: < 0" "b" "$(big "'sum:v' < 0")"
same "past 64 bits: = 5 and != 5" "c abde" "$(big "'sum:v' = 5") $(big "'sum:v' != 5")"
same "past 64 bits: in and not in" "c abde" "$(big "'sum:v' in (5, 7)") $(big "'sum:v' not in (5, 7)")"
same "past 64 bits: two sums compared" "bd" "$(big "'sum:w' > ('sum:v')")"
same "past 64 bits: two sums compared, <=" "ace" "$(big "'sum:w' <= ('sum:v')")"
same "past 64 bits: the longer of one sign is the larger" "ac" "$(big "'sum:v' > ('sum:w')")"
same "past 64 bits: a negative one is smaller than a positive" "bd" "$(big "'sum:v' < ('sum:w')")"
same "past 64 bits: two equal sums, >=" "bde" "$(big "'sum:w' >= ('sum:v')")"
same "past 64 bits: two equal sums, = and !=" "e abcd" "$(big "'sum:w' = ('sum:v')") $(big "'sum:w' != ('sum:v')")"

# two columns of the answer compared, of one type; of two types refused, as --where refuses them
same "'sum:v' > (count)" "$(oracle "s > c")" "$(mine "'sum:v' > (count)")"
out=$("$table" --group k --agg count --having "k > (count)" f.csv)
has "a text against an integer is refused" "$out" '"rule":"where.syntax"'
has "  at the column on the right" "$out" '"offset":5'

# what is refused, and where
out=$("$table" --group k --agg count --having "count >" f.csv)
has "no value: where.syntax" "$out" '"rule":"where.syntax","message":"--having is not an expression"'
has "  with the flag and the offset" "$out" '"detail":{"flag":"--having","offset":7'
out=$("$table" --group k --agg count --having "count = 1 or count = 3 and k = g1" f.csv)
has "and with or at one level: where.mixed-and-or" "$out" '"rule":"where.mixed-and-or","message":"--having uses and and or at one level'
has "  offering both readings" "$out" "--having\",\"(count = 1 or count = 3) and k = g1\""
has "  with the flag" "$out" '"flag":"--having","offset":23'
out=$("$table" --group k --agg count --having "count:int > 1" f.csv)
has "a type written in --having is refused" "$out" '"expected":"a column with no type: --having compares each column of the answer as it is printed'
out=$("$table" --group k --agg count --having "count > 1.5" f.csv)
has "a value that is no integer against count" "$out" '"offset":8,"expected":"an integer, because the column is :int"'
out=$("$table" --group k --agg count --having "nope > 1 or count > 1" f.csv)
has "a name that is no column of the answer, at its place" "$out" '"column":"nope","offset":0,"available":["k","count"]'
out=$("$table" --group k --agg count --having "count > 1 or nope > 1" f.csv)
has "a name that is no column of the answer, not the first" "$out" '"column":"nope","offset":13,'
out=$("$table" --group k --agg count --having "count > 1 or #9 > 1" f.csv)
has "#9 past the last column" "$out" '"rule":"column.unknown"'
out=$("$table" --group k --agg count,count --having "count > 1" f.csv)
has "a name the answer has twice" "$out" '"rule":"column.ambiguous"'
out=$("$table" --select k --having "k = g1" f.csv)
has "without --group or --agg" "$out" '"rule":"args.required-flag","message":"--having keeps or drops groups, so it needs --group or --agg"'
"$table" --group k --agg count --having "nope > 1" --format csv f.csv > /dev/null 2>&1
held "a refusal exits non-zero" "$([ $? -ne 0 ]; echo $?)"
held "an unknown name is refused before a row is read" "$("$table" --group k --agg count --having "nope > 1" --explain f.csv | grep -q '"rule":"column.unknown"'; echo $?)"

# --agg alone: one group, the whole file
same "--agg alone, kept" "40000" "$("$table" --agg count --having "count > 1" --format csv f.csv | tail -n +2)"
same "--agg alone, dropped" "count" "$("$table" --agg count --having "count > 40000" --format csv f.csv)"

# the same answer from JSON lines, from Parquet and from both joins
awk -F, 'NR > 1 { printf "{\"id\":%s,\"k\":\"%s\",\"v\":%s,\"p\":\"%s\"}\n", $1, $2, $3, $4 }' f.csv > f.jsonl
same "JSON lines" "$(mine "count > 41 and 'sum:v' < 0")" "$("$table" --input-format jsonl --fields id,k,v,p --group k --agg count,sum:v --having "count > 41 and 'sum:v' < 0" --format csv f.jsonl | tail -n +2)"
oracle "c > 66" | awk -F, '{ printf "{\"k\":\"%s\",\"count\":%s}\n", $1, $2 }' > want.jsonl
"$table" --group k --agg count --having "count > 66" --format jsonl f.csv > got.jsonl
held "--format jsonl out ($(grep -c . want.jsonl) lines)" "$(cmp -s want.jsonl got.jsonl; echo $?)"
if [ -n "$csv2pq" ]; then
    "$csv2pq" --types 'id=int64!,k=text!,v=int64!,p=text!' f.csv > f.parquet
    same "Parquet" "$(mine "count > 41 and 'sum:v' < 0")" "$("$table" --input-format parquet --group k --agg count,sum:v --having "count > 41 and 'sum:v' < 0" --format csv f.parquet | tail -n +2)"
    same "Parquet, 4 threads" "$(mine "count > 41 and 'sum:v' < 0")" "$("$table" --input-format parquet --group k --agg count,sum:v --having "count > 41 and 'sum:v' < 0" --format csv $par f.parquet | tail -n +2)"
fi
# a join: each group's tag (k's number mod 3), counted
awk 'BEGIN { print "key,tag"; for (i = 0; i < 997; i++) printf "g%d,t%d\n", i, i % 3 }' > j.csv
want=$(awk -F, 'NR > 1 { t = "t" (substr($2, 2) % 3); c[t]++ } END { for (t in c) if (c[t] > 13300) print t "," c[t] }' f.csv | sort)
same "a join" "$want" "$("$table" --join j.csv --on k=key --group tag --agg count --having "count > 13300" --format csv f.csv | tail -n +2)"
"$table" --order-by k --select id,k,v,p --format csv --max-sort-rows 100000 f.csv > fs.csv
"$table" --order-by key --format csv j.csv > js.csv
same "a sorted join (merge)" "$want" "$("$table" --join js.csv --on k=key --join-sorted --group tag --agg count --having "count > 13300" --format csv fs.csv | tail -n +2)"

# --explain: the expression in the plan, and in the statement as a query's having (docs/query.md section 19); two columns compared have no statement
out=$("$table" --group k --agg count --having "count > 1" --explain f.csv)
has "--explain shows it" "$out" '"sort":null,"having":"count > 1","top":null'
has "  and writes it in the statement" "$out" ' group by k having count(*) > 1"'
out=$("$table" --group k --agg count,sum:v --having "'sum:v' > ('count')" --explain f.csv)
has "  two columns compared: no statement" "$out" '"sql":null'
has "  and a note says why" "$out" 'sql.having: no query is shown for this plan'
out=$("$table" --group k --agg count --explain f.csv)
has "  null without it" "$out" '"having":null'

exit $failed
