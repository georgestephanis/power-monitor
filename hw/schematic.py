"""Generate a KiCad schematic from a built board, so the two can't disagree.

  python3 schematic.py power-monitor-jst-tht.kicad_pcb   ->  power-monitor-jst-tht.kicad_sch

Run with KiCad's bundled Python (needs pcbnew). Every symbol pin gets a net label taken from the
matching footprint pad, or a no-connect flag. Symbols come from KiCad's stock libraries.
"""
import glob, os, re, subprocess, sys, tempfile, uuid
import pcbnew as K

SYMDIR = "/Applications/KiCad/KiCad.app/Contents/SharedSupport/symbols"
NS = uuid.UUID("6f1c3c52-6a5e-4d1b-9a43-6a2f1d1f0c01")


def fp_lib_id(fp):   # build.py loads footprints by file, so the board has no library nickname
    name = fp.GetFPID().GetLibItemName().wx_str()
    hit = glob.glob(f"{SYMDIR}/../footprints/*.pretty/{name}.kicad_mod")
    return f"{os.path.basename(os.path.dirname(hit[0]))[:-7]}:{name}" if hit else name


def uid(*k):   # stable uuids, so a rebuild only diffs where the design changed
    return str(uuid.uuid5(NS, "/".join(map(str, k))))


def sexpr_block(text, start):   # text[start] == "(" -> index past its matching ")"
    depth, i, q = 0, start, False
    while True:
        c = text[i]
        if q:
            if c == "\\": i += 1
            elif c == '"': q = False
        elif c == '"': q = True
        elif c == "(": depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0: return i + 1
        i += 1


_libs = {}
def lib_symbol(lib_id):
    """(text for lib_symbols, pins [(number, x, y, angle)] of unit 1 / body style 1)."""
    lib, name = lib_id.split(":")
    if lib not in _libs:
        _libs[lib] = open(f"{SYMDIR}/{lib}.kicad_sym").read()
    t = _libs[lib]
    m = re.search(r'\n\t\(symbol "%s"\n' % re.escape(name), t)
    body = t[m.start() + 1:sexpr_block(t, m.start() + 2)]
    assert "(extends" not in body, lib_id
    pins = []
    for sm in re.finditer(r'\(symbol "%s_(\d+)_(\d+)"' % re.escape(name), body):
        u, style = map(int, sm.groups())
        if u not in (0, 1) or style not in (0, 1): continue
        sub = body[sm.start():sexpr_block(body, sm.start())]
        for pm in re.finditer(r"\(pin ", sub):
            p = sub[pm.start():sexpr_block(sub, pm.start())]
            x, y, a = map(float, re.search(r"\(at ([-\d.]+) ([-\d.]+) ([-\d.]+)\)", p).groups())
            pins.append((re.search(r'\(number "([^"]*)"', p).group(1), x, y, int(a)))
    return body.replace(f'(symbol "{name}"', f'(symbol "{lib_id}"', 1), pins


def pick(fp):
    ref, fpid = fp.GetReference(), fp.GetFPIDAsString()
    if ref.startswith(("RB", "RS", "R")): return "Device:R"
    if ref.startswith("C"): return "Device:C_Polarized" if ":CP_" in fpid else "Device:C"
    if ref.startswith("D"): return "Device:D_Schottky"
    if ref.startswith("U"): return "74xx:CD74HC4067M"
    if ref.startswith("M"): return "MCU_Module:RaspberryPi_Pico"
    if ref.startswith("H"): return "Mechanical:MountingHole_Pad"
    if ref == "J33": return "Connector_Generic:Conn_01x04"
    if ref == "J34": return "Connector:Barrel_Jack_Switch"
    if "Jack" in fpid: return "Connector_Audio:AudioJack3"
    return "Connector_Generic:Conn_01x02"


