# MPC file formats

MPC OS 3.10.1 (MPC One Gen 2) and desktop MPC 3, which ship the same factory content. Worked out from the files
and the strings in both binaries.

## the common wrapper

Most files are gzip: five header lines, then one JSON object.

    ACVS
    3.9.0.20                      writer's app version (factory: 0.1.0.x to 3.9)
    SerialisableTrackData         the JSON's kind: TrackData, InstrumentData, InsertStripData, ProjectData
    json
    Windows                       or OSX, Linux

## plugin states

`.xpl` is XML. `<state>` holds JUCE base64: `<size>.`, then 6 bits a character from `.ABC...xyz0123456789+`, LSB
first. `xty.py state FILE` decodes; all 7372 states in the desktop install re-encode to the same text. Decoded:

| form | layout | who |
|---|---|---|
| list | byte 1, u64 count, count x (u64 length, name, f32) | most Akai effects (314 presets) |
| vc2 | `VC2!`, u32 length, XML `<PluginState><param id= value=/>`, NUL | Sample Delay |
| acvs | `ACVS`, u32 1, a vc2 block | TouchFX, Granulator, AIR Flavor |
| air | [`ACVS`, u32,] name NUL-padded to 64, u32, u32 count, count x f32; no names | AIR effects and instruments (2253 presets) |
| state64 | in `<state64>`, standard base64: `ACVS`, u32, JSON (`params`: values, no names), preset name | Qubiq (AIR Multiband Filterbank, AIR Tape Double Track) |

Odyssey, Hype and 3 AIR Multiband Filterbank `<state>` presets use layouts not decoded here. `xpl.py` reads every form above and writes all but state64.

## the files

| extension | holds | factory location on the MPC |
|---|---|---|
| `.xty` | a track with one keygroup program | `Expansions/<pack>/` |
| `.xtd` | a drum track | `Factory Tracks/` |
| `.xid` | a pad partial: one zone, no samples | `/usr/share/Akai/SME0/InstrumentPresets/Drums`, `.../Keygroups` |
| `.xfx` | an FX rack: inserts and Q-Link mappings | `/usr/share/Akai/SME0/FX Racks/<category>/` |
| `.xpl` | one plugin's preset | `Synths/<maker> - MPC - <plugin>/Presets/` |
| `.articulation` | a pad's hit pattern (rolls, flams, note repeat) | `/usr/share/Akai/SME0/Articulations/` (196) |
| `.progression` | pad chords as MIDI note lists | user: `Progressions/` at the SD card root |
| `.xpm` | a program (Drum, Keygroup, Audio, Plugin); XML `<MPCVObject>` | packs, projects |
| `.sxq` | a sequence: SMF type 1, 960 PPQ, Akai meta events | packs |
| `.xpj` | a project: XML `<Project>` beside `<name>_[ProjectData]/` (packs), or gzip `SerialisableProjectData` (MPC 3 demos) | packs, demos |
| `.wav` | a sample; an `atem` chunk holds slices and loop as JSON | everywhere |
| `.mpcpattern` | a MIDI clip, plain JSON | packs |

An extension can hold more than one layout: `FX Racks/004-Bass/D.I. Bass.xfx` is old XML (`<MPCVObject>` with an
`<InsertEffectStrip>`); the other 188 racks are gzip. `mpcinfo.py` goes by the bytes.

`/usr/share/Akai/SME0` is read-only. The user drive is `/storage` (exFAT; Places > User); `/storage/MPC Documents/`
mirrors SME0: `InstrumentPresets/Drums` (saved `.xid`), `FX Racks`, `Arp Patterns`, `Progressions`, `Midi Learn`,
`Oscillators/SingleCycles`, `Wavetables`, `Plugin Presets`.

**Articulations have no user folder**: one put in `/storage/MPC Documents/Articulations` never appears. A pad
stores `articulationType`, an index (0..195). Partials do: the Preset field's User Presets group lists
`/storage/MPC Documents/InstrumentPresets/Drums`.

## keygroup programs (`.xty`)

`program.type` 1. `program.keygroup.numKeygroups` zones live in `program.drum.instruments[]`; each zone has
`lowNote`..`highNote` (MIDI, 60 = C3 on the MPC), tuning, mono/poly, mute group, its own `synthSection` (2 filters,
amp/filter/pitch/aux envelopes, 2 LFOs, randomisation), 8 slots in `layersv[]`, and the articulation fields below.

A layer plays a sample, or an oscillator when `oscillatorMode` is true:

