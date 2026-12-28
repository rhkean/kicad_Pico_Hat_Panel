#!/usr/bin/env python3
"""Build the Pico + Hat panel and its JLCPCB files from the two board files.

Run with KiCad closed:  python3 build_panel.py
The two source boards are only read, never changed.
"""
import copy, csv, json, os, re, shutil, sys, tempfile, zipfile
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
REPOS = os.path.dirname(HERE)
NAME = "Pico_Hat_Panel"
PICO = os.path.join(REPOS, "ESP32-S3_D1_Pico", "ESP32-S3 Pico D1")
HAT = os.path.join(REPOS, "ESP32-S3_WLED_UnderGlow_Hat", "ESP32-S3_WLED_UnderGlow_Hat")

# Panel geometry in mm
W, H = 78.0, 70.0            # JLCPCB Standard assembly needs at least 70 x 70
X0, Y0 = 50.0, 50.0          # top left corner of the panel on the sheet
RAIL, GAP = 5.0, 2.0
TOP = 17.5                   # height of the top rail
BOARD_W = 31.0
TAB, TAB_ROWS = 4.0, (5.61, 23.39)   # tab height; tab centres, between header pins
BITE, BITE_PITCH, BITES, BITE_OUT = 0.6, 0.85, 5, 0.26
# Rotation fixes for JLCPCB, as (footprint name pattern, degrees)
# From the JLCPCB preview, 2026-12-28. The buttons and the CMC look the same turned 180.
ROTATE = [(r"^Texas_DYC-8_SOT-5X3", 270), (r"^QFN-16-1EP_3x3mm", 270), (r"^WDFN6-4_2\.05x2\.05mm", 270), (r"^CMC_0805", 270)]
# Placed at the footprint origin: the pads include large copper shapes, so their centre is not the chip
AT_ORIGIN = {"Chip Antenna 0402"}
# Mating or placeholder symbols that are not real parts
NOT_PLACED = {"U201", "U301", "NT801"}

MM = pcbnew.FromMM
def V(x, y): return pcbnew.VECTOR2I(MM(x), MM(y))
def rect(x0, y0, x1, y1):
    s = pcbnew.SHAPE_POLY_SET(); s.NewOutline()
    for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)): s.Append(V(*p))
    return s

def load_moved(path, prefix, x, y, tmp):
    """Load a board, move it so its top left is at x, y, and prefix its nets."""
    for e in (".kicad_pro", ".kicad_dru"):
        shutil.copy(path + e, os.path.join(tmp, prefix + e))
    src = os.path.join(tmp, prefix + ".kicad_pcb"); shutil.copy(path + ".kicad_pcb", src)
    b = pcbnew.LoadBoard(src)
    outline = pcbnew.SHAPE_POLY_SET(); b.GetBoardPolygonOutlines(outline, True)
    box = outline.BBox(); d = pcbnew.VECTOR2I(MM(x) - box.GetLeft(), MM(y) - box.GetTop())
    classes = {}
    for n, net in b.GetNetsByName().items():
        n = str(n)
        if n: classes[prefix + ("" if n.startswith("/") else "/") + n] = net.GetNetClassName()
    for net in list(b.GetNetsByNetcode().values()):
        n = net.GetNetname()
        if n: net.SetNetname(prefix + ("" if n.startswith("/") else "/") + n)
    for i in list(b.GetFootprints()) + list(b.GetTracks()) + list(b.GetDrawings()) + list(b.Zones()): i.Move(d)
    for i in b.GetDrawings():
        if i.GetClass() == "PCB_TEXT" and "${" in i.GetText(): i.SetText(i.GetShownText(False))
    for f in b.GetFootprints():      # these outlines cover the whole board and mean nothing on a panel
        if f.GetReference() in ("U201", "U301"):
            for g in list(f.GraphicalItems()):
                if g.GetLayer() in (pcbnew.F_CrtYd, pcbnew.B_CrtYd): f.Delete(g)
            f.SetAllowMissingCourtyard(True); f.SetFPID(pcbnew.LIB_ID("", str(f.GetFPID().GetLibItemName())))
    edge = pcbnew.SHAPE_POLY_SET()   # outer edge only; holes stay with their footprints
    for i in range(outline.OutlineCount()): edge.AddOutline(outline.Outline(i))
    outline = edge; outline.Move(d)
    pcbnew.SaveBoard(os.path.join(tmp, prefix + "_moved.kicad_pcb"), b)
    return outline, classes

