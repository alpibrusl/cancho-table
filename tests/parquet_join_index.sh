#!/bin/sh
# A grouped join of a Parquet FILE read by its key's dictionary index (docs/joins.md section 26) answers what the join over
# the FILE's text answers, and refuses what it refuses, where it refuses it: over row groups of a few hundred rows, keys the
# --join file lacks, a key on pages written plain, nulls, keys and group cells that are quoted, integers past 2^32, and
# plans that may not be read so.
#
#     sh tests/parquet_join_index.sh build/table <pqgroups> <pq2csv of cancho-parquet>
#
# pqgroups is tests/pqgroups.cho built with cancho-parquet's sources (a Parquet file of small row groups).
set -u
abs() { (cd "$(dirname "$1")" && echo "$(pwd)/$(basename "$1")"); }
table="$(abs "$1")"
pqgroups="$(abs "$2")"
pq2csv="$(abs "$3")"
[ -x "$table" ] && [ -x "$pqgroups" ] && [ -x "$pq2csv" ] || { echo "FAILS $1, $2 and $3 must be programs"; exit 1; }
d="$(mktemp -d)"
trap 'rm -rf "$d"' EXIT
cd "$d" || exit 1
failed=0

held() { # <what> <0 if it holds>
    if [ "$2" = 0 ]; then echo "ok    $1"; else echo "FAILS $1"; failed=1; fi
}

# 20,000 orders in row groups of 997 rows. A key is one of 400 customers, but every 50th is one the customer file lacks, every
# 300th a null, and some are "c,7", "c""q" and the empty string; the rows of the sixth row group have keys all different and
# long, so that its pages are written plain. qty is small and signed; qn is too, but a null every 37th row; amt is a decimal;
# mid grows; dn falls; big passes 2^50.
awk 'BEGIN {
    printf "id:int64:0\tcust:text:1\tqty:int64:0\tqn:int64:1\tamt:decimal(9,2):0\tmid:int64:0\tdn:int64:0\tbig:int64:0\tnote:text:1\n";
    for (r = 1; r <= 20000; r++) {
        c = "c" (r * 7) % 400;
        if (r % 50 == 0) { c = "zz" r % 5 }
        if (r % 300 == 0) { c = "\\N" }
        if (r % 211 == 0) { c = "c,7" }
        if (r % 223 == 0) { c = "c\"q" }
        if (r % 227 == 0) { c = "" }
        if (r > 4985 && r <= 5982) { c = sprintf("u%d-%s", r, "abcdefghijklmnopqrstuvwxyz0123456789abcdefghijklmnopqrstuvwxyz") }
        q = (r % 37 == 0) ? "\\N" : (r % 11) - 5;
        printf "%d\t%s\t%d\t%s\t%d.%02d\t%d\t%d\t%d\t%s\n", r, c, (r % 13) - 6, q, r % 500, r % 100, r * 1000003, 0 - r, (r % 7) * 1000000000000000 + r, (r % 9 == 0) ? "\\N" : "n" r % 5
    }
}' > orders.tsv
"$pqgroups" 997 orders.tsv > orders.parquet || { echo "FAILS pqgroups"; exit 1; }
"$pq2csv" orders.parquet > orders.text.csv || { echo "FAILS pq2csv"; exit 1; }

# 403 customers, each once, "c,7", "c""q" and the empty key among them; a segment of every 11th is "s,x" (quoted in the
# text), of every 13th the empty string, of every 19th q""t and of every 17th q"t (each quoted, its quotes doubled: the
# text of the one in its quotes is the other's); written as Parquet, and as the csv text of it
awk 'BEGIN {
    printf "cust:text:0\tseg:text:0\tregion:text:0\trank:int64:0\n";
    for (i = 0; i < 400; i++) {
        s = "s" i % 6;
        if (i % 11 == 0) { s = "s,x" }
        if (i % 13 == 0) { s = "" }
        if (i % 19 == 0) { s = "q\"\"t" }
        if (i % 17 == 0) { s = "q\"t" }
        printf "c%d\t%s\tr%d\t%d\n", i, s, i % 3, i * 17 % 101
    }
    printf "c,7\ts1\tr1\t5\nc\"q\ts2\tr2\t6\n\ts3\tr0\t7\n"
}' > cust.tsv
"$pqgroups" 1000 cust.tsv > cust.parquet || { echo "FAILS pqgroups of the customers"; exit 1; }
"$pq2csv" cust.parquet > cust.text.csv || { echo "FAILS pq2csv of the customers"; exit 1; }

