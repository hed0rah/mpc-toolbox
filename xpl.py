"""Read and write MPC plugin presets (.xpl): show them, set values, make random variations.

    python -I -X utf8 xpl.py show FILE.xpl                          the plugin and every parameter
    python -I -X utf8 xpl.py set IN.xpl OUT.xpl NAME=VALUE...       a copy with those values changed
    python -I -X utf8 xpl.py vary IN.xpl OUTDIR [-n 8] [--amount 0.2] [--seed 1] [--keep NAME,NAME]
                                                                    n copies, every 0..1 value (switches too) moved
                                                                    at random by up to amount; --keep holds some

An .xpl is XML, <pluginstate>: a <PLUGIN> line and the plugin's state in <state> (JUCE base64, xty.py decodes it)
or <state64> (standard base64); the state forms are in docs/formats.md. AIR and Qubiq values have no names: NAME
is the position, from 1. Qubiq (<state64>) is shown, not written. Untried on an MPC.
"""
import base64
import json
import math
import os
import random
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import term as T  # noqa: E402
import xty  # noqa: E402

PARAM = re.compile(r'<param id="([^"]*)" value="([^"]*)"/>')
STATE = re.compile(r"<(state|state64)>([^<]+)</\1>")


class State:
    """a decoded state: its form, its parameters in order, and how to write it back"""
    def __init__(self, raw, b64=False):
        self.raw, self.prefix, self.params = raw, b"", []
        if b64:
            self.form = "state64"
            j, _ = json.JSONDecoder().raw_decode(raw[8:].decode("utf-8", "replace"))
            self.params = [(str(k + 1), float(v)) for k, v in enumerate(j.get("params", []))]
        elif raw[:1] == b"\x01" and self._list():
            self.form = "list"
        elif raw[:4] == b"VC2!" or (raw[:4] == b"ACVS" and raw[8:12] == b"VC2!"):
            self.form = "acvs" if raw[:4] == b"ACVS" else "vc2"
            self.prefix = raw[:8] if self.form == "acvs" else b""
            o = len(self.prefix)
            n = struct.unpack_from("<I", raw, o + 4)[0]
            self.xml = raw[o + 8:o + 8 + n].decode("utf-8")
            self.params = [(k, float(v)) for k, v in PARAM.findall(self.xml)]
        elif self._air():
            self.form = "air"
        else:
            self.form = "binary"

    def _air(self):
        """[ACVS, u32] then the name padded to 64, u32, u32 count, count x f32"""
        o = 8 if self.raw[:4] == b"ACVS" else 0
        h = o + 72
        if len(self.raw) < h or not self.raw[o:o + 1].isalpha():
            return False
        n = struct.unpack_from("<I", self.raw, h - 4)[0]
        if h + 4 * n != len(self.raw):
            return False
        self.prefix = self.raw[:h]
        self.params = [(str(k + 1), v) for k, v in enumerate(struct.unpack_from("<%df" % n, self.raw, h))]
        return True

    def _list(self):
        try:
            n = struct.unpack_from("<Q", self.raw, 1)[0]
            i, out = 9, []
            for _ in range(n):
                L = struct.unpack_from("<Q", self.raw, i)[0]
                name = self.raw[i + 8:i + 8 + L].decode("utf-8")
                i += 8 + L
                out.append((name, struct.unpack_from("<f", self.raw, i)[0]))
                i += 4
        except (struct.error, UnicodeDecodeError):
            return False
        if i != len(self.raw):
            return False
        self.params = out
        return True

    @property
    def writable(self):
        return self.form in ("list", "vc2", "acvs", "air")

    def encode(self, values):
        """the state with values (name -> float) put in"""
        if self.form == "list":
            b = bytearray(b"\x01" + struct.pack("<Q", len(self.params)))
            for name, v in self.params:
                nb = name.encode("utf-8")
                b += struct.pack("<Q", len(nb)) + nb + struct.pack("<f", values.get(name, v))
            return bytes(b)
        if self.form == "air":
            return self.prefix + b"".join(struct.pack("<f", values.get(k, v)) for k, v in self.params)
        def put(m):
            k = m.group(1)
            return '<param id="%s" value="%s"/>' % (k, repr(float(values[k])) if k in values else m.group(2))
        x = PARAM.sub(put, self.xml).encode("utf-8")
        return self.prefix + b"VC2!" + struct.pack("<I", len(x)) + x + b"\0"


def load(path):
    try:
        with open(path, encoding="utf-8", newline="") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise SystemExit("%s: %s" % (path, e.strerror if isinstance(e, OSError) else "not UTF-8 text"))
    m = STATE.search(text)
    pl = re.search(r"<PLUGIN([^>]*)/?>", text)
    if not m or not pl or "<pluginstate" not in text:
        raise SystemExit("%s: not a plugin preset" % path)
    plugin = dict(re.findall(r'(\w+)="([^"]*)"', pl.group(1)))
    b64 = m.group(1) == "state64"
    try:
        raw = base64.b64decode(m.group(2)) if b64 else xty.decode_state(m.group(2))
        return text, m, plugin, State(raw, b64)
    except (ValueError, IndexError, struct.error):
        raise SystemExit("%s: the state does not decode" % path)


