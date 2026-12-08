"""Name any MPC file from its bytes, not its extension, and show what it holds.

    python -I -X utf8 mpcinfo.py FILE              its format, what it holds, the first bytes marked
    python -I -X utf8 mpcinfo.py DIR...            a count per format, and files whose extension says otherwise
    python -I -X utf8 mpcinfo.py --plain PATH...   TSV: path, format, summary, what the extension claims if different

Reads gzip/ACVS, ZIP, XML, JSON, MIDI, RIFF, Inno Setup installers and the old machines' binaries.
Formats: docs/formats.md, docs/anatomy.html.
"""
import gzip
import json
import os
import re
import struct
import sys
import xml.etree.ElementTree as ET
import zipfile
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import term as T  # noqa: E402

CAP = 64 << 20   # the most of a gzip this reads back (a gzip bomb stops here)

ACVS_KINDS = {"SerialisableTrackData": ".xty / .xtd", "SerialisableInstrumentData": ".xid",
              "SerialisableInsertStripData": ".xfx", "SerialisableProjectData": ".xpj"}
DAMAGED = (ValueError, KeyError, ET.ParseError, zipfile.BadZipFile, struct.error, IndexError, AttributeError,
           TypeError, EOFError, zlib.error, OSError)


class Info:
    def __init__(self, fmt, family, summary=""):
        self.fmt, self.family, self.summary = fmt, family, summary
        self.facts, self.tree, self.spans = [], [], []


def gunzip(raw):
    with gzip.GzipFile(fileobj=__import__("io").BytesIO(raw)) as d:
        return d.read(CAP)


def fx_name(e):
    """an insert's plugin name and preset: {"plugin": {"description": {"name"} (value0 in 3.3), "presetName"}}"""
    p = e.get("plugin", e) if isinstance(e, dict) else {}
    d = p.get("description")
    return str(((d.get("name") or d.get("value0")) if isinstance(d, dict) else d) or p.get("name") or "?"), str(p.get("presetName", ""))


def acvs(text):
    """the five header lines and the JSON, or None"""
    lines = text.split("\n", 5)
    if len(lines) < 6 or lines[0] != "ACVS":
        return None
    return lines[1:5], json.loads(lines[5])


def sniff_acvs(raw):
    parsed = acvs(gunzip(raw).decode("utf-8", "replace"))
    if parsed is None:
        return Info("gzip", "gzip", "not ACVS")
    head, doc = parsed
    version, kind, _, platform = head
    d = doc.get("data", doc)
    fmt = ACVS_KINDS.get(kind, "ACVS " + kind)
    i = Info(fmt, "gzip + ACVS")
    i.facts += [("written by", "MPC %s on %s" % (version, platform)), ("holds", kind)]
    i.spans = [(0, 1, "gzip magic"), (2, 2, "deflate"), (3, 3, "flags")]
    if kind == "SerialisableTrackData":
        p = d.get("program", {})
        ptype = p.get("type")
        zones = p.get("drum", {}).get("instruments", [])
        if ptype == 1:
            i.fmt = ".xty"
            osc = sum(1 for z in zones for l in z.get("layersv", []) if l.get("oscillatorMode"))
            i.summary = "keygroup track %r, %d zones, %d oscillator layers" % (d.get("name"), len(zones), osc)
        else:
            i.fmt = ".xtd"
            i.summary = "drum track %r" % d.get("name")
        samples = d.get("samples", [])
        i.tree = [(0, T.ink(repr(d.get("name")), bold=True)), (1, "program " + T.dim("type %s, %d zones" % (ptype, len(zones))))]
        if samples:
            i.tree.append((1, "samples " + T.dim("%d" % len(samples))))
            for s in samples[:6]:
                i.tree.append((2, T.dim(s.get("name", "") if isinstance(s, dict) else str(s))))
            if len(samples) > 6:
                i.tree.append((2, T.faint("... %d more" % (len(samples) - 6))))
        ins = p.get("mixable", {}).get("inserts", {}).get("effects", [])
        if ins:
            i.tree.append((1, "inserts " + T.dim(", ".join(fx_name(e)[0] for e in ins))))
    elif kind == "SerialisableInstrumentData":
        links = sum(1 for m in d.get("modLinks", []) if isinstance(m, dict) and m.get("link.source"))
        i.summary = "pad partial (how a pad plays, no samples)"
        i.facts.append(("mod links", "%d in use" % links))
    elif kind == "SerialisableInsertStripData":
        fx = d.get("inserts", {}).get("effects", [])
        i.summary = "FX rack, %d effects" % len(fx)
        i.tree = [(0, T.ink("rack", bold=True))] + [(1, n + "  " + T.dim(pre)) for n, pre in map(fx_name, fx)]
    elif kind == "SerialisableProjectData":
        i.summary = "project, data version %s" % d.get("version", "?")
    else:
        i.summary = kind
    return i


