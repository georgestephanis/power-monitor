"""Generate the 32-channel CT monitor PCB. Run with KiCad's bundled python:
  /Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3 hw/build.py [jst] [tht]
ponytail: the PCB is the source of truth (nets assigned here); schematic.py derives the schematic from it. See DESIGN.md.
"""
import heapq, math, os, re, sys
import numpy as np
import pcbnew as K

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = "/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints/"
mm = K.FromMM
def V(x, y): return K.VECTOR2I(mm(x), mm(y))
def xy(p): return (K.ToMM(p.x), K.ToMM(p.y))

JST = "jst" in sys.argv[1:]   # `build.py jst` = 2-pin JST XH instead of 3.5mm jacks, 100x90 (cheap fab tier), SMD passives
THT = "tht" in sys.argv[1:]   # `build.py tht` = through-hole passives; muxes stay SOIC (better stocked). Combines with jst.
SUFFIX = ("-jst" if JST else "") + ("-tht" if THT else "")
W, H = (100.0, 90.0) if JST else (155.0, (106.0 if THT else 100.0))
JACK_Y = 12.0            # T pad y of top-row jacks (mouth faces the top edge)
MUX_X, MUX_Y = (50.0, 15.0) if JST else (W / 2 - 2.5, JACK_Y + (18.0 if THT else 15.5))
PITCH, GAP = 9.0, 8.0   # jack pitch; half-gap either side of the mux
# SOIC-24W mux pin geometry: column x offset, pin-1 y offset, pin pitch
MXO, MY0, MPP = 4.65, -6.985, 1.27
# footprints per variant: (lib, name)
FP = {
    "r":   ("Resistor_THT", "R_Axial_DIN0207_L6.3mm_D2.5mm_P2.54mm_Vertical") if THT else ("Resistor_SMD", "R_0603_1608Metric"),
    "c":   ("Capacitor_THT", "C_Disc_D3.0mm_W1.6mm_P2.50mm") if THT else ("Capacitor_SMD", "C_0603_1608Metric"),
    "d":  ("Diode_THT", "D_DO-35_SOD27_P2.54mm_Vertical_AnodeUp") if THT else ("Diode_SMD", "D_SOD-123"),
    "cb":  ("Capacitor_THT", "CP_Radial_D5.0mm_P2.00mm") if THT else ("Capacitor_SMD", "C_1206_3216Metric"),
}
SIG_W, PWR_W, BIAS_W = 0.25, 0.3, 0.5
CLEAR = 0.2
RB_VALUE = "DNP"         # burden: DNP for SCT-013-030 (30 A : 1 V, burden inside the CT). Current-output CT: see DESIGN.md table.

b = K.BOARD()
b.SetCopperLayerCount(2)
ds = b.GetDesignSettings()
nc = ds.m_NetSettings.GetDefaultNetclass()
nc.SetClearance(mm(CLEAR)); nc.SetTrackWidth(mm(SIG_W)); nc.SetViaDiameter(mm(0.6)); nc.SetViaDrill(mm(0.3))

nets = {}
def net(name):
    if name not in nets:
        n = K.NETINFO_ITEM(b, name); b.Add(n); nets[name] = n
    return nets[name]

def place(lib, name, ref, value, x, y, rot=0):
    if name is None: lib, name = FP[lib]
    fp = K.FootprintLoad(LIB + lib + ".pretty", name)
    fp.SetReference(ref); fp.SetValue(value)
    fp.SetPosition(V(x, y)); fp.SetOrientationDegrees(rot)
    fp.Value().SetVisible(False)
    b.Add(fp)
    return fp

def pad(fp, num): return [p for p in fp.Pads() if p.GetNumber() == num][0]
def setnet(fp, num, name):
    for p in fp.Pads():
        if p.GetNumber() == num: p.SetNet(net(name))

def track(pts, netname, layer=K.F_Cu, w=SIG_W):
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        if (x1, y1) == (x2, y2): continue
        t = K.PCB_TRACK(b); t.SetStart(V(x1, y1)); t.SetEnd(V(x2, y2))
        t.SetWidth(mm(w)); t.SetLayer(layer); t.SetNet(net(netname)); b.Add(t)

def via(x, y, netname):
    v = K.PCB_VIA(b); v.SetPosition(V(x, y)); v.SetDrill(mm(0.3)); v.SetWidth(mm(0.6))
    v.SetNet(net(netname)); b.Add(v)

def silk(text, x, y, size=1.0, rot=0):
    t = K.PCB_TEXT(b); t.SetText(text); t.SetPosition(V(x, y)); t.SetLayer(K.F_SilkS)
    t.SetTextSize(V(size, size)); t.SetTextThickness(mm(size * 0.15)); t.SetTextAngleDegrees(rot)
    b.Add(t)