def write(text, m, st, values, out):
    body = text[:m.start(2)] + xty.encode_state(st.encode(values)) + text[m.end(2):]
    with open(out, "x", encoding="utf-8", newline="") as f:
        f.write(body)


def show(path):
    text, m, plugin, st = load(path)
    T.header("xpl", "a plugin preset")
    print("  " + T.red(os.path.splitext(os.path.basename(path))[0], bold=True) + "  " + T.dim("for ") +
          T.ink(plugin.get("name", "?")) + T.dim(" by %s" % plugin.get("manufacturer", "?")))
    T.kv([("uid", plugin.get("uid", "?")), ("state", "%d bytes, %s form" % (len(st.raw), st.form))])
    print()
    if st.form == "binary":
        T.say("a layout this does not know; the first bytes:", "warn")
        T.hexdump(st.raw[:64])
        print()
        return
    w = max((len(k or "(no name)") for k, _ in st.params), default=0)
    for k, v in st.params:
        meter = T.bar(v, 20) if 0.0 <= v <= 1.0 else T.faint(" " * 20)
        print("  " + T.dim((k or "(no name)").rjust(w)) + "  " + meter + "  " + T.ink("%.4g" % v))
    print()


def number(s, what):
    try:
        v = float(s)
    except ValueError:
        raise SystemExit("%s: not a number: %r" % (what, s))
    if not math.isfinite(v):
        raise SystemExit("%s: must be finite" % what)
    return v


def parse_sets(st, pairs):
    if not st.writable:
        raise SystemExit("a %s state is not written by this tool" % st.form)
    names = {k for k, _ in st.params}
    values = {}
    for p in pairs:
        k, eq, v = p.partition("=")
        if not eq:
            raise SystemExit("expected NAME=VALUE, got %r" % p)
        if k not in names:
            raise SystemExit("no parameter %r; the preset has: %s" % (k, ", ".join(k for k, _ in st.params)))
        values[k] = number(v, k)
    return values


def vary(argv):
    src, outdir, rest = argv[0], argv[1], argv[2:]
    opt = {"-n": "8", "--amount": "0.2", "--seed": "1", "--keep": ""}
    while rest:
        if rest[0] not in opt or len(rest) < 2:
            print(__doc__)
            return 2
        opt[rest[0]] = rest[1]
        rest = rest[2:]
    n, amt = number(opt["-n"], "-n"), number(opt["--amount"], "--amount")
    if n != int(n) or not 1 <= n <= 999:
        raise SystemExit("-n: a whole number, 1 to 999")
    seed = int(number(opt["--seed"], "--seed"))
    text, m, plugin, st = load(src)
    if not st.writable:
        raise SystemExit("a %s state is not written by this tool: nothing to vary" % st.form)
    keep = {k for k in opt["--keep"].split(",") if k}
    unknown = keep - {k for k, _ in st.params}
    if unknown:
        raise SystemExit("--keep: no parameter %s" % ", ".join(sorted(unknown)))
    stem = re.sub(r"^\d+-", "", os.path.splitext(os.path.basename(src))[0])
    outs = [os.path.join(outdir, "%s Var %02d.xpl" % (stem, k + 1)) for k in range(int(n))]
    there = [o for o in outs if os.path.exists(o)]
    if there:
        raise SystemExit("%s exists: not overwriting" % there[0])
    if os.path.exists(outdir) and not os.path.isdir(outdir):
        raise SystemExit("%s is a file, not a folder" % outdir)
    os.makedirs(outdir, exist_ok=True)
    rng = random.Random(seed)
    T.header("xpl", "variations on %s" % stem)
    for out in T.progress(outs, "Varying", unit=" presets"):
        values = {name: min(1.0, max(0.0, v + rng.uniform(-amt, amt)))
                  for name, v in st.params if name not in keep and 0.0 <= v <= 1.0}
        write(text, m, st, values, out)
    print()
    for out in outs:
        print("    " + T.red(T.g("ok")) + " " + T.dim(os.path.basename(out)))
    print()
    T.say("untried on an MPC", "warn")
    print()
    return 0


def main(argv):
    if len(argv) == 2 and argv[0] == "show":
        show(argv[1])
    elif len(argv) >= 4 and argv[0] == "set":
        if os.path.exists(argv[2]):
            raise SystemExit("%s exists: not overwriting" % argv[2])
        text, m, plugin, st = load(argv[1])
        values = parse_sets(st, argv[3:])
        os.makedirs(os.path.dirname(argv[2]) or ".", exist_ok=True)
        write(text, m, st, values, argv[2])
        T.header("xpl", "a preset with new values")
        old = dict(st.params)
        for k, v in values.items():
            print("  " + T.dim(k) + "  " + "%.4g" % old[k] + " " + T.g("arrow") + " " + T.red("%.4g" % v))
        print()
        T.say("wrote " + T.ink(argv[2]), "ok")
        print()
    elif len(argv) >= 3 and argv[0] == "vary":
        return vary(argv[1:])
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
