# Akai expansion installers and standalone packs

Akai ships expansions as Windows installers. The content inside is an ordinary expansion;
the installer is not needed to use it.

## the installer

Inno Setup 5.5 (setup data 5.5.7). File data is in the `.exe` or in slices `<Name>-1.bin`,
`<Name>-2.bin`, ..., each starting `idska32\x1a`. Every pack seen is one solid LZMA chunk
starting `zlb\x1a`. `innounpack.py` reads both layouts and checks each SHA-1; `innoextract`
covers more Inno versions.

## where the files go

Two places under `{commonappdata}` (`C:\ProgramData`):

```
Akai\MPC\Content\<identifier>\          the content
Akai\MPC\Expansions\<identifier>.xml    the metadata
Akai\MPC\Expansions\<identifier>.jpg    the cover
```

Newer packs use `Akai\MPC 3\` (Electronic Horizon 1.0.3); older ones `Akai\MPC\` (Techno 1.0.4).
The identifier is reverse-domain: `com.akaipro.mpc.expansion.techno`. Content:

| file | what it is |
| --- | --- |
| `.xpm` | a program |
| `.xtd` with a `<name>_[TrackData]/` folder | a track: a program plus its samples |
| `.sxq` | a sequence |
| `.xpj` with a `<name>_[ProjectData]/` folder | a demo project |
| `[Previews]/<file>.wav` | the browser's audition clip for `<file>` |
| `.wav`, `.WAV` | samples |

## the metadata file

Akai's installed xml:

```xml
<expansion version="1.0">
    <identifier>com.akaipro.mpc.expansion.electronichorizon</identifier>
    <title>Electronic Horizon</title>
    <manufacturer>Akai Professional</manufacturer>
    <version>1.0.3.0</version>
    <type>drum</type>
    <img>com.akaipro.mpc.expansion.electronichorizon.jpg</img>
    <directory>com.akaipro.mpc.expansion.electronichorizon</directory>
    <separator>-</separator>
</expansion>
```

`directory` points at the content folder. `separator` splits names like
`Techno-Kit-Bossy Cm 127` into the fields the browser groups by.

## the standalone layout

One folder: content, cover, `Expansion.xml`.

```
Electronic Horizon/
    Expansion.xml
    com.akaipro.mpc.expansion.electronichorizon.jpg
    [Previews]/
    Afro House-Kit-Drove Cm 116.xtd
    Afro House-Kit-Drove Cm 116_[TrackData]/
    ...
```

`Expansion.xml` has `<local/>` and no `directory`; the content is its own folder:

```xml
<expansion version="2.0.0.0">
  <local/>
  <identifier>com.akaipro.mpc.expansion.electronichorizon</identifier>
  <title>Electronic Horizon</title>
  <manufacturer>Akai Professional</manufacturer>
  <version>1.0.3.0</version>
  <type>drum</type>
  <priority>50</priority>
  <img>com.akaipro.mpc.expansion.electronichorizon.jpg</img>
  <description></description>
  <separator>-</separator>
</expansion>
```

The MPC builds its browser caches on first scan; ship none.

## from installer to MPC

```sh
python -I -X utf8 innounpack.py "Techno-1.0.4.exe" unpacked
python -I -X utf8 standalone.py unpacked packs
```

Copy `packs/Techno/` to `Expansions/` at an MPC drive's root. `standalone.py` moves rather
than copies (no double disk use) and lists what it leaves in `unpacked` (Akai's xml and
cover); it deletes nothing.
