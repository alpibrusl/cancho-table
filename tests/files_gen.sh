#!/bin/sh
# `read_files` is `read_file` made mechanically (scripts/files.cho, docs/readers.md section 14): the committed region is what the file loop makes, an edit of either
# loop alone is noticed, the region has the refill of several files and the partitioned read of them as one stream, and a copy without the region is given it back,
# byte for byte.
#
#     sh tests/files_gen.sh build/files tools/table/table.cho
files=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
src=$(cd "$(dirname "$2")" && pwd)/$(basename "$2")
d="$(mktemp -d)"
trap 'rm -rf "$d"' EXIT
failed=0
held() { # <what> <0 if it holds>
    if [ "$2" = 0 ]; then echo "ok    $1"; else echo "FAILS $1"; failed=1; fi
}

"$files" --check "$src" > /dev/null
held "the committed region is what read_file makes" $?
begin=$(grep -n '^// BEGIN read_files:' "$src" | cut -d: -f1)
end=$(grep -n '^// END read_files$' "$src" | cut -d: -f1)
[ -n "$begin" ] && [ -n "$end" ]
held "the region is marked" $?
sed -n "${begin},${end}p" "$src" > "$d/region"
! grep -q 'par\.run(' "$d/region" && grep -q 'par\.run_stream(' "$d/region" && grep -q 'many\.reached(' "$d/region" && grep -q 'many\.fill(' "$d/region" && grep -q '^fn read_files\[' "$d/region"
held "the region refills from the files and reads them on threads as one stream" $?
head -n "$((begin - 1))" "$src" | grep -q 'many\.fill('
[ $? != 0 ]
held "read_file and the loops before the region do not refill from the files" $?
# an edit of the copy alone (a bound the loops have: > for >=)
old='a[engine.k_records()] >= most {'
awk -v b="$begin" -v o="$old" '{ if (NR > b && !done && index($0, o) > 0) { sub(/>= most/, "> most"); done = 1 } print }' "$src" > "$d/copy.cho"
! cmp -s "$d/copy.cho" "$src" && ! "$files" --check "$d/copy.cho" > /dev/null
held "an edit of the region alone is noticed" $?
# the same edit of read_file alone (its first occurrence)
awk -v o="$old" '{ if (!done && index($0, o) > 0) { sub(/>= most/, "> most"); done = 1 } print }' "$src" > "$d/copy.cho"
! cmp -s "$d/copy.cho" "$src" && ! "$files" --check "$d/copy.cho" > /dev/null
held "an edit of read_file alone is noticed" $?
# a copy without the region is given it back after read_stream_opt, the same bytes
awk -v b="$begin" -v e="$end" 'NR < b - 1 || NR > e' "$src" > "$d/copy.cho"
! grep -q 'BEGIN read_files' "$d/copy.cho" && "$files" "$d/copy.cho" > /dev/null && cmp -s "$d/copy.cho" "$src"
held "a copy without the region is given it back, byte for byte" $?
# a text the edits look for, gone from read_file: nothing is written
sed 's/^                r = lines.fill_file(r, file);$/                r = lines.fill_file(r, file); \/\/ moved/' "$src" > "$d/copy.cho"
cp "$d/copy.cho" "$d/before.cho"
! "$files" "$d/copy.cho" > /dev/null 2>&1 && cmp -s "$d/copy.cho" "$d/before.cho"
held "an edit that does not apply writes nothing" $?
# a text the edits look for, twice in read_file: nothing is written
awk '{ print } /^    var r = lines.start\(heap, cap\);$/ && !done { print; done = 1 }' "$src" > "$d/copy.cho"
cp "$d/copy.cho" "$d/before.cho"
! cmp -s "$d/copy.cho" "$src" && ! "$files" "$d/copy.cho" > /dev/null 2>&1 && cmp -s "$d/copy.cho" "$d/before.cho"
held "an edit whose text is in read_file twice writes nothing" $?
# the partitioned read no longer where read_file had it: nothing is written
awk '!done && index($0, "// The rest of the file, by several threads, when that is asked for and") > 0 { sub(/several threads/, "many threads"); done = 1 } { print }' "$src" > "$d/copy.cho"
cp "$d/copy.cho" "$d/before.cho"
! cmp -s "$d/copy.cho" "$src" && ! "$files" "$d/copy.cho" > /dev/null 2>&1 && cmp -s "$d/copy.cho" "$d/before.cho"
held "a partitioned read that is not where it was writes nothing" $?
exit $failed