# ---------------------------------------------------------------- outline
for (x1, y1), (x2, y2) in [((0, 0), (W, 0)), ((W, 0), (W, H)), ((W, H), (0, H)), ((0, H), (0, 0))]:
    s = K.PCB_SHAPE(b); s.SetShape(K.SHAPE_T_SEGMENT); s.SetStart(V(x1, y1)); s.SetEnd(V(x2, y2))
    s.SetLayer(K.Edge_Cuts); s.SetWidth(mm(0.1)); b.Add(s)

# ---------------------------------------------------------------- channels
# Top row: mux inputs I0..I7 left of the mux, I8..I15 right of it. The nearest jack gets the top
# track so no track crosses another. The bottom row is the top row rotated 180° about board centre.
def P(x, y, flip): return (W - x, H - y) if flip else (x, y)

def mux_pin_for(i):  # CD74HC4067: I0..I7 = pins 9..2, I8..I15 = pins 23..16
    return str(9 - i) if i < 8 else str(23 - (i - 8))

def build_row(flip, mux_ref, ch_base, sig_prefix, refbase):
    rot = 180 if flip else 0
    mux = place("Package_SO", "SOIC-24W_7.5x15.4mm_P1.27mm", mux_ref, "CD74HC4067M", *P(MUX_X, MUX_Y, flip), rot)
    # THT disc cap stands vertically above the mux, between the two inner channels
    cx, cy = P(MUX_X + 3.0, MUX_Y - 10.0, flip) if THT else P(MUX_X + 3.5, MUX_Y - 9.0, flip)
    cdec = place("c", None, f"C{refbase}", "100n", cx, cy, rot + (90 if THT else 0))
    setnet(cdec, "1", "+3V3"); setnet(cdec, "2", "GND")
    for n, nm in [("24", "+3V3"), ("12", "GND"), ("15", "GND"), ("1", f"{sig_prefix}COM"),
                  ("10", "S0"), ("11", "S1"), ("14", "S2"), ("13", "S3")]:
        setnet(mux, n, nm)
    bias_pts = []
    for i in range(16):
        x0 = MUX_X - GAP - (7 - i) * PITCH if i < 8 else MUX_X + GAP + (i - 8) * PITCH
        ch = ch_base + i if not flip else ch_base + i  # CH number follows mux input index
        jx, jy = P(x0, JACK_Y, flip)
        j = place("Connector_Audio", "Jack_3.5mm_PJ320E_Horizontal", f"J{ch}", "PJ-320E", jx, jy, rot)
        rb = place("r", None, f"RB{ch}", RB_VALUE, *P(x0 + (1.5 if THT else 2.25), JACK_Y + 4.6, flip), rot)
        rs = place("r", None, f"RS{ch}", "1k", *P(x0, JACK_Y + (8.4 if THT else 7.2), flip), rot + (-90 if THT else 90))
        tip, sig = f"CT{ch}", f"{sig_prefix}{i}"
        setnet(j, "T", tip); setnet(j, "S", "VBIAS")
        setnet(rb, "1", tip); setnet(rb, "2", "VBIAS")
        rs_pads = sorted(rs.Pads(), key=lambda p: abs(xy(p.GetPosition())[1] - jy))
        rs_pads[0].SetNet(net(tip)); rs_pads[1].SetNet(net(sig))
        setnet(mux, mux_pin_for(i), sig)
        # copper, in top-row coordinates then mapped
        ty = MUX_Y + MY0 + ((8 - i) if i < 8 else (i - 7)) * MPP
        rs_t, rs_s = (xy(p.GetPosition()) for p in rs_pads)
        track([P(x0, JACK_Y, flip), rs_t], tip)
        track([P(x0, JACK_Y + 4.6, flip), xy(pad(rb, "1").GetPosition())], tip)
        sx, sy = x0 + 4.5, JACK_Y + 1.5
        track([P(sx, sy, flip), P(sx, JACK_Y + 4.6, flip), xy(pad(rb, "2").GetPosition())], "VBIAS")
        # bus runs below the jack's NPTH alignment pegs; short bottom-layer drop from each sleeve
        track([P(sx, sy, flip), P(sx, JACK_Y + 3.0, flip)], "VBIAS", K.B_Cu, BIAS_W)
        sy = JACK_Y + 3.0
        mpx = MUX_X - MXO if i < 8 else MUX_X + MXO
        track([rs_s, P(x0, ty, flip), P(mpx, ty, flip)], sig)
        bias_pts.append(P(sx, sy, flip))
        lx, ly = P(x0 + 3.4, JACK_Y + (6.1 if i == 7 and not THT else 6.8), flip)   # SMD: CH8/24 sits by the mux pin-1 mark
        silk(f"{ch}", lx, ly, 1.2)
    track(bias_pts, "VBIAS", K.B_Cu, BIAS_W)  # bias bus through every sleeve, bottom layer
    return mux

