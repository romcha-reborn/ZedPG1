# Engine limits

These numbers come from loading modified tables into the original executable and
watching what it does, not from source code. Treat them as empirical.

## Unit slots

| Limit | Value | What happens |
|---|---|---|
| Purchasable units | 450 | the engine's own limit for units a country may buy |
| Records in `PANZEQUP.EQP` | 458 | 455 loads, 459 crashes on scenario start |
| Free slots in a retail install | 4 | the only records that are in no scenario, not purchasable and not transports |

The four free slots in the retail equipment table are `153 AD Mk II SP`,
`309 IT SM 82`, `399 US M8 Ghd LAC` and `400 US M20 LAC`. They are the natural
targets when you want to add a unit without displacing anything.

The editor refuses to add a unit above slot 450 to the NUPL: `NUPLIT` and the
game both treat the list as a fixed-size structure, and an entry pointing past
the limit produces a broken purchase screen rather than an error.

## Fortifications

Fortification-class units are immobile, cannot be purchased and cannot be built
by engineers. Their NUPL entries exist but do nothing: the retail list assigns
the same four "AD" fortification records to all nine playable countries. Editing
those entries changes nothing in game, so the editor treats them as inert.

## Country table

The set of countries is fixed in `PANZER.EXE` and mirrored by `NUPLed` and
`NUPLIT`. Adding a fifteenth country is not a data edit — it needs a code patch
in the executable and matching space in the NUPL block, which is why the editor
does not offer it.
