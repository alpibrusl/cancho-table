#!/bin/sh
# Several CSV files on several threads (docs/parallel.md section 7): the files of a pattern or of a query's union all are read by --threads as one stream,
# each later file after its header line, a range never running from one file into the next; and the answer is the one thread's, byte for byte, with its
# status: the rows, the groups, a sort, a page, the type and date reports, a cell or a record refused in a later file (named, its line numbered in it),
# a file that is the header alone, first or later, a file whose last record has no line feed, files smaller than a range. --explain says the threads
# are used when what is left of all the files is --parallel-min-bytes or more.
#
#     sh tests/files_threads.sh build/table
table=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
d="$(mktemp -d)"
trap 'rm -rf "$d"' EXIT
cd "$d" || exit 2
failed=0
checks=0
held() { # <what> <0 if it holds>
    checks=$((checks + 1))
    if [ "$2" = 0 ]; then echo "ok    $1"; else echo "FAILS $1"; failed=1; fi
}

# Five files (the fixture of tests/csv_files.sh): a quoted field across two lines in every 11th record, a comma in a quoted field in every 13th, an empty
# note in every 7th; t-2 ends its lines with CR LF, t-4 is the header alone, and the last record of t-3 and of t-5 is a quoted field across lines with no
# line feed after it.
for f in 1 2 3 4 5; do
    awk -v f="$f" 'BEGIN {
        n = (f == 4) ? 0 : 9000 + f * 3500;
        printf "id,city,qty,note,day\n";
        for (r = 1; r <= n; r++) {
            note = (r % 11 == 0) ? "\"two\nlines\"" : (r % 13 == 0) ? "\"a, b\"" : (r % 7 == 0) ? "" : "n" r % 17;
            if ((f == 3 || f == 5) && r == n) note = "\"last\nline\"";
            qty = (r * 31 + f) % 997 - 300;
            eol = (f == 2) ? "\r\n" : "\n";
            if ((f == 3 || f == 5) && r == n) eol = "";
            printf "%d,c%d,%s,%s,2024-%02d-%02d%s", f * 100000 + r, (r + f) % 6, qty, note, r % 12 + 1, r % 28 + 1, eol
        }
    }' > "t-$f.csv"
done

# same <what> <pattern> <flags...>: the answer and the status on 2, 4 and 7 threads, in ranges of 64 bytes, 1000 and 64 KiB, are the one thread's (an
# answer of more than 40 bytes)
same() {
    what=$1
    pat=$2
    shift 2
    one=$("$table" "$@" --threads 1 "$pat" 2>&1; echo "status $?")
    ok=0
    for t in 2 4 7; do
        for c in 64 1000 65536; do
            many=$("$table" "$@" --threads "$t" --chunk-bytes "$c" --parallel-min-bytes 0 "$pat" 2>&1; echo "status $?")
            [ "$many" = "$one" ] || { ok=1; echo "      $t threads, $c bytes differ"; }
        done
    done
    [ "${#one}" -gt 40 ] || ok=1
    held "$what" $ok
}

same "every record (csv)" 't-*.csv' --select id,city,qty,note --format csv
same "every record (json)" 't-*.csv' --select id,city,qty,note --limit 1000000
same "a condition" 't-*.csv' --select id,note --where "qty:int < 0 and note contains 'two'" --format csv
same "groups (csv)" 't-*.csv' --group city --agg count,sum:qty:int,min:qty:int,max:qty:int --format csv
same "groups (json, a page of them)" 't-*.csv' --group city --agg count,sum:qty:int --limit 4
same "distinct" 't-*.csv' --group city --agg distinct:note --format csv
same "a whole sort" 't-*.csv' --select id,qty --order-by qty:int --format csv
same "the first page of rows" 't-*.csv' --select id,note --limit 25
same "the type report" 't-*.csv' --report types
same "the date report" 't-*.csv' --report dates --select day

