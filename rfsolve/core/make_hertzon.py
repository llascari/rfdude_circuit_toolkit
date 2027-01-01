"""A Hertzon project (.hzn) from the board that every solver of rfsolve gets. Runs in Hertzon's own Python.

  make_hertzon.py job.json out.hzn

The project has two designs of the same board: MoM (planar method of moments, seconds) and FEM (3D, adaptive mesh). In a
metal box it has only FEM. The board height h is a variable, so that Hertzon can sweep it; the outlines are numbers, as KiCad has them.
"""
import json
import sys

from hertzon.model import schema
from hertzon.model.design import Assignment, Design, Project, Report, Setup, Sweep
from hertzon.model.materials import Material


def points(ring):
    return ";".join("%.6g,%.6g" % (x, y) for x, y in ring)


def board(j, name, kind):
    d = Design(name=name, units="mm")
    d.settings["SolutionType"] = kind
    f0, f1 = j["band"]
    x0, y0, x1, y1 = j["edge"]
    size = dict(XSize="%.6g" % (x1 - x0), YSize="%.6g" % (y1 - y0))
    top = "0mm"                                        # layers from the ground up
    for i, l in enumerate(j["layers"]):
        v = "h" if len(j["layers"]) == 1 else "h%d" % (i + 1)
        d.variables[v] = "%.6gmm" % l["t"]
        d.add_object("CreateBox", name="Board%d" % (i + 1), material="Board%d" % (i + 1), Position="%.6g,%.6g,%s" % (x0, y0, top), ZSize=v, **size)
        top = v if top == "0mm" else "%s+%s" % (top, v)
    d.add_object("CreateRectangle", name="Ground", Position="%.6g,%.6g,0mm" % (x0, y0), Axis="Z", **size)
    copper = []
    for i, (ring, holes) in enumerate(j["copper"]):
        z = lambda r: ";".join("%s,%s" % (p, top) for p in points(r).split(";"))
        copper.append(d.add_object("CreatePolyline", name="Copper%d" % (i + 1), Points=z(ring), Closed="True", Covered="True",
                                   Holes="|".join(z(h) for h in holes)).name)

    def assign(to, table, kind, name, objects, **props):
        to.append(Assignment(name, kind, {**schema.defaults(table[kind]), **props}, objects=objects))

    metal = dict(UseThickness="True", Thickness="%.6gum" % (1000 * j["cu_t"]))
    if kind != "Planar MoM":
        metal["Roughness"] = "%.6gum" % (j["rough"] or 0)
        assign(d.boundaries, schema.BOUNDARIES, "Finite Conductivity", "Cu_Ground", ["Ground"], **metal)
        if j["box"]:                                   # air, and walls and a lid of the same copper but smooth
            d.variables["cover"] = "%.6gmm" % j["box"]["cover"]
            d.add_object("CreateBox", name="Air", material="vacuum", Position="%.6g,%.6g,%s" % (x0, y0, top), ZSize="cover", **size)
            lid, high = "%s+cover" % top, dict(ZSize="%s+cover" % top)
            d.add_object("CreateRectangle", name="Lid", Position="%.6g,%.6g,%s" % (x0, y0, lid), Axis="Z", **size)
            for n, x in (("WallX0", x0), ("WallX1", x1)):
                d.add_object("CreateRectangle", name=n, Position="%.6g,%.6g,0mm" % (x, y0), Axis="X", YSize=size["YSize"], **high)
            for n, y in (("WallY0", y0), ("WallY1", y1)):
                d.add_object("CreateRectangle", name=n, Position="%.6g,%.6g,0mm" % (x0, y), Axis="Y", XSize=size["XSize"], **high)
            assign(d.boundaries, schema.BOUNDARIES, "Finite Conductivity", "Cu_Box", ["Lid", "WallX0", "WallX1", "WallY0", "WallY1"],
                   **dict(metal, Roughness="0um"))
    else:                                              # it takes the ground as lossless and has no roughness
        assign(d.boundaries, schema.BOUNDARIES, "Perfect E", "Cu_Ground", ["Ground"])
    assign(d.boundaries, schema.BOUNDARIES, "Finite Conductivity", "Cu_Top", copper, TwoSided="True", **metal)
    for i, p in enumerate(j["ports"], 1):
        along_x, w = p["d"][0] != 0, p["w"]
        at = (p["x"], p["y"] - w / 2) if along_x else (p["x"] - w / 2, p["y"])
        side = dict(Axis="X", YSize="%.6g" % w) if along_x else dict(Axis="Y", XSize="%.6g" % w)
        d.add_object("CreateRectangle", name="Port%d" % i, Position="%.6g,%.6g,0mm" % at, ZSize=top, **side)
        extra = {} if kind == "Planar MoM" else {"PortParasitics": "Port simulation"}
        assign(d.excitations, schema.EXCITATIONS, "Lumped Port", str(i), ["Port%d" % i], PortNumber=str(i), Impedance="50ohm",
               IntegrationLine="%.6g,%.6g,0mm;%.6g,%.6g,%s" % (p["x"], p["y"], p["x"], p["y"], top), **extra)
    if kind == "Planar MoM":
        s = Setup("Setup1", props=schema.defaults(schema.PLANAR_SETUP))
        if "Board" in s.props:                                  # since 0.5: "As drawn" is its default, and moves the phase of a plain line by 0.7 mm at each port. All planar solvers here have an endless board
            s.props["Board"] = "Infinite"
        s.props.update(Frequency="%.9gGHz" % ((f0 + f1) / 2), MeshLevel=j["mesh"])
    else:
        if not j["box"]:
            d.settings.update(AutoOpen="Auto Open", AutoOpenBoundary="Auto")
        s = Setup("Setup1")
        # Mesh for the whole band: one frequency in the stopband of a filter would say little about its passband
        s.props.update(SolutionFrequencyMode="Broadband", LowFrequency="%.9gGHz" % (f0 + 0.15 * (f1 - f0)), BroadbandFrequencies="3",
                       HighFrequency="%.9gGHz" % f1, MaximumPasses=str(j["passes"]), MaximumDeltaS=str(j["delta_s"]), MinimumConvergedPasses="2")
    w = Sweep("Sweep")
    w.props.update(SweepType="Interpolating", Distribution="Linear Count", Start="%.9gGHz" % f0, Stop="%.9gGHz" % f1, Count=str(j["points"]))
    s.sweeps.append(w)
    d.setups.append(s)
    n = len(j["ports"])
    d.reports = [Report("S-parameters", "Rectangular", "Setup1 : Sweep", ["dB(S(%d,1))" % (i + 1) for i in range(n)])]
    return d


def main():
    j = json.load(open(sys.argv[1]))
    p = Project(j["name"])
    for i, l in enumerate(j["layers"]):
        p.materials.append(Material(name="Board%d" % (i + 1), permittivity="%.6g" % l["er"], loss_tangent="%.6g" % l["tand"]))
    p.designs = ([] if j["box"] else [board(j, "MoM", "Planar MoM")]) + [board(j, "FEM", "Modal")]
    p.save(sys.argv[2])


if __name__ == "__main__":
    main()
