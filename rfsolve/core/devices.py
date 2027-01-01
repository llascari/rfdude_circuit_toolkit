"""Diodes, bipolar and field effect transistors, DC sources and ammeters: their parameters, and how KiCad, Qucs-S and circuitRF name them.

All four programs have the diode, the Gummel-Poon transistor, the junction FET and the MOSFET of level 1 of SPICE, so the parameters go over one by one. Three things differ, and each was measured:
what a program takes for a parameter that nobody states (circuitRF has the values of one certain transistor), so all are written; the orientation of the symbols;
and a few parameters that a program does not have. Those are named on the sheet.

The pins here are in this order: anode, cathode; base, collector, emitter; gate, drain, source (, bulk); plus, minus. A current source here delivers at the second pin, those of Qucs-S and circuitRF at the first.

A parameter of 0 is an effect that is absent (Vaf, Var, Ikf, Ikr, Irb, Bv), as in SPICE.
"""
import math
import textwrap

from formulas import number

ZERO = 1e9                                                                  # Genesys writes 1e9 for "none"
DIODE = dict(Is=1e-14, N=1, Rs=0, Cjo=0, Vj=1, M=0.5, Fc=0.5, Tt=0, Bv=0, Ibv=1e-3, Xti=3, Eg=1.11, Kf=0, Af=1, Area=1, Temp=27, Tnom=27)
BIPOLAR = dict(Is=1e-16, Bf=100, Nf=1, Vaf=0, Ikf=0, Ise=0, Ne=1.5, Br=1, Nr=1, Var=0, Ikr=0, Isc=0, Nc=2, Rb=0, Irb=0, Rbm=0, Re=0, Rc=0, Cje=0, Vje=0.75, Mje=0.33, Cjc=0, Vjc=0.75, Mjc=0.33,
               Xcjc=1, Cjs=0, Vjs=0.75, Mjs=0, Fc=0.5, Tf=0, Xtf=0, Vtf=0, Itf=0, Tr=0, Ptf=0, Xtb=0, Xti=3, Eg=1.11, Kf=0, Af=1, Area=1, Temp=27, Tnom=27)
JUNCTION = dict(Vto=-2, Beta=1e-4, Lambda=0, Is=1e-14, Rd=0, Rs=0, Cgs=0, Cgd=0, Pb=1, M=0.5, Fc=0.5, Kf=0, Af=1, Area=1, Temp=27, Tnom=27)
MOS = dict(Vto=0, Kp=2e-5, Gamma=0, Phi=0.6, Lambda=0, W=1e-4, L=1e-4, Ld=0, Tox=0, Is=1e-14, Js=0, Rd=0, Rs=0, Cgso=0, Cgdo=0, Cgbo=0, Cbd=0, Cbs=0, Cj=0, Cjsw=0, Ad=0, As=0, Pd=0, Ps=0, Pb=0.8, Mj=0.5, Mjsw=0.5,
           Fc=0.5, Kf=0, Af=1, Temp=27, Tnom=27)
SIZE = ("W", "L", "Ad", "As", "Pd", "Ps")                                   # of a MOSFET: SPICE has them at the part, not in its model
# kind here: its parameters with the usual values of SPICE, for what is not stated
USUAL = {"D": DIODE, "NPN": BIPOLAR, "PNP": BIPOLAR, "NJF": JUNCTION, "NMOS": MOS, "VSRC": dict(V=0), "ISRC": dict(I=0), "AMP": {}, "TR": dict(N=1)}
ACTIVE = ("D", "NPN", "PNP", "NJF", "NMOS", "VSRC", "ISRC", "AMP")                         # what gives a circuit an operating point. A transformer does not
MODELS = {"BIPNPN": "NPN", "BIPNPN4": "NPN", "VDC": "VSRC", "IPROBE": "AMP", "TRF": "TR"}      # of Genesys: those that the maintainer's own workspaces have
OWN = {"VSRC": {"V": "VDC"}}                           # names of Genesys that differ from those here
CHIEF = ("Is", "N", "Bf", "Vto", "Beta", "Kp", "W", "L", "Tox", "Cgs", "Cgd", "Cgso", "Cgdo", "Rs", "Rb", "Cjo", "Cje", "Cjc", "Tf")            # said on the sheet if the file does not have them
ABOUT = ("Part", "Description", "ParentPartName", "Category", "Library")      # what is no value: only for people
NEUTRAL = {"Ab": 1, "Fb": 1, "Ffe": 1, "Nk": 0.5, "Ns": 1, "Mode": 1, "B": 1, "Nrd": 1, "Nrs": 1}       # of parameters that no other program gets; 0 for the rest
# units that `read_genesys.to_si` leaves alone: s, V, A and degrees Celsius
UNITS = {7001: 1e-9, 7002: 1e-6, 7003: 1e-3, 7004: 1, 9001: 1, 10001: 1, 10002: 1e-3}
KELVIN = 12003


