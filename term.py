"""The toolkit's look in a terminal: colour, a header, steps that tick, progress bars, trees, tables, hex.

Colour and redrawing only on a terminal; piped output is plain text. NO_COLOR turns colour off and wins;
FORCE_COLOR (not 0) turns it on when piped.
"""
import os
import shutil
import sys
import time

OUT = sys.stdout


def _vt():
    """a Windows console speaks ANSI only once asked to"""
    if os.name != "nt" or not OUT.isatty():
        return
    import ctypes
    k = ctypes.windll.kernel32
    h = k.GetStdHandle(-11)
    mode = ctypes.c_uint32()
    if k.GetConsoleMode(h, ctypes.byref(mode)):
        k.SetConsoleMode(h, mode.value | 0x0004)


TTY = OUT.isatty()
COLOR = "NO_COLOR" not in os.environ and (TTY or os.environ.get("FORCE_COLOR", "0") not in ("", "0"))
UNI = (getattr(OUT, "encoding", "") or "").lower().replace("-", "") in ("utf8", "utf_8")
_vt()

# the palette: MPC red leads, everything else stays quiet
RED, PINK, AMBER, GREEN, CYAN, VIOLET = (255, 59, 82), (255, 128, 150), (240, 176, 64), (110, 200, 130), (90, 190, 210), (160, 130, 255)
INK, DIM, FAINT = (225, 222, 215), (140, 137, 130), (85, 83, 80)

G = {   # glyphs, and their ASCII stand-ins
    "ok": ("✓", "+"), "bad": ("✗", "x"), "step": ("›", ">"), "dot": ("·", "."), "bar": ("▌", "|"),
    "full": ("█", "#"), "part": (" ▏▎▍▌▋▊▉", " ........"), "empty": ("░", "-"),
    "tee": ("├─", "|-"), "elbow": ("└─", "`-"), "pipe": ("│ ", "| "), "arrow": ("→", "->"),
    "swatch": ("██", "[]"), "warn": ("▲", "!"),
}


def g(name):
    return G[name][0 if UNI else 1]


def paint(text, fg=None, bold=False, dim=False, bg=None):
    if not COLOR:
        return str(text)
    codes = []
    if bold:
        codes.append("1")
    if dim:
        codes.append("2")
    if fg:
        codes.append("38;2;%d;%d;%d" % fg)
    if bg:
        codes.append("48;2;%d;%d;%d" % bg)
    return "\x1b[%sm%s\x1b[0m" % (";".join(codes), text) if codes else str(text)


def red(t, **k): return paint(t, RED, **k)
def dim(t): return paint(t, DIM)
def faint(t): return paint(t, FAINT)
def ok(t): return paint(t, GREEN)
def warn(t): return paint(t, AMBER)
def ink(t, **k): return paint(t, INK, **k)


def visible(s):
    """the printed width of a string that may carry colour codes"""
    import re
    return len(re.sub(r"\x1b\[[0-9;]*m", "", s))


def pad(s, w):
    return s + " " * max(0, w - visible(s))


def width():
    return shutil.get_terminal_size((100, 24)).columns


def header(tool, what):
    """  ▌mpc-toolbox › tool  what it does"""
    print()
    print(" " + red(g("bar")) + faint("mpc-toolbox ") + red(g("step")) + " " + ink(tool, bold=True) + "  " + dim(what))
    print()


def say(text, mark="step", colour=None):
    m = {"step": paint(g("step"), DIM), "ok": ok(g("ok")), "bad": red(g("bad")), "warn": warn(g("warn")), "dot": faint(g("dot"))}[mark]
    print("  " + m + " " + (paint(text, colour) if colour else text))


class step:
    """with step("Reading drive") as s: ... ; s.done("3 found") ticks the line; an exception crosses it out"""
    def __init__(self, text):
        self.text, self.note = text, ""

    def __enter__(self):
        if TTY:
            OUT.write("  " + paint(g("step"), DIM) + " " + self.text + dim(" ...") + "\r")
            OUT.flush()
        return self

    def done(self, note=""):
        self.note = note

    def __exit__(self, kind, *_):
        clear()
        if kind:
            say(self.text, "bad")
        else:
            say(self.text + ("  " + dim(self.note) if self.note else ""), "ok")
        return False


def clear():
    if TTY:
        OUT.write("\r" + " " * (width() - 1) + "\r")


