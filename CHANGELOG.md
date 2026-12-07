# Changelog

## 1.0.0 — 2026-12-08

First public release.

* Unit editor for `PANZEQUP.EQP`: all documented fields, free-slot duplication,
  staged writes with numbered backups.
* Icon editor for `TACICONS.SHP`: preview, replace and append 60x50 BMP icons,
  rebuild through `UNSHP`/`MAKSHP` under DOSBox.
* NUPL editor: per-country, per-class lists, add/remove, write to text and apply
  to `PANZER.EXE` through `NUPLIT`.
* Locates DOSBox and the DOS utilities system-wide, in the game folder, or from
  `pgeditor.ini`; optional bundled copies as a fallback.
* `tools/scnlist.py` reports the starting units of every scenario to Markdown and
  CSV.
* `--check` verifies an installation without opening a window.
