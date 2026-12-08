# mpc-toolbox

Tools and notes for Akai MPC files, outside the MPC. One Python file a tool, standard
library only.

| tool | does |
| --- | --- |
| `mpcinfo.py` | names a file from its first bytes and shows what it holds; on a folder, counts formats and flags wrong extensions |
| `innounpack.py` | unpacks an Akai expansion installer (Inno Setup 5.5) without running it; checks every SHA-1 |
| `standalone.py` | turns an unpacked installer into a standalone pack folder with its own `Expansion.xml` |
| `xpm.py` | draws a program's pads in their colours; builds a drum kit from WAVs |
| `xpl.py` | shows, edits and randomises plugin presets |
| `xty.py` | reads and writes keygroup tracks (`.xty`); decodes and encodes plugin states |

| doc | covers |
| --- | --- |
| [docs/anatomy.html](docs/anatomy.html) | every format on one page, from first bytes to fields; old machines byte by byte. Open it in a browser. |
| [docs/formats.md](docs/formats.md) | the formats in detail, and where each lives on the device |
| [docs/akai-expansions.md](docs/akai-expansions.md) | Akai's installers and the standalone pack layout |

Run as `python -I -X utf8 TOOL.py`. `-I` keeps Python from importing out of the current
folder; `-X utf8` keeps non-ASCII file names intact on Windows.

Colour and live progress on a terminal only; piped output is plain text. `NO_COLOR` turns
colour off, `FORCE_COLOR` on. `mpcinfo.py --plain` prints TSV.

The tools read files you already have and never overwrite one. No commercial content is
kept here.

MIT licence. Not affiliated with Akai Professional or inMusic; MPC is their trademark.
