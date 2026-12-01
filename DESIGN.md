# 32-Channel CT Current Monitor — Board Design

Target CTs: **SCT-013-030** (30 A : 1 V, burden built in, 3.5 mm plug, tip + sleeve = coil), for 15–20 A branch
circuits. The board takes current-output CTs (SCT-013-000, 100 A : 50 mA) too, with a burden fitted (see Burden sizing).
Controller: Raspberry Pi Pico / Pico W module (RP2040), mounted either way: the footprint has both castellation pads and 2.54 mm through-holes. No bare RP2040 —
the module already has the flash, crystal, regulator and USB.

## Block diagram

```
 J1..J16  ──► per-channel front end ──► U1 CD74HC4067 ──► ADC0 (GP26) ┐
 J17..J32 ──► per-channel front end ──► U2 CD74HC4067 ──► ADC1 (GP27) ├─ Pico
                                          S0..S3 shared ◄── GP2..GP5  ┘
 3V3 ──► bias divider ──► VBIAS (shared by all 32 CT sleeves)
```

Both muxes share select lines, so each select step gives you channel *n* on ADC0 and channel *n+16*
on ADC1, read with the RP2040 ADC round-robin. 16 select steps cover all 32 channels.

## Per-channel front end (×32)

```
            Jn (3.5mm TRS)
   TIP  ────┬──────────[ Rs 1k ]──────► mux Yn
            │
         [ Rb burden ]
            │
   SLEEVE ──┴─────────────────────────► VBIAS
   RING     (n/c)
```

- **Rb (burden)** — 0603, per channel. **Not fitted (DNP) by default**: the SCT-013-030 has its burden inside
  (1800 turns into about 60 Ω, so 1 V rms at 30 A). Fit it only for a current-output CT, sized from the table below.
- **Rs 1 kΩ** — limits current into the mux's input clamp diodes during inrush/overrange. A CT is a
  current source; without this, a motor start can push >20 mA into the 4067's clamps (abs max).

### SCT-013-030 on 15–20 A circuits

| Circuit current | CT output | Peak at ADC | ADC range used |
|---|---|---|---|
| 15 A | 0.50 V rms | ±0.71 V | 47 % |
| 20 A | 0.67 V rms | ±0.94 V | 63 % |
| 30 A (CT full scale, inrush) | 1.00 V rms | ±1.41 V | 94 % |

The 30 A rating leaves headroom for motor starts on a 20 A circuit. Firmware: `CT_TURNS 1800`, `RB[]` = 60
(amps = 30 × volts).

### Burden sizing for current-output CTs (3.3 V ADC, 1.65 V bias, ±1.5 V usable swing)

Only if you use a current-output CT such as the SCT-013-000. **It must have a burden fitted**: without one, its
secondary is open and the 1 kΩ Rs and the mux clamps are all that load it.

`Rb = 1.5 V / (I_rms_max × √2 / 2000)` for a 2000-turn CT.

| Max circuit current | Rb (E12) | Peak at ADC |
|---|---|---|
| 100 A (mains feed) | 20 Ω  | ±1.41 V |
| 50 A  | 39 Ω  | ±1.38 V |
| 30 A  | 68 Ω  | ±1.44 V |
| 20 A (typical branch) | 100 Ω | ±1.41 V |
| 15 A  | 130 Ω | ±1.38 V |

Match Rb to the breaker, not the CT rating — a 100 A CT on a 20 A circuit with a 20 Ω burden only
uses ~20 % of the ADC range.

## Shared bias

```
 3V3 ──[ 10k ]──┬──[ 10k ]── GND
                │
                ├── C 22 µF + 100 nF ── GND
                └── VBIAS → all 32 jack sleeves
```

One divider for all channels instead of one per channel. The CT secondary is floating, so its current
loops through its own burden only — no channel's signal current flows into VBIAS. The bias node only
sets the DC level, so sharing it costs nothing and saves 64 resistors + 32 caps. Firmware subtracts
the per-channel mean, so the exact bias value doesn't matter.

Power the divider from the Pico's 3V3 (same rail as ADC_VREF) so bias tracks the ADC reference.

## Muxes

| Net | U1 (CH 1–16) | U2 (CH 17–32) |
|---|---|---|
| VCC | 3V3 + 100 nF | 3V3 + 100 nF |
| E̅ (enable) | GND | GND |
| S0..S3 | GP2..GP5 | GP2..GP5 (shared) |
| SIG (common) | GP26 / ADC0 | GP27 / ADC1 |
| Y0..Y15 | Rs of CH1..16 | Rs of CH17..32 |