def stated(kind, params, names):
    """({parameter: (formula, number)}, {parameter: text} of what does not fit in, [why it is no such part]). `params`: {name in the file: (text or "", unit code, text for people)}."""
    out, why, own = {}, [], OWN.get(kind, {})
    for k, usual in USUAL[kind].items():
        text, code, _ = params.get(own.get(k, k), ("", 0, ""))
        if not text:
            out[k] = ("%g" % usual, usual)
            continue
        v = number(text, names)
        if v is None:
            why.append("its %s = %s cannot be worked out" % (own.get(k, k), text))
            continue
        f = UNITS.get(code, 1e-9 if code == 7000 and v >= 1e-6 else 1)      # no transistor has a transit time of a microsecond: that unit is ns
        v, text = (v - 273.15, "(%s)-273.15" % text) if code == KELVIN else (v * f, text if f == 1 else "(%s)*%g" % (text, f))
        out[k] = ("0", 0) if k in ("Vaf", "Var", "Ikf", "Ikr", "Irb", "Bv", "Vtf") and abs(v) >= ZERO else (text, v)
    if kind in ("NPN", "PNP") and not why and not params.get("Rbm", ("",))[0]:
        out["Rbm"] = out["Rb"]                                              # as in SPICE
    given = lambda k: number(params.get(k, ("",))[0] or "0", names) != 0
    if kind == "NMOS" and not why:                                          # what SPICE works out from the process if it is not stated
        why += ["its %s is not stated and follows from its %s" % (k, x) for x, ks in (("Tox", ("Kp",)), ("Nsub", ("Vto", "Gamma", "Phi"))) if given(x) for k in ks if not params.get(k, ("",))[0]]
        params = {k: v for k, v in params.items() if k not in ("U0", "Nsub", "Nss", "Tpg") and (k not in ("Nrd", "Nrs") or given("Rsh"))}     # without effect beside those
    bad = [k for k in ("Is", "N", "Bf", "Nf", "Br", "Nr", "Beta", "Kp", "W", "L", "Area") if k in out and out[k][1] <= 0]
    why += ["its %s = %g makes no such part" % (k, out[k][1]) for k in bad]
    known = {own.get(k, k) for k in USUAL[kind]} | ({"IDC"} if kind == "AMP" else set())
    rest = {k: shown for k, (text, _, shown) in params.items() if k not in known and text and number(text, names) != NEUTRAL.get(k, 0)}
    unsaid = [k for k in CHIEF if k in USUAL[kind] and not params.get(k, ("",))[0]]
    if unsaid and not why:
        rest["Not in the file, the usual value is taken"] = ", ".join("%s = %g" % (k, USUAL[kind][k]) for k in unsaid)
    return out, rest, why


def lost(p, has):
    """{parameter: text} of a part that a program cannot hold, and that would change something."""
    return {k: "%.6g" % v for k, (_, v) in p.device.items() if k not in has and v and not math.isclose(v, USUAL[p.kind][k])
            and not (k in ("Vjs", "Mjs") and not p.device["Cjs"][1])}


def remarks(p, gone):
    """(lines for the sheet, notes for the report) on a part that is not complete, or whose values are not all from the file."""
    model, rest = (p.model[0], p.model[1]) if p.model else (p.kind, {})
    said = [k for k in rest if k.startswith("Not in the file")]
    more = {**{k: t for k, t in rest.items() if k not in said and k not in ABOUT}, **gone}
    lines = ["%s (%s): the part here has no %s" % (p.name, model, ", ".join("%s = %s" % x for x in more.items()))] if more else []
    told = ["%s = %s" % (k, rest[k]) for k in ABOUT if k in rest]
    lines += ["%s (%s): %s" % (p.name, model, ", ".join(told))] if told else []
    lines += ["%s (%s): %s: %s" % (p.name, model, k, rest[k]) for k in said]
    return lines, ["%s (%s): without %s, the part here has none" % (p.name, model, ", ".join(more))] if more else []