def sniff_zip(path):
    z = zipfile.ZipFile(path)
    names = z.namelist()
    exts = {}
    for n in names:
        e = os.path.splitext(n)[1].lower() or "(none)"
        exts[e] = exts.get(e, 0) + 1
    man = next((n for n in names if os.path.basename(n).lower() == "expansion.xml"), None)
    i = Info(".xpn" if man else "ZIP", "ZIP")
    i.spans = [(0, 3, "PK local header")]
    if man:
        r = ET.fromstring(z.read(man))
        title = r.findtext("title") or "?"
        i.summary = "expansion %r, %d files" % (title, len(names))
        i.facts += [("title", title), ("by", r.findtext("manufacturer") or "?"), ("identifier", r.findtext("identifier") or "?")]
    else:
        i.summary = "%d files, no Expansion.xml" % len(names)
    i.facts.append(("inside", ", ".join("%d %s" % (n, e) for e, n in sorted(exts.items(), key=lambda x: -x[1]))))
    return i


def sniff_xml(path, raw):
    r = ET.fromstring(raw)
    tag = r.tag
    if tag == "MPCVObject" and r.find("InsertEffectStrip") is not None:
        fx = [x.findtext("Name") for x in r.find("InsertEffectStrip") if x.findtext("Name")]
        i = Info(".xfx", "XML", "FX rack, older XML form, %d effects" % len(fx))
        i.tree = [(0, T.ink("rack", bold=True))] + [(1, n) for n in fx]
        return i
    if tag == "MPCVObject":
        p = r.find("Program")
        ptype = p.get("type") if p is not None else "?"
        insts = p.findall("Instruments/Instrument") if p is not None else []
        used = [n for n in insts if any((s.text or "").strip() for s in n.iter("SampleName"))]
        samples = sorted({(s.text or "").strip() for s in r.iter("SampleName") if (s.text or "").strip()})
        i = Info(".xpm", "XML")
        i.spans = [(0, 4, "<?xml")]
        i.summary = "%s program %r, %d of %d pads/zones used, %d samples" % (ptype, p.findtext("ProgramName") if p is not None else "?",
                                                                          len(used), len(insts), len(samples))
        i.facts += [("file version", r.findtext("Version/File_Version") or "?"), ("written by", "%s %s" % (r.findtext("Version/Application") or "",
                                                                                                         r.findtext("Version/Application_Version") or ""))]
        ins = [x.findtext("Name") for x in p.findall("./*") if x.tag.startswith("Insert") and x.findtext("Name")] if p is not None else []
        if ins:
            i.facts.append(("inserts", ", ".join(ins)))
        i.tree = [(0, T.ink(p.findtext("ProgramName") or "?", bold=True) if p is not None else "?")] + \
                 [(1, T.dim(s)) for s in samples[:8]] + ([(1, T.faint("... %d more" % (len(samples) - 8)))] if len(samples) > 8 else [])
        return i
    if tag == "expansion":
        i = Info("Expansion.xml", "XML", "expansion %r" % (r.findtext("title") or "?"))
        i.facts += [("identifier", r.findtext("identifier") or "?"), ("version", r.findtext("version") or "?"),
                    ("layout", "standalone (<local/>)" if r.find("local") is not None else "installed (directory %s)" % r.findtext("directory"))]
        return i
    if tag == "pluginstate":
        pl = r.find("PLUGIN")
        i = Info(".xpl", "XML", "preset for %s" % (pl.get("name") if pl is not None else "?"))
        if pl is not None:
            i.facts += [("plugin", "%s by %s" % (pl.get("name"), pl.get("manufacturer"))), ("uid", pl.get("uid"))]
        st, st64 = r.findtext("state"), r.findtext("state64")
        if st:
            i.facts.append(("state", "%s bytes, JUCE base64 (xpl.py reads it)" % st.split(".", 1)[0]))
        elif st64:
            i.facts.append(("state", "%d bytes, <state64> base64 (xpl.py shows it)" % (len(st64.strip()) * 3 // 4 - st64.strip().count("="))))
        return i
    if tag == "Project" or tag.endswith("Project"):
        return Info(".xpj", "XML", "project")
    return Info("XML <%s>" % tag, "XML", "not an MPC file this knows")


def sniff_json(raw):
    d = json.loads(raw)
    key = next(iter(d)) if isinstance(d, dict) and d else ""
    if key == "pattern":
        ev = d["pattern"].get("events", [])
        i = Info(".mpcpattern", "JSON", "%d events" % len(ev))
        return i
    if key == "articulation":
        a = d["articulation"]
        return Info(".articulation", "JSON", "%r, %d hits%s" % (a.get("name"), len(a.get("hits", [])), ", looped" if a.get("looped") else ""))
    if key == "progression":
        p = d["progression"]
        ch = p.get("chords", [])
        i = Info(".progression", "JSON", "%r in %s %s, %d chords" % (p.get("name"), p.get("rootNote"), p.get("scale"), len(ch)))
        i.tree = [(0, T.ink(p.get("name", "?"), bold=True))] + [(1, "%-8s %s" % (c.get("name"), T.dim(" ".join(map(str, c.get("notes", [])))))) for c in ch]
        return i
    return Info("JSON", "JSON", "top key %r" % key)


def sniff_midi(raw):
    fmt_, ntrk, div = struct.unpack(">HHH", raw[8:14])
    names, i_ = [], 14
    while i_ + 8 <= len(raw) and raw[i_:i_ + 4] == b"MTrk":
        n = struct.unpack(">I", raw[i_ + 4:i_ + 8])[0]
        m = re.search(rb"\xff\x03(.)", raw[i_ + 8:i_ + 8 + n], re.S)
        if m:
            k = raw.index(m.group(0), i_ + 8)
            names.append(raw[k + 3:k + 3 + m.group(1)[0]].decode("latin-1").strip("\0 "))
        else:
            names.append("")
        i_ += 8 + n
    i = Info(".sxq / .mid", "Standard MIDI File", "type %d, %d tracks, %d ticks a beat" % (fmt_, ntrk, div))
    i.spans = [(0, 3, "MThd"), (8, 9, "type"), (10, 11, "tracks"), (12, 13, "ticks a beat")]
    if names:
        i.tree = [(0, T.ink("tracks", bold=True))] + [(1, n or T.faint("(no name)")) for n in names[:10]]
        if len(names) > 10:
            i.tree.append((1, T.faint("... %d more" % (len(names) - 10))))
    return i


def sniff_wav(raw):
    ch = {}
    i_ = 12
    while i_ + 8 <= len(raw):
        cid, n = raw[i_:i_ + 4], struct.unpack("<I", raw[i_ + 4:i_ + 8])[0]
        ch[cid.decode("latin-1")] = (i_ + 8, n)
        i_ += 8 + n + (n & 1)
    i = Info(".wav", "RIFF WAVE")
    i.spans = [(0, 3, "RIFF"), (8, 11, "WAVE")]
    if "fmt " in ch:
        o, _ = ch["fmt "]
        tag, nch, rate, _, _, bits = struct.unpack("<HHIIHH", raw[o:o + 16])
        frames = ch["data"][1] // max(1, nch * bits // 8) if "data" in ch else 0
        i.summary = "%d Hz, %d-bit, %s, %.2f s" % (rate, bits, {1: "mono", 2: "stereo"}.get(nch, "%d ch" % nch), frames / max(1, rate))
    i.facts.append(("chunks", " ".join(k.strip() for k in ch)))
    if "atem" in ch:
        o, n = ch["atem"]
        try:
            a = json.loads(raw[o:o + n].rstrip(b"\0"))
            sl = a.get("value0", {}).get("defaultSlice", {})
            i.facts.append(("atem", "the MPC's own chunk: slices and loop as JSON (end %s)" % sl.get("End", "?")))
        except ValueError:
            i.facts.append(("atem", "the MPC's own chunk"))
    return i


def sniff_exe(raw):
    if b"rDlPtS\xcd\xe6\xd7\x7b\x0b\x2a" in raw:
        i = Info("installer", "MZ", "Inno Setup installer: innounpack.py unpacks it")
    elif b"Inno Setup" in raw:
        i = Info("Windows program", "MZ", "an Inno Setup program with no setup data (an uninstaller?)")
    else:
        i = Info("Windows program", "MZ", "not an Inno Setup installer")
    i.spans = [(0, 1, "MZ")]
    return i


def sniff_old(path, raw, n):
    if raw[4:20] == b"MPC1000 PGM 1.00":
        names = []
        for p in range(64):
            for l in range(4):
                o = 24 + p * 164 + l * 24
                s = raw[o:o + 16].split(b"\0", 1)[0].decode("latin-1")
                if s:
                    names.append(s)
        i = Info(".PGM", "MPC1000 / 2500 program", "%d layers used, %d samples" % (len(names), len(set(names))))
        i.spans = [(0, 1, "file size"), (4, 19, "magic")]
        return i
    if n >= 38 and raw[0] == 1 and raw[1] < 5:
        nch = raw[21] + 1
        frames = struct.unpack("<I", raw[26:30])[0]
        for hdr in (38, 42):
            if hdr + frames * nch * 2 == n:
                i = Info(".snd", "MPC2000 sound", "%r, %s, %d frames, %d-byte header" % (raw[2:18].decode("latin-1").rstrip(),
                                                                                          "stereo" if nch == 2 else "mono", frames, hdr))
                i.spans = [(0, 0, "valid"), (1, 1, "type"), (2, 17, "name"), (21, 21, "channels"), (26, 29, "frames")]
                return i
    if raw[:4] == b"S80p":
        return Info(".50s", "MPC500 program", "not taken apart yet")
    return None


def whole(path):
    with open(path, "rb") as f:
        return f.read()


def sniff(path):
    try:
        n = os.path.getsize(path)
        if n == 0:
            return Info("empty", "-", "0 bytes")
        with open(path, "rb") as f:
            raw = f.read(min(n, 16 << 20))
        head = raw[:8]
        if head[:2] == b"\x1f\x8b":
            return sniff_acvs(raw if n <= len(raw) else whole(path))
        if head[:4] == b"PK\x03\x04":
            return sniff_zip(path)
        if head[:4] == b"MThd":
            return sniff_midi(raw)
        if head[:4] == b"RIFF" and raw[8:12] == b"WAVE":
            return sniff_wav(raw)
        if head[:2] == b"MZ":
            return sniff_exe(raw)
        if head.startswith(b"idska32"):
            return Info("installer slice", "Inno Setup", "a -N.bin slice: give innounpack.py the .exe beside it")
        txt = raw.lstrip(b"\xef\xbb\xbf \t\r\n")
        if txt[:1] == b"<":
            return sniff_xml(path, raw if n <= len(raw) else whole(path))
        if txt[:1] == b"{":
            return sniff_json(raw)
        old = sniff_old(path, raw, n)
        if old:
            return old
    except DAMAGED as e:
        return Info("damaged?", "unreadable", "%s: %s" % (type(e).__name__, e))
    return Info("unknown", "?", "not an MPC file this knows")


def expected(path):
    """formats the extension claims"""
    e = os.path.splitext(path)[1].lower()
    return {".xtd": ".xtd", ".xty": ".xty", ".xid": ".xid", ".xfx": ".xfx", ".xpm": ".xpm", ".xpn": ".xpn", ".xpl": ".xpl",
            ".xpj": ".xpj", ".sxq": ".sxq / .mid", ".mid": ".sxq / .mid", ".wav": ".wav", ".snd": ".snd",
            ".mpcpattern": ".mpcpattern", ".articulation": ".articulation", ".progression": ".progression"}.get(e)


def lies(path, i):
    """what the extension claims, when the bytes say otherwise"""
    claim = expected(path)
    if not claim or claim == i.fmt or i.fmt in ("empty", "damaged?") or {claim, i.fmt} <= {".xty", ".xtd"}:
        return None
    return claim


def one(path):
    i = sniff(path)
    n = os.path.getsize(path)
    T.header("mpcinfo", "what this file is")
    print("  " + T.red(i.fmt, bold=True) + "  " + T.dim(i.family) + "  " + T.faint(T.size(n)))
    print("  " + T.ink(os.path.basename(path)))
    if i.summary:
        print("  " + i.summary)
    print()
    claim = lies(path, i)
    if claim:
        T.say("the extension says %s" % claim, "warn")
        print()
    if i.facts:
        T.kv(i.facts)
        print()
    if i.tree:
        T.tree(i.tree)
        print()
    with open(path, "rb") as f:
        T.hexdump(f.read(32), i.spans)
    print()


def scan(paths, plain):
    files = []                                       # (the root it was found under, the file)
    for p in paths:
        if os.path.isdir(p):
            for d, subs, fs in os.walk(p):
                subs.sort()
                files += [(p, os.path.join(d, f)) for f in sorted(fs)]
        else:
            files.append((None, p))
    if plain:
        for _, f in files:
            i = sniff(f)
            print("%s\t%s\t%s\t%s" % (f, i.fmt, i.summary, lies(f, i) or ""))
        return
    T.header("mpcinfo", "what these files are")
    seen, odd = {}, []
    for root, f in T.progress(files, "Reading", unit=" files"):
        i = sniff(f)
        k = seen.setdefault(i.fmt, [0, 0])
        k[0] += 1
        k[1] += os.path.getsize(f)
        claim = lies(f, i)
        if claim:
            odd.append((os.path.relpath(f, root) if root else f, claim, i.fmt))
    print()
    total = sum(v[0] for v in seen.values())
    rows = []
    for fmt, (cnt, sz) in sorted(seen.items(), key=lambda x: -x[1][0]):
        rows.append([T.red(fmt) if fmt not in ("unknown", "damaged?") else T.warn(fmt), str(cnt), T.bar(cnt / total, 20), T.dim(T.size(sz))])
    T.table(rows, ["format", "files", "", "size"])
    print()
    if odd:
        T.say("%d %s not what %s extension says" % (len(odd), "file is" if len(odd) == 1 else "files are", "its" if len(odd) == 1 else "their"), "warn")
        for f, claim, got in odd[:12]:
            print("    " + T.dim(f) + "  " + claim + " " + T.g("arrow") + " " + T.red(got))
        if len(odd) > 12:
            print("    " + T.faint("... %d more (--plain lists them all)" % (len(odd) - 12)))
        print()


def main(argv):
    plain = "--plain" in argv
    paths = [a for a in argv if a != "--plain"]
    if not paths or any(a.startswith("-") for a in paths):
        print(__doc__)
        return 2
    missing = [p for p in paths if not os.path.exists(p)]
    if missing:
        T.say("no such file: " + ", ".join(missing), "bad")
        return 1
    if len(paths) == 1 and os.path.isfile(paths[0]) and not plain:
        one(paths[0])
    else:
        scan(paths, plain)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
