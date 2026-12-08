"""Unpack an Inno Setup 5.5 installer without running it: file data in the .exe or in slices
(Name-1.bin, ...).

    python -I -X utf8 innounpack.py PACK.exe OUTDIR     unpack, checking every SHA-1
    python -I -X utf8 innounpack.py --list PACK.exe     list the files

Files land under OUTDIR at their install path, minus {app} or {commonappdata} up to Content\\. Nothing is written
if any target exists or would fall outside OUTDIR. 5.5.x ANSI headers with LZMA only. Exit 1 on a failed SHA-1."""
import hashlib, lzma, os, re, struct, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import term as T  # noqa: E402


def lzma1(props):
    b = props[0]
    return lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=[{"id": lzma.FILTER_LZMA1, "lc": b % 9,
        "lp": (b // 9) % 5, "pb": b // 45, "dict_size": int.from_bytes(props[1:5], "little")}])


def block(exe, p):
    """a setup-0 block: crc, stored size, compressed flag, then 4096-byte pieces each led by a crc"""
    _, stored, comp = struct.unpack_from("<IIB", exe, p); p += 9
    raw, end = bytearray(), p + stored
    while p < end:
        n = min(4096, end - p - 4); p += 4; raw += exe[p:p + n]; p += n
    return (lzma1(raw).decompress(bytes(raw[5:])) if comp else bytes(raw)), end


def table(exe):
    # the loader's offset table (resource 11111): id, version, total, exe offset, sizes, crc, then the offsets of
    # setup-0 (the header) and setup-1 (the file data when it is in the exe; 0 when it is in slices)
    for m in re.finditer(re.escape(b"rDlPtS\xcd\xe6\xd7\x7b\x0b\x2a"), exe):
        setup0, setup1 = struct.unpack_from("<II", exe, m.start() + 32)
        if exe[setup0:setup0 + 10] == b"Inno Setup":
            break
    else:
        sys.exit("no Inno Setup offset table")
    ver = exe[setup0:setup0 + 64].rstrip(b"\0 ").decode("latin-1")
    if not ver.startswith("Inno Setup Setup Data (5.5"):
        sys.exit(f"unsupported: {ver}")
    head, p = block(exe, setup0 + 64)
    locs, _ = block(exe, p)
    # a file entry: 10 strings (source, dest, ...), two 10-byte version records, then its data entry index
    files = []
    for m in re.finditer(rb"\{(app|commonappdata|userappdata)\}", head):
        i = m.start()
        n = struct.unpack_from("<I", head, i - 4)[0]
        if not 3 < n < 1024 or struct.unpack_from("<I", head, i - 8)[0] != 0 or b"\0" in head[i:i + n]:
            continue
        p = i - 4
        for _ in range(9):
            p += 4 + struct.unpack_from("<I", head, p)[0]
        dest, loc = head[i:i + n].decode("cp1252"), struct.unpack_from("<i", head, p + 20)[0]
        if "." in dest.rsplit("\\", 1)[-1] and 0 <= loc < len(locs) // 74:   # skip [Dirs] entries
            files.append((dest, loc))
    parents = {d[:i] for d, _ in files for i in range(len(d)) if d[i] == "\\"}
    files = [f for f in files if f[0] not in parents]                # a dotted [Dirs] name
    data = [struct.unpack_from("<IIIqqq20s", locs, k * 74) for k in range(len(locs) // 74)]
    return files, data, setup1


def main(argv):
    listing = "--list" in argv
    args = [a for a in argv if a != "--list"]
    if len(args) != (1 if listing else 2) or any(a.startswith("-") for a in args):
        print(__doc__)
        return 2
    exe_path, out = args[0], (None if listing else args[1])
    if not os.path.isfile(exe_path):
        sys.exit("no such file: %s" % exe_path)
    T.header("innounpack", "an installer's files, without running it")
    with T.step("Reading " + os.path.basename(exe_path)) as s:
        with open(exe_path, "rb") as f:
            exe = f.read()
        files, data, setup1 = table(exe)
        s.done("%d files, %s" % (len(files), T.size(sum(data[l][4] for _, l in files))))
    if len({l for _, l in files}) != len(data):
        sys.exit(f"{len(files)} names for {len(data)} data entries; header layout not understood")
    if listing:
        print()
        if T.TTY:
            T.table([[T.dim(T.size(data[l][4])), d] for d, l in files], ["size", "install path"])
        else:
            for d, l in files:
                print(data[l][4], d)
        return 0

    root = os.path.abspath(out)

    def target(dest):
        rel = re.sub(r"^\{[a-z]+\}\\(.*?\\Content\\)?", "", dest)
        return rel, os.path.abspath(os.path.join(root, *rel.split("\\")))

    paths = [target(d)[1] for d, _ in files]
    def inside(t):
        try:
            return os.path.commonpath([root, t]) == root
        except ValueError:                                           # another drive
            return False

    outside = [t for t in paths if not inside(t)]
    if outside:
        sys.exit("%d files would land outside %s, for example %s: nothing written" % (len(outside), out, outside[0]))
    if len({t.casefold() for t in paths}) != len(paths):
        sys.exit("two files map to the same path: nothing written")
    there = [t for t in paths if os.path.exists(t)]
    if there:
        sys.exit("%d files are already in %s, for example %s: nothing written" % (len(there), out, there[0]))
    if len({d[2] for d in data}) != 1:
        sys.exit("more than one compressed chunk; not handled")
    stem = os.path.splitext(exe_path)[0]
    slices = sorted({data[l][0] for _, l in files} | {data[l][1] for _, l in files})
    if not setup1:
        missing = [f"{stem}-{n + 1}.bin" for n in range(slices[0], slices[-1] + 1) if not os.path.isfile(f"{stem}-{n + 1}.bin")]
        if missing:
            sys.exit("missing slice: " + ", ".join(missing))

    def chunk():
        if setup1:                                                   # the data is in the exe
            for at in range(setup1 + data[0][2], len(exe), 8 << 20):
                yield exe[at:at + (8 << 20)]
            return
        for n in range(slices[0], slices[-1] + 1):
            with open(f"{stem}-{n + 1}.bin", "rb") as f:
                if f.read(8) != b"idska32\x1a":
                    sys.exit(f"{stem}-{n + 1}.bin: not an Inno Setup slice")
                f.seek(12 + (data[0][2] - 12 if n == 0 else 0))
                while blk := f.read(8 << 20):
                    yield blk

    gen = chunk(); first = next(gen)
    if first[:4] != b"zlb\x1a":
        sys.exit("the data chunk is not LZMA (no zlb magic); not handled")
    dec = lzma1(first[4:9])
    buf, pos, bad = bytearray(dec.decompress(first[9:])), 0, 0
    bar = T.progress(sorted((data[l][3], data[l][4], data[l][6], d) for d, l in files), "Unpacking", unit=" files")
    for off, size, sha, dest in bar:
        while pos + len(buf) < off + size:
            buf += dec.decompress(next(gen))
        piece = bytes(buf[off - pos:off - pos + size])
        del buf[:off + size - pos]; pos = off + size
        ok = hashlib.sha1(piece).digest() == sha
        bad += not ok
        rel, path = target(dest)
        bar.note = rel
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "xb") as f:
            f.write(piece)
        if not ok:
            T.clear()
            T.say("SHA-1 does not match: " + rel, "bad")
    print()
    if bad:
        T.say("%d of %d files failed their SHA-1" % (bad, len(files)), "bad")
        return 1
    T.say("%d files, every SHA-1 matches" % len(files), "ok")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
