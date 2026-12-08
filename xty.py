"""Read and write MPC keygroup tracks (.xty); decode plugin states. Format: docs/formats.md.

    python -I -X utf8 xty.py dump FILE...                 zones and layers
    python -I -X utf8 xty.py state FILE...                the plugin states in an .xpl, .xfx, .xtd or .xty, decoded
    python -I -X utf8 xty.py template SRC.xty OUT.json    a template from a keygroup .xty of your own

From Python: osc() and zone() describe sounds, build(name, zones, template) returns a document, save(path, doc)
writes it. Nothing is overwritten.
"""
import base64
import copy
import gzip
import json
import os
import re
import sys
import zlib

HEADER = "ACVS\n3.9.0.20\nSerialisableTrackData\njson\nWindows\n"
NOTE = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

# oscillatorType: 11 of the 13 model names in MPC 3.exe, numbered by parameter use in the 100 factory presets.
# ? marks a best fit not confirmed on the device.
TYPES = {
    0: "Warm Sine",          # the default; no parameters
    1: "Digital Sine ?",     # no parameters in use
    2: "FM2 ?",              # 2 parameters (FM Level, FM Decay; Coarse rarely moved)
    3: "Digital Saw ?",      # no parameters
    4: "Saw Square ?",       # 1 parameter; pads, strings, plucks
    5: "Noise ?",            # 1 parameter; hats and cymbals
    6: "FRM3 ?",             # 5 parameters (Coarse 1, Decay 1, Coarse 2, Coarse 3, Decay 2-3); kicks, toms, bass, bells
    7: "Pulse ?",            # 1 parameter
    8: "Algorithmic",        # sub type a name: "3 Sines", "Folded Saw 2", "Formant 3"
    9: "Wavetable",          # sub type "<bank>/<table>_<n>"
    10: "Single Cycle",      # sub type "<bank>/<wave>"
}


def note_name(n):
    return f"{NOTE[n % 12]}{n // 12 - 2}"  # the MPC's naming: 60 = C3


def load(path):
    """(the header lines, the document); exits with one line if the file is not an ACVS gzip"""
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            raw = f.read()
        i = raw.index("{")
        if not raw.startswith("ACVS\n"):
            raise ValueError
        return raw[:i], json.loads(raw[i:])
    except FileNotFoundError:
        raise SystemExit("no such file: %s" % path)
    except (OSError, EOFError, ValueError, zlib.error):
        raise SystemExit("%s: not an ACVS gzip" % path)


def save(path, doc, head=HEADER):
    """write a document; head is load()'s first value to keep the source's version and OS"""
    with gzip.open(path, "xt", encoding="utf-8", newline="\n") as f:
        f.write(head + json.dumps(doc, indent=4))


def zones(doc):
    p = doc["data"]["program"]
    return p["drum"]["instruments"][: p["keygroup"]["numKeygroups"]]


def dump(path):
    _, doc = load(path)
    p = doc.get("data", {}).get("program", {})
    if p.get("type") != 1 or "keygroup" not in p:
        print(f"{os.path.basename(path)}: not a keygroup track (program type {p.get('type')})")
        return
    print(f"{os.path.basename(path)}: {len(zones(doc))} zones")
    for i, k in enumerate(zones(doc)):
        print(f"  zone {i + 1} {note_name(k['lowNote'])}..{note_name(k['highNote'])} tune {k.get('coarseTune', 0):+d}"
              f"{' mono' if k.get('monophonic') else ''}")
        for j, l in enumerate(k.get("layersv", [])):
            osc_on = l.get("oscillatorMode", False)
            if not osc_on and not l.get("sampleName"):
                continue
            t = l.get("oscillatorType", 0)
            src = l.get("sampleName") or f"{t} {TYPES.get(t, '')} {l.get('oscillatorSubTypeName', '')}"
            line = (f"    layer {j + 1} {src.strip():34s} vel {l.get('velocityStart', 0):3d}-{l.get('velocityEnd', 127):3d} "
                    f"vol {l.get('volume', {}).get('controlValue', 0):.2f} pan {l.get('pan', 0.5):.2f} pitch {l.get('pitch', 0):+6.2f}")
            if osc_on:
                p = " ".join(f"{x:.2f}" for x in l.get("oscillatorParams", []))
                line += f" decay {l.get('oscillatorDecay', 1):.2f} [{p}]"
            print(line)


JUCE64 = ".ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+"


def decode_state(s):
    """a plugin state blob (juce MemoryBlock::toBase64Encoding): '<size>.' then 6 bits a char, LSB first"""
    size, _, body = s.partition(".")
    size = int(size)
    out = bytearray(size)
    bit = 0
    for c in body:
        v = JUCE64.index(c)
        for i in range(6):
            if bit < size * 8 and v & (1 << i):
                out[bit >> 3] |= 1 << (bit & 7)
            bit += 1
    return bytes(out)


def encode_state(b):
    """the inverse of decode_state"""
    bits = len(b) * 8
    chars = []
    for start in range(0, bits, 6):
        v = 0
        for i in range(6):
            k = start + i
            if k < bits and b[k >> 3] & (1 << (k & 7)):
                v |= 1 << i
        chars.append(JUCE64[v])
    return "%d.%s" % (len(b), "".join(chars))


