"""Read MPC programs (.xpm) and make drum kits from WAVs.

    python -I -X utf8 xpm.py show FILE.xpm                            the pads as the MPC lays them out, in colour
    python -I -X utf8 xpm.py kit TEMPLATE.xpm OUT.xpm WAV|DIR...      a drum program, one WAV a pad from A01

An .xpm is XML: <MPCVObject>, <Version>, one <Program type="Drum|Keygroup|Audio|Plugin"> with 128 <Instrument>s
(a pad each in a drum program), 4 <Layer>s each. A layer names its sample without the extension; the .wav sits
beside the program. <ProgramPads...> holds the pad colours as JSON, <PadNoteMap> each pad's note.

kit: TEMPLATE is a drum program the MPC saved. WAV n goes on pad n, layer 1; other layers and pads are emptied; the
WAVs are copied beside OUT.xpm; other pad settings stay the template's. A DIR gives its WAVs in name order. Nothing
is written if a target exists. Untried on an MPC.
"""
import glob
import json
import os
import re
import shutil
import struct
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import term as T  # noqa: E402

BANKS = "ABCDEFGH"


def load(path):
    try:
        tree = ET.parse(path)
    except OSError as e:
        raise SystemExit("%s: %s" % (path, e.strerror))
    except ET.ParseError:
        raise SystemExit("%s: not XML" % path)
    root = tree.getroot()
    if root.tag != "MPCVObject" or root.find("Program") is None:
        raise SystemExit("%s: not an MPC program (root <%s>)" % (path, root.tag))
    return tree


def save(tree, path):
    """as MPC 3 writes it: CRLF between elements, LF inside the pad JSON, &quot; in text, JUCE's empty elements"""
    ET.indent(tree, "  ")
    body = ET.tostring(tree.getroot(), encoding="unicode")
    body = re.sub(r"<(?!QLinkAssignments )([\w.-]+) />", r"<\1></\1>", body).replace(" />", "/>")
    body = re.sub(r">([^<]*)<", lambda m: ">" + m.group(1).replace('"', "&quot;") + "<", body)
    text = '<?xml version="1.0" encoding="UTF-8"?>\r\n\r\n' + re.sub(r"\n(?= *<)", "\r\n", body) + "\r\n"
    with open(path, "xb") as f:
        f.write(text.encode("utf-8"))


def pad_colours(program):
    node = next((c for c in program if c.tag.startswith("ProgramPads")), None)
    if node is None or not (node.text or "").strip():
        return {}
    d = json.loads(node.text)
    pads = next(iter(d.values())).get("pads", {})
    return {int(k[5:]): v for k, v in pads.items() if k.startswith("value")}