| field | meaning |
|---|---|
| `oscillatorType` | the model, table below |
| `oscillatorParams` | 5 values 0..1, the model's knobs in order |
| `oscillatorDecay` | the layer's own decay, 0..1; 1 holds |
| `oscillatorStartPhase` | 0..1 |
| `oscillatorSubTypeName` | the waveform file for types 8..10 |
| `pitch`, `coarseTune`, `fineTune` | semitones; pitch = coarse + fine/100 |
| `velocityStart`, `velocityEnd` | velocity split |
| `volume.controlValue`, `pan` | 0..1 |

An oscillator tracks the note whatever `keyTrackEnable` says. Zones may overlap: MPC Core Oscillators' kits stack
kick, snares, toms and hats in one program.

Oscillator models (the app names 13), numbered by parameter use in the 100 factory presets; `?` is unconfirmed:

| type | model | parameters |
|---|---|---|
| 0 | Warm Sine | none |
| 1 | Digital Sine ? | none in use |
| 2 | FM2 ? | FM Level, FM Decay, Coarse |
| 3 | Digital Saw ? | none |
| 4 | Saw Square ? | 1 |
| 5 | Noise ? | 1 |
| 6 | FRM3 ? (class RM3) | Coarse 1, Decay 1, Coarse 2, Coarse 3, Decay 2-3 |
| 7 | Pulse ? | 1 |
| 8 | Algorithmic | sub type a name: "3 Sines", "Folded Saw 2", "Formant 3" |
| 9 | Wavetable | sub type `<bank>/<table>_<n>` |
| 10 | Single Cycle | sub type `<bank>/<wave>` |

User single cycles and wavetables: `*.wav`, `*.xwt`, a folder with `format.json`; 512 files a folder at most.

## pad partials (`.xid`)

`SerialisableInstrumentData`: one zone as above, no samples. Loaded on a pad it changes how the pad plays, not what.
112 factory ones: Pitch-Drop Long, Pitch-LFO Stutter, Lofi-Tape Flutter, MPCe-XY Pan Pitch, ...

Fields the factory partials change, diffed against `000-Init` (ss = `synthSection`):

- envelopes: `ss.ampEnvelope`, `filterEnvelope`, `pitchEnvelope`, `auxEnvelope`, each Attack/Decay/Sustain/Release/
  Hold as 0..1 knob positions, plus `OneShot` (Init true; false to follow note-off),
  `DecayFromEnd`, `AD`, curves. `ss.pitchEnvelopeAmount` is bipolar, 0.5 = none (Pitch-Drop uses 1.0).
- filter: `ss.filterData.value0`: `filterType` (2 Init, 3 lowpass, 8 highpass, 20 and 27 the XY band and vocal
  ones), `filterCutoff`, `filterResonance`, `filterEnvelopeAmount`.
- lfos: `ss.lfoData.value0/1`: `lfoWaveformType` (0 sine, 1 triangle, 2 random, 3 ramp, 4 square, 5 stepped random,
  6 smooth random), `lfoSync` (1 = a bar; 6 and 9 the common slow and fast rates),
  `lfoRate`, `lfoLevel`, `lfoFadein`. `ss.driftSpeed` 0..1.
- `padEffects.padEffectsData.value0..7`: 8 slots of `fxType`/`fxValue`; slot 2 bitcrush, slot 3 decimator, slot 4
  drive; tape and warmth partials set slot 5 or 7 to fxType 6 or 8.
- `noteCounters.value0/value1`: the lengths of two counters that step once per hit and wrap.
- `modLinks[32]`: `link.source` to `link.target`, scaled `link.min`..`link.max`, `link.amount` (-1..1),
  `link.bipolar`, optional `link.viaSource`/`viaAmount` (a second source scaling it), `link.shaper`.

| source | | target | |
|---|---|---|---|
| 1 | LFO 1 | 1 | filter cutoff |
| 6 | the filter envelope (drives resonance in the Reso fades) | 3 | resonance |
| 16 | mod wheel | 8 | level |
| 18 | aftertouch | 9 | pan |
| 23 | note counter 1 | 10 | pitch (bipolar: 0..1 spans -12..+12 semitones) |
| 27 | drift | 27 | tune |
| 28 | note counter 2 | 46 | LFO 1 depth (vibrato on the mod wheel) |
| 29, 30 | pad X, pad Y (MPCe pads) | 59 | amp decay |
| 31 | distance from the pad's centre | 153, 154 | layer crossfade X, Y |
| 42, 43 | X and Y movement | 155, 156 | ring mod, a second fx amount |
| | | 157, 158 | bitcrush, decimator |

