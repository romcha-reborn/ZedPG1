# Panzer General file formats

Everything here was recovered by inspecting the retail DOS files and cross-checking
against the game's behaviour; it is not official documentation. Offsets are
decimal and little-endian unless noted. "Record" means one unit.

## `DAT/PANZEQUP.EQP` — equipment table

```
+0    u16   number of records (N)
+2    record 0
      record 1
      ...
```

Each record is **50 bytes**:

| Offset | Size | Field |
|---|---|---|
| 0 | 20 | name, CP866, NUL-padded |
| 20 | 1 | class |
| 21 | 1 | soft attack |
| 22 | 1 | hard attack |
| 23 | 1 | air attack |
| 24 | 1 | naval attack |
| 25 | 1 | ground defence |
| 26 | 1 | air defence |
| 27 | 1 | close defence |
| 28 | 1 | target type |
| 29 | 1 | flags |
| 31 | 1 | initiative |
| 32 | 1 | range |
| 33 | 1 | spotting |
| 34 | 1 | availability (month/year packed) |
| 35 | 1 | movement type |
| 36 | 1 | movement allowance |
| 37 | 1 | fuel |
| 38 | 1 | ammo |
| 39 | 1 | unknown |
| 40 | 1 | unknown |
| 41 | 1 | cost |
| 42 | 2 | icon index |
| 44 | 2 | sound |
| 46 | 1 | release year |
| 47 | 1 | release month |
| 48 | 1 | obsolete year |
| 49 | 1 | transport |

Byte 30 and byte 45 are zero in every shipped record and in every record the
editor writes; there is no documented per-unit flag byte outside offset 29.

## `DAT/TACICONS.SHP` — icon sheet

```
+0   char[4]  "1.10"
+4   u32      image count
+8   u32[]    offset of each image
```

Each image starts with a 24-byte header (size and offsets) followed by the pixel
data in the game palette. Transparency is a single palette index rather than an
alpha channel, which is why the BMP round-trip uses the RGB 255,225,225 sentinel
described in ShpEd's help.

`UNSHP` exports the sheet to `icoNNNN.bmp` plus an index file, `MAKSHP` rebuilds
the sheet from that index. A rebuild re-quantises edge pixels, so a round-trip can
change 1–4 px along the silhouette of an icon.

## `DAT/GAMExxx.SCN` — scenario

Unit records are a contiguous array at the end of the file; the offset is found by
scanning for the longest run of plausible records.

| Offset | Size | Field |
|---|---|---|
| 0 | 2 | unit type (index into EQP) |
| 2 | 2 | transport unit |
| 4 | 1 | country |
| 5 | 1 | transport for air/naval |
| 6 | 1 | zero |
| 7 | 1 | X |
| 8 | 1 | zero |
| 9 | 1 | Y |
| 10 | 1 | entrenchment |
| 11 | 1 | strength |
| 12 | 2 | unused |

Country codes seen in the shipped scenarios: `02` Belgium, `03` Netherlands,
`07` France, `08` Germany, `09` Yugoslavia, `0A` USA, `0B` Greece, `0D` Italy,
`0F` Norway, `10` Poland, `12` Hungary, `14` USSR, `17` Britain, `18` Rumania.

## NUPL

The purchase list is not a separate file: it lives inside `PANZER.EXE` and maps
(country, class) to an ordered list of unit numbers. `NUPLed` edits it and writes
a text file; `NUPLIT` patches the executable in place. The text file lists unit
numbers per country and class, and the number of slots per class is fixed by the
executable — removing a unit frees a slot, adding one consumes it.

Because the list is part of the executable, the editor backs up `PANZER.EXE`
before applying a NUPL file, and applying the same file twice is not idempotent.
