#!/bin/sh
# A pattern of Parquet files is read as the one file of the same rows (docs/parquet.md section 1): every plan answers over
# `part-*.parquet` what it answers over `whole.parquet`, written by csv2pq from the same CSV, on one core and on threads; and
# what only a pattern can meet is refused by its rule, naming the file it is in.
#
#     sh tests/parquet_files.sh build/table <csv2pq of cancho-parquet>
set -u
# (the plans run inside a directory of their own, so both are made absolute first)
abs() { (cd "$(dirname "$1")" && echo "$(pwd)/$(basename "$1")"); }
table="$(abs "$1")"
csv2pq="$(abs "$2")"
[ -x "$table" ] && [ -x "$csv2pq" ] || { echo "FAILS $1 and $2 must be programs"; exit 1; }
d="$(mktemp -d)"
trap 'rm -rf "$d"' EXIT
failed=0

held() { # <what> <0 if it holds>
    if [ "$2" = 0 ]; then echo "ok    $1"; else echo "FAILS $1"; failed=1; fi
}

# 24,000 rows: a text key of a few values in the first rows and 400 after, integers, a small integer, a double, a decimal, a key
# of 600 values, and a text column with no null
awk 'BEGIN {
    srand(20261217);
    print "id,c,v,w,f,p,g,t";
    for (r = 0; r < 24000; r++) {
        k = (r < 5000) ? int(rand() * 5) : int(rand() * 400);
        printf "%d,k%d,%d,%d,%s,%.2f,g%d,t%d\n", r, k, int(rand() * 2000000000) - 1000000000, int(rand() * 180) - 90, int(rand() * 160 - 80) / 8, (int(rand() * 19998) - 9999) / 100, int(r / 40), r % 13
    }
}' > "$d/all.csv"
types="id=int64!,c=text!,v=int64!,w=int32!,f=double!,p=decimal(9,2)!,g=text!,t=text!"
"$csv2pq" --types "$types" "$d/all.csv" > "$d/whole.parquet"
# five parts, one of a single row, each with another codec
head -1 "$d/all.csv" > "$d/head.csv"
part() { # <name> <first row> <last row> <codec>
    { cat "$d/head.csv"; sed -n "$(($2 + 2)),$(($3 + 2))p" "$d/all.csv"; } > "$d/$1.csv"
    "$csv2pq" --types "$types" --codec "$4" "$d/$1.csv" > "$d/$1.parquet"
}
part part-0 0 6999 snappy
part part-1 7000 7000 zstd
part part-2 7001 14999 gzip
part part-3 15000 19999 none
part part-4 20000 23999 snappy

# <plan...>: the same bytes and status over the parts as over the whole file
same() {
    for threads in 1 4; do
        (cd "$d" && "$table" --input-format parquet --threads "$threads" --parallel-min-bytes 0 "$@" 'part-*.parquet' > got 2>&1; echo "status $?" >> got)
        (cd "$d" && "$table" --input-format parquet --threads "$threads" --parallel-min-bytes 0 "$@" whole.parquet > want 2>&1; echo "status $?" >> want)
        # (a bound of the whole read names the operand: the pattern, or the file)
        sed 's/part-\*\.parquet/whole.parquet/g' "$d/got" > "$d/got2"
        cmp -s "$d/got2" "$d/want"
        held "the parts answer the whole on $threads thread(s): $*" $?
    done
}
for format in csv jsonl json; do
    same --format "$format"
    same --group c --agg count --format "$format"
    same --group c --agg count,sum:v,min:v,max:v,mean:w@1,sum:p,max:p --format "$format"
    same --group w --agg count,sum:v,max:p --format "$format"
    same --group c,w --agg count --format "$format"
    same --group w --agg sum:f,mean:f@3 --format "$format"
    same --group g --agg count,sum:f --max-groups 1000 --format "$format"
    same --group c --agg count,distinct:w --format "$format"
    same --group c --agg count,sum:v --where "v > 0 and w != 3" --format "$format"
    same --group t --agg count --where "c = k3" --format "$format"
    same --agg count,sum:v,min:p --format "$format"
    same --select id,c,v --limit 5 --from 6998 --format "$format"
    same --order-by -v --top 3 --select id,v --format "$format"
    same --rows --limit 3 --from 7000 --format "$format"
    same --report types --format "$format"
done
same --group g --agg count --max-groups 100
same --agg count --max-rows 20000 --format csv
same --group c --agg count --max-rows 7001
same --select c --where "w:int > 89" --limit 4

# files of more than one row group (a group is 16 MB of csv2pq's CSV): each is read on threads, and the groups of a file after
# the first are added to those before it (`absorb`)
mkdir "$d/big"
awk 'BEGIN {
    srand(7);
    pad = sprintf("%300s", ""); gsub(/ /, "x", pad);
    print "c,v,w,g,pad";
    for (r = 0; r < 180000; r++) printf "k%d,%d,%d,g%d,%s\n", int(rand() * 300), int(rand() * 2000000) - 1000000, r % 50, int(r / 20), pad
}' > "$d/big.csv"
types="c=text!,v=int64!,w=int32!,g=text!,pad=text!"
"$csv2pq" --types "$types" --threads 4 "$d/big.csv" > "$d/big/whole.parquet"
for k in 0 1 2; do
    { head -1 "$d/big.csv"; sed -n "$((k * 60000 + 2)),$((k * 60000 + 60001))p" "$d/big.csv"; } > "$d/big$k.csv"
    "$csv2pq" --types "$types" "$d/big$k.csv" > "$d/big/part-$k.parquet"
