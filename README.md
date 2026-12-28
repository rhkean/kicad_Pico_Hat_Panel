# Pico and Hat panel

One ESP32-S3 D1 Pico and one WLED UnderGlow Hat on a single panel, for assembly by JLCPCB.

**Do not edit the panel board by hand.** It is built from the two board files, which must sit in folders next to this one. After changing either board, close KiCad and run:

```
python3 build_panel.py
```

This rebuilds the panel and everything in `jlcpcb/production_files/`. The two boards are only read, never changed.

## Panel

- 78 x 70 mm, 6 layers, 1.6 mm. JLCPCB's Standard assembly needs at least 70 x 70 mm.
- A frame surrounds both boards. Each board is held by four break-off tabs with 0.6 mm holes.
- Four 2 mm tooling holes, and three fiducials on each side.
- 176 parts: 129 on top and 47 on the bottom, 32 different part numbers.
- Net names start with `Pico/` or `Hat/`, so the rule check treats the two boards separately.

## Ordering

| Setting | Choose |
|---|---|
| Delivery format | Panel by Customer |
| Different designs | 2 |
| Layers and thickness | 6 layers, 1.6 mm |
| Vias | Filled and capped |
| Assembly | Standard, both sides |
| BOM and CPL | They cover the whole panel; do not repeat them |

Upload the three files in `jlcpcb/production_files/`. In JLCPCB's preview, check the rotation of every chip, diode, LED and connector. Only the two buttons have a rotation correction (90 degrees), the same as in the Pico's v1.1 files.

After breaking the boards out, sand off what is left of the tabs.