CD74HC4067 at 3.3 V: analog range 0–VCC, Ron ≈ 100–200 Ω — fine into the RP2040 ADC.

## Pico pin usage

| Pin | Use |
|---|---|
| GP2–GP5 | Mux S0–S3 |
| GP26 / ADC0 | U1 SIG |
| GP27 / ADC1 | U2 SIG |
| GP28 / ADC2 | AC voltage reference from J34 (see Voltage reference) |
| GP23 | Drive HIGH in firmware (forces SMPS to PWM mode, cuts ADC ripple) |
| GP20 / GP21 | UART1 TX / RX → J33 (ESP32 link) |
| VSYS | +5 V from J33 pin 1 through Schottky D1 |

## Voltage reference (J34)

Real power and power factor need the mains voltage waveform, not just its RMS. J34 is a 2.1/5.5 mm
barrel jack for a **9–12 V AC-AC wall transformer** (an AC output adapter, *not* a DC one), plugged into
an outlet near the panel. The transformer is the isolation; nothing on this board touches mains.

```
J34 tip (VAC) ── R3 120k ──┬── GP28 / ADC2
                           │
                          R4 10k
                           │
                         VBIAS (1.65 V)
J34 sleeve ── GND
```

- Ratio 13: a 12 V adapter unloaded (~15 V rms, ~21 V peak) swings ±1.6 V around 1.65 V, a 9 V one ±1.2 V.
  The RP2040's input diodes and 120 kΩ cap the fault current well under 1 mA.
- The firmware samples it on the same round-robin as the two muxes, so every channel gets a
  voltage capture taken alongside its own current capture.
- Output: `V,<volts>`, `P,<W x32>` (signed real power) and `F,<PF x32>`, after each `I` line, only when
  J34 reads above 30 V. Unplugged, the board behaves exactly as before.
- Calibrate `VCAL` in `firmware/main.c` against a multimeter at an outlet: `VCAL × meter / reported`.
- `VMUL[]` maps each circuit to the adapter's leg: `1` same leg, `-1` opposite leg in a US split-phase
  panel (or a CT on backwards), `2`/`-2` for a 240 V double-pole breaker (one CT on one leg).
- Not corrected: the V and I samples sit one or two ADC slots apart (about 1° at 60 Hz), and the
  transformer adds a few degrees of its own. Fine for watts, roughly ±0.03 on PF at high PF.
- Placement: left edge (jack boards between the two left M3 holes; JST boards between the top CT rows and J33).

## ESP32 link (J33)

1×4 2.54 mm header below the Pico, fits Dupont or a JST cable: **5V · GND · TX · RX** (silk-labelled).

- The ESP32 side (outside the panel, for Wi-Fi) handles Home Assistant / ESPHome. This board just measures
  and streams. Plain 3.3 V UART at 115200 is fine for the ~30 cm run; go RS-485 only if it gets past ~2 m.
- Cross over: J33 TX → ESP32 RX, J33 RX → ESP32 TX. RX is optional (config/commands from the ESP32).
- 5V from the ESP32's USB supply powers the Pico through D1, so no second USB cable. The diode stops the
  Pico's own USB from back-feeding the ESP32 if both are plugged in.
- Framing: one line per scan, `I,<ch1 A>,<ch2 A>,...,<ch32 A>\n`, plus `V`, `P` and `F` lines when
  J34 is in use. Parsed by an ESPHome `uart` + lambda into sensors.
- Run the cable out through its own knockout, away from mains conductors.

## Board layout (as built — `hw/`)

- 155 × 100 mm, 2-layer, GND pour on both layers. 4× M3 holes (GND).
- Top row: J1–J16 (CH1–16 → U1 Y0–Y15, left to right). Bottom row is the top row rotated 180°:
  J17–J32 (CH17–32 → U2 Y0–Y15), **CH17 at bottom right, CH32 at bottom left**.
- Jacks: PJ320E-style 3.5 mm TRS, plug entry at the board edge (their silk overhangs the edge on purpose).
- Rb + Rs (0603) right behind each jack; channel number silk next to each Rs. Channel parts carry no
  refdes on the silk (no room); a legend line on the board says Jn / RBn (nearer the jack) / RSn.
