# AGENTS.md

Notes for coding agents working in this repo. Read [DESIGN.md](DESIGN.md) for the circuit.

## Layout

- `hw/build.py`: the generator for every board, and the source of truth.
  - It places the footprints and assigns the nets.
  - It routes with its own A* grid router (`route()`, 0.2 mm grid).
  - It pours GND on both layers and saves `power-monitor{suffix}.kicad_pcb`.
  - Flags: `jst` (JST XH instead of 3.5 mm jacks, 100 × 90) and `tht` (through-hole passives).
    They combine.
- `hw/schematic.py`: writes `power-monitor{suffix}.kicad_sch` from the built board. The schematic is
  an output: it reads the nets off the pads and asserts KiCad's netlist of it matches the board.
- `hw/export.sh`: build, then DRC, schematic, ERC, gerbers, drill, pos, zip and render for each variant.
- `esphome/ct-monitor.yaml`: ESP32 side. Parses the Pico's `I`, `V`, `P` and `F` lines into sensors.
- `firmware/`: RP2040 firmware for the Pico SDK.
  - `main.c`: sampling loop and output.
  - `ct.h`: RMS and real-power math.
  - `test_ct.c`: host test for that math.

## Rules

- **Never hand-edit `.kicad_pcb`, `.kicad_sch`, schematic PDFs, gerbers, BOM or pos files.** Change `build.py` and run
  `hw/export.sh`, then commit the source and the regenerated outputs together.
- **Every variant must pass DRC with 0 errors and 0 unconnected items** (`export.sh` enforces this).
  Silkscreen warnings are accepted. ERC must have 0 errors too. A new footprint reference prefix
  needs a symbol in `pick()` and a position in `schematic.py`.
- **Run build.py with KiCad's bundled Python**, which has `pcbnew`:
  `/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3`.
  You can ignore its wx assert line `create wxApp before calling this`.
- **A shared change has to build in all four variants:** no flags, `tht`, `jst` and `jst tht`.
  The jack variants use `build_row()` and the JST variants use `build_half_jst()`.
- **If a route fails, it prints `UNROUTED`.** The usual cause is a fixed track (a bias bus, for
  example) blocking a mux pin. Move or split the fixed track. Don't shrink the clearances.
- **The `I,`/`V,`/`P,`/`F,` line formats are shared by `firmware/main.c` and `esphome/ct-monitor.yaml`.** Change both.
- **Firmware channel order follows the board.** Mux step `s` reads U1 Y`s` (CH `s+1`) on ADC0 and
  U2 Y`s` (CH `s+17`) on ADC1, with S0..S3 on GP2..GP5. If the mux-to-connector mapping in
  `build.py` changes, check the firmware and DESIGN.md still agree.

## Checks

```bash
hw/export.sh                                                         # boards
cc -O2 -Wall -o /tmp/test_ct firmware/test_ct.c -lm && /tmp/test_ct  # RMS and power math
cp esphome/secrets.example.yaml esphome/secrets.yaml && esphome config esphome/ct-monitor.yaml
```

The cross-compiled firmware build runs in GitHub Actions (`.github/workflows/firmware.yml`), and the ESPHome
compile in `.github/workflows/esphome.yml`.