# The query's union all of the files, and of the pattern twice.
q="select id, qty from 't-1.csv' where qty::int > 500 union all select id, qty from 't-2.csv' where qty::int > 500 union all select id, qty from 't-5.csv' where qty::int > 500"
same "a union all" 't-1.csv' --query "$q" --format csv
same "a union all of a pattern and a file" 't-1.csv' --query "select city, count(*) from 't-*.csv' union all select city, count(*) from 't-1.csv'" --format csv
same "a pattern in a query, grouped" 't-1.csv' --query "select city, count(*) as n, sum(qty::int) as s from 't-*.csv' where note != '' group by city order by s desc" --format csv

# Refusals in a later file: a cell that is not an integer, line 5,001 of t-3, and a record of three fields, line 7,001 of t-5. The one thread names the file and
# numbers the line in it; so do the threads, wherever the ranges fall.
mkdir bad
for f in 1 2 3 4 5; do cp "t-$f.csv" bad/; done
awk 'NR == 5001 { sub(/,-?[0-9]+,/, ",x9,") } { print }' t-3.csv > bad/t-3.csv
awk 'NR == 7001 { $0 = "1,2,3" } { print }' t-5.csv > bad/t-5.csv
same "a cell refused in the third file" 'bad/t-*.csv' --select id --where "qty:int > 0" --format csv
a=$("$table" --select id --where "qty:int > 0" --format csv --threads 4 --chunk-bytes 1000 --parallel-min-bytes 0 'bad/t-*.csv' 2>&1)
echo "$a" 2>/dev/null | grep -q 'bad/t-3.csv' && echo "$a" 2>/dev/null | grep -q '5001'
held "the refused cell's file is named and its line numbered in it" $?
same "a record of three fields in the fifth file" 'bad/t-*.csv' --select id,city,qty,note --format csv
a=$("$table" --select id,city,qty,note --format csv --threads 4 --chunk-bytes 1000 --parallel-min-bytes 0 'bad/t-*.csv' 2>&1)
echo "$a" 2>/dev/null | grep -q 'bad/t-5.csv' && echo "$a" 2>/dev/null | grep -q '7001'
held "the ragged record's file is named and its line numbered in it" $?

# Forty files of five records, each smaller than a range; a first file that is the header alone.
mkdir small
i=10
while [ "$i" -lt 50 ]; do
    awk -v i="$i" 'BEGIN { printf "k,v\n"; for (r = 1; r <= 5; r++) printf "%d,%d\n", i * 10 + r, (i * r) % 7 }' > "small/s-$i.csv"
    i=$((i + 1))
done
printf 'k,v\n' > small/s-00.csv
same "forty small files after one that is the header alone (rows)" 'small/s-*.csv' --select k,v --format csv
same "forty small files after one that is the header alone (groups)" 'small/s-*.csv' --group v --agg count,sum:k:int --format csv
"$table" --agg count --threads 4 --chunk-bytes 64 --parallel-min-bytes 0 'small/s-*.csv' | grep -q '"rows":\[\["200"\]\]'
held "every record of the small files is counted once" $?

# --explain: the threads are used when the files hold --parallel-min-bytes after their headers, though the first holds less.
first=$(($(wc -c < t-1.csv) - 25))
a=$("$table" --explain --agg count --threads 4 --parallel-min-bytes $((first + 1000)) 't-*.csv')
echo "$a" 2>/dev/null | grep -q '"threads":{"requested":4,"effective":4,"reason":null}'
held "--explain: all the files count toward --parallel-min-bytes" $?
total=$(cat t-*.csv | wc -c)
a=$("$table" --explain --agg count --threads 4 --parallel-min-bytes $((total * 2)) 't-*.csv')
echo "$a" 2>/dev/null | grep -q '"effective":1,"reason":"the file after the header is under --parallel-min-bytes"'
held "--explain: files that hold less than --parallel-min-bytes are read on one thread" $?
a=$("$table" --explain --threads 4 --parallel-min-bytes $((first + 1000)) --query "select id from 't-1.csv' union all select id from 't-5.csv'")
echo "$a" 2>/dev/null | grep -q '"threads":{"requested":4,"effective":4,"reason":null}'
held "--explain: a union all's files count toward --parallel-min-bytes" $?

echo "$checks checks"
exit $failed