done
for plan in "--group c --agg count,sum:v" "--group w --agg count,sum:v,min:v" "--group c,w --agg count" "--agg count,sum:v" "--group g --agg count --max-groups 5000" "--agg count --max-rows 150000"; do
    for threads in 1 4 16; do
        (cd "$d/big" && "$table" --input-format parquet --threads "$threads" --parallel-min-bytes 0 $plan --format csv 'part-*.parquet' > ../got 2>&1; echo "status $?" >> ../got)
        (cd "$d/big" && "$table" --input-format parquet --threads 1 $plan --format csv whole.parquet > ../want 2>&1; echo "status $?" >> ../want)
        sed 's/part-[0-9*]\.parquet/whole.parquet/g' "$d/got" > "$d/got2"
        cmp -s "$d/got2" "$d/want"
        held "files of two row groups each on $threads thread(s) answer the whole: $plan" $?
    done
done

# a refusal in a file after the first names that file, and its row in it
"$table" --input-format parquet --group c --agg count,sum:v --where "v:int < (w)" --format jsonl "$d/part-*.parquet" > /dev/null 2>&1
held "a typed comparison of two columns reads every file" $([ $? -eq 0 ]; echo $?)
mkdir "$d/odd"
cp "$d/part-0.parquet" "$d/odd/a0.parquet"
{ echo "id,c,v,f,p,g,t"; cut -d, -f1-3,5- "$d/part-1.csv" | sed 1d; } > "$d/fewer.csv"
"$csv2pq" --types "id=int64!,c=text!,v=int64!,f=double!,p=decimal(9,2)!,g=text!,t=text!" "$d/fewer.csv" > "$d/odd/a1.parquet"
(cd "$d" && "$table" --input-format parquet --group c --agg count 'odd/a*.parquet') > "$d/said"
grep -q '"rule":"parse.parquet-unsupported"' "$d/said" && grep -q '"detail":{"path":"odd/a1.parquet","column":"w","reason":"columns-differ"}' "$d/said"
held "a file with a column fewer is refused, naming it and the column" $?
mkdir "$d/typed"
cp "$d/part-0.parquet" "$d/typed/a0.parquet"
"$csv2pq" --types "id=int64!,c=text!,v=int64!,w=text!,f=double!,p=decimal(9,2)!,g=text!,t=text!" "$d/part-1.csv" > "$d/typed/a1.parquet"
(cd "$d" && "$table" --input-format parquet --agg count 'typed/a*.parquet') > "$d/said"
grep -q '"detail":{"path":"typed/a1.parquet","column":"w","reason":"columns-differ"}' "$d/said"
held "a file whose column has another type is refused, naming it and the column" $?
(cd "$d" && "$table" --input-format parquet --agg count 'nothing-*.parquet') > "$d/said"
[ $? -ne 0 ] && grep -q '"rule":"io.not-found"' "$d/said" && grep -q '"path":"nothing-\*.parquet"' "$d/said"
held "a pattern that matches no file is io.not-found" $?
mkdir "$d/nulls"
cp "$d/part-0.parquet" "$d/nulls/b0.parquet"
{ cat "$d/head.csv"; sed -n '2,10p' "$d/part-1.csv"; echo "9,k1,5,,1.5,2.00,g1,t1"; } > "$d/withnull.csv"
"$csv2pq" --types "id=int64!,c=text!,v=int64!,w=int32,f=double!,p=decimal(9,2)!,g=text!,t=text!" "$d/withnull.csv" > "$d/nulls/b1.parquet"
(cd "$d" && "$table" --input-format parquet --group c --agg sum:w 'nulls/b*.parquet') > "$d/said"
grep -q '"rule":"parse.parquet-null"' "$d/said" && grep -q '"detail":{"path":"nulls/b1.parquet","row":2,"column":"w"}' "$d/said"
held "a null in a file after the first is refused at its row in that file" $?
(cd "$d" && "$table" --input-format parquet --max-rows 9000 --agg count --format csv 'part-*.parquet') > /dev/null 2> "$d/said"
grep -q 'limit.too-many-rows' "$d/said" && grep -q '"path":"part-\*.parquet"' "$d/said"
held "--max-rows counts the rows of every file, and names the pattern" $?
(cd "$d" && "$table" --input-format parquet --agg count .hidden-*.parquet part-0.parquet) > "$d/said"
grep -q '"rule":"args.too-many-operands"' "$d/said"
held "a pattern is one operand" $?
(cd "$d" && "$table" --agg count 'part-*.csv') > "$d/said"
(cd "$d" && "$table" --agg count all.csv) > "$d/want"
cmp -s "$d/said" "$d/want" && grep -q '"rows":\[\["[1-9]' "$d/said"
held "a pattern of CSV files is read by the CSV reader, as one file (docs/readers.md section 14)" $?
(cd "$d" && "$table" --query "select c, count(*) from 'part-*.parquet' group by c order by count(*) desc limit 2" --input-format parquet --format csv) > "$d/got"
(cd "$d" && "$table" --query "select c, count(*) from 'whole.parquet' group by c order by count(*) desc limit 2" --input-format parquet --format csv) > "$d/want"
cmp -s "$d/got" "$d/want"
held "a query's from is a pattern too" $?
exit $failed