# JST variant: each half = 2 rows x (4 left + 4 right of the mux). Cell, top-half coords, pin 1 (T) at (x0, y0):
# XH connector, Rb across T/S just below it, Rs below that; mux signals are autorouted (SIG_ROUTES).
JST_COLS_L, JST_COLS_R, JST_ROWS = (11.5, 20.0, 28.5, 37.0), (60.5, 69.0, 77.5, 86.0), (4.0, 18.0)
SIG_ROUTES, BIAS_TAPS = [], []

def build_half_jst(flip, mux_ref, ch_base, sig_prefix, refbase):
    rot = 180 if flip else 0
    mux = place("Package_SO", "SOIC-24W_7.5x15.4mm_P1.27mm", mux_ref, "CD74HC4067M", *P(MUX_X, MUX_Y, flip), rot)
    cdec = place("c", None, f"C{refbase}", "100n", *P(MUX_X + 3.5, MUX_Y - 9.0, flip), rot)
    setnet(cdec, "1", "+3V3"); setnet(cdec, "2", "GND")
    if THT: pad(cdec, "2").SetLocalZoneConnection(K.ZONE_CONNECTION_FULL)   # tracks crowd out its thermal spokes
    for n, nm in [("24", "+3V3"), ("12", "GND"), ("15", "GND"), ("1", f"{sig_prefix}COM"),
                  ("10", "S0"), ("11", "S1"), ("14", "S2"), ("13", "S3")]:
        setnet(mux, n, nm)
    # mux input per cell: left column pins carry I0-I7 (I7 at top), right column I8-I15 (I8 at top)
    cells = [(x, JST_ROWS[0], 4 + k) for k, x in enumerate(JST_COLS_L)] + [(x, JST_ROWS[1], k) for k, x in enumerate(JST_COLS_L)] \
          + [(x, JST_ROWS[0], 8 + k) for k, x in enumerate(JST_COLS_R)] + [(x, JST_ROWS[1], 12 + k) for k, x in enumerate(JST_COLS_R)]
    taps = {}   # one sleeve per bus is enough: the bus joins the rest
    for x0, y0, i in cells:
        ch = ch_base + i
        j = place("Connector_JST", "JST_XH_B2B-XH-A_1x02_P2.50mm_Vertical", f"J{ch}", "B2B-XH-A", *P(x0, y0, flip), rot)
        if THT:   # standing axials, pads straight below the XH pins: Rb (T|S) then Rs (T|sig)
            rb = place("r", None, f"RB{ch}", RB_VALUE, *P(x0, y0 + 5.6, flip), rot)
            rs = place("r", None, f"RS{ch}", "1k", *P(x0, y0 + 9.0, flip), rot)
        else:
            rb = place("r", None, f"RB{ch}", RB_VALUE, *P(x0 + 1.25, y0 + 5.3, flip), rot)
            rs = place("r", None, f"RS{ch}", "1k", *P(x0, y0 + 7.8, flip), rot + 90)
        tip, sig = f"CT{ch}", f"{sig_prefix}{i}"
        setnet(j, "1", tip); setnet(j, "2", "VBIAS")
        rb_p = sorted(rb.Pads(), key=lambda p: abs(xy(p.GetPosition())[0] - P(x0, y0, flip)[0]))
        rb_p[0].SetNet(net(tip)); rb_p[1].SetNet(net("VBIAS"))
        rs_p = sorted(rs.Pads(), key=lambda p: abs(xy(p.GetPosition())[1] - P(x0, y0, flip)[1]))
        rs_p[0].SetNet(net(tip)); rs_p[1].SetNet(net(sig))
        setnet(mux, mux_pin_for(i), sig)
        track([P(x0, y0, flip), xy(rs_p[0].GetPosition())], tip)
        if THT:
            track([P(x0 + 2.5, y0, flip), xy(rb_p[1].GetPosition())], "VBIAS")
        else:
            track([P(x0, y0 + 5.3, flip), xy(rb_p[0].GetPosition())], tip)
            track([P(x0 + 2.5, y0, flip), P(x0 + 2.5, y0 + 4.3, flip), xy(rb_p[1].GetPosition())], "VBIAS")
        track([P(x0 + 2.5, y0, flip), P(x0 + 2.5, y0 + 2.2, flip)], "VBIAS", K.B_Cu, BIAS_W)   # drop to the row's bias bus
        SIG_ROUTES.append((sig, rs_p[1], pad(mux, mux_pin_for(i))))
        silk(f"{ch}", *P(x0 - (2.6 if THT else 1.9), y0 + 6.5, flip), 1.2)
        if x0 in (JST_COLS_L[-1], JST_COLS_R[0]): taps[(x0, y0)] = j
    for y0 in JST_ROWS:   # bottom-layer bias bus per row and side, through every sleeve (kept out from under the mux)
        for cols in (JST_COLS_L, JST_COLS_R):
            track([P(cols[0] + 2.5, y0 + 2.2, flip), P(cols[-1] + 2.5, y0 + 2.2, flip)], "VBIAS", K.B_Cu, BIAS_W)
    BIAS_TAPS.extend(pad(j, "2") for j in taps.values())
    return mux

