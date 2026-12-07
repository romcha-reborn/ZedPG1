#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""scnlist.py - листинг сценариев Panzer General: юниты по странам и классам.

Читает GAMExxx.SCN (массив 14-байтных записей в конце файла) и PANZEQUP.EQP.
Пишет отчёт в Markdown и CSV.

Формат записи .SCN (выверен по сценарию 1 - Poland, 11+11 юнитов):
    0:2  тип юнита (индекс в EQP)
    2:2  транспорт (TRN)
    4:1  страна (08 Германия, 10 Польша, 14 СССР, 17 Британия, ...)
    5:1  транспорт для авиации/моря (LOD)
    6:1  0
    7:1  X
    8:1  0
    9:1  Y
   10:1  окопы (EN)
   11:1  прочность (ST)
   12:2  прочее
"""

import collections
import glob
import os
import struct
import sys

COUNTRIES = {
    0x02: "Belgium", 0x03: "Netherlands", 0x07: "France", 0x08: "Germany",
    0x09: "Yugoslavia", 0x0B: "Greece", 0x0A: "USA", 0x0D: "Italy",
    0x0F: "Norway", 0x10: "Poland", 0x12: "Hungary", 0x14: "USSR",
    0x17: "Britain", 0x18: "Rumania",
}
CLASSES = ["Infantry", "Tank", "Recon", "Anti-Tank", "Artillery", "Anti-Aircraft",
           "Air Defense", "Fortification", "Fighter", "Tactical Bomber", "Level Bomber",
           "Submarine", "Destroyer", "Capital Ship", "Aircraft Carrier",
           "Land Transport", "Air Transport", "Sea Transport"]


def find_ci(root, *parts):
    p = os.path.join(root, *parts)
    if os.path.exists(p):
        return p
    d = os.path.dirname(p)
    if os.path.isdir(d):
        base = os.path.basename(p).lower()
        for f in os.listdir(d):
            if f.lower() == base:
                return os.path.join(d, f)
    return None


def load_eqp(path):
    b = open(path, "rb").read()
    n = struct.unpack("<H", b[:2])[0]
    classes = []
    for i in range(n):
        rec = b[2 + i * 50: 2 + (i + 1) * 50]
        classes.append(rec[20])
    return classes


def load_names(root):
    """Имена сценариев 1..38 из SCENSTAT.BIN (первые 38 строк)."""
    p = find_ci(root, "DAT", "SCENSTAT.BIN")
    if not p:
        return {}
    import re
    data = open(p, "rb").read()
    strs = [m.group().decode("cp866", "replace") for m in re.finditer(rb"[ -~]{3,}", data)]
    names = {}
    for i, s in enumerate(strs[:38], start=1):
        names[i] = s
    return names


def rec_at(d, o):
    if o + 14 > len(d):
        return None
    typ, trn = struct.unpack_from("<HH", d, o)
    cn, lod = d[o + 4], d[o + 5]
    x, y, en, st = d[o + 7], d[o + 9], d[o + 10], d[o + 11]
    if typ < 450 and cn <= 40 and x < 128 and y < 128 and 1 <= st <= 15 and en <= 15 and trn < 450 and lod < 450:
        return typ, cn
    return None


def parse_units(path):
    d = open(path, "rb").read()
    best = (0, 0)
    for o in range(0, len(d) - 14):
        if rec_at(d, o) is None:
            continue
        n = 1
        while rec_at(d, o + n * 14) is not None:
            n += 1
        if n > best[0]:
            best = (n, o)
    n, s = best
    return [rec_at(d, s + i * 14) for i in range(n)]


def build(root, out_md, out_csv):
    eqp = find_ci(root, "DAT", "PANZEQUP.EQP")
    classes = load_eqp(eqp)
    names = load_names(root)
    rows = []
    files = sorted(glob.glob(os.path.join(os.path.dirname(eqp), "GAME0*.SCN")))
    for f in files:
        num = int(os.path.basename(f)[4:7])
        units = parse_units(f)
        per = collections.defaultdict(lambda: collections.Counter())
        for typ, cn in units:
            cls = classes[typ] if typ < len(classes) else 255
            per[cn][CLASSES[cls] if cls < len(CLASSES) else "?" ] += 1
        rows.append((num, len(units), per))

    with open(out_csv, "w", encoding="utf-8-sig", newline="") as fh:
        fh.write("scenario;units;country;class;count\n")
        for num, total, per in rows:
            for cn in sorted(per):
                for cls, cnt in sorted(per[cn].items()):
                    fh.write("%d;%d;%s;%s;%d\n" % (num, total, COUNTRIES.get(cn, "0x%02X" % cn), cls, cnt))

    lines = ["# Panzer General: юниты в сценариях", "",
             "Сценарий — общее число стартовых юнитов, далее по странам с разбивкой по классам.", ""]
    for num, total, per in rows:
        parts = []
        for cn in sorted(per):
            name = COUNTRIES.get(cn, "0x%02X" % cn)
            det = ", ".join("%s %d" % (c, k) for c, k in sorted(per[cn].items(), key=lambda t: (-t[1], t[0])))
            parts.append("**%s**: %d (%s)" % (name, sum(per[cn].values()), det))
        title = "GAME%03d" % num
        if num in names:
            title += " — %s" % names[num]
        lines.append("- **%s** — юнитов %d. %s" % (title, total, "; ".join(parts) if parts else "нет"))
    open(out_md, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    return rows


if __name__ == "__main__":
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    md = sys.argv[2] if len(sys.argv) > 2 else os.path.join(root, "scenarios_units.md")
    csv = sys.argv[3] if len(sys.argv) > 3 else os.path.join(root, "scenarios_units.csv")
    rows = build(root, md, csv)
    print("сценариев:", len(rows), "| отчёт:", md, "| csv:", csv)