def items(text):
    """Split a board file into its top level blocks."""
    out, cur = [], None
    for line in text.split("\n")[1:]:
        if cur is None:
            if line.startswith("\t("): cur = [line]
            elif line.startswith(")"): break
            else: continue
        else: cur.append(line)
        if line == "\t)" or (len(cur) == 1 and line.startswith("\t(") and line.count("(") == line.count(")")):
            out.append("\n".join(cur)); cur = None
    return out

KEEP = ("arc", "footprint", "segment", "via", "zone", "group", "gr_", "dimension", "generated", "image")
def is_item(t): return t[2:].startswith(KEEP)
def is_edge(t): return t.startswith("\t(gr_") and '(layer "Edge.Cuts")' in t

def make_project(folder):
    hat = json.load(open(HAT + ".kicad_pro")); pico = json.load(open(PICO + ".kicad_pro"))
    p = copy.deepcopy(hat); p["meta"]["filename"] = NAME + ".kicad_pro"
    rh = p["board"]["design_settings"]["rules"]; rp = pico["board"]["design_settings"]["rules"]
    for k, v in rp.items():
        if k.startswith("min_") and isinstance(v, (int, float)) and k in rh: rh[k] = min(rh[k], v)
    rh["min_copper_edge_clearance"] -= 0.002   # rounding on the curved corners
    p["board"]["design_settings"]["drc_exclusions"] = []
    p["net_settings"]["netclass_patterns"] += [{"netclass": q["netclass"], "pattern": pre + "/" + q["pattern"]}
        for q in hat["net_settings"]["netclass_patterns"] if not q["pattern"].startswith("*") for pre in ("Pico", "Hat")]
    p["sheets"] = []; p.get("schematic", {}).pop("top_level_sheets", None)
    json.dump(p, open(os.path.join(folder, NAME + ".kicad_pro"), "w"), indent=2)
    dru = open(HAT + ".kicad_dru").read().rstrip()
    dru += '\n\n(rule "Hat copper to edge"\n    (constraint edge_clearance (min 0.298mm))\n    (condition "A.NetName == \'Hat/*\'"))\n'
    open(os.path.join(folder, NAME + ".kicad_dru"), "w").write(dru)

