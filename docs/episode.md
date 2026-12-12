# Episode files: cancho-robot's arm, read as a table

> **Status: built.** `--input-format episode` reads one episode file. Checked against an independent Python reader
> (`tests/conformance/episode_ref.py`) on 60 generated episodes in CI, and on all 102 real episodes of the left arm
> (57,390 lines, 8.8 MB, `EPISODE.ELF` and `REACH.ELF`, 2026-12-08 to 12-09) on the Mac with
> `EPISODE_DIR=<dir> python3 -m unittest test_episode`. The real files are in no repository, so CI does not run them.

## 1. Why

cancho-os runs the arm a 50 ms cycle at a time and keeps each episode as a file (cancho-os `docs/episode.md`). Every
consumer parsed it its own way: `train/fit.cho`, the judges in cancho-os, cancho-robot and cancho-rl, and the
hand-made table of rounds. `table` now reads it directly, so a question across cycles is a flag, not a script:

```console
$ table --input-format episode --group status,rule --agg count R31.EP
{"ok":true,...,"data":{"columns":["status","rule","count"],"rows":[["ok","","404"],["refused","limit.workspace","5"]],...}}
$ table --input-format episode --order-by -ms:int --top 1 --select source,ms,status --format csv R31.EP
source,ms,status
W1.TXT,4626645,refused
```

## 2. The file, and the columns

The board writes the file once, whole, at the episode's end. A line is words separated by single spaces.

| line | what `table` does |
|---|---|
| `episode 1 plan <plan> sha256 <hex> ...` or `reach 1 weights <weights> sha256 <hex> ...` | not a row: its 1st, 4th and 6th words are `kind`, `source` and `sha256` of every row after it |
| `box ...`, `spans ...`, `rest ...`, `target ...`, `end ...` | not rows |
| `<request> <a1..a5> cycle <ms> <read1..5> ok <goal1..5>` | a row |
| `<request> <a1..a5> cycle <ms> <read1..5> refused <rule> <joint>` | a row, the goals empty |
| `<request> <a1..a5> cycle <ms> no-answer <joint> <error...>` | a row, the reads and goals empty, `error` the rest of the line |

The columns, fixed and in this order: `kind`, `source`, `sha256`, `request`, `a1` to `a5` (whole degrees asked),
`ms` (the board's clock), `read1` to `read5` (servo ticks read), `status` (`ok`, `refused` or `no-answer`), `goal1` to
`goal5` (the ticks written), `rule`, `joint`, `error`. A cell is the word as written: type it in the plan
(`ms:int`, `goal3:int`), as for any column.

Every other flag of a plan works on them: `--select`, `--where`, `--group`, `--agg`, `--order-by`, `--rename`,
`--query`, `--explain`, `--format csv|jsonl`, `--out`, standard input.

## 3. Refusals

A line that the board does not write is `parse.episode-line` (exit 8), with `detail.reason`:

- `first-line`: an `episode` or `reach` line without its source and `sha256` in places 4 and 5;
- `unknown-line`: a line that begins with a word the file does not have;
- `cycle-shape`: a cycle line that is not one of the three shapes (an empty word, a double space, a missing goal);
- `too-many-words`: more than 32 words;

and `detail.line`, `detail.row` and `detail.near` (the line's first 64 bytes). Nothing is skipped silently and
nothing is guessed.

`--fields`, `--absent`, `--max-json-nodes`, `--discover`, `--join` and `--compute` are `args.conflict` with it: write
the episode as `--format csv` and give that to a second call.

## 4. How it is built

An episode is read by the JSON-lines loop (`jsonl.cho`), with `eprec.cho` cutting a line into cells in place of the
JSON parser: the cells are slices of the line (flag 0), and the first line's three words are put after each row's
line in the record. The loop gains one branch a line and the CSV loops none. Measured on the Mac (2026-12-12, load 3.8, one thread, `--group status --agg count,sum:bytes` over 1,000,000 JSON lines of 71.7 MB, interleaved, three runs each): 0.128 to 0.132 s before, 0.129 to 0.133 s after, within the noise.
It reads on one core: `--threads` gives the same bytes. An episode is at most 4,000 cycles (about 350 KB).

## 5. What it is not

- **One file a call.** All episodes of a round are one shell loop of `--format csv` calls, then a second call over the
  joined CSV. A glob of operands is the next step if it is wanted.
- **The `end` line's reason is not a column** (it is the last line, and the read is one pass). The refusals in a row
  that ended an episode are in `status` and `rule`.
- **`target` lines** (where `REACH.ELF` put a target, at which cycle) are not read.
- **Not columnar.** 102 episodes are 8.8 MB of text and an unattended hour about 6 MB; a columnar file would save
  disk and nothing else. When servo load, voltage and temperature, a camera, or more than about 100 MB of episodes
  arrive, the plan is Parquet written on the Mac for the trainer and the same subset read here (docs/backlog.md item 10).