if JST:
    build_half_jst(False, "U1", 1, "A", 1)
    build_half_jst(True, "U2", 17, "B", 2)
else:
    build_row(False, "U1", 1, "A", 1)
    build_row(True, "U2", 17, "B", 2)

# ---------------------------------------------------------------- Pico + bias
# Pico: castellated pads + 2.54mm through-holes, so it can be soldered flat or on headers/socket; USB end flush with the right edge
PCX, PCY = W - 26.63, H / 2   # module centre
pico = place("Module", "RaspberryPi_Pico_Common_Unspecified", "M1", "Raspberry Pi Pico", PCX, PCY, -90)
for n, nm in [("4", "S0"), ("5", "S1"), ("6", "S2"), ("7", "S3"), ("31", "ACOM"), ("32", "BCOM"),
              ("36", "+3V3"), ("33", "GND")] + [(g, "GND") for g in ("3", "8", "13", "18", "23", "28", "38")]:
    setnet(pico, n, nm)

# ESP32 link: 1x4 2.54mm header (5V, GND, TX, RX) on UART1 (GP20/GP21); 5V feeds VSYS via a Schottky
if JST:   # left-side open area, so the board isn't taller than the CT rows need
    J_Y = H / 2 + 1
    jx = place("Connector_PinHeader_2.54mm", "PinHeader_1x04_P2.54mm_Vertical", "J33", "ESP32 link", 5.0, J_Y, 90)
    d1 = place("d", None, "D1", "SD103A" if THT else "1N5819HW", 20.0 if THT else 17.5, J_Y, 180)
else:
    J_Y = PCY + 16.5
    jx = place("Connector_PinHeader_2.54mm", "PinHeader_1x04_P2.54mm_Vertical", "J33", "ESP32 link", W - 11.5, J_Y, -90)
    d1 = place("d", None, "D1", "SD103A" if THT else "1N5819HW", W - 10.0, PCY + 13.2, 180)
for n, nm in [("1", "+5V"), ("2", "GND"), ("3", "UART_TX"), ("4", "UART_RX")]: setnet(jx, n, nm)
setnet(d1, "1", "VSYS"); setnet(d1, "2", "+5V")
for n, nm in [("26", "UART_TX"), ("27", "UART_RX"), ("39", "VSYS")]: setnet(pico, n, nm)
for i, t in enumerate(("5V", "GND", "TX", "RX")):
    silk(t, xy(pad(jx, str(i + 1)).GetPosition())[0], J_Y + 2.0, 0.8)

BX, BY = (34.0 if JST else MUX_X + 21), H / 2
r1 = place("r", None, "R1", "10k", BX, BY - 3, 0)
r2 = place("r", None, "R2", "10k", BX, BY + 3, 0)
c1 = place("cb", None, "C3", "22u", BX - (7 if THT else 6), BY, 90)
c2 = place("c", None, "C4", "100n", BX - (3 if THT else 2.5), BY, 90)
setnet(r1, "1", "+3V3"); setnet(r1, "2", "VBIAS"); setnet(r2, "1", "VBIAS"); setnet(r2, "2", "GND")
for c in (c1, c2): setnet(c, "1", "VBIAS"); setnet(c, "2", "GND")

# AC voltage reference: 9-12 V AC wall transformer -> J34 (plug faces the left edge) -> R3/R4 divider
# riding on VBIAS -> GP28/ADC2. 120k/10k keeps a ~20 V-peak unloaded 12 V adapter inside 0..3.3 V.
VJX, VJY = 14.0, (34.0 if JST else H / 2)
vj = place("Connector_BarrelJack", "BarrelJack_Horizontal", "J34", "9-12V AC", VJX, VJY, 0)
r3 = place("r", None, "R3", "120k", VJX + 5.5, VJY - 1, 0)
r4 = place("r", None, "R4", "10k", VJX + 5.5, VJY + 3, 0)
setnet(vj, "1", "VAC"); setnet(vj, "2", "GND")   # pad 3 (switch) unused
setnet(r3, "1", "VAC"); setnet(r3, "2", "VSENSE"); setnet(r4, "1", "VSENSE"); setnet(r4, "2", "VBIAS")
setnet(pico, "34", "VSENSE")
silk("AC", VJX - 6, VJY + 6, 1.0)

HOLES = [(4, 4), (W - 4, 4), (4, H - 4), (W - 4, H - 4)] if JST else [(5, H / 2 - 12), (5, H / 2 + 12), (W - 4, H / 2 - 15), (W - 4, H / 2 + 15)]
for i, (x, y) in enumerate(HOLES):
    h = place("MountingHole", "MountingHole_3.2mm_M3_Pad", f"H{i+1}", "M3", x, y)
    for p in h.Pads(): p.SetSize(K.F_Cu, V(4.4, 4.4))   # 0.6mm ring: keeps clear of the Pico's castellations (was 6.4)
    setnet(h, "1", "GND")