A counter driving pitch steps evenly over min..max: Pitch-Chromatic Step is a 13-step counter over 0.5..1.0, 0 to +12
semitones; Octave Step is counter 3 over 0..1, -12 0 +12.

## articulations (`.articulation`)

Plain JSON. One press plays a list of hits:

    { "articulation": { "version": 2, "group": "Standard Rudiments", "name": "Flam Tap",
        "looped": false, "synced": true, "baseTempo": 120, "fadeoutMs": 2000, "aftertouchSensitivity": 0,
        "hits": [ { "minDelay": 0, "maxDelay": 0, "minDetune": 0, "maxDetune": 0,
                    "levelScale": 1, "panOffset": -5, "velocityScale": 1 }, ... ] } }

- `minDelay`/`maxDelay`: ms after the previous hit at `baseTempo`, scaled to the song tempo when `synced`; a range
  gives a random delay per hit (humanise).
- `minDetune`/`maxDetune`: a pitch offset per hit in cents (Buzz Roll Chromatic Descent: -100, -200, ...), also a
  random range.
- `levelScale`, `velocityScale`, `panOffset` per hit; `looped` repeats the pattern while held, `fadeoutMs` ends it.
- Factory set, 196 in eight groups: Default Articulations 15, Note Repeats 18, Standard Rudiments 35, Dotted
  Rudiments 34, Triplet Rudiments 34, Metric Rudiments 16, Rolls 18, Pitched Rolls 26.

Zone fields: `articulations`, `articulationUseXY`, `articulationType`, `articulationSpeed`, `articulationDynamics`,
`articulationStereo`, `articulationSpeedScaling`.

## progressions (`.progression`)

Plain JSON, in a `Progressions` folder at the **SD card root**, any depth. **Groups come from the name, not the
folders**: up to the first `-` (`Ballad-Ballad 01`; 82 factory, flat in SME0), else `Other`. `I-VI-ii-V Simple`
lands in group `I`. `/storage/MPC Documents/Progressions` is untested.

    { "progression": { "name": "Mine-Minor Walk", "rootNote": "F#", "scale": "Major",
        "recordingOctave": 2,
        "chords": [ { "name": "F#min", "role": "Root",   "notes": [54, 61, 66, 69] },
                    { "name": "E",     "role": "Normal", "notes": [52, 64, 68, 71] }, ... ] } }

- `notes`: MIDI note numbers, the whole voicing, bass first (54 is F#2 with the MPC's 60 = C3); factory chords
  have 2 to 12, mostly 5 or 6.
- chord `name`: free text on the pad. `role`: `Root` first, `Normal` after; other values unknown.
- `rootNote`, `scale`, `recordingOctave`: key context; whether they transpose is untested.
- Groups do not nest.

## MIDI clips (`.mpcpattern`)

Plain JSON: `{"pattern": {"length", "events": [...]}}`; `length` is often 2^63-1 (unbounded). Two event shapes:

| MPC 2 (flat) | | MPC 3 (nested) | |
|---|---|---|---|
| `type` | 2 and 2050 notes; 1 and 257 markers | `type` | 3 a note, 1 automation |
| `time`, `len` | ticks | `note.note` | pitch |
| `"1"` | pitch | `note.velocity` | 0.0..1.0 |
| `"2"` | velocity, 0.0..1.0 | `note.length` | ticks |
| `prob`, `ratchet` | probability %, ratchet count | `note.articulation` | an articulation id |

## FX racks (`.xfx`) and XYFX

`SerialisableInsertStripData`: `inserts.effects[]` (each a plugin with its `state` blob, `presetName`) and
`qlinkFXRackMode[]`, the Q-Link mappings: target `parameter` id, `controlInputRange` and `parameterRange`
(min, max, stride, skew), `controlValue`. 189 factory racks in 11 categories (Performance: DJ EQ, Drum Mangler,
Stutter, Spacey Kill Switch, ...).

XYFX is part of the app, not a plugin: it drives a track's insert parameters from the touchscreen (`XYFX X-Axis`,
`XYFX Y-Axis`, automatable). No preset files found; open.

TouchFX (20 presets) is the touch-performance plugin; its state lists each sub-effect's parameters (Beat Repeat,
Tape Stop, Beat Sync Filter/Delay, Phaser, Comb, Washout, Granulator, Flanger), each with an `Assigned Parameter`.
