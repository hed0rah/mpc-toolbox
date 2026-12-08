"""Turn an unpacked Akai expansion installer into standalone pack folders.

    python -I -X utf8 standalone.py UNPACKED OUTDIR

UNPACKED is what innounpack.py or innoextract wrote: content in <identifier>/, metadata in Expansions/<identifier>.xml
and .jpg. Each pack moves (not copies) to OUTDIR/<title>/, gets the cover and an Expansion.xml with <local/>.
Every destination is checked before anything moves; nothing is overwritten or deleted. What is left is listed.
"""
import os, re, shutil, sys
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

FIELDS = ("identifier", "title", "manufacturer", "version", "type")

TEMPLATE = """<?xml version="1.0" encoding="UTF-8"?>

<expansion version="2.0.0.0">
  <local/>
  <identifier>{identifier}</identifier>
  <title>{title}</title>
  <manufacturer>{manufacturer}</manufacturer>
  <version>{version}</version>
  <type>{type}</type>
  <priority>50</priority>
  <img>{img}</img>
  <description></description>
  <separator>{separator}</separator>
</expansion>
"""


def packs(root):
    """(xml path, fields, cover path or None, content dir) for every Expansions/*.xml under root"""
    dirs = {}
    for d, subs, _ in os.walk(root):
        for s in subs:
            dirs.setdefault(s, []).append(os.path.join(d, s))
    for d, _, files in os.walk(root):
        if os.path.basename(d) != "Expansions":
            continue
        for f in files:
            if not f.endswith(".xml"):
                continue
            x = os.path.join(d, f)
            e = ET.parse(x).getroot()
            meta = {k: (e.findtext(k) or "").strip() for k in FIELDS + ("img", "separator")}
            content = dirs.get(meta["identifier"], [])
            if len(content) != 1:
                sys.exit(f"{x}: {len(content)} folders named {meta['identifier']}")
            cover = os.path.join(d, meta["img"]) if meta["img"] else None
            yield x, meta, cover if cover and os.path.isfile(cover) else None, content[0]


def main(argv):
    if len(argv) != 2 or any(a.startswith("-") for a in argv):
        print(__doc__)
        return 2
    root, out = argv
    if not os.path.isdir(root):
        sys.exit(f"no such folder: {root}")
    found = list(packs(root))
    if not found:
        sys.exit(f"no Expansions/*.xml under {root}")
    plan = []
    for _, meta, cover, content in found:
        dest = os.path.join(out, re.sub(r'[<>:"/\\|?*]', "_", meta["title"] or meta["identifier"]).rstrip(". "))
        if os.path.exists(dest):
            sys.exit(f"{dest} exists: nothing moved")
        clash = [n for n in ("Expansion.xml", os.path.basename(cover) if cover else None)
                 if n and os.path.exists(os.path.join(content, n))]
        if clash:
            sys.exit(f"{content} already holds {clash[0]}: nothing moved")
        plan.append((meta, cover, content, dest))
    if len({d.casefold() for *_, d in plan}) != len(plan):
        sys.exit("two packs share a title: nothing moved")
    os.makedirs(out, exist_ok=True)
    for meta, cover, content, dest in plan:
        shutil.move(content, dest)
        if cover:
            shutil.copy2(cover, dest)
        fields = {k: escape(v) for k, v in meta.items()}
        fields["img"] = escape(os.path.basename(cover)) if cover else ""
        fields["separator"] = fields["separator"] or "-"
        with open(os.path.join(dest, "Expansion.xml"), "x", encoding="utf-8", newline="\n") as f:
            f.write(TEMPLATE.format(**fields))
        n = sum(len(fs) for _, _, fs in os.walk(dest))
        print(f"{dest}: {n} files{'' if cover else ', no cover image'}")
    left = [os.path.join(d, f) for d, _, fs in os.walk(root) for f in fs]
    if left:
        print(f"left in {root}:", *left, sep="\n  ")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