def of_ports(parts):
    """(lines, notes) on what the sources of the design give and a port here does not. Only a direct voltage changes what is worked out: it moves the operating point."""
    lines, notes = [], []
    active = any(getattr(p, "kind", "") in ACTIVE for p in parts)
    for p in parts:
        if getattr(p, "kind", "") == "PORT" and p.model and p.model[1]:
            bias = [k for k in p.model[1] if k in ("VDC", "IDC")]
            lines.append("Port %d (%s): the port here does not hold %s%s" % (p.num, p.model[0], ", ".join("%s = %s" % x for x in p.model[1].items()),
                         ". Without its direct voltage the operating point is another one" if bias and active else ""))
            if bias and active:
                notes.append("Port %d (%s): without %s, the part here has none. The operating point is another one until a source is added" % (p.num, p.model[0], ", ".join("%s = %s" % (k, p.model[1][k]) for k in bias)))
    coils = [p.name for p in parts if getattr(p, "kind", "") == "TR"]
    if coils and active:
        lines.append("%s: at direct current the windings of a transformer are shorts in Qucs-S, while circuitRF, LTspice and KiCad's simulator pass the voltage by the ratio. Check the operating point" % ", ".join(coils))
        notes.append(lines[-1])
    return lines, notes


def fit(symbol, p, placed):
    """(how the symbol of a program lies best on the pins of the part, where its pins are then). `symbol`: its pins in the order of the part; `placed(q, turns, mirror)`: where that program puts one."""
    want = [(x - p.at[0], y - p.at[1]) for x, y in p.pins]
    cost = lambda way: sum(math.dist(placed(q, *way), w) for q, w in zip(symbol, want))
    way = min(((t, m) for m in (0, 1) for t in range(4)), key=lambda w: (round(cost(w), 6), w[1], w[0]))
    return way, [placed(q, *way) for q in symbol]


def sheet(lines, width=150):
    """The remarks as lines of a sheet: nothing is cut off."""
    return [x for t in lines for x in textwrap.wrap(t, width, subsequent_indent="    ", break_long_words=True)]


# ---- the parts of Qucs-S: name, pins from the middle in the order here, their numbers in Qucs, its properties in their order
QUCS = {"D": ("Diode", [(3, 0), (-3, 0)], (2, 1), "Is N Cjo M Vj Fc Cp=0 Isr=0 Nr=2 Rs Tt Ikf=0 Kf Af Ffe=1 Bv Ibv Temp Xti Eg Tbv=0 Trs=0 Ttt1=0 Ttt2=0 Tm1=0 Tm2=0 Tnom Area Symbol=normal UseGlobTemp=yes LibName=Generic CompName=Generic"),
        "VSRC": ("Vdc", [(3, 0), (-3, 0)], (1, 2), "V"), "ISRC": ("Idc", [(-3, 0), (3, 0)], (2, 1), "I"), "AMP": ("IProbe", [(-3, 0), (3, 0)], (1, 2), ""),
        "TR": ("Tr", [(-3, -3), (3, -3), (-3, 3), (3, 3)], (1, 2, 4, 3), "N"),
        **{k: ("_BJT", [(-3, 0), (0, -3), (0, 3)], (1, 2, 3),
               "Type=%s Is Nf Nr Ikf Ikr Vaf Var Ise Ne Isc Nc Bf Br Rbm Irb Rc Re Rb Cje Vje Mje Cjc Vjc Mjc Xcjc Cjs=0 Vjs Mjs Fc Tf Xtf Vtf Itf Tr Temp Kf Af Ffe=1 Kb=0 Ab=1 Fb=1 Ptf Xtb Xti Eg Tnom Area "
               "UseGlobTemp=yes LibName=Generic CompName=Generic" % k.lower()) for k in ("NPN", "PNP")},
        "NJF": ("JFET", [(-3, 0), (0, -3), (0, 3)], (1, 2, 3), "Type=nfet Vto Beta Lambda Rd Rs Is N=1 Isr=0 Nr=2 Cgs Cgd Pb Fc M Kf Af Ffe=1 Temp Xti=3 Vt0tc=0 Betatce=0 Tnom Area"),
        "NMOS": ("MOSFET", [(-3, 0), (0, -3), (0, 3), (2, 0)], (1, 2, 3, 4), "Type=nfet Vto Kp Gamma Phi Lambda Rd Rs Rg=0 Is N=1 W L Ld Tox Cgso Cgdo Cgbo Cbd Cbs Pb Mj Fc Cjsw Mjsw Tt=0 Nsub=0 Nss=0 Tpg=1 Uo=600 Rsh=0 Nrd=1 Nrs=1 "
                 "Cj Js Ad As Pd Ps Kf Af Ffe=1 Temp Tnom")}