# a plan over the Parquet FILE and over its text: the same answer, in each format, with the customers as csv and as Parquet
# (a refusal names the file it read, and its repair repeats the flags: those of the Parquet read are made the text's)
plain() {
    sed -e 's/\([a-z]*\)\.parquet/\1.text.csv/g' \
        -e 's/ --absent empty//g; s/ --input-format parquet//g; s/ --join-input-format [a-z]*//g' \
        -e 's/,"--absent","empty"//g; s/,"--input-format","parquet"//g; s/,"--join-input-format","[a-z]*"//g'
}
same() { # <what> <flags...>
    what=$1; shift
    for fmt in csv json; do
        for side in csv parquet; do
            if [ $side = parquet ]; then
                a=$("$table" "$@" --absent empty --format "$fmt" --input-format parquet orders.parquet --join cust.parquet --join-input-format parquet 2>&1)
            else
                a=$("$table" "$@" --absent empty --format "$fmt" --input-format parquet orders.parquet --join cust.text.csv --join-input-format csv 2>&1)
            fi
            b=$("$table" "$@" --format "$fmt" orders.text.csv --join cust.text.csv 2>&1)
            [ -n "$a" ] && [ "$(echo "$a" | plain)" = "$(echo "$b" | plain)" ]
            held "$what ($fmt, a $side --join file)" $?
        done
    done
}
same "counts by a segment" --on cust --group seg --agg count
same "sums, least and most of a signed column" --on cust --group seg --agg count,sum:qty:int,min:qty:int,max:qty:int
same "a mean (not by index)" --on cust --group region --agg count,mean:qty
same "a sum that grows" --on cust --group region --agg sum:mid:int,count
same "the least of a column that falls (a later row's)" --on cust --group cust --agg min:dn:int,max:dn:int
same "a sum past 2^63 is refused alike" --on cust --group region --agg sum:big:int
same "a null of an integer is refused alike (--absent empty: an empty cell)" --on cust --group seg --agg count,sum:qn:int
same "grouped by the key itself" --on cust --group cust --agg count,sum:mid:int
same "a left join: the rows the customers lack are a group" --on cust --join-type left --group seg --agg count,sum:qty:int
same "a left join by the key" --on cust --join-type left --group cust --agg count,max:mid:int
same "a column twice" --on cust --group seg --agg sum:qty:int,max:qty:int,min:qty:int,sum:mid:int
# plans that are not read by index answer alike too
same "a distinct count (not by index)" --on cust --group seg --agg count,distinct:qty
same "a --where (not by index)" --on cust --where 'qty:int > 0' --group seg --agg count,sum:mid:int
same "two group columns (not by index)" --on cust --group seg,region --agg count
same "a sum of a --join file's column (not by index)" --on cust --group seg --agg count,max:rank:int
same "an untyped sum (not by index)" --on cust --group seg --agg count,sum:mid
same "a sum of an integer column as a decimal (not by index)" --on cust --group seg --agg 'count,sum:qty:dec(2)'
same "grouped by a column of the FILE (not by index)" --on cust --group note --agg count,sum:qty:int
same "a semi join (not by index)" --on cust --join-type semi --group cust --agg count,sum:qty:int
same "an anti join (not by index)" --on cust --join-type anti --group cust --agg count,sum:qty:int
same "a decimal is not read as an integer" --on cust --group seg --agg count,sum:amt:int
same "a sum of a decimal (not by index)" --on cust --group seg --agg 'count,sum:amt:dec(2)'
same "a --join-where" --on cust --join-where 'region = r1' --group seg --agg count,sum:qty:int
# a group cap met by the first row of an index: the same refusal, at the same row
same "--max-groups met by a first row" --on cust --group cust --agg count --max-groups 30
# --max-join-rows and --max-rows within the file: not read by index, and refused alike
same "--max-join-rows" --on cust --group seg --agg count --max-join-rows 5000
same "--max-rows" --on cust --group seg --agg count --max-rows 5000

