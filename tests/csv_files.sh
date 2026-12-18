#!/bin/sh
# Several CSV files as one table (docs/readers.md section 14): an operand or a query's `from` whose last part holds a `*` is the files it matches, read one after another
# in the order of their names, and answers what one file of the first one's header and all their records answers, byte for byte, in csv and json, whatever their line
# endings and last lines; a refusal names the file and the line in it; a file whose header is not the first one's is refused before a row is read; and what reads one
# file at a time is refused with a pattern. With duckdb at hand, its own read of the pattern is compared.
#
#     sh tests/csv_files.sh build/table
table=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
d="$(mktemp -d)"
trap 'chmod -R u+rwx "$d" 2>/dev/null; rm -rf "$d"' EXIT
cd "$d" || exit 2
failed=0
held() { # <what> <0 if it holds>
    if [ "$2" = 0 ]; then echo "ok    $1"; else echo "FAILS $1"; failed=1; fi
}

# Five files of 12,500 to 26,500 records (74,500): a quoted field across two lines in every 11th record, a comma in a quoted field in every 13th, an empty cell in every
# 7th note. f-2 ends its lines with CR LF, f-4 is the header alone, and the last record of f-3 and of f-5 ends in a quoted field across
# lines with no line feed after it (a record that is still open when its file has no more bytes, until the line feed it is given). one/all.csv is the header and every file's records, a line feed after each file's last.
mkdir one sub.csv
for f in 1 2 3 4 5; do
    awk -v f="$f" 'BEGIN {
        n = (f == 4) ? 0 : 9000 + f * 3500;
        printf "id,city,qty,note\n";
        for (r = 1; r <= n; r++) {
            note = (r % 11 == 0) ? "\"two\nlines\"" : (r % 13 == 0) ? "\"a, b\"" : (r % 7 == 0) ? "" : "n" r % 17;
            if ((f == 3 || f == 5) && r == n) note = "\"last\nline\"";
            qty = (r * 31 + f) % 997 - 300;
            eol = (f == 2) ? "\r\n" : "\n";
            if ((f == 3 || f == 5) && r == n) eol = "";
            printf "%d,c%d,%s,%s%s", f * 100000 + r, (r + f) % 6, qty, note, eol
        }
    }' > "f-$f.csv"
done
printf 'id,city,qty,note\n' > one/all.csv
for f in 1 2 3 4 5; do
    tail -n +2 "f-$f.csv" >> one/all.csv
    if [ -n "$(tail -c 1 "f-$f.csv")" ] && [ "$f" != 4 ]; then printf '\n' >> one/all.csv; fi
done
printf 'id,city,qty,note\n9,c0,1,hidden\n' > .f-0.csv
printf 'not,a,match\n' > f-6.txt

same() { # <what> <flags...>: the pattern and the one file answer the same bytes, an answer of at least one row
    what=$1; shift
    for fmt in csv json; do
        a=$("$table" "$@" --format "$fmt" 'f-*.csv' 2>&1; echo "status $?")
        b=$(cd one && "$table" "$@" --format "$fmt" all.csv 2>&1; echo "status $?")
        [ "$a" = "$b" ] && echo "$a" | grep -q '^status 0$' && { [ "$(echo "$a" | wc -l)" -gt 2 ] || echo "$a" | grep -q '"rows":\[\['; }
        held "$what ($fmt)" $?
    done
}

