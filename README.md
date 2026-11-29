# power-monitor

A 32-channel mains current monitor for a breaker panel. Clip-on current transformers
(SCT-013-000 style) plug into a board with a Raspberry Pi Pico, which measures every circuit
about twice a second and streams the readings over a UART to an ESP32. The ESP32 handles Wi-Fi
and Home Assistant.

![JST through-hole board](hw/render-top-jst-tht.png)

- 2× CD74HC4067 analog muxes into the RP2040's ADC0/ADC1, so 16 select steps cover all 32 channels.
- One burden resistor and one 1 kΩ protection resistor per channel, plus a shared mid-rail bias.
- Apparent current (A RMS) per channel. Real power needs a voltage reference, which isn't built yet
  (see [DESIGN.md](DESIGN.md#not-included-add-when-needed)).

## Board variants

All four come from the same generator and pass KiCad DRC with 0 errors and 0 unconnected.

| Variant | CT connector | Passives | Size | Files (`hw/`) |
|---|---|---|---|---|
| JST, through-hole | JST XH 2-pin | ¼ W axial | 100 × 100 | `power-monitor-jst-tht.*` |
| JST, SMD | JST XH 2-pin | 0603 | 100 × 100 | `power-monitor-jst.*` |
| Jack, SMD | 3.5 mm jack | 0603 | 155 × 100 | `power-monitor.*` |
| Jack, through-hole | 3.5 mm jack | ¼ W axial | 155 × 106 | `power-monitor-tht.*` |

- **JST variants:** cut the plug off each CT and crimp on an XHP-2 housing with SXH-001T-P0.6
  contacts. XH is 2.50 mm pitch, not 2.54 mm. At 100 × 100 the bare boards fall into most fabs'
  cheapest tier.
- **Jack variants:** the CTs plug straight in.
- **Through-hole variants:** the only SMD parts are the two SOIC-24 muxes.
- **Pico:** solder it flat by its castellations, or put it on headers.

Every variant has:

- `*-gerbers.zip`: gerbers and drill files
- `*-bom.csv`: bill of materials
- `*-pos.csv`: pick-and-place file
- `render-top*.png`: 3D render
- `.kicad_pcb`: the board, which opens in KiCad 10

There is no schematic. [`hw/build.py`](hw/build.py) places the parts, assigns the nets and routes
the board, and it is the source of truth. See [DESIGN.md](DESIGN.md) for the circuit, burden
sizing, the pinout and the BOM.

## Firmware

[`firmware/`](firmware/) is C for the Pico SDK. It prints one line per scan, at 115200 baud, to
UART1 (J33: GP20 TX, GP21 RX) and to USB serial:

```
I,<ch1 A>,<ch2 A>,...,<ch32 A>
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
- `RB[]`, which must match the burden resistors fitted on your board
- `NOISE_COUNTS`, optional

## Regenerating the boards

You need KiCad 10 installed. Edit `hw/build.py`, then run:

```bash
hw/export.sh
```

The script rebuilds, routes, runs DRC on and exports all four variants. It stops if any DRC check
fails.

## Safety

The board itself is isolated low voltage, but the CTs go around live mains conductors. Install
them with the panel de-energized, or have an electrician do it. Don't unplug a CT while its
conductor is carrying current.

## License

MIT, for the hardware and the firmware. See [LICENSE](LICENSE).