def pad_label(i):
    """instrument index 0..127 as the MPC names the pad: A01..H16"""
    return "%s%02d" % (BANKS[i // 16], i % 16 + 1)


def layers(inst):
    return list(inst.iter("Layer"))


def sample(inst):
    return next(((l.findtext("SampleName") or "").strip() for l in layers(inst) if (l.findtext("SampleName") or "").strip()), "")


def show(path):
    p = load(path).getroot().find("Program")
    insts = p.findall("Instruments/Instrument")
    notes = {int(n.get("number")) - 1: int(n.findtext("Note") or 0) for n in p.findall("PadNoteMap/PadNote")}
    cols = pad_colours(p)
    T.header("xpm", "the pads")
    print("  " + T.red(p.findtext("ProgramName") or "?", bold=True) + "  " + T.dim("%s program" % p.get("type")))
    print()
    if p.get("type") != "Drum":
        rows = []
        for k, inst in enumerate(insts):
            ss = [s for s in ((l.findtext("SampleName") or "").strip() for l in layers(inst)) if s]
            if ss:
                rows.append([T.red("zone %d" % (k + 1)), "%s..%s" % (inst.findtext("LowNote"), inst.findtext("HighNote")), T.dim(", ".join(ss))])
        if rows:
            T.table(rows, ["zone", "keys", "samples"])
        else:
            T.say("no samples", "dot")
        print()
        return
    cell = 22
    for b in range(8):
        if not any(sample(i) for i in insts[b * 16:(b + 1) * 16]):
            continue
        print("  " + T.dim("bank ") + T.red(BANKS[b], bold=True))
        for row in (12, 8, 4, 0):          # the MPC's grid: pad 1 bottom left, 16 top right
            top, bot = [], []
            for c in range(4):
                k = b * 16 + row + c
                name = sample(insts[k])
                rgb = cols.get(k, 0)
                rgb = ((rgb >> 16) & 255, (rgb >> 8) & 255, rgb & 255)
                sw = T.swatch(rgb) if name and rgb != (0, 0, 0) else T.faint(T.g("swatch") if name else "  ")
                top.append(T.pad(sw + " " + (T.ink(pad_label(k)) if name else T.faint(pad_label(k))) + " " + T.dim(str(notes.get(k, ""))), cell))
                short = name.split("-")[-1] if name else ""
                bot.append(T.pad("   " + (T.ink(short[:cell - 4]) if name else T.faint(T.g("dot"))), cell))
            print("  " + "".join(top))
            print("  " + "".join(bot))
        print()


def frames(path):
    """a WAV's length in frames, from its fmt and data chunks (any PCM or float width)"""
    with open(path, "rb") as f:
        raw = f.read()
    if raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
        raise SystemExit("%s: not a WAV" % path)
    i, block, data = 12, 0, 0
    while i + 8 <= len(raw):
        cid, n = raw[i:i + 4], struct.unpack("<I", raw[i + 4:i + 8])[0]
        if cid == b"fmt " and i + 22 <= len(raw):
            block = struct.unpack("<H", raw[i + 20:i + 22])[0]
        elif cid == b"data":
            data = n
        i += 8 + n + (n & 1)
    if not block:
        raise SystemExit("%s: a WAV with no usable fmt chunk" % path)
    return data // block


def wav_list(args):
    out = []
    for a in args:
        if os.path.isdir(a):
            out += sorted(os.path.join(a, f) for f in os.listdir(a) if f.lower().endswith(".wav"))
        elif os.path.isfile(a):
            out.append(a)
        elif any(c in a for c in "*?["):
            out += sorted(glob.glob(a))
        else:
            raise SystemExit("no such file: %s" % a)
    if not out:
        raise SystemExit("no WAVs given")
    return out


def kit(template, out, args):
    wavs = wav_list(args)
    if os.path.exists(out):
        raise SystemExit("%s exists: not overwriting" % out)
    if len(wavs) > 128:
        raise SystemExit("a program has 128 pads; %d WAVs given" % len(wavs))
    dest = os.path.dirname(os.path.abspath(out))
    names = [os.path.basename(w) for w in wavs]
    if len({n.casefold() for n in names}) != len(names):
        raise SystemExit("two WAVs share a file name; they would land on the same path beside the program")
    copies = [(w, os.path.join(dest, n)) for w, n in zip(wavs, names)
              if os.path.normcase(os.path.abspath(w)) != os.path.normcase(os.path.join(dest, n))]
    there = [t for _, t in copies if os.path.exists(t)]
    if there:
        raise SystemExit("%s exists: not overwriting" % there[0])
    lengths = [frames(w) for w in wavs]
    tree = load(template)
    p = tree.getroot().find("Program")
    if p.get("type") != "Drum":
        raise SystemExit("%s: the template must be a drum program" % template)
    T.header("xpm", "a drum kit from WAVs")
    p.find("ProgramName").text = os.path.splitext(os.path.basename(out))[0]
    insts = p.findall("Instruments/Instrument")
    for k in T.progress(range(len(insts)), "Laying out pads", unit=" pads"):
        for j, l in enumerate(layers(insts[k])):
            on = k < len(wavs) and j == 0
            for tag, v in (("Active", "True" if on else "False"), ("SampleName", os.path.splitext(names[k])[0] if on else ""),
                           ("SampleFile", ""), ("SampleStart", 0), ("SampleEnd", 0), ("SliceStart", 0),
                           ("SliceEnd", lengths[k] if on else 0), ("VelStart", 0), ("VelEnd", 127),
                           ("TuneCoarse", 0), ("TuneFine", 0), ("Volume", "1.000000")):
                if l.find(tag) is not None:
                    l.find(tag).text = str(v)
    os.makedirs(dest, exist_ok=True)
    for w, t in T.progress(copies, "Copying samples", unit=" files"):
        shutil.copy2(w, t)
    save(tree, out)
    T.say("wrote %s" % T.ink(out), "ok")
    print()
    for k, n in enumerate(names):
        print("    " + T.red(pad_label(k)) + "  " + T.dim(n))
    print()
    T.say("untried on an MPC", "warn")
    print()


def main(argv):
    if len(argv) == 2 and argv[0] == "show":
        show(argv[1])
    elif len(argv) >= 4 and argv[0] == "kit":
        kit(argv[1], argv[2], argv[3:])
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