same "every record" --select id,city,qty,note
same "a condition" --select id,note --where "qty:int < 0 and note contains 'two'"
same "groups" --group city --agg count,sum:qty:int,min:qty:int,max:qty:int
same "a sort" --select id,qty --order-by qty:int --limit 40
same "a page across the first file's end" --select id,note --from 12490 --limit 25
same "a page across the end of the third file, the fourth (no record) and into the fifth" --select id,note --from 47990 --limit 25
same "--threads 4 reads the files on one thread, the same rows" --select id --where "city = c3" --threads 4
same "distinct" --group city --agg distinct:note
a=$("$table" 'f-*.csv'; echo "status $?")
b=$(cd one && "$table" all.csv; echo "status $?")
[ "$a" = "$b" ] && echo "$a" | grep -q '"row_count":74500'
held "the shape counts every file's records" $?
a=$("$table" --format csv --query "select city, count(*) as n, sum(qty::int) as s from 'f-*.csv' where note != '' group by city order by s desc")
b=$(cd one && "$table" --format csv --query "select city, count(*) as n, sum(qty::int) as s from 'all.csv' where note != '' group by city order by s desc")
[ "$a" = "$b" ] && [ "$(echo "$a" | wc -l)" -eq 7 ]
held "a query's from names a pattern" $?
a=$("$table" --agg count 'f-1*.csv')
b=$("$table" --agg count f-1.csv)
[ "$a" = "$b" ]
held "a pattern of one file is that file" $?
"$table" --agg count 'f-*.csv' | grep -q '"rows":\[\["74500"\]\]'
held "a name that begins with . is not matched, nor a directory, nor another suffix" $?
mkdir bom
printf '\357\273\277k,v\na,1\n' > bom/a.csv
printf '\357\273\277k,v\nb,2\n' > bom/b.csv
(cd bom && "$table" --select k,v --format csv '*.csv') | tr '\n' ' ' | grep -q '^k,v a,1 b,2 $'
held "a byte order mark that every file has is the header's" $?
[ "$("$table" --agg count - < f-1.csv)" = "$("$table" --agg count f-1.csv)" ]
held "standard input is one input, as before" $?

refused() { # <what> <dir> <rule> <detail> <flags...>: the pattern *.csv of the directory is refused with the rule, its detail as given
    what=$1; dir=$2; rule=$3; detail=$4; shift 4
    got=$(cd "$dir" && "$table" "$@" '*.csv')
    echo "$got" | grep -q "\"rule\":\"$rule\"" && echo "$got" | grep -qF "$detail"
    held "$what" $?
}

mkdir r1 r2 r3 r4 r5 r6 r7 r8
printf 'k,v\na,1\nb,2\n' > r1/a.csv; printf 'k,v\nc,3\nd,4,5\n' > r1/b.csv
refused "a ragged record names its file, its record and its line there" r1 parse.csv-ragged-row '"detail":{"path":"b.csv","ragged_rows":1,"first_row":2,"first_line":3,' --agg count
printf 'k,v\na,1\n' > r2/a.csv; printf 'k,v\nb,2\nc,"x"y\n' > r2/b.csv; printf 'k,v\nz,9\n' > r2/c.csv
refused "a bad quote names its file and line" r2 parse.csv-bad-quote '"detail":{"path":"b.csv","line":3}' --agg count
printf 'k,v\na,1\nb,2\n' > r3/a.csv; printf 'k,v\nb,2\nc,x\n' > r3/b.csv
refused "a cell that is not its type names its file, record and line" r3 value.not-integer '"path":"b.csv","context":"sum","column":"v","row":2,"line":3,"value":"x"' --agg sum:v:int
printf 'k,v\na,1\n' > r4/a.csv; printf 'k,w\nb,2\n' > r4/b.csv; printf 'k,v\nb,2\n' > r4/c.csv
refused "a header that differs is refused before a row is read, naming its file" r4 parse.csv-columns-differ '"detail":{"path":"b.csv","line":1}' --select k
got=$(cd r4 && "$table" --select k --format csv '*.csv' 2> /dev/null)
[ -z "$got" ]
held "no row of the first file is written before the refusal" $?
got=$(cd r4 && "$table" --format csv --query "select k from '*.csv'" 2> "$d/said")
[ -z "$got" ] && grep -q 'parse.csv-columns-differ' "$d/said"
held "nor before a query's refusal" $?
printf 'k,v\na,1\n' > r5/a.csv; printf 'k,v\r\nb,2\r\n' > r5/b.csv
refused "a header with another line ending differs" r5 parse.csv-columns-differ '"path":"b.csv"' --agg count
printf 'k,v\na,"open\n' > r6/a.csv; printf 'k,v\nclose"\n' > r6/b.csv
refused "a quoted field open at a file's end is not carried into the next (whose first line would close it)" r6 parse.csv-unterminated-quote '"detail":{"path":"a.csv","line":2}' --agg count
printf 'k,v' > r7/a.csv; printf 'k,v\nb,2\n' > r7/b.csv
refused "a first file with no line feed after its header: the second cannot begin with it" r7 parse.csv-columns-differ '"path":"b.csv"' --agg count
printf 'k,"v\nw"\na,1\n' > r8/a.csv; printf 'k,"v\nw"\nb,2\n' > r8/b.csv
refused "a header across lines is not one a pattern reads" r8 parse.csv-columns-differ '"path":"b.csv"' --agg count
"$table" --agg count 'q-*.csv' | grep -q '"rule":"io.not-found".*"path":"q-\*.csv"'
held "a pattern that matches nothing is not found" $?
mkdir r9
printf 'k,v\na,1\n' > r9/a.csv; printf 'k,v\nb,2\n' > r9/b.csv
chmod 000 r9/b.csv
if [ "$(id -u)" != 0 ]; then
    (cd r9 && "$table" --agg count '*.csv') | grep -q '"rule":"io.permission-denied".*"path":"b.csv"'
    held "a file that cannot be opened is named" $?