# ---- of circuitRF: symbol, pins, numbers, parameters
CIRCUITRF = {"D": ("Diode", [(0, -2), (0, 2)], (1, 2), {k: "Cj0" if k == "Cjo" else k for k in DIODE}), "VSRC": ("Vdc", [(0, -2), (0, 2)], (1, 2), {"V": "Vdc"}),
             "ISRC": ("Idc", [(0, 2), (0, -2)], (2, 1), {"I": "Idc"}), "AMP": ("IProbe", [(0, 1), (1, 1)], (1, 2), {}),
             "TR": ("Transformer", [(-2, -2), (2, -2), (-2, 2), (2, 2)], (1, 3, 2, 4), {"N": "N"}),
             **{k: ("Bjt" + k.capitalize(), [(-2, 0), (0, -2), (0, 2)], (2, 1, 3), {x: x for x in BIPOLAR if x not in ("Cjs", "Vjs", "Mjs", "Ptf")}) for k in ("NPN", "PNP")},
             "NJF": ("JfetN", [(-2, 0), (0, -2), (0, 2)], (2, 1, 3), {x: x for x in JUNCTION if x not in ("Kf", "Af")}),
             "NMOS": ("Mos1N", [(-2, 0), (0, -2), (0, 2), (2, 0)], (2, 1, 3, 4), {x: x for x in MOS})}
# ---- of KiCad: symbol, pins in steps of 1.27 mm, their numbers, the fields for its simulator, parameters without a place there
KICAD = {"D": ("Device:D", [(3, 0), (-3, 0)], (2, 1), {"Sim.Device": "D", "Sim.Pins": "1=K 2=A"}), "AMP": ("Device:Ammeter_DC", [(0, -4), (0, 4)], (2, 1), {"Sim.Device": "V", "Sim.Type": "DC", "Sim.Pins": "2=+ 1=-"}),
         "TR": ("RF_Microstrip:Transformer", [(-2, -3), (2, -3), (-2, 3), (2, 3)], (1, 2, 3, 4), {"Sim.Device": "SPICE", "Sim.Pins": "1=1 2=2 3=3 4=4"}),
         "VSRC": ("Simulation_SPICE:VDC", [(0, -4), (0, 4)], (1, 2), {"Sim.Device": "V", "Sim.Type": "DC", "Sim.Pins": "1=+ 2=-"}),
         "ISRC": ("Simulation_SPICE:IDC", [(0, -4), (0, 4)], (1, 2), {"Sim.Device": "I", "Sim.Type": "DC", "Sim.Pins": "1=+ 2=-"}),
         **{k: ("Simulation_SPICE:" + k, [(-4, 0), (2, -4), (2, 4)], (2, 1, 3), {"Sim.Device": k, "Sim.Type": "GUMMELPOON", "Sim.Pins": "1=C 2=B 3=E"}) for k in ("NPN", "PNP")},
         "NJF": ("Simulation_SPICE:NJFET", [(-4, 0), (2, -4), (2, 4)], (2, 1, 3), {"Sim.Device": "NJFET", "Sim.Type": "SHICHMANHODGES", "Sim.Pins": "1=D 2=G 3=S"}),
         "NMOS": ("Simulation_SPICE:NMOS_Substrate", [(-3, 0), (2, -4), (2, 4), (4, 4)], (2, 1, 3, 4), {"Sim.Device": "NMOS", "Sim.Type": "MOS1", "Sim.Pins": "1=D 2=G 3=S 4=B"})}
NO_OXIDE = "1"                                                              # Tox of Qucs for a MOSFET without a gate capacitance
KICAD_LACKS = {"NJF": ("M",)}                                               # ngspice reads it and does not use it

# ngspice has coupled inductors (K) but no ideal transformer, and the source names no inductance. So controlled sources, N to 1: the voltage at p is N times that at s, and the current of s is N times that of p; the 0 V source measures it
SUBCIRCUIT = """.subckt ideal_transformer p1 s1 p2 s2 n=1
E1 p1 x s1 s2 {n}
V1 x p2 0
F1 s2 s1 V1 {n}
.ends"""

SHORTS = {**dict.fromkeys(("MLI", "MTAPER", "MST", "MBN", "TLE", "TLP", "L", "AMP", "VSRC"), ((0, 1),)), "MTE": ((0, 1), (0, 2)), "MCR": ((0, 1), (0, 2), (0, 3)), "MCP": ((0, 3), (1, 2)),
          "CPL": ((0, 3), (1, 2))}


def rings(parts):
    """The parts that close a ring without resistance at direct current, such as the second of two lines side by side. A via is a short to ground."""
    up, out = {}, []

    def root(n):
        while up.get(n, n) != n:
            n = up[n]
        return n
    for p in parts:
        for a, b in [(p.nets[0], "ground")] if p.kind == "MVH" else [(p.nets[i], p.nets[k]) for i, k in SHORTS.get(p.kind, ())]:
            a, b = root(a), root(b)
            if a == b and p.name not in out:
                out.append(p.name)
            up[a] = b
    return out
