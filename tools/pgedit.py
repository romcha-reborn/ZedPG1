#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""pgedit.py - редактор Panzer General (DOS): юниты, иконки, список покупок.

Одним окном:
  * таблица юнитов из PANZEQUP.EQP с полями по документации PGEQUIP;
  * добавление юнита (в пределах лимита движка) и клонирование иконки;
  * правка NUPL (что какая страна может купить) и применение в PANZER.EXE
    через штатный NUPLIT.EXE в DOSBox.

Запуск:  python tools/pgedit.py [папка_игры]
Проверка без окна: python tools/pgedit.py --check <папка_игры>
"""

import os
import shutil
import struct
import subprocess
import sys
import tempfile

REC = 50
NAME_LEN = 20
LIMIT = 450  # предел движка для покупаемых юнитов (по документации PGEQUIP)
MAX_UNITS = 458  # проверено: 458 грузится, 459 падает

CLASSES = ["Infantry", "Tank", "Recon", "Anti-Tank", "Artillery", "Anti-Aircraft",
           "Air Defense", "Fortification", "Fighter", "Tactical Bomber", "Level Bomber",
           "Submarine", "Destroyer", "Capital Ship", "Aircraft Carrier",
           "Land Transport", "Air Transport", "Sea Transport"]
TARGET = ["Soft", "Hard", "Air", "Naval"]
MOVE = ["Tracked", "Halftracked", "Wheeled", "Leg", "Towed", "Air", "Naval", "All Terrain"]
TRANSPORT = ["None", "Sea", "Sea/Air", "Sea/Para"]
NUPL_CLASSES = ["Infantry", "Tank", "Recon", "Anti-Tank", "Artillery", "Anti-Aircraft",
                "Air Defense", "Fortification", "Fighter", "Tactical Bomber",
                "Level Bomber", "Transport"]

# смещение в записи (после 20-байтного имени) -> поле
FIELDS = {
    "class": (0, 1), "SA": (1, 1), "HA": (2, 1), "AA": (3, 1), "NA": (4, 1),
    "GD": (5, 1), "AD": (6, 1), "CD": (7, 1), "TT": (8, 1), "TF": (9, 1),
    "IN": (11, 1), "RA": (12, 1), "SP": (13, 1), "AU": (14, 1), "MT": (15, 1),
    "MA": (16, 1), "FU": (17, 1), "AM": (18, 1), "U1": (19, 1), "U2": (20, 1),
    "CO": (21, 1), "IM": (22, 2), "AN": (24, 2), "RM": (26, 1), "RY": (27, 1),
    "LY": (28, 1), "TC": (29, 1),
}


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


def bmp_photo(path, scale=3, bg="#f0f0f0"):
    """Читает 24-битный BMP от UNSHP; розовый (255,0,255) считаем прозрачным."""
    import tkinter as tk
    try:
        d = open(path, "rb").read()
        off = struct.unpack_from("<I", d, 10)[0]
        w, h = struct.unpack_from("<ii", d, 18)
        bpp = struct.unpack_from("<H", d, 28)[0]
    except (OSError, struct.error):
        return None
    if bpp != 24 or not (0 < w <= 400 and 0 < h <= 400):
        return None
    row = (w * 3 + 3) // 4 * 4
    img = tk.PhotoImage(width=w * scale, height=h * scale)
    for y in range(h):
        base = off + (h - 1 - y) * row
        line = d[base:base + w * 3]
        if len(line) < w * 3:
            return None
        cols = []
        for x in range(w):
            b, g, r = line[3 * x], line[3 * x + 1], line[3 * x + 2]
            if r >= 250 and 215 <= g <= 235 and 215 <= b <= 235:
                c = bg
            else:
                c = "#%02x%02x%02x" % (r, g, b)
            cols.extend([c] * scale)
        s = "{" + " ".join(cols) + "}"
        for k in range(scale):
            img.put(s, to=(0, y * scale + k))
    return img


class Game:
    def __init__(self, root):
        self.root = root
        self.eqp_path = find_ci(root, "DAT", "PANZEQUP.EQP")
        self.shp_path = find_ci(root, "DAT", "TACICONS.SHP")
        self.nupl_dir = find_ci(root, "NUPL", "NUPLHelp.txt")
        self.exe_path = find_ci(root, "EXE", "PANZER.EXE")
        if not self.eqp_path:
            raise SystemExit("не найден DAT/PANZEQUP.EQP в %s" % root)
        self.cfg = self.load_config()
        self.load()

    # --- конфигурация -----------------------------------------------------
    def config_file(self):
        exe_dir = os.path.dirname(os.path.abspath(sys.executable)) if getattr(sys, "frozen", False) \
            else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for cand in (os.path.join(exe_dir, "pgeditor.ini"),
                     os.path.join(os.environ.get("APPDATA", tempfile.gettempdir()), "PGEditor", "pgeditor.ini")):
            try:
                if os.path.exists(cand):
                    return cand
            except OSError:
                pass
        return os.path.join(exe_dir, "pgeditor.ini")

    def load_config(self):
        import configparser
        cp = configparser.ConfigParser()
        try:
            cp.read(self.config_file(), encoding="utf-8")
        except Exception:
            return {}
        out = {}
        if cp.has_section("paths"):
            out.update({k.lower(): v for k, v in cp.items("paths") if v.strip()})
        return out

    def save_config(self, values):
        import configparser
        path = self.config_file()
        cp = configparser.ConfigParser()
        try:
            cp.read(path, encoding="utf-8")
        except Exception:
            pass
        if not cp.has_section("paths"):
            cp.add_section("paths")
        for k, v in values.items():
            cp.set("paths", k.lower(), v)
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                cp.write(fh)
            self.cfg.update({k.lower(): v for k, v in values.items()})
            return path
        except OSError:
            return None

    def load(self):
        b = open(self.eqp_path, "rb").read()
        n = struct.unpack("<H", b[:2])[0]
        self.raw = b
        self.recs = [bytearray(b[2 + i * REC: 2 + (i + 1) * REC]) for i in range(n)]
        self.shp_count = None
        if self.shp_path:
            sb = open(self.shp_path, "rb").read()
            if sb[:4] == b"1.10":
                self.shp_count = struct.unpack("<I", sb[4:8])[0]

    # --- юниты -----------------------------------------------------------
    def name(self, i):
        return bytes(self.recs[i][:NAME_LEN]).split(b"\0")[0].decode("cp866", "replace")

    def get(self, i, key):
        off, size = FIELDS[key]
        off += NAME_LEN
        return struct.unpack_from("<H" if size == 2 else "<B", self.recs[i], off)[0]

    def set(self, i, key, value):
        off, size = FIELDS[key]
        off += NAME_LEN
        struct.pack_into("<H" if size == 2 else "<B", self.recs[i], off, int(value))

    def set_name(self, i, text):
        raw = text.encode("cp866", "replace")
        if len(raw) > NAME_LEN:
            raise ValueError("имя длиннее %d байт" % NAME_LEN)
        self.recs[i][:NAME_LEN] = raw + b"\0" * (NAME_LEN - len(raw))

    def _snapshot(self, path):
        """Один раз сохраняет исходное состояние файла (*.orig)."""
        orig = path + ".orig"
        if not os.path.exists(orig):
            shutil.copy2(path, orig)

    def save(self):
        body = struct.pack("<H", len(self.recs)) + b"".join(bytes(r) for r in self.recs)
        self._snapshot(self.eqp_path)
        shutil.copy2(self.eqp_path, self.eqp_path + ".bak")
        open(self.eqp_path, "wb").write(body)
        self.raw = body

    def clone_icon(self, src):
        if not self.shp_path:
            raise SystemExit("нет TACICONS.SHP")
        b = open(self.shp_path, "rb").read()
        n = struct.unpack("<I", b[4:8])[0]
        tab = list(struct.unpack("<%dI" % (2 * n), b[8:8 + 8 * n]))
        offs, pals = tab[0::2], tab[1::2]
        if not 0 <= src < n:
            raise ValueError("нет иконки %d" % src)
        start = offs[src]
        end = offs[src + 1] if src + 1 < n else len(b)
        blob = b[start:end]
        shift = 8
        payload = bytearray(b[8 + 8 * n:]) + blob
        pairs = [(o + shift, p + shift) for o, p in zip(offs, pals)]
        pairs.append((8 + 8 * (n + 1) + len(payload) - len(blob), pals[src] + shift))
        out = b"1.10" + struct.pack("<I", n + 1) + b"".join(struct.pack("<II", o, p) for o, p in pairs) + bytes(payload)
        self._snapshot(self.shp_path)
        shutil.copy2(self.shp_path, self.shp_path + ".bak")
        open(self.shp_path, "wb").write(out)
        self.shp_count = n + 1
        return n

    def run_dosbox(self, commands, timeout=120):
        """Запускает DOSBox со штатным конфигом игры и своими командами."""
        dosbox = self.find_tool("DOSBox.exe")
        if not dosbox:
            return False
        parent = os.path.dirname(os.path.abspath(self.root))
        src = None
        for cand in (os.path.join(self.root, "DOSBox", "dosbox.conf"),
                     os.path.join(parent, "DOSBox", "dosbox.conf")):
            if os.path.exists(cand):
                src = cand
                break
        text = open(src, encoding="latin1", errors="replace").read() if src else "[sdl]\nfullscreen=false\n[dosbox]\nmemsize=32\n"
        cut = text.lower().find("[autoexec]")
        if cut >= 0:
            text = text[:cut]
        text += "\n[autoexec]\n" + "\n".join(commands) + "\nexit\n"
        conf = os.path.join(tempfile.gettempdir(), "pg_tool.conf")
        with open(conf, "w", encoding="latin1", errors="replace") as fh:
            fh.write(text)
        try:
            subprocess.run([dosbox, "-conf", conf], timeout=timeout)
            return True
        except subprocess.TimeoutExpired:
            return False

    def ensure_icons(self, timeout=120, force=False):
        """Распаковывает TACICONS.SHP в BMP через UNSHP в DOSBox; кэш в ICONCACHE."""
        if not self.shp_path:
            return None
        cache = os.path.join(self.root, "ICONS")
        probe = os.path.join(cache, "ico0001.bmp")
        stamp = os.path.join(cache, "build.txt")
        mark = "%d:%d" % (os.path.getsize(self.shp_path), int(os.path.getmtime(self.shp_path)))
        fresh = False
        if not force and os.path.exists(probe) and os.path.exists(stamp):
            try:
                fresh = open(stamp).read().strip() == mark
            except OSError:
                fresh = False
        if fresh:
            return cache
        unshp = self.find_tool("UNSHP.EXE")
        dosbox = self.find_tool("DOSBox.exe")
        if not (unshp and dosbox):
            return None
        os.makedirs(cache, exist_ok=True)
        for f in os.listdir(cache):
            if f.lower().endswith((".bmp", ".idx")):
                try:
                    os.remove(os.path.join(cache, f))
                except OSError:
                    pass
        shutil.copy2(self.shp_path, os.path.join(cache, "TACICONS.SHP"))
        shutil.copy2(unshp, os.path.join(cache, "UNSHP.EXE"))
        cws = self.find_tool("CWSDPMI.EXE")
        if cws:
            shutil.copy2(cws, os.path.join(cache, "CWSDPMI.EXE"))
        cmd = ["mount c %s" % os.path.abspath(self.root), "c:", "cd ICONS"]
        if cws:
            cmd.append("cwsdpmi -p")
        cmd.append("unshp tacicons.shp ico")
        if not self.run_dosbox(cmd, timeout):
            return None
        if os.path.exists(probe):
            try:
                with open(stamp, "w") as fh:
                    fh.write(mark)
            except OSError:
                pass
            return cache
        return None

    def _write_placeholders(self, cache, count):
        """Создаёт прозрачные BMP для пустых слотов, иначе MAKSHP споткнётся."""
        w, h = 60, 50
        for i in range(1, count + 1):
            p = os.path.join(cache, "ico%04d.bmp" % i)
            if os.path.exists(p):
                d = open(p, "rb").read()
                w, h = struct.unpack_from("<ii", d, 18)
                break
        row = (w * 3 + 3) // 4 * 4
        line = bytes((225, 225, 255)) * w + b"\0" * (row - w * 3)
        data = line * h
        hdr = b"BM" + struct.pack("<IHHI", 54 + len(data), 0, 0, 54) + struct.pack(
            "<IiiHHIIiiII", 40, w, h, 1, 24, 0, len(data), 2835, 2835, 0, 0)
        made = 0
        for i in range(1, count + 1):
            p = os.path.join(cache, "ico%04d.bmp" % i)
            if not os.path.exists(p):
                open(p, "wb").write(hdr + data)
                made += 1
        return made

    def normalize_bmp(self, src, dst, expect=(60, 50)):
        """Приводит BMP (24 или 8 бит) к 24-битному нужного размера."""
        d = open(src, "rb").read()
        if d[:2] != b"BM":
            raise ValueError("это не BMP")
        off = struct.unpack_from("<I", d, 10)[0]
        w, h = struct.unpack_from("<ii", d, 18)
        bpp = struct.unpack_from("<H", d, 28)[0]
        if (w, h) != tuple(expect):
            raise ValueError("нужен BMP %dx%d, а выбран %dx%d" % (expect[0], expect[1], w, h))
        rows = []
        if bpp == 24:
            row = (w * 3 + 3) // 4 * 4
            for y in range(h):
                base = off + (h - 1 - y) * row
                rows.append(d[base:base + w * 3])
        elif bpp == 8:
            ncol = struct.unpack_from("<I", d, 46)[0] or 256
            pbase = 14 + struct.unpack_from("<I", d, 14)[0]
            pal = [(d[pbase + 4 * i + 2], d[pbase + 4 * i + 1], d[pbase + 4 * i]) for i in range(ncol)]
            row = (w + 3) // 4 * 4
            for y in range(h):
                base = off + (h - 1 - y) * row
                line = bytearray()
                for x in range(w):
                    r, g, b = pal[d[base + x]]
                    line += bytes((b, g, r))
                rows.append(bytes(line))
        else:
            raise ValueError("поддерживаются BMP 24 или 8 бит, а тут %d" % bpp)
        rowsz = (w * 3 + 3) // 4 * 4
        body = bytearray()
        for y in range(h - 1, -1, -1):
            body += rows[y] + b"\0" * (rowsz - len(rows[y]))
        hdr = b"BM" + struct.pack("<IHHI", 54 + len(body), 0, 0, 54) + struct.pack(
            "<IiiHHIIiiII", 40, w, h, 1, 24, 0, len(body), 2835, 2835, 0, 0)
        open(dst, "wb").write(hdr + bytes(body))

    def import_icon(self, index, bmp_path, append=False):
        """Импортирует BMP в TACICONS.SHP: замена по индексу или добавление в конец."""
        cache = self.ensure_icons()
        if not cache:
            raise RuntimeError("иконки не подготовлены (нужны UNSHP.EXE и DOSBox)")
        n = self.shp_count or 0
        target = n if append else index
        if not append and not (0 <= index < n):
            raise ValueError("нет иконки %d (всего %d)" % (index, n))
        count = n + (1 if append else 0)
        self._write_placeholders(cache, count)
        self.normalize_bmp(bmp_path, os.path.join(cache, "ico%04d.bmp" % (target + 1)))
        with open(os.path.join(cache, "all.idx"), "w") as fh:
            for i in range(1, count + 1):
                fh.write("ico%04d.bmp\n" % i)
        mak = self.find_tool("MAKSHP.EXE")
        if not mak:
            raise RuntimeError("не найден MAKSHP.EXE (положите его в TOOLS)")
        shutil.copy2(mak, os.path.join(cache, "MAKSHP.EXE"))
        cws = self.find_tool("CWSDPMI.EXE")
        if cws:
            shutil.copy2(cws, os.path.join(cache, "CWSDPMI.EXE"))
        out = os.path.join(cache, "out.shp")
        if os.path.exists(out):
            os.remove(out)
        cmds = ["mount c %s" % os.path.abspath(self.root), "c:", "cd ICONS"]
        if cws:
            cmds.append("cwsdpmi -p")
        cmds.append("makshp out.shp all.idx")
        if not self.run_dosbox(cmds, 240) or not os.path.exists(out):
            raise RuntimeError("MAKSHP не смог собрать SHP")
        data = open(out, "rb").read()
        if data[:4] != b"1.10" or struct.unpack("<I", data[4:8])[0] != count:
            raise RuntimeError("MAKSHP вернул некорректный файл")
        self._snapshot(self.shp_path)
        shutil.copy2(self.shp_path, self.shp_path + ".bak")
        shutil.copy2(out, self.shp_path)
        self.shp_count = count
        stamp = os.path.join(cache, "build.txt")
        if os.path.exists(stamp):
            os.remove(stamp)
        self.ensure_icons()
        return target

    def backup(self, path):
        """Нумерованная копия рядом с оригиналом: NAME.EQP_1.bak, _2 ..."""
        i = 1
        dst = "%s_%d.bak" % (path, i)
        while os.path.exists(dst):
            i += 1
            dst = "%s_%d.bak" % (path, i)
        shutil.copy2(path, dst)
        return dst

    def write_eqp(self):
        body = struct.pack("<H", len(self.recs)) + b"".join(bytes(r) for r in self.recs)
        open(self.eqp_path, "wb").write(body)
        self.raw = body

    def stage_icon(self, index, bmp_path, append=False):
        """Кладёт BMP в кэш, ничего не пересобирая. Сборка — в commit_icons()."""
        cache = self.ensure_icons()
        if not cache:
            raise RuntimeError("иконки не подготовлены (нужны UNSHP.EXE и DOSBox)")
        n = self.shp_count or 0
        target = n if append else index
        if not append and not (0 <= index < n):
            raise ValueError("нет иконки %d (всего %d)" % (index, n))
        if append:
            self.shp_count = n + 1
        self._write_placeholders(cache, self.shp_count)
        self.normalize_bmp(bmp_path, os.path.join(cache, "ico%04d.bmp" % (target + 1)))
        return target

    def commit_icons(self):
        """Собирает TACICONS.SHP из кэша (MAKSHP) и ставит на место с бэкапом."""
        cache = os.path.join(self.root, "ICONS")
        count = self.shp_count
        self._write_placeholders(cache, count)
        with open(os.path.join(cache, "all.idx"), "w") as fh:
            for i in range(1, count + 1):
                fh.write("ico%04d.bmp\n" % i)
        mak = self.find_tool("MAKSHP.EXE")
        if not mak:
            raise RuntimeError("не найден MAKSHP.EXE")
        shutil.copy2(mak, os.path.join(cache, "MAKSHP.EXE"))
        cws = self.find_tool("CWSDPMI.EXE")
        if cws:
            shutil.copy2(cws, os.path.join(cache, "CWSDPMI.EXE"))
        out = os.path.join(cache, "out.shp")
        if os.path.exists(out):
            os.remove(out)
        cmds = ["mount c %s" % os.path.abspath(self.root), "c:", "cd ICONS"]
        if cws:
            cmds.append("cwsdpmi -p")
        cmds.append("makshp out.shp all.idx")
        if not self.run_dosbox(cmds, 240) or not os.path.exists(out):
            raise RuntimeError("MAKSHP не смог собрать SHP")
        data = open(out, "rb").read()
        if data[:4] != b"1.10" or struct.unpack("<I", data[4:8])[0] != count:
            raise RuntimeError("MAKSHP вернул некорректный файл")
        bak = self.backup(self.shp_path)
        shutil.copy2(out, self.shp_path)
        stamp = os.path.join(cache, "build.txt")
        if os.path.exists(stamp):
            os.remove(stamp)
        self.ensure_icons(force=True)
        return bak

    def problems(self):
        out = []
        n = len(self.recs)
        if len(self.raw) != 2 + REC * n:
            out.append("размер EQP не совпадает со счётчиком")
        if n > MAX_UNITS:
            out.append("юнитов %d — выше проверенного предела %d" % (n, MAX_UNITS))
        elif n > LIMIT:
            out.append("юнитов %d: сверх %d — их нельзя покупать (только сценарии)" % (n, LIMIT))
        low = [self.name(i).lower() for i in range(n)]
        if len(set(low)) != n:
            out.append("есть дубли имён")
        if self.shp_count is not None:
            bad = [i for i in range(n) if self.get(i, "IM") >= self.shp_count]
            if bad:
                out.append("иконки вне набора: %s" % bad[:5])
        return out

    # --- NUPL ------------------------------------------------------------
    def nupl_file(self):
        if not self.nupl_dir:
            return None
        for f in os.listdir(os.path.dirname(self.nupl_dir)):
            if f.lower().endswith(".txt") and "nupl" in f.lower() and f.lower() != "nuplhelp.txt":
                return os.path.join(os.path.dirname(self.nupl_dir), f)
        return None

    def load_nupl(self, path=None):
        path = path or self.nupl_file()
        data, cur, cls = {}, None, None
        if not path or not os.path.exists(path):
            return data
        for line in open(path, encoding="cp866", errors="replace").read().splitlines():
            if not line.strip() or line.strip().upper().startswith("NUPLST"):
                continue
            if not line.startswith(" "):
                cur = line.strip()
                data.setdefault(cur, {})
                continue
            body = line.strip()
            if body in NUPL_CLASSES:
                cls = body
                data.setdefault(cur, {}).setdefault(cls, [])
                continue
            parts = body.split(None, 1)
            if len(parts) == 2 and cur and cls:
                try:
                    uid = int(parts[0], 16)
                except ValueError:
                    continue
                data[cur][cls].append(uid)
        return data

    def save_nupl(self, data, path=None):
        path = path or self.nupl_file()
        lines = ["NUPLST by Fred Chlanda with great assistance from Panos Stoucas", ""]
        for country, classes in data.items():
            lines.append(country)
            for cls in NUPL_CLASSES:
                lines.append("  %s " % cls)
                for uid in classes.get(cls, []):
                    nm = self.name(uid) if 0 <= uid < len(self.recs) else "??? %d" % uid
                    lines.append("     %03X %s" % (uid, nm))
            lines.append("")
        open(path, "w", encoding="cp866", errors="replace").write("\r\n".join(lines) + "\r\n")
        return path

    def asset_dirs(self):
        out = []
        base = getattr(sys, "_MEIPASS", None)
        if base:
            out.append(os.path.join(base, "assets"))
        out.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets"))
        out.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets"))
        return [d for d in out if os.path.isdir(d)]

    def find_tool(self, exe_name):
        fixed = self.cfg.get(exe_name.lower()) or self.cfg.get(exe_name.lower().replace(".exe", ""))
        if fixed and os.path.exists(fixed):
            return fixed
        tools = self.cfg.get("tools")
        if tools and os.path.isdir(tools):
            p = os.path.join(tools, exe_name)
            if os.path.exists(p):
                return p
        nupl_dir = os.path.dirname(self.nupl_dir) if self.nupl_dir else None
        parent = os.path.dirname(os.path.abspath(self.root))
        dirs = (nupl_dir, self.root, os.path.join(self.root, "TOOLS"),
                os.path.join(self.root, "DAT"), os.path.join(self.root, "EXE"),
                parent, os.path.join(parent, "TOOLS"), os.path.join(parent, "NUPL"),
                os.path.join(parent, "DAT"), os.path.join(parent, "EXE"),
                os.path.join(parent, "DOSBox"), os.path.join(self.root, "DOSBox"))
        for d in dirs:
            if d and os.path.isdir(d):
                for f in os.listdir(d):
                    if f.lower() == exe_name.lower():
                        return os.path.join(d, f)
        found = shutil.which(exe_name)
        if found:
            return found
        if exe_name.lower() == "dosbox.exe":
            bases = [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
                     os.environ.get("LOCALAPPDATA"), os.environ.get("ProgramData")]
            subdirs = ("DOSBox-0.74-3", "DOSBox-0.74", "DOSBox", "DOSBox-X")
            for base in [b for b in bases if b]:
                for sd in subdirs:
                    p = os.path.join(base, sd, "DOSBox.exe")
                    if os.path.exists(p):
                        return p
                try:
                    for name in os.listdir(base):
                        if name.lower().startswith("dosbox"):
                            p = os.path.join(base, name, "DOSBox.exe")
                            if os.path.exists(p):
                                return p
                except OSError:
                    pass
        # 5) встроенные в редактор копии (assets\tools) — резервный вариант
        for d in self.asset_dirs() + [os.path.join(a, "tools") for a in self.asset_dirs()]:
            p = os.path.join(d, exe_name)
            if os.path.exists(p):
                return p
        return None

    def apply_nupl(self, txt_path):
        """Прогоняет NUPLIT.EXE в DOSBox и патчит PANZER.EXE на месте."""
        nupl_dir = os.path.dirname(self.nupl_dir)
        nuplit = self.find_tool("NUPLIT.EXE")
        if not nuplit:
            raise SystemExit("не найден NUPLIT.EXE — положите его в папку NUPL")
        dst = os.path.join(nupl_dir, "NUPLIT.EXE")
        if os.path.abspath(nuplip := nuplit) != os.path.abspath(dst):
            shutil.copy2(nuplip, dst)
        parent = os.path.dirname(os.path.abspath(self.root))
        folder = os.path.basename(os.path.abspath(self.root))
        ok = self.run_dosbox(["mount c %s" % parent, "c:",
                              "cd %s\\NUPL" % folder,
                              "nuplit %s" % os.path.basename(txt_path)], timeout=90)
        if not ok:
            raise SystemExit("DOSBox не смог выполнить NUPLIT")
        return True


def check(root):
    g = Game(root)
    print("EQP: %s" % g.eqp_path)
    print("  юнитов: %d, размер %d (ожидается %d)" % (len(g.recs), len(g.raw), 2 + REC * len(g.recs)))
    print("  запас до предела %d: %d" % (LIMIT, LIMIT - len(g.recs)))
    print("  иконок в наборе: %s" % (g.shp_count if g.shp_count is not None else "нет SHP"))
    p = g.problems()
    print("ИТОГ: %s" % ("; ".join(p) if p else "проблем нет"))


def gui(root, start_tab=0):
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog

    g = Game(root)
    try:
        icon_cache = g.ensure_icons()
    except Exception:
        icon_cache = None
    win = tk.Tk()
    win.title("ZedPG1 — Panzer General unit editor")
    win.geometry("1400x820")

    nb = ttk.Notebook(win)
    nb.pack(fill="both", expand=True)

    # ---------- вкладка юнитов ----------
    tab = ttk.Frame(nb)
    nb.add(tab, text="Юниты")
    left = ttk.Frame(tab)
    right = ttk.Frame(tab, width=560)
    tab.columnconfigure(0, weight=1)
    tab.rowconfigure(0, weight=1)
    left.grid(row=0, column=0, sticky="nsew")
    right.grid(row=0, column=1, sticky="ns", padx=6, pady=6)
    filt = tk.StringVar()
    ttk.Entry(left, textvariable=filt).pack(fill="x", padx=4, pady=4)
    holder = ttk.Frame(left)
    holder.pack(fill="both", expand=True, padx=4, pady=(0, 4))
    cols = ("i", "name", "cls", "cost", "icon")
    tree = ttk.Treeview(holder, columns=cols, show="headings", height=24)
    for c, w, t in zip(cols, (50, 240, 130, 60, 60), ("#", "Имя", "Класс", "Цена", "Иконка")):
        tree.heading(c, text=t)
        tree.column(c, width=w, anchor="w")
    vsb = ttk.Scrollbar(holder, orient="vertical", command=tree.yview)
    hsb = ttk.Scrollbar(holder, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
    holder.rowconfigure(0, weight=1)
    holder.columnconfigure(0, weight=1)
    tree.grid(row=0, column=0, sticky="nsew")
    vsb.grid(row=0, column=1, sticky="ns")
    hsb.grid(row=1, column=0, sticky="ew")

    def refresh(filter_text=""):
        tree.delete(*tree.get_children())
        for i in range(len(g.recs)):
            nm = g.name(i)
            if filter_text and filter_text.lower() not in nm.lower():
                continue
            cls = CLASSES[g.get(i, "class")] if g.get(i, "class") < len(CLASSES) else "?"
            tree.insert("", "end", iid=str(i), values=(i, nm, cls, g.get(i, "CO"), g.get(i, "IM")))

    filt.trace_add("write", lambda *a: refresh(filt.get()))
    refresh()

    vars_ = {}
    form = ttk.Frame(right)
    form.pack(fill="x")
    form.columnconfigure(1, weight=1)
    form.columnconfigure(3, weight=1)

    def field(label, key, factory, row, col, span=1):
        ttk.Label(form, text=label, width=15).grid(row=row, column=col, sticky="w", padx=(0, 2))
        w = factory(form)
        w.grid(row=row, column=col + 1, columnspan=span, sticky="ew", padx=(0, 8))
        if key:
            vars_[key] = w
        return w

    field("Name", "name", lambda p: ttk.Entry(p), 0, 0, span=3)
    field("Class", "class", lambda p: ttk.Combobox(p, values=CLASSES, state="readonly"), 1, 0, span=3)
    LABELS = [("SA", "Soft Attack"), ("HA", "Hard Attack"), ("AA", "Air Attack"),
              ("NA", "Naval Attack"), ("GD", "Ground Defence"), ("AD", "Air Defence"),
              ("CD", "Close Defence"), ("TF", "Bombard Acc."), ("IN", "Initiative"),
              ("RA", "Range"), ("SP", "Spotting"), ("MA", "Movement"), ("FU", "Fuel"),
              ("AM", "Ammo"), ("CO", "Cost")]
    for idx, (k, label) in enumerate(LABELS):
        field(label, k, lambda p: ttk.Spinbox(p, from_=0, to=255, width=7), 2 + idx // 2, (idx % 2) * 2)
    base = 2 + (len(LABELS) + 1) // 2
    field("Target Type", "TT", lambda p: ttk.Combobox(p, values=TARGET, state="readonly"), base, 0)
    field("Movement Type", "MT", lambda p: ttk.Combobox(p, values=MOVE, state="readonly"), base, 2)
    field("Transport", "TC", lambda p: ttk.Combobox(p, values=TRANSPORT, state="readonly"), base + 1, 0)
    field("Icon", "IM", lambda p: ttk.Spinbox(p, from_=0, to=4095, width=7), base + 1, 2)
    field("Animation", "AN", lambda p: ttk.Spinbox(p, from_=0, to=4095, width=7), base + 2, 0)
    field("Release month", "RM", lambda p: ttk.Spinbox(p, from_=1, to=12, width=7), base + 2, 2)
    field("Release year", "RY", lambda p: ttk.Spinbox(p, from_=30, to=60, width=7), base + 3, 0)
    field("Obsolete year", "LY", lambda p: ttk.Spinbox(p, from_=30, to=60, width=7), base + 3, 2)

    au_row = ttk.Frame(right)
    au_row.pack(fill="x", pady=2)
    au_var = tk.IntVar()
    ttk.Checkbutton(au_row, text="Air unit", variable=au_var).pack(side="left")

    cur = {"i": None}
    sel_lbl = tk.StringVar(value="Выбранный юнит на вкладке «Юниты»: —")

    def load_unit(i):
        cur["i"] = i
        vars_["name"].delete(0, "end")
        vars_["name"].insert(0, g.name(i))
        for k in ("class", "TT", "MT", "TC"):
            w = vars_[k]
            idx = g.get(i, k)
            src = {"class": CLASSES, "TT": TARGET, "MT": MOVE, "TC": TRANSPORT}[k]
            w.current(idx if idx < len(src) else 0)
        for k in ("SA", "HA", "AA", "NA", "GD", "AD", "CD", "TF", "IN", "RA", "SP",
                  "MA", "FU", "AM", "CO", "IM", "AN", "RM", "RY", "LY"):
            vars_[k].delete(0, "end")
            vars_[k].insert(0, str(g.get(i, k)))
        au_var.set(1 if g.get(i, "AU") else 0)
        update_preview()

    def on_select(event=None):
        s = tree.selection()
        if not s:
            return
        i = int(s[0])
        load_unit(i)
        sel_lbl.set("Выбранный юнит на вкладке «Юниты»: #%d %s" % (i, g.name(i)))

    tree.bind("<<TreeviewSelect>>", on_select)

    def apply():
        i = cur["i"]
        if i is None:
            return
        try:
            g.set_name(i, vars_["name"].get())
        except ValueError as ex:
            messagebox.showerror("Ошибка", str(ex))
            return
        for k in ("class", "TT", "MT", "TC"):
            g.set(i, k, vars_[k].current())
        for k in ("SA", "HA", "AA", "NA", "GD", "AD", "CD", "TF", "IN", "RA", "SP",
                  "MA", "FU", "AM", "CO", "IM", "AN", "RM", "RY", "LY"):
            g.set(i, k, int(float(vars_[k].get() or 0)))
        g.set(i, "AU", 1 if au_var.get() else 0)
        g.save()
        refresh(filt.get())
        update_preview()
        messagebox.showinfo("Готово", "Запись %d сохранена.\nБэкап: %s.bak" % (i, os.path.basename(g.eqp_path)))

    def duplicate():
        i = cur["i"]
        if i is None:
            return
        if len(g.recs) >= LIMIT:
            messagebox.showerror("Предел", "Достигнут предел %d юнитов. Освободите слот (замените существующий)." % LIMIT)
            return
        g.recs.append(bytearray(g.recs[i]))
        g.set_name(len(g.recs) - 1, (g.name(i) + "-new")[:NAME_LEN])
        g.save()
        refresh(filt.get())
        messagebox.showinfo("Добавлено", "Юнит добавлен как запись %d.\nБэкап: %s.bak" % (len(g.recs) - 1, os.path.basename(g.eqp_path)))

    def new_icon():
        i = cur["i"]
        if i is None or g.shp_count is None:
            return
        n = g.clone_icon(max(0, g.shp_count - 1))
        g.set(i, "IM", n)
        g.save()
        messagebox.showinfo("Иконка", "Добавлена копия иконки #%d.\nДорисуйте её в ShpEd.\nБэкап: %s.bak" % (n, os.path.basename(g.shp_path)))

    btns = ttk.Frame(right)
    btns.pack(fill="x", pady=8)
    ttk.Button(btns, text="Применить", command=apply).pack(fill="x", pady=2)
    ttk.Button(btns, text="Дублировать как новый", command=duplicate).pack(fill="x", pady=2)
    ttk.Button(btns, text="Добавить иконку (копию)", command=new_icon).pack(fill="x", pady=2)

    def reload_all():
        g.load()
        refresh(filt.get())
        cur["i"] = None
        if tree.get_children():
            first = tree.get_children()[0]
            tree.selection_set(first)
            tree.focus(first)
            load_unit(int(first))
        data.clear()
        data.update(g.load_nupl())
        refresh_nupl()

    def do_reset():
        nonlocal icon_cache
        if not messagebox.askyesno("Сброс", "Перечитать PANZEQUP.EQP, TACICONS.SHP и NUPL с диска?\n"
                                            "Несохранённые правки в форме и в списке покупок будут потеряны."):
            return
        icon_cache = g.ensure_icons()
        reload_all()

    def do_rollback():
        nonlocal icon_cache
        orig_pairs = [(g.eqp_path, g.eqp_path + ".orig"), (g.shp_path, g.shp_path + ".orig")]
        bak_pairs = [(g.eqp_path, g.eqp_path + ".bak"), (g.shp_path, g.shp_path + ".bak")]
        has_orig = all(os.path.exists(src) for _, src in orig_pairs)
        has_bak = all(os.path.exists(src) for _, src in bak_pairs)
        if not has_orig and not has_bak:
            messagebox.showerror("Откат", "Не найдены ни .orig, ни .bak")
            return
        if has_orig:
            ans = messagebox.askyesnocancel(
                "Откат",
                "Да — вернуть исходные файлы (.orig, самый первый вариант).\n"
                "Нет — вернуть последнее сохранение (.bak).\n"
                "Отмена — ничего не делать.")
            if ans is None:
                return
            if ans and not has_orig or (not ans and not has_bak):
                messagebox.showerror("Откат", "Нужный набор бэкапов не найден")
                return
            pairs = orig_pairs if ans else bak_pairs
        else:
            if not messagebox.askyesno("Откат", "Вернуть предыдущее сохранение (.bak)?"):
                return
            pairs = bak_pairs
        for target, src in pairs:
            shutil.copy2(target, target + ".before_rollback")
            shutil.copy2(src, target)
        g.load()
        icon_cache = g.ensure_icons()
        reload_all()

    row2 = ttk.Frame(right)
    row2.pack(fill="x", pady=(4, 0))
    ttk.Button(row2, text="Сброс", command=do_reset).pack(side="left", expand=True, fill="x", padx=(0, 3))
    ttk.Button(row2, text="Откат к .bak", command=do_rollback).pack(side="left", expand=True, fill="x", padx=(3, 0))
    ttk.Label(right, text="Предел движка: %d юнитов" % LIMIT, foreground="#555").pack(anchor="w", pady=6)

    prev_box = ttk.LabelFrame(right, text="Иконка")
    prev_box.pack(fill="both", expand=True, pady=(4, 0))
    prev = ttk.Label(prev_box, text="нет данных", anchor="center")
    prev.pack(fill="both", expand=True, padx=4, pady=4)
    ttk.Button(prev_box, text="Заменить из BMP…", command=lambda: import_bmp(False)).pack(fill="x", padx=4, pady=(0, 2))
    ttk.Button(prev_box, text="Добавить из BMP…", command=lambda: import_bmp(True)).pack(fill="x", padx=4, pady=(0, 4))

    def update_preview(*_):
        i = cur["i"]
        if i is None:
            return
        try:
            idx = int(float(vars_["IM"].get()))
        except (ValueError, KeyError):
            idx = g.get(i, "IM")
        img = bmp_photo(os.path.join(icon_cache, "ico%04d.bmp" % (idx + 1)), 3) if icon_cache else None
        if img is None:
            total = " из %d" % g.shp_count if g.shp_count else ""
            prev.configure(image="", text="иконка #%d%s\nнет данных" % (idx, total))
            prev.image = None
        else:
            prev.configure(image=img, text="")
            prev.image = img

    def import_bmp(as_new):
        nonlocal icon_cache
        i = cur["i"]
        if i is None:
            messagebox.showinfo("Импорт", "Сначала выберите юнит в списке.")
            return
        try:
            idx = int(float(vars_["IM"].get()))
        except (ValueError, KeyError):
            idx = g.get(i, "IM")
        path = filedialog.askopenfilename(title="Иконка BMP 60×50",
                                          filetypes=[("BMP", "*.bmp"), ("Все файлы", "*.*")])
        if not path:
            return
        try:
            new_idx = g.import_icon(idx, path, append=as_new)
        except Exception as ex:
            messagebox.showerror("Импорт", str(ex))
            return
        if as_new:
            g.set(i, "IM", new_idx)
            g.save()
        g.load()
        refresh(filt.get())
        load_unit(i)
        update_preview()
        messagebox.showinfo("Импорт", "Готово: иконка #%d.\nБэкап: %s.bak" % (new_idx, os.path.basename(g.shp_path)))

    for event in ("<KeyRelease>", "<<Increment>>", "<<Decrement>>", "<FocusOut>"):
        vars_["IM"].bind(event, update_preview)

    # ---------- вкладка NUPL ----------
    tab2 = ttk.Frame(nb)
    nb.add(tab2, text="Список покупок (NUPL)")
    data = g.load_nupl()
    top = ttk.Frame(tab2)
    top.pack(fill="x", padx=6, pady=6)
    country = tk.StringVar(value=list(data)[0] if data else "")
    cls = tk.StringVar(value=NUPL_CLASSES[0])
    ttk.Label(top, text="Страна").pack(side="left")
    cb_country = ttk.Combobox(top, textvariable=country, values=list(data), state="readonly", width=20)
    cb_country.pack(side="left", padx=4)
    ttk.Label(top, text="Класс").pack(side="left")
    cb_cls = ttk.Combobox(top, textvariable=cls, values=NUPL_CLASSES, state="readonly", width=18)
    cb_cls.pack(side="left", padx=4)

    state = {"dirty": False}

    ttk.Label(tab2, text="«Добавить» берёт юнит, выделенный на вкладке «Юниты». "
                        "«Убрать» удаляет выделенный в списке ниже.",
              foreground="#666").pack(fill="x", padx=8, pady=(0, 2))
    ttk.Label(tab2, textvariable=sel_lbl, foreground="#004080").pack(fill="x", padx=8, pady=(0, 4))

    lb = tk.Listbox(tab2, height=18)
    lb.pack(fill="both", expand=True, padx=6)

    status = tk.StringVar(value="")
    ttk.Label(tab2, textvariable=status, foreground="#a00000").pack(fill="x", padx=8)

    def mark_dirty(flag=True):
        state["dirty"] = flag
        status.set("Есть несохранённые правки NUPL — нажмите «Записать NUPL.TXT» "
                   "(только файл) или «Применить в PANZER.EXE» (файл + патч игры)." if flag else "")

    def refresh_nupl():
        lb.delete(0, "end")
        for uid in data.get(country.get(), {}).get(cls.get(), []):
            lb.insert("end", "%03X  %s" % (uid, g.name(uid)))

    cb_country.bind("<<ComboboxSelected>>", lambda e: refresh_nupl())
    cb_cls.bind("<<ComboboxSelected>>", lambda e: refresh_nupl())
    country.trace_add("write", lambda *a: refresh_nupl())
    cls.trace_add("write", lambda *a: refresh_nupl())
    refresh_nupl()

    def add_nupl():
        sel = tree.selection()
        if not sel:
            messagebox.showinfo("NUPL", "Сначала выделите юнит на вкладке «Юниты».")
            return
        uid = int(sel[0])
        lst = data.setdefault(country.get(), {}).setdefault(cls.get(), [])
        if uid in lst:
            pos = lst.index(uid)
            lb.selection_clear(0, "end")
            lb.selection_set(pos)
            lb.see(pos)
            messagebox.showinfo("NUPL", "Этот юнит уже есть в списке.")
            return
        lst.append(uid)
        refresh_nupl()
        lb.selection_clear(0, "end")
        lb.selection_set("end")
        lb.see("end")
        mark_dirty()

    def del_nupl():
        s = lb.curselection()
        if not s:
            return
        data[country.get()][cls.get()].pop(s[0])
        refresh_nupl()
        mark_dirty()

    def save_only():
        g.save_nupl(data)
        mark_dirty(False)
        messagebox.showinfo("NUPL", "Файл записан:\n%s" % g.nupl_file())

    def apply_exe():
        if not messagebox.askyesno("NUPL", "Пропатчить PANZER.EXE по текущему списку?\n"
                                           "Перед этим будет создан PANZER.EXE.bak"):
            return
        try:
            g.save_nupl(data)
            g.apply_nupl(g.nupl_file())
        except Exception as ex:
            messagebox.showerror("NUPL", str(ex))
            return
        mark_dirty(False)
        messagebox.showinfo("NUPL", "PANZER.EXE пропатчен.\nБэкап: PANZER.EXE.bak")

    bb = ttk.Frame(tab2)
    bb.pack(fill="x", padx=6, pady=6)
    ttk.Button(bb, text="Добавить выбранный юнит", command=add_nupl).pack(side="left")
    ttk.Button(bb, text="Убрать", command=del_nupl).pack(side="left", padx=4)
    ttk.Button(bb, text="Записать NUPL.TXT", command=save_only).pack(side="left", padx=4)
    ttk.Button(bb, text="Применить в PANZER.EXE", command=apply_exe).pack(side="left", padx=4)

    nb.bind("<<NotebookTabChanged>>", lambda e: refresh_nupl())

    def on_close():
        if state["dirty"]:
            ans = messagebox.askyesnocancel("Выход", "В NUPL есть несохранённые правки.\n"
                                                     "Сохранить NUPL.TXT перед выходом?")
            if ans is None:
                return
            if ans:
                g.save_nupl(data)
        win.destroy()

    win.protocol("WM_DELETE_WINDOW", on_close)
    if start_tab:
        nb.select(start_tab)

    if tree.get_children():
        first = tree.get_children()[1] if len(tree.get_children()) > 1 else tree.get_children()[0]
        tree.selection_set(first)
        tree.focus(first)
        tree.see(first)
        on_select()
    win.mainloop()


def asset_path(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, "assets", name)


def gui_single(root):
    """Одностраничный редактор: правки копятся в памяти, запись — одной кнопкой."""
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog

    g = Game(root)
    try:
        icon_cache = g.ensure_icons()
    except Exception:
        icon_cache = None
    data = g.load_nupl()

    win = tk.Tk()
    win.title("ZedPG1 — Panzer General unit editor")
    win.geometry("1520x900")
    try:
        win.iconbitmap(asset_path("pg_editor.ico"))
    except Exception:
        pass

    state = {"units": False, "icons": False, "nupl": False, "added": set()}
    cur = {"i": None}
    vars_ = {}

    top = ttk.Frame(win)
    top.pack(fill="x", padx=8, pady=(8, 4))
    filt = tk.StringVar()
    ttk.Label(top, text="Поиск:").pack(side="left")
    ttk.Entry(top, textvariable=filt, width=44).pack(side="left", padx=6)
    limit_lbl = ttk.Label(top, text="")
    limit_lbl.pack(side="right")

    body = ttk.Frame(win)
    body.pack(fill="both", expand=True, padx=8)
    body.columnconfigure(0, weight=1)
    body.rowconfigure(0, weight=1)

    left = ttk.Frame(body)
    left.grid(row=0, column=0, sticky="nsew")
    right = ttk.Frame(body, width=620)
    right.grid(row=0, column=1, sticky="ns", padx=(8, 0))

    holder = ttk.Frame(left)
    holder.pack(fill="both", expand=True)
    cols = ("i", "name", "cls", "cost", "icon")
    tree = ttk.Treeview(holder, columns=cols, show="headings", height=26)
    for c, w, t in zip(cols, (50, 260, 130, 60, 60), ("#", "Имя", "Класс", "Цена", "Иконка")):
        tree.heading(c, text=t)
        tree.column(c, width=w, anchor="w")
    vsb = ttk.Scrollbar(holder, orient="vertical", command=tree.yview)
    hsb = ttk.Scrollbar(holder, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
    holder.rowconfigure(0, weight=1)
    holder.columnconfigure(0, weight=1)
    tree.grid(row=0, column=0, sticky="nsew")
    vsb.grid(row=0, column=1, sticky="ns")
    hsb.grid(row=1, column=0, sticky="ew")

    # ---------- форма ----------
    form = ttk.Frame(right)
    form.pack(fill="x")
    form.columnconfigure(1, weight=1)
    form.columnconfigure(3, weight=1)

    def field(label, key, factory, row, col, span=1):
        ttk.Label(form, text=label, width=16).grid(row=row, column=col, sticky="w")
        w = factory(form)
        w.grid(row=row, column=col + 1, columnspan=span, sticky="ew", padx=(0, 10))
        if key:
            vars_[key] = w
        return w

    field("Name", "name", lambda p: ttk.Entry(p), 0, 0, span=3)
    au_var = tk.IntVar()
    field("Class", "class", lambda p: ttk.Combobox(p, values=CLASSES, state="readonly"), 1, 0)
    ttk.Checkbutton(form, text="Air unit", variable=au_var).grid(row=1, column=2, columnspan=2, sticky="w", padx=(10, 0))

    STATS = [("SA", "Soft Attack"), ("HA", "Hard Attack"), ("AA", "Air Attack"), ("NA", "Naval Attack"),
             ("GD", "Ground Defence"), ("AD", "Air Defence"), ("CD", "Close Defence"), ("TF", "Bombard Acc."),
             ("IN", "Initiative"), ("RA", "Range"), ("SP", "Spotting"), ("MA", "Movement"),
             ("FU", "Fuel"), ("AM", "Ammo"), ("CO", "Cost")]
    for idx, (k, label) in enumerate(STATS):
        w = 4 if k in ("SA", "HA", "AA", "NA", "GD", "AD", "CD", "TF", "IN", "RA", "SP") else 5
        field(label, k, lambda p, w=w: ttk.Spinbox(p, from_=0, to=255, width=w),
              2 + idx // 2, (idx % 2) * 2)

    base = 2 + (len(STATS) + 1) // 2
    field("Release year", "RY", lambda p: ttk.Spinbox(p, from_=30, to=60, width=4), base, 0)
    field("Obsolete year", "LY", lambda p: ttk.Spinbox(p, from_=30, to=60, width=4), base, 2)
    field("Release month", "RM", lambda p: ttk.Spinbox(p, from_=1, to=12, width=4), base + 1, 0)
    field("Target Type", "TT", lambda p: ttk.Combobox(p, values=TARGET, state="readonly", width=12), base + 1, 2)
    field("Movement Type", "MT", lambda p: ttk.Combobox(p, values=MOVE, state="readonly", width=12), base + 2, 0)
    field("Transport", "TC", lambda p: ttk.Combobox(p, values=TRANSPORT, state="readonly", width=12), base + 2, 2)

    ttk.Button(right, text="Дублировать как новый", command=lambda: duplicate()).pack(fill="x", pady=(8, 4))

    # ---------- иконка ----------
    icon_box = ttk.LabelFrame(right, text="Иконка")
    icon_box.pack(fill="both", expand=False, pady=(2, 4))
    prev = ttk.Label(icon_box, text="нет данных", anchor="center", width=26)
    prev.pack(fill="x", pady=4)
    irow = ttk.Frame(icon_box)
    irow.pack(fill="x", padx=6)
    ttk.Label(irow, text="Icon").pack(side="left")
    icon_entry = ttk.Spinbox(irow, from_=0, to=4095, width=5)
    icon_entry.pack(side="left", padx=(4, 10))
    vars_["IM"] = icon_entry
    ttk.Label(irow, text="60×50, фон RGB 255.225.225", foreground="#666").pack(side="left")
    brow = ttk.Frame(icon_box)
    brow.pack(fill="x", padx=6, pady=(6, 6))
    ttk.Button(brow, text="Заменить из BMP…", command=lambda: import_bmp(False)).pack(side="left", expand=True, fill="x", padx=(0, 3))
    ttk.Button(brow, text="Добавить из BMP…", command=lambda: import_bmp(True)).pack(side="left", expand=True, fill="x", padx=(3, 0))

    # ---------- NUPL ----------
    nupl_box = ttk.LabelFrame(right, text="Список покупок (NUPL)")
    nupl_box.pack(fill="both", expand=True, pady=(2, 4))
    nrow = ttk.Frame(nupl_box)
    nrow.pack(fill="x", padx=6, pady=(4, 2))
    country = tk.StringVar(value=list(data)[0] if data else "")
    cls = tk.StringVar(value=NUPL_CLASSES[0])
    ttk.Label(nrow, text="Страна").pack(side="left")
    cb_country = ttk.Combobox(nrow, textvariable=country, values=list(data), state="readonly", width=16)
    cb_country.pack(side="left", padx=(4, 8))
    ttk.Label(nrow, text="Класс").pack(side="left")
    cb_cls = ttk.Combobox(nrow, textvariable=cls, values=NUPL_CLASSES, state="readonly", width=15)
    cb_cls.pack(side="left", padx=4)

    sel_lbl = tk.StringVar(value="выбранный юнит: —")
    ttk.Label(nupl_box, textvariable=sel_lbl, foreground="#004080").pack(fill="x", padx=6)

    nlist = ttk.Frame(nupl_box)
    nlist.pack(fill="both", expand=True, padx=6, pady=(2, 4))
    lb = tk.Listbox(nlist, height=6)
    lsb = ttk.Scrollbar(nlist, orient="vertical", command=lb.yview)
    lb.configure(yscrollcommand=lsb.set)
    lb.pack(side="left", fill="both", expand=True)
    lsb.pack(side="left", fill="y")

    nbtn = ttk.Frame(nupl_box)
    nbtn.pack(fill="x", padx=6, pady=(0, 6))
    ttk.Button(nbtn, text="Убрать", command=lambda: del_nupl()).pack(side="left", expand=True, fill="x", padx=(0, 3))
    ttk.Button(nbtn, text="Добавить выбранный юнит", command=lambda: add_nupl()).pack(side="left", expand=True, fill="x", padx=(3, 0))

    # ---------- нижняя панель ----------
    info = ttk.Frame(win)
    info.pack(fill="x", padx=8, pady=(0, 2))
    ttk.Label(info, text="Папка игры:", foreground="#555").pack(side="left")
    ttk.Label(info, text=os.path.abspath(root), foreground="#004080").pack(side="left", padx=(4, 12))
    files_txt = "файлы: %s, %s, %s" % (
        os.path.basename(g.eqp_path),
        os.path.basename(g.shp_path) if g.shp_path else "нет SHP",
        os.path.basename(g.exe_path) if g.exe_path else "нет EXE")
    ttk.Label(info, text=files_txt, foreground="#777").pack(side="left")

    def open_folder():
        try:
            os.startfile(os.path.abspath(root))
        except Exception as ex:
            messagebox.showerror("Папка", str(ex))

    def tools_report():
        lines = []
        for name in ("DOSBox.exe", "UNSHP.EXE", "MAKSHP.EXE", "CWSDPMI.EXE", "NUPLIT.EXE"):
            p = g.find_tool(name)
            lines.append("%-12s %s" % (name, p) if p else "%-12s НЕ НАЙДЕН" % name)
        report = "Игра: %s\n\n%s" % (os.path.abspath(root), "\n".join(lines))
        if messagebox.askyesno("Инструменты", report + "\n\nУказать путь к DOSBox вручную?"):
            p = filedialog.askopenfilename(title="DOSBox.exe",
                                           filetypes=[("DOSBox", "DOSBox.exe"), ("EXE", "*.exe")])
            if p:
                saved = g.save_config({"dosbox": p})
                messagebox.showinfo("Инструменты", "DOSBox: %s\n%s" %
                                    (p, ("Сохранено в " + saved) if saved else "Не удалось сохранить настройку"))

    ttk.Button(info, text="Инструменты…", command=tools_report).pack(side="right", padx=(0, 6))
    ttk.Button(info, text="Открыть папку", command=open_folder).pack(side="right")

    bottom = ttk.Frame(win)
    bottom.pack(fill="x", padx=8, pady=8)
    status = tk.StringVar(value="")
    ttk.Button(bottom, text="Сброс", command=lambda: do_reset()).pack(side="left")
    ttk.Label(bottom, textvariable=status, foreground="#a00000").pack(side="left", padx=12)
    ttk.Button(bottom, text="Записать всё", command=lambda: do_commit()).pack(side="right")

    # ---------- логика ----------
    def update_status():
        items = [name for key, name in (("units", "юниты"), ("icons", "иконки"), ("nupl", "NUPL")) if state[key]]
        status.set("К записи: " + ", ".join(items) if items else "Изменений нет")
        limit_lbl.configure(text="Юнитов: %d / покупаемых до %d / потолок %d    Иконок: %s"
                            % (len(g.recs), LIMIT, MAX_UNITS, g.shp_count if g.shp_count is not None else "?"))

    def refresh(text=""):
        tree.delete(*tree.get_children())
        for i in range(1, len(g.recs)):
            nm = g.name(i)
            if text and text.lower() not in nm.lower():
                continue
            c = CLASSES[g.get(i, "class")] if g.get(i, "class") < len(CLASSES) else "?"
            tree.insert("", "end", iid=str(i), values=(i, nm, c, g.get(i, "CO"), g.get(i, "IM")))
        update_status()

    def load_unit(i):
        vars_["name"].delete(0, "end")
        vars_["name"].insert(0, g.name(i))
        for k in ("class", "TT", "MT", "TC"):
            idx = g.get(i, k)
            src = {"class": CLASSES, "TT": TARGET, "MT": MOVE, "TC": TRANSPORT}[k]
            vars_[k].current(idx if idx < len(src) else 0)
        for k in ("SA", "HA", "AA", "NA", "GD", "AD", "CD", "TF", "IN", "RA", "SP",
                  "MA", "FU", "AM", "CO", "IM", "RM", "RY", "LY"):
            vars_[k].delete(0, "end")
            vars_[k].insert(0, str(g.get(i, k)))
        au_var.set(1 if g.get(i, "AU") else 0)
        update_preview()

    def flush_form():
        i = cur["i"]
        if i is None:
            return True
        before = bytes(g.recs[i])
        try:
            g.set_name(i, vars_["name"].get())
        except ValueError as ex:
            messagebox.showerror("Имя", str(ex))
            return False
        for k in ("class", "TT", "MT", "TC"):
            g.set(i, k, vars_[k].current())
        for k in ("SA", "HA", "AA", "NA", "GD", "AD", "CD", "TF", "IN", "RA", "SP",
                  "MA", "FU", "AM", "CO", "IM", "RM", "RY", "LY"):
            g.set(i, k, int(float(vars_[k].get() or 0)))
        g.set(i, "AU", 1 if au_var.get() else 0)
        if bytes(g.recs[i]) != before:
            state["units"] = True
            update_status()
        return True

    def on_select(event=None):
        s = tree.selection()
        if not s:
            return
        i = int(s[0])
        if cur["i"] is not None and cur["i"] != i and not flush_form():
            return
        cur["i"] = i
        load_unit(i)
        sel_lbl.set("выбранный юнит: #%d %s" % (i, g.name(i)))

    def update_preview(*_):
        i = cur["i"]
        if i is None:
            return
        try:
            idx = int(float(icon_entry.get()))
        except (ValueError, tk.TclError):
            idx = g.get(i, "IM")
        img = bmp_photo(os.path.join(icon_cache, "ico%04d.bmp" % (idx + 1)), 2) if icon_cache else None
        if img is None:
            total = " из %d" % g.shp_count if g.shp_count else ""
            prev.configure(image="", text="иконка #%d%s\nнет данных" % (idx, total))
            prev.image = None
        else:
            prev.configure(image=img, text="")
            prev.image = img

    def import_bmp(as_new):
        nonlocal icon_cache
        if cur["i"] is None:
            messagebox.showinfo("Импорт", "Сначала выберите юнит.")
            return
        try:
            idx = int(float(icon_entry.get()))
        except (ValueError, tk.TclError):
            idx = g.get(cur["i"], "IM")
        path = filedialog.askopenfilename(title="Иконка BMP 60×50",
                                          filetypes=[("BMP", "*.bmp"), ("Все файлы", "*.*")])
        if not path:
            return
        try:
            new_idx = g.stage_icon(idx, path, append=as_new)
        except Exception as ex:
            messagebox.showerror("Импорт", str(ex))
            return
        icon_cache = g.ensure_icons()
        if as_new:
            g.set(cur["i"], "IM", new_idx)
            icon_entry.delete(0, "end")
            icon_entry.insert(0, str(new_idx))
        state["icons"] = True
        update_status()
        update_preview()
        messagebox.showinfo("Иконка", "Иконка #%d подготовлена.\nОна попадёт в файл при нажатии «Записать всё»." % new_idx)

    def duplicate():
        if cur["i"] is None:
            return
        if not flush_form():
            return
        if len(g.recs) >= MAX_UNITS:
            messagebox.showerror("Предел", "Достигнут проверенный потолок %d юнитов — дальше игра падает." % MAX_UNITS)
            return
        g.recs.append(bytearray(g.recs[cur["i"]]))
        new = len(g.recs) - 1
        g.set_name(new, (g.name(cur["i"]) + "-new")[:NAME_LEN])
        state["units"] = True
        state["added"].add(new)
        refresh(filt.get())
        tree.selection_set(str(new))
        tree.focus(str(new))
        tree.see(str(new))
        on_select()
        messagebox.showinfo("Юнит", "Добавлен #%d.%s" % (new, "" if new < LIMIT else
                            "\n\nОн выше предела покупки (%d): в NUPL его добавить нельзя, только в сценарий." % LIMIT))

    def refresh_nupl():
        lb.delete(0, "end")
        for uid in data.get(country.get(), {}).get(cls.get(), []):
            lb.insert("end", "%03X  %s" % (uid, g.name(uid)))

    def add_nupl():
        s = tree.selection()
        if not s:
            messagebox.showinfo("NUPL", "Выделите юнит в списке слева.")
            return
        uid = int(s[0])
        if uid >= LIMIT:
            messagebox.showinfo("NUPL", "Юнит #%d выше предела покупки (%d): покупать его нельзя.\n"
                                        "Такие юниты существуют только для сценариев." % (uid, LIMIT))
            return
        lst = data.setdefault(country.get(), {}).setdefault(cls.get(), [])
        if uid in lst:
            pos = lst.index(uid)
            lb.selection_clear(0, "end")
            lb.selection_set(pos)
            lb.see(pos)
            messagebox.showinfo("NUPL", "Этот юнит уже есть в списке.")
            return
        lst.append(uid)
        refresh_nupl()
        lb.selection_clear(0, "end")
        lb.selection_set("end")
        lb.see("end")
        state["nupl"] = True
        update_status()

    def del_nupl():
        s = lb.curselection()
        if not s:
            return
        data[country.get()][cls.get()].pop(s[0])
        refresh_nupl()
        state["nupl"] = True
        update_status()

    def do_reset():
        nonlocal icon_cache
        if any(state[k] for k in ("units", "icons", "nupl")):
            if not messagebox.askyesno("Сброс", "Отменить все изменения этого сеанса?"):
                return
        stamp = os.path.join(root, "ICONS", "build.txt")
        if os.path.exists(stamp):
            os.remove(stamp)
        g.load()
        icon_cache = g.ensure_icons(force=True)
        data.clear()
        data.update(g.load_nupl())
        state["units"] = state["icons"] = state["nupl"] = False
        state["added"].clear()
        cur["i"] = None
        refresh(filt.get())
        if tree.get_children():
            first = tree.get_children()[0]
            tree.selection_set(first)
            tree.focus(first)
            on_select()
        update_status()

    def do_commit():
        nonlocal icon_cache
        if not flush_form():
            return
        dirty = [k for k in ("units", "icons", "nupl") if state[k]]
        if not dirty:
            messagebox.showinfo("Запись", "Изменений нет.")
            return
        missing = []
        if state["added"]:
            present = {u for c in data.values() for lst in c.values() for u in lst}
            missing = sorted(i for i in state["added"] if i not in present)
        msg = "Будет записано:\n"
        if state["units"]:
            msg += "• юниты: %d записей в PANZEQUP.EQP\n" % len(g.recs)
        if state["icons"]:
            msg += "• иконки: %d образов в TACICONS.SHP\n" % (g.shp_count or 0)
        if state["nupl"]:
            msg += "• список покупок и патч PANZER.EXE\n"
        if missing:
            msg += "\nВнимание: юниты %s не внесены в NUPL — покупать их будет нельзя.\n" % missing
        msg += "\nБудут созданы резервные копии *_N.bak. Продолжить?"
        if not messagebox.askyesno("Запись", msg):
            return
        made = []
        if state["nupl"]:
            over = sorted({u for c in data.values() for lst in c.values() for u in lst if u >= LIMIT})
            if over:
                for c in data.values():
                    for k in list(c):
                        c[k] = [u for u in c[k] if u < LIMIT]
                messagebox.showwarning("NUPL", "Юниты %s исключены из магазина: они выше предела %d,\n"
                                                "покупать их нельзя — только ставить в сценариях." % (over, LIMIT))
        try:
            if state["units"]:
                made.append(os.path.basename(g.backup(g.eqp_path)))
                g.write_eqp()
            if state["icons"]:
                made.append(os.path.basename(g.commit_icons()))
            if state["nupl"]:
                made.append(os.path.basename(g.backup(g.exe_path)))
                g.save_nupl(data)
                g.apply_nupl(g.nupl_file())
        except Exception as ex:
            messagebox.showerror("Запись", "%s\n\nУже созданные копии: %s" % (ex, ", ".join(made) or "нет"))
            return
        state["units"] = state["icons"] = state["nupl"] = False
        state["added"].clear()
        g.load()
        icon_cache = g.ensure_icons(force=True)
        data.clear()
        data.update(g.load_nupl())
        refresh(filt.get())
        update_status()
        messagebox.showinfo("Запись", "Готово.\n\nСозданы резервные копии:\n" + "\n".join(made))

    def on_close():
        if any(state[k] for k in ("units", "icons", "nupl")):
            if not messagebox.askyesno("Выход", "Есть незаписанные изменения. Выйти без записи?"):
                return
        win.destroy()

    filt.trace_add("write", lambda *a: refresh(filt.get()))
    tree.bind("<<TreeviewSelect>>", on_select)
    for ev in ("<KeyRelease>", "<<Increment>>", "<<Decrement>>", "<FocusOut>"):
        icon_entry.bind(ev, update_preview)
    cb_country.bind("<<ComboboxSelected>>", lambda e: refresh_nupl())
    cb_cls.bind("<<ComboboxSelected>>", lambda e: refresh_nupl())
    country.trace_add("write", lambda *a: refresh_nupl())
    cls.trace_add("write", lambda *a: refresh_nupl())
    win.protocol("WM_DELETE_WINDOW", on_close)

    refresh_nupl()
    refresh()
    if tree.get_children():
        first = tree.get_children()[0]
        tree.selection_set(first)
        tree.focus(first)
        on_select()
    update_status()
    win.mainloop()


def app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def default_root():
    base = app_dir()
    for cand in (os.path.join(base, "_edited"), base, os.path.join(base, "..", "_edited"), os.path.join(base, "..")):
        cand = os.path.abspath(cand)
        if find_ci(cand, "DAT", "PANZEQUP.EQP"):
            return cand
    return base


if __name__ == "__main__":
    try:
        if len(sys.argv) >= 3 and sys.argv[1] == "--check":
            check(sys.argv[2])
        else:
            root = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else default_root()
            tab = 0
            if "--tab" in sys.argv:
                try:
                    tab = int(sys.argv[sys.argv.index("--tab") + 1])
                except (ValueError, IndexError):
                    tab = 0
            try:
                Game(root)
            except SystemExit:
                import tkinter as tk
                from tkinter import filedialog
                pick = tk.Tk()
                pick.withdraw()
                chosen = filedialog.askdirectory(title="Папка Panzer General (где лежат DAT и EXE)")
                pick.destroy()
                if not chosen:
                    raise SystemExit(1)
                root = chosen
            gui_single(root)
    except Exception:
        import traceback
        log = os.path.join(app_dir(), "pgedit_crash.log")
        try:
            with open(log, "w", encoding="utf-8") as fh:
                fh.write(traceback.format_exc())
        except OSError:
            pass
        raise