- Pico at the right edge, USB facing out, either soldered flat by its castellations or on pin headers / a socket — same footprint, your choice. Bias divider (R1/R2/C3/C4) between the muxes and the Pico.
- Routing is generated, not hand-drawn — see Files below. DRC: 0 errors, 0 unconnected
  (64 silkscreen warnings: jack outlines past the edge, on purpose).

## Files

| Path | What |
|---|---|
| `hw/build.py` | Board generator — source of truth (placement + autorouter + pours) |
| `hw/schematic.py` | Writes a `.kicad_sch` from each built board and checks its netlist matches pad for pad |
| `hw/*.kicad_sch`, `hw/*-schematic.pdf` | Generated schematic per variant (ERC clean) |
| `hw/power-monitor.kicad_pcb` | Generated KiCad 10 board |
| `hw/power-monitor-gerbers.zip` | Gerbers + Excellon drills, ready for JLCPCB/PCBWay |
| `hw/power-monitor-pos.csv` | Pick-and-place positions (if you want SMT assembly) |
| `hw/render-top.png` | 3D render |
| `hw/power-monitor-tht.kicad_pcb`, `-tht-gerbers.zip`, `-tht-pos.csv`, `render-top-tht.png` | Through-hole variant (below) |
| `hw/power-monitor-jst.kicad_pcb`, `-jst-gerbers.zip`, `-jst-pos.csv`, `render-top-jst.png` | JST XH variant, 100 × 90 (below) |
| `hw/power-monitor-jst-tht.kicad_pcb`, `-jst-tht-gerbers.zip`, … | JST XH + through-hole passives, 100 × 90 (below) |
| `hw/*-bom.csv` | BOM per variant, grouped by value + footprint |
| `hw/*-jlc-bom.csv`, `hw/*-jlc-cpl.csv` | JLCPCB assembly BOM (LCSC part numbers) and placement, SMD parts only; upload as-is |
| `hw/export.sh` | Rebuild, DRC and export every variant |
| `firmware/` | RP2040 firmware (Pico SDK), see Firmware below |
| `esphome/ct-monitor.yaml` | ESPHome config for the ESP32 on J33: 32 Home Assistant current sensors |

Regenerate after edits (KiCad 10 installed; rebuilds, DRCs and exports all four variants, stops on any DRC error):

```bash
hw/export.sh            # all variants
hw/export.sh jst tht    # just one
```

`build.py` takes `jst` and/or `tht`: no flags = jacks + SMD, `tht` = jacks + through-hole, `jst` = JST + SMD,
`jst tht` = JST + through-hole.

Change the burden for every channel with `RB_VALUE` at the top of `build.py`. `"DNP"` (the default, for the SCT-013-030)
marks RB1–RB32 do-not-place, so they drop out of the BOM and pos files; a value such as `"100R"` fits them.

## BOM

| Qty | Part | Ref | Notes |
|---|---|---|---|
| 1 | Raspberry Pi Pico or Pico W | M1 | solder flat by castellations, or 2× 1×20 headers (+ socket strips) |
| 2 | CD74HC4067M (SOIC-24) | U1, U2 | |
| 32 | PJ320E 3.5 mm TRS jack | J1–J32 | JST variant: B2B-XH-A header + XHP-2 housing + 2× SXH-001T-P0.6 crimp each |
| 32 | Rb burden, 0603 1 % | RB1–RB32 | Not fitted for the SCT-013-030; current-output CTs only, see the burden table |
| 32 | SCT-013-030 clamp CT, 30 A : 1 V | — | off-board; one per circuit |
| 32 | 1 kΩ 0603 | RS1–RS32 | |
| 2 | 10 kΩ 0603 | R1, R2 | bias divider |
| 1 | 22 µF 1206 | C3 | bias |
| 3 | 100 nF 0603 | C1, C2, C4 | mux decoupling + bias |
| 1 | 1N5819HW Schottky, SOD-123 | D1 | 5V → VSYS (THT: SD103A, DO-35, standing) |
| 1 | 1×4 2.54 mm pin header | J33 | ESP32 link |
| 1 | DC barrel jack 2.1 mm, horizontal, 3-pin | J34 | AC voltage reference. KiCad generic BarrelJack_Horizontal pads; check a part's datasheet against it |
| 1 | 120 kΩ 0603 | R3 | voltage divider (THT: ¼ W axial) |
| 1 | 10 kΩ 0603 | R4 | voltage divider (THT: ¼ W axial) |
| 1 | 9–12 V **AC** output wall adapter, 2.1 mm plug | — | optional; without it you get amps only |