LEGEND = f"Channel n: Jn, RBn {RB_VALUE} burden (nearer the connector), RSn 1k"
if JST:
    silk("32ch CT monitor v0.1 JST" + (" THT" if THT else ""), 22, H / 2 + 8, 1.5)
    silk("Top CH1-16 = U1/ADC0  Bottom CH17-32 = U2/ADC1", 22, H / 2 + 11, 0.8)
    silk(LEGEND, 22, H / 2 + 13, 0.8)
else:
    silk("32ch CT monitor v0.1" + (" THT" if THT else ""), 33, H / 2 - 5, 1.5)
    silk("Top row CH1-16 = U1 / ADC0   Bottom row CH17-32 = U2 / ADC1", 50, H / 2 + 4, 0.9)
    silk(LEGEND, 50, H / 2 + 6, 0.9)

# ---------------------------------------------------------------- maze router
G = 0.2
NX, NY = int(W / G) + 1, int(H / G) + 1
GX, GY = np.meshgrid(np.arange(NX) * G, np.arange(NY) * G, indexing="ij")
owner = np.zeros((2, NX, NY), np.int32)        # 0 free, >0 net code, -1 blocked
LAYERS = (K.F_Cu, K.B_Cu)
RW = PWR_W
INFL = CLEAR + RW / 2 + 0.1                     # keep-out around foreign copper for route centrelines

def stamp(li, mask, code):
    o = owner[li]
    o[mask & (o == 0)] = code
    o[mask & (o != code) & (o != 0)] = -1

def box(x1, y1, x2, y2):
    i1, i2 = max(0, math.ceil(x1 / G)), min(NX, math.floor(x2 / G) + 1)
    j1, j2 = max(0, math.ceil(y1 / G)), min(NY, math.floor(y2 / G) + 1)
    return slice(i1, i2), slice(j1, j2)

def stamp_seg(li, a, bb, half, code):
    (x1, y1), (x2, y2) = a, bb
    r = half + INFL
    sl = box(min(x1, x2) - r, min(y1, y2) - r, max(x1, x2) + r, max(y1, y2) + r)
    px, py = GX[sl], GY[sl]
    dx, dy = x2 - x1, y2 - y1
    L = dx * dx + dy * dy
    t = np.clip(((px - x1) * dx + (py - y1) * dy) / L, 0, 1) if L else 0
    d = np.hypot(px - (x1 + t * dx), py - (y1 + t * dy))
    m = np.zeros((NX, NY), bool); m[sl] = d <= r
    stamp(li, m, code)

def stamp_pad(p):
    code = p.GetNetCode() or -1
    bb = p.GetBoundingBox()
    x1, y1 = xy(bb.GetPosition()); x2, y2 = x1 + K.ToMM(bb.GetWidth()), y1 + K.ToMM(bb.GetHeight())
    sl = box(x1 - INFL, y1 - INFL, x2 + INFL, y2 + INFL)
    m = np.zeros((NX, NY), bool); m[sl] = True
    for li, L in enumerate(LAYERS):
        if p.IsOnLayer(L) or p.GetAttribute() == K.PAD_ATTRIB_NPTH:
            stamp(li, m, code)

for fp in b.GetFootprints():
    for p in fp.Pads(): stamp_pad(p)
for t in b.GetTracks():
    stamp_seg(LAYERS.index(t.GetLayer()), xy(t.GetStart()), xy(t.GetEnd()), K.ToMM(t.GetWidth()) / 2, t.GetNetCode())
# board edge and the underside of the Pico module (its test pads) are off-limits
edge = (GX < 0.6) | (GX > W - 0.6) | (GY < 0.6) | (GY > H - 0.6)
for li in (0, 1): owner[li][edge] = -1
owner[0][box(PCX - 26, PCY - 7.6, PCX + 26, PCY + 7.6)] = -1   # under the module, inside its pad rows (test pads)
for z in pico.Zones():   # footprint rule areas: Pico W antenna, test-pad and USB keepouts
    if not z.GetIsRuleArea(): continue
    bb = z.GetBoundingBox()
    x1, y1 = xy(bb.GetPosition()); sl = box(x1 - INFL, y1 - INFL, x1 + K.ToMM(bb.GetWidth()) + INFL, y1 + K.ToMM(bb.GetHeight()) + INFL)
    for li, L in enumerate(LAYERS):
        if z.IsOnLayer(L): owner[li][sl] = -1

def pad_cells(p):
    cells = []
    bb = p.GetBoundingBox()
    x1, y1 = xy(bb.GetPosition()); x2, y2 = x1 + K.ToMM(bb.GetWidth()), y1 + K.ToMM(bb.GetHeight())
    for i in range(int(x1 / G), int(x2 / G) + 2):
        for j in range(int(y1 / G), int(y2 / G) + 2):
            if p.HitTest(V(i * G, j * G)):
                for li, L in enumerate(LAYERS):
                    if p.IsOnLayer(L): cells.append((li, i, j))
    return cells