# a line past --max-line-bytes that is a key on the pages written plain (a row read as any row): its line, and its length,
# as the text read of the same columns has them (a distinct count is not read by index; a line has the cells read, not the
# file's others)
a=$("$table" --on cust --absent empty --group seg --agg count,sum:mid:int --max-line-bytes 60 --input-format parquet orders.parquet --join cust.text.csv --join-input-format csv 2>&1)
b=$("$table" --on cust --absent empty --group seg --agg count,distinct:mid --max-line-bytes 60 --input-format parquet orders.parquet --join cust.text.csv --join-input-format csv 2>&1)
echo "$a" | grep -q '"rule":"limit.line-too-long"' && [ "$(echo "$a" | grep -o '"detail":{[^}]*}')" = "$(echo "$b" | grep -o '"detail":{[^}]*}')" ]
held "--max-line-bytes met by a long key, at the line and length of the text read" $?
# a key many times (its page written with a dictionary), the later rows its index's: a line past --max-line-bytes that is a
# later row (its integer seven digits where the first row's is one; the header is short, so that the rows meet the bound),
# and a later row whose two integers are null
awk 'BEGIN {
    printf "k:text:0\tv:int64:1\tw:int64:1\n";
    for (i = 0; i < 40; i++) { printf "a\t1\t2\n" }
    printf "a\t1234567\t2\na\t\\N\t\\N\nb\t7\t8\n"
}' > short.tsv
"$pqgroups" 100 short.tsv > short.parquet && "$pq2csv" short.parquet > short.text.csv
printf 'k,g\na,x\nb,y\n' > shortj.csv
a=$("$table" --on k --group g --agg sum:v:int,max:w:int --max-line-bytes 6 --input-format parquet short.parquet --join shortj.csv --join-input-format csv 2>&1 | plain)
b=$("$table" --on k --group g --agg sum:v:int,max:w:int --max-line-bytes 6 short.text.csv --join shortj.csv 2>&1 | plain)
[ -n "$a" ] && [ "$a" = "$b" ] && echo "$a" | grep -q '"rule":"limit.line-too-long"'
held "--max-line-bytes met by a later row of an index" $?
# with --absent empty, a later row's null is the text's empty cell, refused as not an integer at its line
a=$("$table" --on k --group g --agg sum:w:int --absent empty --input-format parquet short.parquet --join shortj.csv --join-input-format csv 2>&1 | plain)
b=$("$table" --on k --group g --agg sum:w:int short.text.csv --join shortj.csv 2>&1 | plain)
[ -n "$a" ] && [ "$a" = "$b" ] && echo "$a" | grep -q '"rule":"value.not-integer"'
held "a later row's null is not read as an integer" $?
# without it, the null is refused by the read, naming the file's first null column (v), not the plan's first (w)
a=$("$table" --on k --group g --agg sum:w:int,sum:v:int --input-format parquet short.parquet --join shortj.csv --join-input-format csv 2>&1)
b=$("$table" --on k --group g --agg count,distinct:v --input-format parquet short.parquet --join shortj.csv --join-input-format csv 2>&1)
d=$(echo "$a" | grep -o '"detail":{[^}]*}')
[ -n "$d" ] && [ "$d" = "$(echo "$b" | grep -o '"detail":{[^}]*}')" ] && echo "$d" | grep -q '"v"'
held "a later row's nulls are refused at the file's first null column" $?

# a --join file that holds a key twice: not read by index, and the same answer
cp cust.text.csv cust2.csv
echo "c5,s9,r9,9" >> cust2.csv
a=$("$table" --on cust --absent empty --group seg --agg count,sum:qty:int --format csv --input-format parquet orders.parquet --join cust2.csv --join-input-format csv)
b=$("$table" --on cust --group seg --agg count,sum:qty:int --format csv orders.text.csv --join cust2.csv)
[ -n "$a" ] && [ "$a" = "$b" ]
held "a --join file that holds a key twice" $?

# refusals: a null where nulls are refused, at its row and column; a damaged page, as the text read names it
refused() { # <what> <text it holds> <flags...>
    what=$1; text=$2; shift 2
    out=$("$table" "$@" 2>&1)
    echo "$out" | grep -qF -- "$text"
    held "$what" $?
}
refused "the first null of a column read: qn at row 37" '"detail":{"path":"orders.parquet","row":37,"column":"qn"}' --on cust --group seg --agg count,sum:qn:int --input-format parquet orders.parquet --join cust.text.csv --join-input-format csv
refused "the first null of the key: row 300" '"detail":{"path":"orders.parquet","row":300,"column":"cust"}' --on cust --group seg --agg count,sum:mid:int --input-format parquet orders.parquet --join cust.text.csv --join-input-format csv
# the read by index and the text read (a distinct count of the same column is not read by index) meet a damaged page at the
# same row and column
cp orders.parquet bad.parquet
size=$(wc -c < bad.parquet)
# 4 KB of the middle of the file made 0xff: every column of the row groups there
awk 'BEGIN { for (i = 0; i < 4096; i++) printf "\377" }' | dd of=bad.parquet bs=1 seek=$((size / 2)) conv=notrunc 2>/dev/null
a=$("$table" --on cust --absent empty --group seg --agg count,sum:qty:int,sum:mid:int --input-format parquet bad.parquet --join cust.text.csv --join-input-format csv 2>&1)
b=$("$table" --on cust --absent empty --group seg --agg count,distinct:qty,sum:mid:int --input-format parquet bad.parquet --join cust.text.csv --join-input-format csv 2>&1)
echo "$a" | grep -q '"rule":"parse.parquet-damaged"' && [ "$(echo "$a" | grep -o '"detail":{[^}]*}')" = "$(echo "$b" | grep -o '"detail":{[^}]*}')" ]
held "a damaged page: the same rule, row and column as the text read" $?

[ "$failed" = 0 ] || { echo "FAILS: a grouped join read by index is not the join over the text"; exit 1; }
echo "a grouped join read by index is the join over the text"
