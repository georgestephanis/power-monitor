# power-monitor

A 32-channel mains current monitor for a breaker panel. Clip-on current transformers
(SCT-013-030, 30 A : 1 V) plug into a board with a Raspberry Pi Pico, which measures every circuit
about twice a second and streams the readings over a UART to an ESP32. The ESP32 handles Wi-Fi
and Home Assistant.

![JST through-hole board](hw/render-top-jst-tht.png)

- 2× CD74HC4067 analog muxes into the RP2040's ADC0/ADC1, so 16 select steps cover all 32 channels.
- One 1 kΩ protection resistor per channel, plus a shared mid-rail bias. The burden footprints are
  left empty for the SCT-013-030, which has its own; fit them for current-output CTs.
- Current (A RMS) per channel. Plug a 9–12 V AC wall adapter into J34 and you also get mains voltage,
  real power (W) and power factor per channel (see [DESIGN.md](DESIGN.md#voltage-reference-j34)).

## Board variants

All four come from the same generator and pass KiCad DRC with 0 errors and 0 unconnected.

| Variant | CT connector | Passives | Size | Files (`hw/`) |
|---|---|---|---|---|
| JST, through-hole | JST XH 2-pin | ¼ W axial | 100 × 90 | `power-monitor-jst-tht.*` |
| JST, SMD | JST XH 2-pin | 0603 | 100 × 90 | `power-monitor-jst.*` |
| Jack, SMD | 3.5 mm jack | 0603 | 155 × 100 | `power-monitor.*` |
| Jack, through-hole | 3.5 mm jack | ¼ W axial | 155 × 106 | `power-monitor-tht.*` |

- **JST variants:** cut the plug off each CT and crimp on an XHP-2 housing with SXH-001T-P0.6
  contacts. XH is 2.50 mm pitch, not 2.54 mm. At 100 × 90 the bare boards fall into most fabs'
  cheapest tier.
- **Jack variants:** the CTs plug straight in.
- **Through-hole variants:** the only SMD parts are the two SOIC-24 muxes.
- **Pico:** solder it flat by its castellations, or put it on headers.

Every variant has:

- `*-gerbers.zip`: gerbers and drill files
- `*-bom.csv`: bill of materials
- `*-pos.csv`: pick-and-place file
- `*-jlc-bom.csv`, `*-jlc-cpl.csv`: JLCPCB assembly BOM and placement (SMD parts, LCSC numbers, rotations fixed)
- `render-top*.png`: 3D render
- `.kicad_pcb`: the board, which opens in KiCad 10
- `.kicad_sch` and `*-schematic.pdf`: the schematic

[`hw/build.py`](hw/build.py) places the parts, assigns the nets and routes the board, and it is
the source of truth. The schematic is generated from the finished board by
[`hw/schematic.py`](hw/schematic.py), which checks that the two agree pad for pad. See [DESIGN.md](DESIGN.md) for the circuit, burden
sizing, the pinout and the BOM.

## Firmware

[`firmware/`](firmware/) is C for the Pico SDK. It prints one line per scan, at 115200 baud, to
UART1 (J33: GP20 TX, GP21 RX) and to USB serial:

```
I,<ch1 A>,<ch2 A>,...,<ch32 A>
V,<mains V>                      # these three only with an AC adapter in J34
P,<ch1 W>,...,<ch32 W>
F,<ch1 PF>,...,<ch32 PF>
```

To build it:

```bash
export PICO_SDK_PATH=/path/to/pico-sdk     # SDK 2.x
cmake -S firmware -B firmware/build        # add -DPICO_BOARD=pico_w for a Pico W
cmake --build firmware/build
```

To flash it, hold BOOTSEL while plugging in the Pico, then copy `firmware/build/ct_monitor.uf2` to
the drive that appears. GitHub Actions also builds the `.uf2` on every push; download it from the
run's artifacts.

Before you install it, set these at the top of `firmware/main.c`:

- `MAINS_HZ`
- `CT_TURNS` and `RB[]`: 1800 and 60 for the SCT-013-030; for a current-output CT, 2000 and the burden fitted
- `NOISE_COUNTS`, optional
- `VCAL` and `VMUL[]`, if you use J34: calibrate `VCAL` against a meter, and set `VMUL` to -1 for
  circuits on the other leg (2 for 240 V double-pole circuits)

## ESPHome (ESP32 side)

[`esphome/ct-monitor.yaml`](esphome/ct-monitor.yaml) turns the Pico's output into Home Assistant
sensors, each averaged over 10 s: current per circuit, and with J34 also power, power factor and
mains voltage. Wire an ESP32 dev board to J33:

| J33 | ESP32 |
|---|---|
| 1 +5V | 5V / VIN |
| 2 GND | GND |
| 3 TX | GPIO16 (RX) |
| 4 RX | GPIO17 (TX) |

The ESP32 powers the board from its USB supply. To flash it:

```bash
cd esphome
cp secrets.example.yaml secrets.yaml   # fill in Wi-Fi, OTA password and an API key
esphome run ct-monitor.yaml
```

Rename the circuits in Home Assistant, or edit the `name:` lines in the YAML.

## Regenerating the boards

You need KiCad 10 installed. Edit `hw/build.py`, then run:

```bash
hw/export.sh
```

The script rebuilds, routes, runs DRC on, regenerates the schematic for, runs ERC on and exports
all four variants. It stops if any DRC or ERC check fails.

## Safety

The board itself is isolated low voltage, but the CTs go around live mains conductors. Install
them with the panel de-energized, or have an electrician do it. Don't unplug a CT while its
conductor is carrying current.

## License

MIT, for the hardware and the firmware. See [LICENSE](LICENSE).