DIRS = [(1, 0, 1), (-1, 0, 1), (0, 1, 1), (0, -1, 1), (1, 1, 1.414), (1, -1, 1.414), (-1, 1, 1.414), (-1, -1, 1.414)]

def astar(code, sources, targets, tcenter):
    ok = (owner == 0) | (owner == code)
    blk = ~ok
    d = blk.copy()
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            d |= np.roll(np.roll(blk, di, 1), dj, 2)
    via_ok = ~(d[0] | d[1])
    tset = set(targets)
    tx, ty = tcenter[0] / G, tcenter[1] / G
    def h(i, j):
        a, c = abs(i - tx), abs(j - ty)
        return max(a, c) + 0.414 * min(a, c)
    openq, came, g = [], {}, {}
    for s in sources:
        g[s] = 0; came[s] = None; heapq.heappush(openq, (h(s[1], s[2]), 0, s, None))
    while openq:
        f, gc, cur, dirn = heapq.heappop(openq)
        if gc > g.get(cur, 1e18): continue
        if cur in tset:
            path = []
            while cur is not None: path.append(cur); cur = came[cur]
            return path[::-1]
        li, i, j = cur
        steps = [((li, i + di, j + dj), c + (1.0 if dirn not in (None, (di, dj)) else 0), (di, dj)) for di, dj, c in DIRS]
        if via_ok[i, j]: steps.append(((1 - li, i, j), 6, dirn))
        for nxt, c, nd in steps:
            l2, i2, j2 = nxt
            if not (0 <= i2 < NX and 0 <= j2 < NY) or not ok[l2, i2, j2]: continue
            if nd and nd[0] and nd[1] and l2 == li and not (ok[li, i + nd[0], j] and ok[li, i, j + nd[1]]): continue
            ng = gc + c
            if ng < g.get(nxt, 1e18):
                g[nxt] = ng; came[nxt] = cur
                heapq.heappush(openq, (ng + h(i2, j2), ng, nxt, nd))
    return None

def emit(path, code, name, w):
    runs, cur = [], [path[0]]
    for c in path[1:]:
        if c[0] != cur[-1][0]:
            runs.append(cur); via(c[1] * G, c[2] * G, name)
            stamp_seg(0, (c[1] * G, c[2] * G), (c[1] * G, c[2] * G), 0.3, code)
            stamp_seg(1, (c[1] * G, c[2] * G), (c[1] * G, c[2] * G), 0.3, code)
            cur = [c]
        else: cur.append(c)
    runs.append(cur)
    for run in runs:
        pts = [(c[1] * G, c[2] * G) for c in run]
        simp = [pts[0]]
        for k in range(1, len(pts) - 1):
            a, m, z = simp[-1], pts[k], pts[k + 1]
            if (m[0] - a[0]) * (z[1] - m[1]) != (m[1] - a[1]) * (z[0] - m[0]): simp.append(m)
        if len(pts) > 1: simp.append(pts[-1])
        li = run[0][0]
        track(simp, name, LAYERS[li], w)
        for a, z in zip(simp, simp[1:]): stamp_seg(li, a, z, w / 2, code)

def route(name, pads, w=PWR_W):
    code = net(name).GetNetCode()
    tree = []
    first = pads[0]
    tree += pad_cells(first)
    centers = {c: xy(first.GetPosition()) for c in tree}
    for p in sorted(pads[1:], key=lambda p: math.dist(xy(p.GetPosition()), xy(first.GetPosition()))):
        tc = pad_cells(p)
        path = astar(code, tree, tc, xy(p.GetPosition()))
        if not path:
            print("  UNROUTED", name, p.GetParentFootprint().GetReference(), p.GetNumber()); continue
        emit(path, code, name, w)
        s, e = path[0], path[-1]
        if s in centers: track([centers[s], (s[1] * G, s[2] * G)], name, LAYERS[s[0]], w)
        track([(e[1] * G, e[2] * G), xy(p.GetPosition())], name, LAYERS[e[0]], w)
        for c in tc: centers[c] = xy(p.GetPosition())
        tree += path + tc

fps = {f.GetReference(): f for f in b.GetFootprints()}
def pads_of(name): return [p for f in b.GetFootprints() for p in f.Pads() if p.GetNetname() == name and f.GetReference()[0] != "H"]
def P_(ref, n): return pad(fps[ref], n)

for sig, a, z in sorted(SIG_ROUTES, key=lambda r: math.dist(xy(r[1].GetPosition()), xy(r[2].GetPosition()))):
    route(sig, [a, z], SIG_W)