def main(pcb):
    board = K.LoadBoard(pcb)
    stem = os.path.splitext(os.path.basename(pcb))[0]
    fps = {fp.GetReference(): fp for fp in board.GetFootprints()}
    nets = {r: {p.GetNumber(): p.GetNetname() for p in fp.Pads() if p.GetNumber()} for r, fp in fps.items()}

    # ---- placement (schematic coords, mm, y down) ----
    pos = {}
    for ch in range(1, 33):   # 4 columns x 8 rows of channel blocks: connector, burden, series R
        c, r = divmod(ch - 1, 8)
        x, y = 25.4 + c * 53.34, 30.48 + r * 30.48
        pos[f"J{ch}"], pos[f"RB{ch}"], pos[f"RS{ch}"] = (x, y), (x + 17.78, y), (x + 30.48, y)
    pos.update({"U1": (256.54, 66.04), "U2": (256.54, 147.32), "M1": (345.44, 101.6),
                "R1": (241.3, 220.98), "R2": (256.54, 220.98), "C3": (271.78, 220.98),
                "C4": (287.02, 220.98), "C1": (302.26, 220.98), "C2": (317.5, 220.98),
                "J33": (345.44, 182.88), "D1": (365.76, 182.88),
                "J34": (241.3, 182.88), "R3": (264.16, 182.88), "R4": (279.4, 182.88)})
    for i, h in enumerate(sorted(r for r in fps if r.startswith("H"))):
        pos[h] = (345.44 + i * 10.16, 220.98)
    missing = set(fps) - set(pos)
    assert not missing, missing

    root = uid(stem, "root")
    out, libs, items = [], {}, []
    font = "(effects (font (size 1.27 1.27))"
    for ref in sorted(fps, key=lambda r: (re.sub(r"\d", "", r), int(re.sub(r"\D", "", r) or 0))):
        fp, (sx, sy) = fps[ref], pos[ref]
        lib_id = pick(fp)
        if lib_id not in libs:
            libs[lib_id] = lib_symbol(lib_id)
            if lib_id.endswith("Pico"):   # the Pico symbol calls GND and AGND both power outputs, but the
                t = libs[lib_id][0]       # board ties AGND (33) to GND on purpose: make AGND passive here
                i = t.index('(number "33"'); j = t.rindex("(pin power_out", 0, i)
                libs[lib_id] = (t[:j] + "(pin passive" + t[j + 14:], libs[lib_id][1])
        pins = libs[lib_id][1]
        xmax = max([p[1] for p in pins] + [0])
        tx, ty = sx + xmax + 2.54, sy - 1.27          # text beside the part (vertical 2-pin parts)
        if all(p[2] == 0 for p in pins) and len(pins) == 2:
            tx, ty = sx - 2.54, sy - 5.08             # horizontal (diode): above it
        elif xmax > 0:
            tx, ty = sx + 2.54, sy - min(p[2] for p in pins) + 1.27   # ICs: under the bottom pin
        props = [("Reference", ref, tx, ty, ""),
                 ("Value", fp.GetValue(), tx, ty + 2.54, ""),
                 ("Footprint", fp_lib_id(fp), sx, sy, " (hide yes)")]
        s = [f'(symbol (lib_id "{lib_id}") (at {sx:.2f} {sy:.2f} 0) (unit 1) (exclude_from_sim no)'
             f' (in_bom {"no" if ref.startswith("H") or fp.IsExcludedFromBOM() else "yes"}) (on_board yes) (dnp {"yes" if fp.IsDNP() else "no"}) (uuid "{uid(stem, ref)}")']
        s += [f'  (property "{k}" "{v}" (at {x:.2f} {y:.2f} 0) {font} (justify left){h}))' for k, v, x, y, h in props]
        seen = set()
        for num, px, py, a in pins:
            if num in seen: continue   # stacked duplicate
            seen.add(num)
            s.append(f'  (pin "{num}" (uuid "{uid(stem, ref, "pin", num)}"))')
            x, y = sx + px, sy - py
            net = nets[ref].get(num, "")
            if net:
                la = {0: 180, 180: 0, 90: 270, 270: 90}[a]
                just = "right" if la in (180, 270) else "left"
                items.append(f'(label "{net}" (at {x:.2f} {y:.2f} {la}) {font} (justify {just} bottom))'
                             f' (uuid "{uid(stem, ref, "lbl", num)}"))')
            else:
                items.append(f'(no_connect (at {x:.2f} {y:.2f}) (uuid "{uid(stem, ref, "nc", num)}"))')
        s.append(f'  (instances (project "{stem}" (path "/{root}" (reference "{ref}") (unit 1)))))')
        out.append("\n".join(s))

    # Power flags: the Pico's VSYS input has no power_out pin driving it (the Pico drives GND).
    flag = lib_symbol("power:PWR_FLAG")
    libs["power:PWR_FLAG"] = flag
    for i, net in enumerate(["VSYS", "+5V"]):
        x, y = 378.46 + i * 12.7, 200.66
        out.append(f'(symbol (lib_id "power:PWR_FLAG") (at {x:.2f} {y:.2f} 0) (unit 1) (exclude_from_sim no)'
                   f' (in_bom no) (on_board no) (dnp no) (uuid "{uid(stem, "flag", net)}")\n'
                   f'  (property "Reference" "#FLG0{i + 1}" (at {x:.2f} {y - 5:.2f} 0) {font} (hide yes)))\n'
                   f'  (property "Value" "PWR_FLAG" (at {x:.2f} {y - 3.81:.2f} 0) {font}))\n'
                   f'  (pin "1" (uuid "{uid(stem, "flag", net, 1)}"))\n'
                   f'  (instances (project "{stem}" (path "/{root}" (reference "#FLG0{i + 1}") (unit 1)))))')
        items.append(f'(label "{net}" (at {x:.2f} {y:.2f} 270) {font} (justify right bottom)) (uuid "{uid(stem, "flaglbl", net)}"))')

    sch = f"{os.path.dirname(pcb) or '.'}/{stem}.kicad_sch"
    with open(sch, "w") as f:
        f.write(f'(kicad_sch (version 20250114) (generator "power-monitor-schematic.py") (generator_version "9.0")\n'
                f' (uuid "{root}") (paper "A3")\n'
                f' (title_block (title "32ch CT monitor {stem}") (rev "0.1") (comment 1 "Generated from {stem}.kicad_pcb by hw/schematic.py - do not edit"))\n'
                f' (lib_symbols\n' + "\n".join(v[0] for v in libs.values()) + ")\n"
                + "\n".join(out) + "\n" + "\n".join(items) +
                '\n (sheet_instances (path "/" (page "1")))\n (embedded_fonts no)\n)\n')

    # Check: the netlist KiCad reads back from the schematic must match the board pad for pad.
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(["kicad-cli", "sch", "export", "netlist", "-o", f"{d}/n.net", sch],
                       check=True, capture_output=True)
        nl = open(f"{d}/n.net").read()
    got = {}
    for nm in re.finditer(r'\(net\s+\(code "\d+"\)\s+\(name "([^"]*)"\)', nl):
        blk = nl[nm.start():sexpr_block(nl, nm.start())]
        name = nm.group(1).lstrip("/")
        for r, p in re.findall(r'\(node\s+\(ref "([^"]+)"\)\s+\(pin "([^"]+)"\)', blk):
            if not r.startswith("#"): got[(r, p)] = "" if name.startswith("unconnected-") else name
    want = {(r, p): n for r, d in nets.items() for p, n in d.items()}
    bad = {k: (want.get(k), got.get(k)) for k in set(want) | set(got) if want.get(k, "") != got.get(k, "")}
    assert not bad, f"schematic/board mismatch: {sorted(bad.items())[:10]}"
    print(f"{sch}: {len(want)} pads match")


if __name__ == "__main__":
    main(sys.argv[1])