def main():
    tmp = tempfile.mkdtemp()
    xp, xh, yb = X0 + RAIL + GAP, X0 + RAIL + GAP + BOARD_W + GAP, Y0 + TOP + GAP - GAP
    op, cp = load_moved(PICO, "Pico", xp, yb, tmp); oh, ch = load_moved(HAT, "Hat", xh, yb, tmp)
    make_project(tmp)
    a = items(open(os.path.join(tmp, "Hat_moved.kicad_pcb")).read())
    c = items(open(os.path.join(tmp, "Pico_moved.kicad_pcb")).read())
    head = [t for t in a if not is_item(t) and not t.startswith(("\t(title_block", "\t(embedded_fonts"))]
    body = [t for t in a + c if is_item(t) and not is_edge(t)]
    unknown = {t[2:].split()[0] for t in a + c if not is_item(t)} - {"version", "generator", "generator_version", "general", "paper", "title_block", "layers", "setup", "embedded_fonts"}
    if unknown: sys.exit(f"Unexpected items in a board file: {unknown}")
    out = os.path.join(tmp, NAME + ".kicad_pcb")
    open(out, "w").write("(kicad_pcb\n" + "\n".join(head + body) + "\n\t(embedded_fonts no)\n)\n")
    b = pcbnew.LoadBoard(out)

    # Frame, slots and tabs
    boards = pcbnew.SHAPE_POLY_SET(op); boards.BooleanAdd(oh)
    void = pcbnew.SHAPE_POLY_SET(boards); void.Inflate(MM(GAP), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.005))
    void.BooleanSubtract(boards)
    # fill the thin wedges between the boards so the slot there is one clean gap
    void.BooleanAdd(rect(xp + BOARD_W, yb, xh, yb + 30)); void.BooleanSubtract(boards)
    gaps = (xp - GAP, xp + BOARD_W, xh + BOARD_W)
    bites = []
    for gx in gaps:
        for r in TAB_ROWS:
            void.BooleanSubtract(rect(gx - 0.01, yb + r - TAB / 2, gx + GAP + 0.01, yb + r + TAB / 2))
            for side in ([gx + GAP - BITE_OUT] if gx == gaps[0] else [gx + BITE_OUT] if gx == gaps[2] else [gx + BITE_OUT, gx + GAP - BITE_OUT]):
                bites += [(side, yb + r + (k - (BITES - 1) / 2) * BITE_PITCH) for k in range(BITES)]
    void.Simplify()
    def line(p, q):
        s = pcbnew.PCB_SHAPE(b, pcbnew.SHAPE_T_SEGMENT); s.SetStart(p); s.SetEnd(q); s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(MM(0.1)); b.Add(s)
    def contour(ch):
        n = ch.PointCount()
        for i in range(n): line(ch.CPoint(i), ch.CPoint((i + 1) % n))
    for i in range(void.OutlineCount()):
        contour(void.Outline(i))
        for j in range(void.HoleCount(i)): sys.exit("A board is not held by any tab")
    frame = rect(X0 + 1, Y0 + 1, X0 + W - 1, Y0 + H - 1); frame.Inflate(MM(1), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.005))
    contour(frame.Outline(0))

    # Mouse bites, tooling holes, fiducials
    def fp(ref, x, y, pads):
        f = pcbnew.FOOTPRINT(b); f.SetReference(ref); f.Reference().SetVisible(False); f.Value().SetVisible(False)
        f.SetAttributes(pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES | pcbnew.FP_BOARD_ONLY)
        f.SetAllowMissingCourtyard(True)
        f.SetPosition(V(x, y)); b.Add(f)
        for px, py, dia, kind in pads:
            p = pcbnew.PAD(f); p.SetShape(pcbnew.PAD_SHAPE_CIRCLE); p.SetSize(V(dia, dia)); p.SetPosition(V(px, py))
            if kind == "hole":
                p.SetAttribute(pcbnew.PAD_ATTRIB_NPTH); p.SetDrillSize(V(dia, dia)); p.SetLayerSet(pcbnew.PAD.UnplatedHoleMask())
            else:
                top = kind == "top"; p.SetAttribute(pcbnew.PAD_ATTRIB_SMD); s = pcbnew.LSET()
                for l in ((pcbnew.F_Cu, pcbnew.F_Mask) if top else (pcbnew.B_Cu, pcbnew.B_Mask)): s.AddLayer(l)
                p.SetLayerSet(s); p.SetLocalSolderMaskMargin(MM(0.5)); p.SetLocalClearance(MM(0.6))
            f.Add(p)
    for n in range(0, len(bites), BITES):
        g = bites[n:n + BITES]; fp(f"MB{n // BITES + 1}", g[0][0], g[0][1], [(x, y, BITE, "hole") for x, y in g])
    E = 3.85
    for n, (x, y) in enumerate(((E, E), (W - E, E), (E, H - E), (W - E, H - E)), 1): fp(f"TH{n}", X0 + x, Y0 + y, [(X0 + x, Y0 + y, 2.0, "hole")])
    # three per side; the uneven spacing shows which way round the panel is
    for n, (x, y) in enumerate(((12, E), (W - 12, E), (18, H - E)), 1):
        for side in ("top", "bottom"): fp(f"FID{n}{side[0].upper()}", X0 + x, Y0 + y, [(X0 + x, Y0 + y, 1.0, side)])
    t = pcbnew.PCB_TEXT(b); t.SetText("ESP32-S3 D1 Pico v2.0 + WLED UnderGlow Hat"); t.SetPosition(V(X0 + W / 2, Y0 + 9)); t.SetLayer(pcbnew.F_SilkS)
    t.SetTextSize(V(1.5, 1.5)); t.SetTextThickness(MM(0.2)); b.Add(t)
    b.GetDesignSettings().SetAuxOrigin(V(X0, Y0 + H))
    b.BuildConnectivity(); pcbnew.SaveBoard(out, b)
    b = pcbnew.LoadBoard(out)
    wrong = [n for n, k in {**cp, **ch}.items() if b.FindNet(n) and b.FindNet(n).GetNetClassName() != k]
    if wrong: sys.exit(f"Net class changed: {wrong[:10]}")
    production(b, tmp)
    # everything worked: put the results in place
    for e in (".kicad_pro", ".kicad_dru", ".kicad_pcb"): shutil.copy(os.path.join(tmp, NAME + e), os.path.join(HERE, NAME + e))
    os.makedirs(os.path.join(HERE, "jlcpcb"), exist_ok=True)
    shutil.copytree(os.path.join(tmp, "production_files"), os.path.join(HERE, "jlcpcb", "production_files"), dirs_exist_ok=True)
    print("Panel built:", len(b.GetFootprints()), "footprints,", W, "x", H, "mm")

