# ZedPG1

An unofficial, single-window editor for **Panzer General** (1994, MS-DOS): units,
unit icons and the New Unit Purchase List (NUPL).

[Русская версия README](README.ru.md)

![ZedPG1 main window](docs/screenshot.png)

## What it does

* **Units** — browses and edits the 50-byte records of `DAT/PANZEQUP.EQP`: name,
  class, attack/defence values, movement, fuel, cost, availability dates, target
  type, transport. Can duplicate a unit into a free slot.
* **Icons** — previews `DAT/TACICONS.SHP`, replaces or appends 60x50 BMP icons and
  rebuilds the sheet. Packing and unpacking is done by Fred Chlanda's `UNSHP` and
  `MAKSHP` running under DOSBox, so the SHP codec does not have to be
  reimplemented.
* **NUPL** — shows which country can buy which unit in each class, adds and
  removes entries, writes a NUPL text file and applies it to `EXE/PANZER.EXE`
  with `NUPLIT`.
* **Deferred writes** — every change stays in memory until you press
  *Write everything*. The editor keeps numbered backups (`file_1.bak`,
  `file_2.bak`, ...) and can roll back to the newest one.
* **Scenario listing** — `tools/scnlist.py` dumps the unit table of every `.SCN`
  file to Markdown/CSV.

## Requirements

* Windows (tested on Windows 10/11 x64). The editor is plain Tkinter, no
  third-party Python packages. The user interface is in Russian.
* Python 3.9 or newer to run from source. A frozen build needs no Python.
* A legitimate copy of Panzer General (DOS). Expected layout:

  ```
  <game>/
    DAT/PANZEQUP.EQP     equipment table
    DAT/TACICONS.SHP     icon sheet
    EXE/PANZER.EXE       game executable (patched by NUPLIT)
    NUPL/NUPLHelp.txt    marks the utility folder
  ```

* DOSBox, installed system-wide or inside the game folder.
* Fred Chlanda's utilities: `UNSHP.EXE`, `MAKSHP.EXE`, `NUPLIT.EXE`, and
  `CWSDPMI.EXE` (DPMI host required by the DOS tools). They are **not** included
  here — see [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

The editor looks for the utilities in `pgeditor.ini`, then in `<game>\TOOLS`,
`DAT`, `EXE`, `NUPL`, the parent folder, `PATH`, the usual DOSBox install
locations, and only then in its own bundled copies.

## Quick start

```powershell
git clone https://github.com/<you>/ZedPG1.git
cd ZedPG1
python tools/pgedit.py "C:\PG"
```

Without an argument the editor probes the current folder for a game and asks for
a path if it finds none. Verify an installation without opening a window:

```powershell
python tools/pgedit.py --check "C:\PG"
python tools/scnlist.py "C:\PG"
```

## Building a single executable

```powershell
pip install pyinstaller
powershell -File scripts/build.ps1
```

The script produces `dist/ZedPG1.exe`. Add `-BundleTools` to embed the DOS
utilities you have the right to redistribute; without it the executable expects
them next to the game.

## Engine limits worth knowing

* At most **450** units can be purchased; the table itself holds **458** records.
  455 load, 459 crashes the game.
* Units above slot 450 cannot be added to the NUPL — the editor refuses them.
* Fortifications are immobile, cannot be bought or built; their NUPL entries are
  inert.

More in [docs/LIMITS.md](docs/LIMITS.md); file layouts are described in
[docs/FILE-FORMATS.md](docs/FILE-FORMATS.md).

## Legal

ZedPG1 is an unofficial fan tool. It is not affiliated with Ubisoft or SSI, and
it **ships no game data**: no executables, equipment files, icon sheets, maps,
scenarios or sounds from Panzer General are distributed in this repository. The
tool only modifies files of the copy you already own, on your own machine.

"Panzer General" is a trademark of its respective owner. Reverse engineering the
file formats for interoperability is what makes this tool possible; please keep
the assets where they belong.

## Credits

* Fred Chlanda — `ShpEd`, `UNSHP`, `MAKSHP`, `HDSHP`, `NUPLed`, `NUPLit`,
  `NUPLlst`, and the documentation this editor's format handling is based on.
* Charles W. Sandmann — `CWSDPMI`.
* The DOSBox team.

## License

MIT — see [LICENSE](LICENSE).
