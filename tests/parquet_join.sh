#!/bin/sh
# A Parquet file of a join is read as the csv text pq2csv writes of it (docs/joins.md section 25): every plan answers over the
# Parquet files what it answers over that text, with either file or both Parquet, in every output format; and what a Parquet
# file of a join can meet is refused by the rule the reader of one Parquet file gives, naming that file.
#
#     sh tests/parquet_join.sh build/table <csv2pq of cancho-parquet> <pq2csv of cancho-parquet>
set -u
# (the plans run inside a directory of their own, so the programs are made absolute first)
abs() { (cd "$(dirname "$1")" && echo "$(pwd)/$(basename "$1")"); }
table="$(abs "$1")"
csv2pq="$(abs "$2")"
pq2csv="$(abs "$3")"
[ -x "$table" ] && [ -x "$csv2pq" ] && [ -x "$pq2csv" ] || { echo "FAILS $1, $2 and $3 must be programs"; exit 1; }
d="$(mktemp -d)"
trap 'rm -rf "$d"' EXIT
cd "$d" || exit 1
failed=0

held() { # <what> <0 if it holds>
    if [ "$2" = 0 ]; then echo "ok    $1"; else echo "FAILS $1"; failed=1; fi
}

# 12,000 orders over 700 customers (a customer of every 23rd order is not in the customer file, and every 17th order has no
# note: a null), and 650 customers, one of them with a cell that holds a comma, a quote and a line break
awk 'BEGIN {
    srand(20261217);
    print "id,cust,amt,qty,note";
    for (r = 1; r <= 12000; r++) {
        c = (r % 23 == 0) ? 690 + r % 10 : int(rand() * 650);
        note = (r % 17 == 0) ? "" : "n" (r % 9);
        printf "%d,c%d,%.2f,%d,%s\n", r, c, (int(rand() * 99999) - 20000) / 100, int(rand() * 40), note
    }
}' > orders.csv
awk 'BEGIN {
    print "cust,region,tier";
    for (i = 0; i < 650; i++) {
        if (i == 7) { printf "c%d,\"north, \"\"far\"\"\nside\",gold\n", i } else if (i == 8) { printf "c%d,\"east, coast\",std\n", i } else { printf "c%d,r%d,%s\n", i, i % 6, (i % 4 == 0) ? "gold" : "std" }
    }
}' > cust.csv
"$csv2pq" --types 'id=int64!,cust=text!,amt=decimal(9,2)!,qty=int32!,note=text' orders.csv > orders.parquet
"$csv2pq" --types 'cust=text!,region=text!,tier=text!' --codec zstd cust.csv > cust.parquet
"$pq2csv" orders.parquet > orders.text.csv
"$pq2csv" cust.parquet > cust.text.csv

# a join over the Parquet files (probe and build each Parquet, P, or csv, C) is the join over their pq2csv text
same() { # <sides PP|PC|CP> <format> <flags...>
    sides=$1; fmt=$2; shift 2
    case $sides in
        PP) a=$("$table" "$@" --absent empty --format "$fmt" --input-format parquet orders.parquet --join cust.parquet 2>&1) ;;
        PC) a=$("$table" "$@" --absent empty --format "$fmt" --input-format parquet orders.parquet --join cust.text.csv --join-input-format csv 2>&1) ;;
        CP) a=$("$table" "$@" --absent empty --format "$fmt" orders.text.csv --join cust.parquet --join-input-format parquet 2>&1) ;;
    esac
    b=$("$table" "$@" --format "$fmt" orders.text.csv --join cust.text.csv 2>&1)
    [ -n "$a" ] && [ "$a" = "$b" ]
    held "$sides $fmt $*" $?
}
for sides in PP PC CP; do
    for fmt in json csv jsonl; do
        same $sides $fmt --on cust
        same $sides $fmt --on cust --join-type left --select id,cust,region,note --order-by -id:int --limit 50
        same $sides $fmt --on cust --join-type semi --where 'note = n3'
        same $sides $fmt --on cust --join-type anti --select id,cust
        same $sides $fmt --on cust --group region,tier --agg 'count,sum:amt:dec(2),max:qty:int'
        same $sides $fmt --on cust --join-where 'tier = gold' --group region --agg count
        same $sides $fmt --on cust --join-prefix b_ --select id,b_region,b_tier --where 'qty:int >= 30' --order-by amt:dec\(2\),id:int
        same $sides $fmt --on cust --select id,qty --where 'qty >= 5'
    done
    same $sides json --on cust --join-type left --where 'region = ' --select id,cust
done
# a --delimiter of the answer: a Parquet side is read in it, so a cell that holds a comma is a cell
a=$("$table" --on cust --absent empty --delimiter ';' --group region --agg count --input-format parquet orders.parquet --join cust.parquet)
b=$("$table" --on cust --group region --agg count orders.text.csv --join cust.text.csv)
[ "$a" = "$b" ]
held "--delimiter ; reads a Parquet side in it" $?
# standard input as the probe, a Parquet build
a=$("$table" --on cust --format csv --join cust.parquet --join-input-format parquet < orders.text.csv)
b=$("$table" --on cust --format csv orders.text.csv --join cust.text.csv)
[ "$a" = "$b" ]
held "standard input joined with a Parquet --join file" $?