def bar(frac, w=28):
    """a bar with eighth-block resolution"""
    frac = min(1.0, max(0.0, frac))
    cells = frac * w
    full = int(cells)
    eighth = int((cells - full) * 8) if full < w else 0
    part = G["part"][0 if UNI else 1][eighth] if eighth else ""
    rest = w - full - (1 if part else 0)
    return red(g("full") * full + part) + faint(g("empty") * rest)


class progress:
    """for x in progress(items, "Scanning"): ... draws a bar that redraws in place on a terminal"""
    def __init__(self, items, label, total=None, unit=""):
        self.items, self.label, self.unit = items, label, unit
        self.total = total if total is not None else len(items)
        self.n, self.note, self.t0, self.last = 0, "", time.monotonic(), 0.0

    def draw(self, final=False):
        if not TTY:
            return
        now = time.monotonic()
        if not final and now - self.last < 0.05:
            return
        self.last = now
        f = self.n / self.total if self.total else 1.0
        head = "  %s %s " % (paint(g("step"), DIM), self.label)
        count = dim(" %3d%%  %d/%d%s" % (f * 100, self.n, self.total, self.unit))
        room = width() - 1 - visible(head) - visible(count)
        w = max(0, min(28, room))
        room -= w + 2
        note = dim("  " + self.note[:room]) if room > 4 else ""
        OUT.write("\r" + head + (bar(f, w) if w >= 4 else "") + count + note + "\x1b[K")
        OUT.flush()

    def __iter__(self):
        try:
            for x in self.items:
                yield x
                self.n += 1
                self.draw()
        finally:
            clear()
        say("%s  %s" % (self.label, dim("%d%s in %.1f s" % (self.n, self.unit, time.monotonic() - self.t0))), "ok")


def _more(rows, i, d):
    """does another row at depth d follow row i before the tree climbs above d?"""
    for r in rows[i + 1:]:
        if r[0] < d:
            return False
        if r[0] == d:
            return True
    return False


def tree(rows):
    """rows of (depth, text), depth 0 the root: drawn with branch lines"""
    for i, (d, text) in enumerate(rows):
        lead = "".join(faint(g("pipe")) + " " if _more(rows, i, k) else "   " for k in range(1, d))
        branch = "" if d == 0 else faint(g("tee") if _more(rows, i, d) else g("elbow")) + " "
        print("  " + lead + branch + text)


def table(rows, head=None, gap=2):
    """columns sized to their widest cell; head in the dim colour"""
    allr = ([head] if head else []) + rows
    ws = [max(visible(str(r[c])) for r in allr if c < len(r)) for c in range(max(len(r) for r in allr))]
    if head:
        print("  " + (" " * gap).join(pad(dim(str(h).upper()), ws[c]) for c, h in enumerate(head)).rstrip())
    for r in rows:
        print("  " + (" " * gap).join(pad(str(v), ws[c]) for c, v in enumerate(r)).rstrip())


def kv(pairs):
    """aligned key: value lines"""
    w = max((len(k) for k, _ in pairs), default=0)
    for k, v in pairs:
        print("  " + dim(k.rjust(w)) + "  " + str(v))


HEX_TINTS = [RED, AMBER, CYAN, VIOLET, GREEN, PINK]


def hexdump(data, spans=(), per=16, base=0):
    """bytes with named spans tinted: spans are (start, end inclusive, name); a key line follows"""
    tint = {}
    for k, (a, b, _) in enumerate(spans):
        for i in range(a, b + 1):
            tint[i] = HEX_TINTS[k % len(HEX_TINTS)]
    for row in range(0, len(data), per):
        chunk = data[row: row + per]
        hx = " ".join(paint("%02x" % v, tint.get(row + i)) if tint.get(row + i) else faint("%02x" % v) for i, v in enumerate(chunk))
        asc = "".join(paint(chr(v) if 32 <= v < 127 else ".", tint.get(row + i)) if tint.get(row + i)
                      else faint(chr(v) if 32 <= v < 127 else ".") for i, v in enumerate(chunk))
        print("  " + dim("%06x" % (base + row)) + "  " + hx + "   " * (per - len(chunk)) + "  " + asc)
    if spans:
        print("  " + "  ".join(paint(g("swatch")[0] if UNI else "#", HEX_TINTS[k % len(HEX_TINTS)]) + " " + dim(n) for k, (_, _, n) in enumerate(spans)))


def swatch(rgb):
    return paint(g("swatch"), rgb) if COLOR else "[]"


def size(n):
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return ("%d %s" % (n, u)) if u == "B" else ("%.1f %s" % (n, u))
        n /= 1024.0
