"""An independent oracle for `--input-format episode` (docs/episode.md), written from cancho-os's docs/episode.md and nothing in tools/table.

    decode(data) -> ("ok", rows) | ("refuse", reason, line, row)

`rows` are lists of the 24 cells of COLUMNS, as text. `gen_episode(seed)` writes an episode the way EPISODE.ELF or REACH.ELF does, with every kind of cycle line.
"""

import random

COLUMNS = ["kind", "source", "sha256", "request", "a1", "a2", "a3", "a4", "a5", "ms",
           "read1", "read2", "read3", "read4", "read5", "status",
           "goal1", "goal2", "goal3", "goal4", "goal5", "rule", "joint", "error"]
NOT_ROWS = ("box", "spans", "rest", "target", "end")


def decode(data):
    head = ["", "", ""]
    rows = []
    for number, raw in enumerate(data.split(b"\n"), 1):
        if raw.endswith(b"\r"):
            raw = raw[:-1]
        if number == 1 and raw.startswith(b"\xef\xbb\xbf"):
            raw = raw[3:]
        line = raw.decode("latin-1")
        if line.strip(" \t\r") == "":
            continue
        w = line.split(" ")
        if not line[0].isdigit():
            if w[0] in ("episode", "reach"):
                if len(w) > 32 or len(w) < 6 or w[4] != "sha256":
                    return ("refuse", "first-line", number, len(rows) + 1)
                head = [w[0], w[3], w[5]]
                continue
            if w[0] in NOT_ROWS:
                continue
            return ("refuse", "unknown-line", number, len(rows) + 1)
        if len(w) > 32:
            return ("refuse", "too-many-words", number, len(rows) + 1)
        if len(w) < 9 or w[6] != "cycle" or "" in w:
            return ("refuse", "cycle-shape", number, len(rows) + 1)
        row = head + w[0:6] + [w[7]] + [""] * 14
        if w[8] == "no-answer":
            if len(w) < 11:
                return ("refuse", "cycle-shape", number, len(rows) + 1)
            row[15], row[22], row[23] = w[8], w[9], " ".join(w[10:])
        elif len(w) == 19 and w[13] == "ok":
            row[10:15] = w[8:13]
            row[15] = "ok"
            row[16:21] = w[14:19]
        elif len(w) == 16 and w[13] == "refused":
            row[10:15] = w[8:13]
            row[15] = "refused"
            row[21], row[22] = w[14], w[15]
        else:
            return ("refuse", "cycle-shape", number, len(rows) + 1)
        rows.append(row)
    return ("ok", rows)


def gen_episode(seed, cycles=None):
    r = random.Random(seed)
    reach = r.random() < 0.5
    sha = "".join(r.choice("0123456789abcdef") for _ in range(64))
    lines = []
    if reach:
        lines.append("reach 1 weights W%d.TXT sha256 %s targets T3.TXT sha256 %s count 12" % (seed % 10, sha, sha[::-1]))
    else:
        lines.append("episode 1 plan P%d.PLN sha256 %s requests 50 cycles 80" % (seed % 10, sha))
    lines.append("box -3 18 -102 -80 75 97 -95 -74 -20 40")
    if reach:
        lines.append("spans 771 3065 428 2752 836 3053 896 3206 448 3648")
        lines.append("rest 4 -101 96 -95 8")
    ms = r.randrange(1, 10 ** 8)
    req = 1
    for i in range(cycles if cycles is not None else r.randrange(1, 300)):
        ang = " ".join(str(r.randrange(-120, 120)) for _ in range(5))
        reads = " ".join(str(r.randrange(0, 4096)) for _ in range(5))
        k = r.random()
        if k < 0.85:
            tail = "%s ok %s" % (reads, " ".join(str(r.randrange(0, 4096)) for _ in range(5)))
        elif k < 0.95:
            tail = "%s refused %s %d" % (reads, r.choice(["limit.workspace", "collision.tower", "ik.jump", "hot.board"]), r.randrange(0, 6))
        else:
            tail = "no-answer %d %s" % (r.randrange(1, 6), r.choice(["timeout", "checksum 3", "-5"]))
        lines.append("%d %s cycle %d %s" % (req, ang, ms, tail))
        ms += 50
        if r.random() < 0.6:
            req += 1
        if reach and r.random() < 0.02:
            lines.append("target %d mark %d 91859 -11473 338621" % (req, i))
    lines.append("end plan-end cycles %d written %d refused 0" % (len(lines), len(lines)))
    return ("\n".join(lines) + "\n").encode()