fi
chmod 644 r9/b.csv
for f in "--input-format jsonl --fields k,v --select k|--input-format" "--skip-lines 1 --select k|--skip-lines" "--na NA --select k|--na" "--compute d=v:int*2|--compute" "--join b.csv --on k=k --select k|--join"; do
    flags=${f%|*}; flag=${f#*|}
    # shellcheck disable=SC2086
    got=$(cd r9 && "$table" $flags '*.csv')
    echo "$got" | grep -q '"rule":"args.conflict"' && echo "$got" | grep -qF "\"flags\":\"$flag\""
    held "a pattern is refused with $flag" $?
done
got=$(cd r9 && "$table" --query "select *, v::int * 2 as d from '*.csv'")
echo "$got" | grep -q '"rule":"args.conflict"' && echo "$got" | grep -qF '"flags":"--query"'
held "a pattern is refused with a query's expression, naming --query" $?
got=$(cd r9 && "$table" --input-format parquet --agg count 'x*.csv' a.csv)
echo "$got" | grep -q '"rule":"args.too-many-operands"'
held "a pattern is one operand" $?
got=$("$table" --max-rows 20000 --select id --format csv 'f-*.csv' 2>&1 > /dev/null)
echo "$got" | grep -q 'limit.too-many-rows' && echo "$got" | grep -qF '"path":"f-*.csv"'
held "--max-rows counts every file's records, and names the pattern" $?

if python3 -c "import duckdb" 2>/dev/null; then
    # (duckdb's strict mode refuses f-2, a header ended by LF and records by CR LF; with it off it reads the records table reads)
    a=$("$table" --format csv --query "select city, count(*) as n, sum(qty::int) as s from 'f-*.csv' group by city order by city" | tail -n +2)
    b=$(python3 -c "
import duckdb, sys
for row in duckdb.sql(sys.argv[1]).fetchall():
    print(','.join(str(x) for x in row))
" "select city, count(*), sum(nullif(qty, '')::bigint) from read_csv('f-*.csv', all_varchar=true, header=true, delim=',', quote='\"', escape='\"', strict_mode=false) group by city order by city")
    [ "$a" = "$b" ] && [ -n "$a" ]
    held "duckdb reads the pattern as the same groups" $?
else
    echo "skip  duckdb is not at hand"
fi

exit $failed