def states(path):
    """every plugin state in an .xpl (XML) or a gzipped JSON file, decoded"""
    try:
        with open(path, "rb") as f:
            raw = f.read()
        text = (gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw).decode("utf-8", "replace")
    except (OSError, EOFError, zlib.error) as e:
        raise SystemExit("%s: %s" % (path, e))
    out = []
    for juce, b64, js in re.findall(r'<state>([^<]+)</state>|<state64>([^<]+)</state64>|"state":\s*"([^"]+)"', text):
        out.append(base64.b64decode(b64) if b64 else decode_state(juce or js))
    return out


def make_template(src, out):
    """keep one zone with one empty layer as the prototype; drop the source's sounds and effects"""
    if os.path.exists(out):
        raise SystemExit("%s exists: not overwriting" % out)
    _, doc = load(src)
    p = doc["data"]["program"]
    if p.get("type") != 1:
        raise SystemExit("%s: not a keygroup track" % src)
    proto = copy.deepcopy(p["drum"]["instruments"][0])
    empty = next((l for k in zones(doc) for l in k["layersv"] if not l.get("oscillatorMode") and not l.get("sampleName")), None)
    if empty is None or "oscillatorMode" not in empty:
        raise SystemExit("%s: needs a 3.9 track with at least one empty layer" % src)
    proto["layersv"] = [copy.deepcopy(empty) for _ in range(8)]
    proto["mixable"]["inserts"]["effects"] = []
    proto["mixable"]["volume"], proto["mixable"]["pan"] = 0.708091139793396, 0.5   # 0 dB, centre
    p["mixable"]["inserts"]["effects"] = []
    p["drum"]["instruments"] = []
    p["keygroup"]["numKeygroups"] = 0
    with open(out, "x", encoding="utf-8", newline="\n") as f:
        json.dump({"track": doc, "zone": proto}, f, indent=1)
    print("wrote", out)


# building

def osc(kind, params=(), decay=1.0, level=0.7, pan=0.5, pitch=0.0, vel=(0, 127), phase=0.0, sub=""):
    """one oscillator layer; pitch in semitones, level and pan 0..1"""
    return dict(kind=kind, params=list(params) + [0.0] * (5 - len(params)), decay=decay, level=level, pan=pan,
                pitch=pitch, vel=vel, phase=phase, sub=sub)


def zone(lo, hi, layers, tune=0, mono=False, attack=0.0, decay=0.05, sustain=1.0, release=0.0, one_shot=False,
         cutoff=1.0, resonance=0.0, filter_type=0, mute_group=0):
    """one keygroup over lo..hi (MIDI notes); envelope values are the MPC's own 0..1 knob positions"""
    return dict(lo=lo, hi=hi, layers=layers, tune=tune, mono=mono, attack=attack, decay=decay, sustain=sustain,
                release=release, one_shot=one_shot, cutoff=cutoff, resonance=resonance, filter_type=filter_type,
                mute_group=mute_group)


def _env(e, z):
    e["Attack"]["value0"] = z["attack"]
    e["Decay"]["value0"] = z["decay"]
    e["Sustain"]["value0"] = z["sustain"]
    e["Release"]["value0"] = z["release"]
    e["OneShot"]["value0"] = z["one_shot"]


def build(name, zone_specs, template, colour=0x2A9D8F):
    """a track document holding one keygroup program; template is what `xty.py template` wrote"""
    with open(template, encoding="utf-8") as f:
        t = json.load(f)
    doc, proto = t["track"], t["zone"]
    d = doc["data"]
    d["name"] = d["program"]["name"] = name
    d["colour"] = colour
    p = d["program"]
    out = []
    for z in zone_specs:
        if len(z["layers"]) > 8:
            raise ValueError(f"{name}: a zone holds at most 8 layers")
        k = copy.deepcopy(proto)
        k["lowNote"], k["highNote"] = z["lo"], z["hi"]
        k["coarseTune"], k["fineTune"] = z["tune"], 0
        k["monophonic"] = z["mono"]
        k["whichMuteGroup"] = z["mute_group"]
        k["polyphony"] = 1 if z["mono"] else 0
        ss = k["synthSection"]
        _env(ss["ampEnvelope"], z)
        f = ss["filterData"]["value0"]
        f["filterType"], f["filterCutoff"], f["filterResonance"] = z["filter_type"], z["cutoff"], z["resonance"]
        for slot, spec in zip(k["layersv"], z["layers"]):
            semis = round(spec["pitch"])
            slot.update(active=True, oscillatorMode=True, oscillatorType=spec["kind"],
                        oscillatorParams=spec["params"], oscillatorDecay=spec["decay"],
                        oscillatorStartPhase=spec["phase"], oscillatorSubTypeName=spec["sub"],
                        pan=spec["pan"], pitch=spec["pitch"], coarseTune=semis,
                        fineTune=round((spec["pitch"] - semis) * 100),
                        velocityStart=spec["vel"][0], velocityEnd=spec["vel"][1])
            slot["volume"].update(gainCoefficient=spec["level"], controlValue=spec["level"])
        out.append(k)
    p["drum"]["instruments"] = out
    p["keygroup"]["numKeygroups"] = len(out)
    return doc


def main(argv):
    if len(argv) >= 2 and argv[0] == "dump":
        for f in argv[1:]:
            dump(f)
    elif len(argv) >= 2 and argv[0] == "state":
        for f in argv[1:]:
            for s in states(f):
                sys.stdout.buffer.write(s + b"\n")
    elif len(argv) == 3 and argv[0] == "template":
        make_template(argv[1], argv[2])
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