route("UART_TX", [P_("M1", "26"), P_("J33", "3")], SIG_W)
route("UART_RX", [P_("M1", "27"), P_("J33", "4")], SIG_W)
SEL = [("S0", "4"), ("S1", "5"), ("S2", "6"), ("S3", "7")]
for s, n in (SEL):
    route(s, [P_("M1", n), P_("U1", {"S0": "10", "S1": "11", "S2": "14", "S3": "13"}[s]),
              P_("U2", {"S0": "10", "S1": "11", "S2": "14", "S3": "13"}[s])], SIG_W)
route("ACOM", [P_("U1", "1"), P_("M1", "31")], SIG_W)
route("BCOM", [P_("U2", "1"), P_("M1", "32")], SIG_W)
route("+3V3", [P_("M1", "36"), P_("R1", "1"), P_("C1", "1"), P_("U1", "24"), P_("C2", "1"), P_("U2", "24")])
route("VBIAS", [P_("R1", "2"), P_("R2", "1"), P_("C3", "1"), P_("C4", "1"), P_("R4", "2")] + (BIAS_TAPS if JST else [P_("J8", "S"), P_("J24", "S")]), BIAS_W)
route("GND", [P_("M1", "38"), P_("R2", "2"), P_("C3", "2"), P_("C4", "2"), P_("C1", "2"), P_("U1", "12"),
              P_("U1", "15"), P_("C2", "2"), P_("U2", "12"), P_("U2", "15"), P_("M1", "33")])
route("+5V", [P_("J33", "1"), P_("D1", "2")])
route("VSYS", [P_("D1", "1"), P_("M1", "39")])
route("VAC", [P_("J34", "1"), P_("R3", "1")])
route("VSENSE", [P_("R3", "2"), P_("R4", "1"), P_("M1", "34")], SIG_W)

# ---------------------------------------------------------------- ground pours
for n in ("3", "8", "13", "18", "23", "28", "33", "38"):  # ponytail: Pico GND pins boxed in by tracks; solid join beats a starved thermal
    for p in fps["M1"].Pads():
        if p.GetNumber() == n: p.SetLocalZoneConnection(K.ZONE_CONNECTION_FULL)
for L in LAYERS:
    z = K.ZONE(b); z.SetLayer(L); z.SetNet(net("GND"))
    z.SetLocalClearance(mm(0.3)); z.SetMinThickness(mm(0.25))
    z.SetPadConnection(K.ZONE_CONNECTION_THERMAL)
    o = z.Outline(); o.NewOutline()
    for x, y in [(0.3, 0.3), (W - 0.3, 0.3), (W - 0.3, H - 0.3), (0.3, H - 0.3)]: o.Append(mm(x), mm(y))
    b.Add(z)
K.ZONE_FILLER(b).Fill(b.Zones())

# ---------------------------------------------------------------- reference labels
# Upright, one size, first free spot around each part (below, above, right, left, then sliding).
# Channel cells (Jn/RBn/RSn) have no room for three refs: they show the channel number only, and the
# LEGEND silk says which part is which. ponytail: greedy bbox test, not glyph shapes; any other ref
# with no free spot is hidden and printed.
REF_H, GAP_ = 0.8, 0.25
def bbox(it):
    r = it.GetBoundingBox(); return (K.ToMM(r.GetLeft()), K.ToMM(r.GetTop()), K.ToMM(r.GetRight()), K.ToMM(r.GetBottom()))
def grow(a, c): return (min(a[0], c[0]), min(a[1], c[1]), max(a[2], c[2]), max(a[3], c[3]))
def hit(a, c): return a[0] < c[2] + GAP_ and c[0] < a[2] + GAP_ and a[1] < c[3] + GAP_ and c[1] < a[3] + GAP_
body, crt, obst = {}, {}, [bbox(t) for t in b.GetDrawings() if t.GetLayer() == K.F_SilkS and isinstance(t, K.PCB_TEXT)]
for f in b.GetFootprints():   # a ref may sit over a neighbour's courtyard, never its own (it'd be under the part)
    hard = [bbox(p) for p in f.Pads()] + [bbox(g) for g in f.GraphicalItems() if g.GetLayer() == K.F_SilkS]
    crt[f.GetReference()] = [bbox(g) for g in f.GraphicalItems() if g.GetLayer() == K.F_CrtYd]
    obst += hard
    boxes = hard + crt[f.GetReference()]
    body[f.GetReference()] = boxes[0]
    for c in boxes[1:]: body[f.GetReference()] = grow(body[f.GetReference()], c)