# a JSON-lines side with a Parquet side, either way round
awk 'BEGIN {
    for (i = 0; i < 650; i++) {
        if (i == 7) { printf "{\"cust\":\"c%d\",\"region\":\"north, \\\"far\\\"\\nside\",\"tier\":\"gold\"}\n", i } else if (i == 8) { printf "{\"cust\":\"c%d\",\"region\":\"east, coast\",\"tier\":\"std\"}\n", i } else { printf "{\"cust\":\"c%d\",\"region\":\"r%d\",\"tier\":\"%s\"}\n", i, i % 6, (i % 4 == 0) ? "gold" : "std" }
    }
}' > cust.jsonl
awk -F, 'NR > 1 { printf "{\"id\":\"%s\",\"cust\":\"%s\"}\n", $1, $2 }' orders.text.csv > orders.jsonl
a=$("$table" --on cust --absent empty --format csv --input-format parquet orders.parquet --join cust.jsonl --join-input-format jsonl --join-fields cust,region,tier)
b=$("$table" --on cust --format csv orders.text.csv --join cust.text.csv)
[ -n "$a" ] && [ "$a" = "$b" ]
held "a Parquet FILE joined with a JSON-lines --join file" $?
a=$("$table" --on cust --format csv --input-format jsonl --fields id,cust orders.jsonl --join cust.parquet --join-input-format parquet)
b=$("$table" --on cust --format csv --select id,cust,region,tier orders.text.csv --join cust.text.csv)
[ -n "$a" ] && [ "$a" = "$b" ]
held "a JSON-lines FILE joined with a Parquet --join file" $?

# a file of one column whose cell is an empty string: its line is "", not a blank line, so it is a row (an empty key, which an
# empty key matches)
printf 'k,v\n,empty\nc1,one\n' > keys.csv
printf 'k\nc1\n""\nc2\n' > keyset.csv
"$csv2pq" --types 'k=text!' keyset.csv > keyset.parquet
a=$("$table" --on k --join-type semi --format csv keys.csv --join keyset.parquet --join-input-format parquet)
[ "$a" = "$(printf 'k,v\n,empty\nc1,one')" ]
held "an empty string of a one-column Parquet file is a row" $?

# a refusal: its rule, and a detail member that holds a text
refused() { # <what> <rule, or empty for an answer> <text it holds> <flags...>
    what=$1; rule=$2; text=$3; shift 3
    out=$("$table" "$@" 2>&1)
    { [ -z "$rule" ] || echo "$out" | grep -q "\"rule\":\"$rule\""; } && echo "$out" | grep -qF -- "$text"
    held "$what" $?
}
refused "a null of the probe" parse.parquet-null '"detail":{"path":"orders.parquet","row":17,"column":"note"}' --on cust --input-format parquet orders.parquet --join cust.parquet
awk 'NR == 5 { print "c3,,gold"; next } { print }' cust.csv > custn.csv
"$csv2pq" --types 'cust=text!,region=text,tier=text!' custn.csv > custn.parquet
refused "a null of the build" parse.parquet-null '"detail":{"path":"custn.parquet","row":4,"column":"region"}' --on cust orders.text.csv --join custn.parquet --join-input-format parquet
refused "a null's repair is --absent empty" parse.parquet-null '"--absent","empty"' --on cust orders.text.csv --join custn.parquet --join-input-format parquet
head -c 400 cust.parquet > cut.parquet
refused "a file cut short" parse.parquet-damaged '"path":"cut.parquet"' --on cust orders.text.csv --join cut.parquet --join-input-format parquet
cp orders.parquet bad.parquet
printf '\377\377\377\377\377\377\377\377' | dd of=bad.parquet bs=1 seek=200 conv=notrunc 2>/dev/null
refused "a page that is damaged" parse.parquet-damaged '"path":"bad.parquet"' --on cust --input-format parquet bad.parquet --join cust.parquet
refused "a pattern is not joined" args.conflict 'names a pattern' --on cust --input-format parquet 'orders*.parquet' --join cust.parquet
refused "--join-sorted is not with Parquet" args.conflict '--join-sorted does not read a Parquet file' --on cust --join-sorted --input-format parquet orders.parquet --join cust.parquet
refused "--skip-lines is not with Parquet" args.conflict 'a Parquet file has none' --on cust --skip-lines 1 orders.text.csv --join cust.parquet --join-input-format parquet
refused "--join-delimiter is not with Parquet" args.conflict 'JSON-lines or Parquet file has none' --on cust --join-delimiter ';' orders.text.csv --join cust.parquet --join-input-format parquet
refused "a Parquet probe is not standard input" args.conflict 'cannot be standard input' --on cust --input-format parquet --join cust.parquet

# --explain names the Parquet side and the rules it can meet, and reads no row
refused "--explain: a Parquet probe" '' '"format":"parquet","delimiter":null' --explain --on cust --input-format parquet orders.parquet --join cust.parquet
refused "--explain: a Parquet build" '' '"build_reader":{"format":"parquet"' --explain --on cust orders.text.csv --join cust.parquet --join-input-format parquet
refused "--explain: its refusals" '' '"parse.parquet-null"' --explain --on cust orders.text.csv --join cust.parquet --join-input-format parquet
refused "--explain: no exchange" '' 'a file of the join is Parquet' --explain --on cust --input-format parquet orders.parquet --join cust.parquet

[ "$failed" = 0 ] || { echo "FAILS: a join over Parquet is not the join over its text"; exit 1; }
echo "a join over Parquet is the join over its text"