## Through-hole variant (`build.py tht`)

Same circuit, nets and routing approach. Only the parts and the outline change:

- 155 × 106 mm (6 mm taller so the vertical resistors fit behind the jacks). DRC: 0 errors, 0 unconnected.
- RB/RS/R1/R2: ¼ W axial, standing up (DIN0207, 2.54 mm pitch).
- C1/C2/C4 100 nF: ceramic disc, 2.5 mm pitch. C3 22 µF: radial electrolytic, 5 mm dia, 2 mm pitch (mind polarity: + toward VBIAS).
- **Still SMD:** U1/U2 CD74HC4067M (SOIC-24W; the DIP-24 E-suffix is scarce), and the muxes are the only true SMD parts left.
  The Pico can go on headers here, which makes this a fully iron-friendly build apart from 2 SOICs.

## JST XH variant (`build.py jst`)

Same circuit, SMD passives. The 3.5 mm jacks become 2-pin JST XH headers, so the board shrinks to
**100 × 90 mm**, inside the fab's cheapest (≤ 100 × 100) tier: 5 bare boards for about $5 instead of $43.62 at 155 × 100.
The ESP32 header J33 and its Schottky D1 sit in the open area left of the Pico.
DRC: 0 errors, 0 unconnected.

- J1–J32: B2B-XH-A, vertical, **2.50 mm pitch**. XH is not 2.54 mm, so Dupont housings won't fit.
  Pin 1 = CT tip (signal), pin 2 = VBIAS (CT sleeve). Polarity doesn't matter for an AC CT.
- Cut the CT's 3.5 mm plug off. Crimp SXH-001T-P0.6 contacts onto the two wires (AWG 28–22) and
  push them into an XHP-2 housing.
- Layout: two 2×4 blocks per mux, eight connectors per block, with the Pico in the middle band.
  The bottom half is the top half rotated 180°. Every connector has its channel number in silk;
  per half the order is:

  | | Left block | Right block |
  |---|---|---|
  | Outer row (board edge) | CH 5–8 | CH 9–12 |
  | Inner row | CH 1–4 | CH 13–16 |

  (CH 17–32 follow the same pattern, rotated.)
- Each block's sleeves share a bottom-layer VBIAS bus, tapped once into the main bias net.
- 4× M3 holes in the corners.

### JST + through-hole (`build.py jst tht`)

The easiest one to solder by hand and still 100 × 90. Same layout as the SMD JST board; RB/RS/R1/R2
are standing ¼ W axials (2.54 mm), with each channel's Rb then Rs straight below its XH header.
Caps and D1 as in the through-hole jack variant. The two SOIC-24 muxes are the only SMD parts.
DRC: 0 errors, 0 unconnected.

## Firmware sampling budget

Implemented in `firmware/main.c`. Per select step: wait 100 µs for the mux to settle, then sample
ADC0 and ADC1 round-robin at 12 kS/s each for 2 full mains cycles (33 ms at 60 Hz), and compute
`Irms = sqrt(mean((x - mean(x))²)) × (VREF/4096) / Rb × CT_TURNS` (SCT-013-030: Rb 60, 1800 turns, so 30 A per volt). A full 32-channel scan takes about 0.55 s.
ADC2 (the voltage reference) rides on the same round-robin, so it is 3 inputs × 12 kS/s.
Real power is `mean((i - mean i)(v - mean v))`, scaled the same way.
Set `MAINS_HZ`, `CT_TURNS`, the per-channel `RB[]` burden values, `NOISE_COUNTS`, `VCAL` and `VMUL[]` at the top of `main.c`.

## Not included (add when needed)

- **Phase calibration** — see Voltage reference. Add per-sample interpolation if PF must be exact.
- **Simultaneous sampling** — channels are time-multiplexed, so loads that change faster than the
  ~0.5 s scan are averaged/missed. Fix would be dedicated metering ICs (e.g. ATM90E32), not more MCUs.
- **Per-channel bias dividers** — not needed electrically (see Shared bias).

## Safety

- The CTs clip around mains conductors but the board itself is isolated low voltage. Install CTs with
  the panel de-energized and by someone qualified.
- The SCT-013-030's burden is inside the CT, so unplugging it under load is safe.
- With a current-output CT and the burden on the board, **unplugging the CT while its conductor carries current
  open-circuits the secondary**. SCT-013-000 has an internal clamp, but don't make a habit of it; use CTs with
  built-in protection only.