hidden = []
for f in sorted(b.GetFootprints(), key=lambda f: (body[f.GetReference()][2] - body[f.GetReference()][0]) * (body[f.GetReference()][3] - body[f.GetReference()][1])):
    t = f.Reference()
    t.SetTextSize(V(REF_H, REF_H)); t.SetTextThickness(mm(0.15)); t.SetTextAngleDegrees(0)
    t.SetHorizJustify(K.GR_TEXT_H_ALIGN_CENTER); t.SetVertJustify(K.GR_TEXT_V_ALIGN_CENTER)
    if f.GetReference()[0] == "H" or re.fullmatch(r"(J|RB|RS)([1-9]|[12]\d|3[0-2])", f.GetReference()):
        t.SetVisible(False); continue
    t.SetPosition(V(0, 0)); tb = bbox(t); hw, hh = (tb[2] - tb[0]) / 2, (tb[3] - tb[1]) / 2
    x1, y1, x2, y2 = body[f.GetReference()]; cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    d = GAP_ + 0.05
    spots = [(cx, y2 + d + hh), (cx, y1 - d - hh), (x2 + d + hw, cy), (x1 - d - hw, cy)]
    spots += [(x + s, y) for s in (0.5, -0.5, 1, -1, 1.5, -1.5, 2, -2) for x, y in spots[:2]]
    spots += [(x, y + s) for s in (0.5, -0.5, 1, -1, 1.5, -1.5, 2, -2) for x, y in spots[2:4]]
    for x, y in spots:
        r = (x - hw, y - hh, x + hw, y + hh)
        if r[0] > 0.5 and r[1] > 0.5 and r[2] < W - 0.5 and r[3] < H - 0.5 and not any(hit(r, o) for o in obst + crt[f.GetReference()]):
            t.SetPosition(V(x, y)); obst.append(r); break
    else:
        t.SetVisible(False); hidden.append(f.GetReference())
if hidden: print("  refs hidden (no room):", " ".join(hidden))

out = os.path.join(HERE, f"power-monitor{SUFFIX}.kicad_pcb")
for f in b.GetFootprints():
    if f.GetValue() == "DNP": f.SetDNP(True); f.SetExcludedFromBOM(True); f.SetExcludedFromPosFiles(True)
b.Save(out)
print("saved", out)

# BOM for assembly quotes, grouped by value + footprint. ponytail: MPNs only where the part isn't generic; fab picks R/C.
import csv, itertools
MPN = {"CD74HC4067M": "CD74HC4067M96", "B2B-XH-A": "B2B-XH-A(LF)(SN)", "PJ-320E": "PJ-320E", "1N5819HW": "1N5819HW-7-F",
       "SD103A": "SD103A-TR", "Raspberry Pi Pico": "SC0915"}
parts = sorted(((f.GetValue(), f.GetFPIDAsString(), f.GetReference()) for f in b.GetFootprints() if f.GetReference()[0] != "H" and not f.IsExcludedFromBOM()),
               key=lambda t: (t[0], t[1]))
with open(os.path.join(HERE, f"power-monitor{SUFFIX}-bom.csv"), "w", newline="") as fh:
    w = csv.writer(fh); w.writerow(["Qty", "Value", "Footprint", "MPN", "Refs"])
    for (val, fpid), grp in itertools.groupby(parts, key=lambda t: (t[0], t[1])):
        refs = [g[2] for g in grp]
        w.writerow([len(refs), val, fpid, MPN.get(val, ""), " ".join(refs)])

# JLCPCB assembly files: SMD parts with an LCSC number. THT parts (jacks, headers, Pico) are left for hand soldering.
# Rotation offsets are where LCSC's footprint model differs from KiCad's (checked in JLC's placement viewer).
LCSC = {"100n": "C14663", "10k": "C25804", "120k": "C25808", "1k": "C21190", "22u": "C12891", "1N5819HW": "C82544", "CD74HC4067M": "C496123"}
ROT = {"C496123": -90}
fab = [f for f in b.GetFootprints() if f.GetValue() in LCSC and f.GetAttributes() & K.FP_SMD and not f.IsExcludedFromPosFiles()]
key = lambda f: (f.GetValue(), f.GetFPID().GetLibItemName().wx_str())
refkey = lambda r: (r.rstrip("0123456789"), int(r[len(r.rstrip("0123456789")):]))
with open(os.path.join(HERE, f"power-monitor{SUFFIX}-jlc-bom.csv"), "w", newline="") as fh:
    w = csv.writer(fh); w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
    for (val, fpn), grp in itertools.groupby(sorted(fab, key=key), key=key):
        w.writerow([val, ",".join(sorted((g.GetReference() for g in grp), key=refkey)), fpn, LCSC[val]])
with open(os.path.join(HERE, f"power-monitor{SUFFIX}-jlc-cpl.csv"), "w", newline="") as fh:
    w = csv.writer(fh); w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
    for f in sorted(fab, key=lambda f: refkey(f.GetReference())):
        p = f.GetPosition()
        w.writerow([f.GetReference(), f"{K.ToMM(p.x):.6f}mm", f"{-K.ToMM(p.y):.6f}mm", "Top",
                    f"{(f.GetOrientationDegrees() + ROT.get(LCSC[f.GetValue()], 0)) % 360:.6f}"])