def production(b, folder):
    """Write Gerbers, drill files, BOM and CPL the way kicad-jlcpcb-tools does."""
    out = os.path.join(folder, "production_files"); os.makedirs(out, exist_ok=True)
    g = tempfile.mkdtemp(); pc = pcbnew.PLOT_CONTROLLER(b); o = pc.GetPlotOptions()
    o.SetOutputDirectory(g); o.SetFormat(1); o.SetPlotValue(True); o.SetPlotReference(True); o.SetSketchPadsOnFabLayers(False)
    o.SetUseGerberProtelExtensions(False); o.SetCreateGerberJobFile(False); o.SetSubtractMaskFromSilk(True); o.SetUseAuxOrigin(True)
    o.SetUseGerberX2format(True); o.SetIncludeGerberNetlistInfo(True); o.SetDisableGerberMacros(False)
    o.SetDrillMarksType(pcbnew.DRILL_MARKS_NO_DRILL_SHAPE); o.SetPlotFrameRef(False)
    plan = [("CuTop", pcbnew.F_Cu), ("SilkTop", pcbnew.F_SilkS), ("MaskTop", pcbnew.F_Mask), ("PasteTop", pcbnew.F_Paste)]
    plan += [(f"CuIn{i}", getattr(pcbnew, f"In{i}_Cu")) for i in range(1, b.GetCopperLayerCount() - 1)]
    plan += [("CuBottom", pcbnew.B_Cu), ("SilkBottom", pcbnew.B_SilkS), ("MaskBottom", pcbnew.B_Mask), ("EdgeCuts", pcbnew.Edge_Cuts), ("PasteBottom", pcbnew.B_Paste)]
    for n, l in plan:
        o.SetSkipPlotNPTH_Pads(pcbnew.IsCopperLayer(l)); pc.SetLayer(l); pc.OpenPlotfile(n, pcbnew.PLOT_FORMAT_GERBER, n)
        if not pc.PlotLayer(): sys.exit("Could not plot " + n)
    pc.ClosePlot()
    d = pcbnew.EXCELLON_WRITER(b); d.SetOptions(False, False, b.GetDesignSettings().GetAuxOrigin(), False); d.SetFormat(False)
    d.CreateDrillandMapFilesSet(g, True, True)
    with zipfile.ZipFile(os.path.join(out, f"GERBER-{NAME}.zip"), "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(g)):
            if f.endswith(("gbr", "drl", "pdf")): z.write(os.path.join(g, f), f)
    org = b.GetDesignSettings().GetAuxOrigin(); cpl, bom = [], {}
    for f in sorted(b.GetFootprints(), key=lambda f: f.GetReference()):
        r = f.GetReference()
        if r in NOT_PLACED or f.IsDNP() or f.IsExcludedFromPosFiles(): continue
        lcsc = f.GetFieldText("LCSC") if f.HasField("LCSC") else ""
        if not lcsc: sys.exit(f"{r} has no LCSC number")
        box = None
        for p in f.Pads():
            q = p.GetBoundingBox()
            if box is None: box = q
            else: box.Merge(q)
        c = box.GetCenter(); top = f.GetLayer() == pcbnew.F_Cu; name = str(f.GetFPID().GetLibItemName())
        if name in AT_ORIGIN: c = f.GetPosition()
        rot = f.GetOrientationDegrees() if top else 180 - f.GetOrientationDegrees()
        rot += next((v for k, v in ROTATE if re.search(k, name)), 0)
        cpl.append([r, f.GetValue(), name, round((c.x - org.x) / 1e6, 4), round((org.y - c.y) / 1e6, 4), round(rot % 360, 2), "top" if top else "bottom"])
        e = bom.setdefault(lcsc, [f.GetValue(), [], name]); e[1].append(r)
        if e[0] != f.GetValue(): print(f"Note: {lcsc} is called both {e[0]} and {f.GetValue()}")
    with open(os.path.join(out, f"CPL-{NAME}.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["Designator", "Val", "Package", "Mid X", "Mid Y", "Rotation", "Layer"]); w.writerows(cpl)
    with open(os.path.join(out, f"BOM-{NAME}.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["Comment", "Designator", "Footprint", "LCSC", "Quantity"])
        for k, (v, refs, name) in sorted(bom.items(), key=lambda i: i[1][0]): w.writerow([v, ",".join(refs), name, k, len(refs)])
    print(len(cpl), "parts placed,", len(bom), "BOM lines")

if __name__ == "__main__": main()
