# The neutral netlist, `.rfnet`

The complete description of the file, version 1, for developers and coding agents whose program shall hand a circuit to `rfsolve` or take one from it. You should need nothing else: no knowledge of Genesys, KiCad, Qucs-S, circuitRF or LTspice, and none of our code.

A `.rfnet` file is one JSON object with the parts of a circuit, the nets between them, and their values in SI units. It holds **schematics, not layouts**.

- [A first file](#a-first-file) · [The rules in short](#the-rules-in-short) · [The file](#the-file) · [A part](#a-part) · [All kinds of parts](#all-kinds-of-parts)
- [Ideal lines](#ideal-lines-exactly) and [transformer, exactly](#transformer-exactly) · [Diodes and transistors](#diodes-and-transistors) · [Placeholders](#placeholders) · [Board](#board) · [Names and formulas](#names-and-formulas) · [Drawing](#drawing)
- [Write one from your program](#write-one-from-your-program) · [Read one in your program](#read-one-in-your-program) · [Errors](#errors) · [Versions](#versions-and-entries-of-your-own) · [What it does not hold](#what-it-does-not-hold)

The program behind this page is [`netlist.py`](../rfsolve/core/netlist.py); the tests compare every table and example here with it. The machine-readable part is the [JSON Schema](schemas/rfnet-1.schema.json).

## A first file

```json
{"rfnet": 1, "name": "match", "band": [1e9, 3e9],
 "parts": [
  {"name": "P1",  "kind": "port", "number": 1,  "nets": ["in"],          "values": {"R": 50}},
  {"name": "C1",  "kind": "C",                  "nets": ["in", "0"],     "values": {"C": 1.5e-12}},
  {"name": "L1",  "kind": "L",                  "nets": ["in", "mid"],   "values": {"L": 2.2e-9}},
  {"name": "TL1", "kind": "ideal-line",         "nets": ["mid", "stub"], "values": {"Z": 70, "E": 40, "F": 2e9}},
  {"name": "TL2", "kind": "ideal-line",         "nets": ["mid", "out"],  "values": {"Z": 50, "E": 30, "F": 2e9}},
  {"name": "P2",  "kind": "port", "number": 2,  "nets": ["out"],         "values": {"R": 25}}]}
```

```bash
rfsolve convert match.rfnet --to genesys,qucs,circuitrf-sch,kicad-sch,ltspice --out made
```

A matching network: `C1` to ground, `L1` in series, an open stub `TL1` and a line to port 2. There is no drawing in the file, and none is needed: `rfsolve` makes one.

## The rules in short

1. **UTF-8 text, one JSON object.** Numbers are JSON numbers, never text: `1.5e-12`, not `"1.5p"`. No NaN, no infinity.
2. **SI units everywhere:** ohm, H, F, m, Hz, V, A, s. Only angles are in degrees, and temperatures in degrees Celsius.
3. **Pins with the same net name are connected.** The order of `nets` is the [order of the pins](#all-kinds-of-parts).
4. **Ground** is the net `0`, `gnd` or `ground`, in any case. `rfsolve` writes `ground`.
5. **Other net names are free text** and are compared exactly: `A` and `a` are two nets. A whole number is allowed too: `1`, `1.0` and `"1"` are the same net.
6. **An open end** is a net with only one pin. It needs no part.
7. **Names of parts** begin with a letter, digit or `_`; then letters, digits, `_`, space, `.`, `+`, `-`. Two names that differ only in case or in such signs count as the same, and are refused.
8. **The order of the parts** means nothing.

## The file

| Entry | Needed | What it is |
| --- | --- | --- |
| `rfnet` | yes | `1`, the [version](#versions-and-entries-of-your-own) |
| `parts` | yes | list of [parts](#a-part), at least one |
| `name` | no | name of the circuit, also of the files that are made. Without it: the name of the file |
| `band` | no | `[start, stop]` in Hz: what a simulation will calculate. Without it 0.1 to 10 GHz, and a note |
| `board` | if there is a microstrip part | the [board](#board) |
| `names` | no | [names](#names-and-formulas) for formulas |
| `drawing` | no | [places of the symbols, and wires](#drawing) |
| `needs` | no | words that a reader [must know](#versions-and-entries-of-your-own) |
| `made_by` | no | program and version that wrote the file. Shown in messages |
| `from` | no | where the circuit comes from, for people |

## A part

| Entry | Needed | What it is |
| --- | --- | --- |
| `name` | yes | unique in the file |
| `kind` | yes | one of the [kinds](#all-kinds-of-parts), spelled exactly so |
| `nets` | yes | one for each pin, in the order of the pins |
| `values` | [by kind](#all-kinds-of-parts) | object of numbers. An unknown name is refused, because the circuit would be another one |
| `formulas` | no | object of texts: how a value is [worked out](#names-and-formulas). The number stays in `values` |
| `number` | for a port | 1, 2, 3 … without gaps |
| `square` | no | of a `bend`: `true` if its outer corner is not cut. Otherwise it is a mitred bend |
| `common_edge` | no | of a `step`: `true` if the two lines are in line at one edge. Otherwise they are centred. Only Qucs-S gets something from it today: a [small inductor](literature.md#a-correction-to-wad91) |
| `model`, `says`, `pins` | no | texts of a [placeholder](#placeholders). At a diode or transistor `model` and `says` are what the source had and no program needs |

A program for matching networks needs only `port`, `R`, `L`, `C` and `ideal-line`.

## All kinds of parts

| Kind | Nets, in this order | Values |
| --- | --- | --- |
| `port` | one; its other side is ground | `R` in ohm, above 0: the reference impedance of the S-parameters there. Also `"number"` |
| `R` | two | `R` in ohm |
| `L` | two | `L` in H |
| `C` | two | `C` in F |
| `ideal-line` | two | `Z`, `E`, `F` or `Z`, `L`, `K`, never mixed ([exactly](#ideal-lines-exactly)) |
| `ideal-coupled-lines` | line 1 left, line 2 left, line 2 right, line 1 right | `ZE`, `ZO`, `L`, `KE`, `KO` ([exactly](#ideal-lines-exactly)) |
| `microstrip` | two | `W` width, `L` length, in m |
| `taper` | two | `W1` at the first net, `W2` at the second, `LEN` length |
| `coupled-lines` | line 1 left, line 2 left, line 2 right, line 1 right | `W` width of each, `L` length, `S` gap between their edges |
| `tee` | left, right, branch | `W1` left, `W2` right, `WS` branch |
| `cross` | left, right, up, down | `W1` of left and right, `W2` of up and down |
| `bend` | two | `W`. Also `"square"` |
| `step` | two | `W1` at the first net, `W2` at the second. Each can be left out: then the one line on that net tells it. Also `"common_edge"` |
| `open-end` | one | `W`. Not needed: an open net gets its end by itself |
| `via` | one; its other end is ground | `D`, diameter of the drill |
| `transformer` | primary, secondary, primary back, secondary back | `N`: primary has N turns for 1 of the secondary, [exactly](#transformer-exactly). Without it 1 |
| `dc-voltage` | plus, minus | `V`, needed |
| `dc-current` | two; the current leaves the source at the second | `I` in A, needed |
| `ammeter` | two | none: a short |
| `diode` | anode, cathode | [names of SPICE](#diodes-and-transistors) |
| `npn` | base, collector, emitter | the same |
| `pnp` | base, collector, emitter | the same |
| `jfet-n` | gate, drain, source | the same |
| `mosfet-n` | gate, drain, source, bulk | the same |
| `placeholder` | any number, at least one | none. [Text only](#placeholders) |

The parts with more than two pins, as they are drawn. The numbers are the places in `nets`, starting at 1:

```text
coupled-lines, ideal-coupled-lines     tee               cross             transformer

  1 ======= 4   line 1            1 ----+---- 2         3              1 --.  .-- 2
  2 ======= 3   line 2                  |           1 --+-- 2              )||(
                                        3               4              3 --'  '-- 4
```

**Check the order at coupled lines.** It goes around the part; pin 4 is opposite pin 1. If your program counts line by line (1 to 2, 3 to 4), its nets a, b, c, d are written `[a, c, d, b]`.

Values must be above 0. Exceptions: `R`, `L` and `C` may be 0 or negative, `E` may be 0, and sources and transistors have their own rules. A resistor of 0 ohm is lost in LTspice, so that file is not made; join the two nets instead.

**Lengths of microstrip parts** end at the edges of the tee, cross or bend between them, and in the middle of a via. The square in the middle of a tee belongs to the tee.

Not every program has every part. If one cannot hold a part, its file is refused and the message names the part; the other files are made. `rfsolve formats` lists the programs, [the README](../rfsolve/README.md#translate-layouts-into-other-programs) the exceptions.

## Ideal lines, exactly

Without loss, and with ground as the return. All values are numbers at one place, so nothing depends on the frequency except the phase.

- **`Z`, `E`, `F`:** impedance in ohm, electrical length in degrees at the frequency `F` in Hz. At a frequency f the line has the phase E · f / F.
- **`Z`, `L`, `K`:** impedance, length in m and effective permittivity. The phase in degrees is 360 · f · L · √K / c, with c = 299792458 m/s.
- **Coupled:** two equal lines of the length `L`. `ZE` and `KE` belong to the even mode (both lines at the same voltage), `ZO` and `KO` to the odd mode (opposite voltages). Each impedance is that of **one** line to ground, so the ideal coupler has Z0 = √(ZE · ZO).

Both forms of a single line can become the other one in a written file, because Qucs-S and LTspice know only one. The delay stays the same.

## Transformer, exactly

Pins 1 and 2 have the same polarity. With the voltages at the pins and the currents into pins 1 and 2: V1 − V3 = N · (V2 − V4), and I2 = −N · I1. No loss and no inductance.

## Diodes and transistors

The parameters are those of SPICE, with its units: A, V, ohm, F, s, eV, and for a MOSFET m, m², F/m and F/m². The transistors are Gummel-Poon, the junction FET of SPICE and MOSFET level 1. Write only what you know; for the rest these values are taken, **which are not the ones of every simulator**. A file that `rfsolve` writes states all.

```text
diode:    Is=1e-14 N=1 Rs=0 Cjo=0 Vj=1 M=0.5 Fc=0.5 Tt=0 Bv=0 Ibv=0.001 Xti=3 Eg=1.11 Kf=0 Af=1 Area=1 Temp=27 Tnom=27
npn, pnp: Is=1e-16 Bf=100 Nf=1 Vaf=0 Ikf=0 Ise=0 Ne=1.5 Br=1 Nr=1 Var=0 Ikr=0 Isc=0 Nc=2 Rb=0 Irb=0 Rbm=0 Re=0 Rc=0
          Cje=0 Vje=0.75 Mje=0.33 Cjc=0 Vjc=0.75 Mjc=0.33 Xcjc=1 Cjs=0 Vjs=0.75 Mjs=0 Fc=0.5 Tf=0 Xtf=0 Vtf=0 Itf=0 Tr=0
          Ptf=0 Xtb=0 Xti=3 Eg=1.11 Kf=0 Af=1 Area=1 Temp=27 Tnom=27
jfet-n:   Vto=-2 Beta=0.0001 Lambda=0 Is=1e-14 Rd=0 Rs=0 Cgs=0 Cgd=0 Pb=1 M=0.5 Fc=0.5 Kf=0 Af=1 Area=1 Temp=27 Tnom=27
mosfet-n: Vto=0 Kp=2e-05 Gamma=0 Phi=0.6 Lambda=0 W=0.0001 L=0.0001 Ld=0 Tox=0 Is=1e-14 Js=0 Rd=0 Rs=0 Cgso=0 Cgdo=0 Cgbo=0
          Cbd=0 Cbs=0 Cj=0 Cjsw=0 Ad=0 As=0 Pd=0 Ps=0 Pb=0.8 Mj=0.5 Mjsw=0.5 Fc=0.5 Kf=0 Af=1 Temp=27 Tnom=27
```

- **0 means "not there"** for `Bv`, `Vaf`, `Var`, `Ikf`, `Ikr`, `Irb` and `Vtf`, as in SPICE: no breakdown, no Early effect.
- **The substrate of a bipolar transistor has no pin.** `Cjs`, `Vjs` and `Mjs` stay in this file, but Qucs-S and circuitRF cannot take them; their sheets name what is missing.
- `Rbm` that is not given has the value of `Rb`.
- `Temp` is the temperature of the part, `Tnom` the one at which its parameters were measured, both in degrees Celsius.
- `Is`, `N`, `Bf`, `Nf`, `Br`, `Nr`, `Beta`, `Kp`, `W`, `L` and `Area` must be above 0.

## Placeholders

A part that no program here has a model for, such as an amplifier chip. It is drawn as a box with its pins, their names and its nets. A simulation stops at it, or somebody puts a model inside.

```json
{"rfnet": 1, "name": "amplifier", "band": [1e9, 6e9],
 "parts": [
  {"name": "P1", "kind": "port", "number": 1, "nets": ["in"],  "values": {"R": 50}},
  {"name": "U1", "kind": "placeholder", "nets": ["in", "out", "0"], "model": "gain block",
   "pins": ["IN", "OUT", "GND"], "says": {"gain": "15 dB", "supply": "5 V"}},
  {"name": "P2", "kind": "port", "number": 2, "nets": ["out"], "values": {"R": 50}}]}
```

`model` is the name of the part, `pins` one text for each net (without it 1, 2, 3), `says` any texts. It needs `--allow placeholders`, because the result is not a complete circuit. Genesys gets none.

## Board

Needed as soon as there is a `microstrip`, `taper`, `coupled-lines`, `tee`, `cross`, `bend`, `step`, `open-end` or `via`. One for the whole circuit: lines on the top, one ground below.

```json
{"rfnet": 1, "name": "line", "band": [1e9, 6e9],
 "names": {"w": 1.1e-3, "len": "2*w + 3e-3"},
 "board": {"dielectrics": [{"height": 5.08e-4, "er": 3.66, "tand": 0.0037}], "copper": 35e-6, "roughness": 1e-6},
 "parts": [
  {"name": "P1",  "kind": "port", "number": 1, "nets": ["a"],      "values": {"R": 50}},
  {"name": "TL1", "kind": "microstrip",        "nets": ["a", "b"], "values": {"W": 1.1e-3, "L": 5.2e-3}, "formulas": {"W": "w", "L": "len"}},
  {"name": "P2",  "kind": "port", "number": 2, "nets": ["b"],      "values": {"R": 50}}]}
```

| Entry of `board` | Needed | What it is |
| --- | --- | --- |
| `dielectrics` | yes | list from the top down to the ground. Each has `height` in m (above 0), `er` (1 or more) and `tand` (loss tangent; without it 0) |
| `copper` | no | thickness in m. Without it 35 µm |
| `roughness` | no | [RMS roughness](../GLOSSARY.md#board-and-materials) in m. Without it 0, smooth |

Several dielectrics are allowed. Qucs-S and Genesys schematics can hold one, so there they become one with the same total height, and a message gives its values. Air above; a solder mask cannot be said.

## Names and formulas

Both are optional. They let the next program keep `w` and `len` as things that somebody can change or tune.

- **`names`** gives each name a number, or a formula as text. A name has letters, digits and `_`, and does not begin with a digit. A formula may use other names, in any order, but not in a circle. All in SI units.
- **`formulas`** of a part gives the formula of a value. **The number in `values` is always there too, and both must agree** to one part in a million. So a reader may ignore all formulas.
- **A formula** has numbers, names, `+ - * /`, `^` or `**` for a power, brackets, and `sqrt` `abs` `floor` `round` `mod(a, b)`. No units, no `pi`, no other functions: write the number.
- Upper and lower case mean the same in names: `Len` and `len` are one name, and a file with both is refused.
- A plain number as a formula is allowed and has no effect.

## Drawing

Leave it out if you have none: a chain from port to port with branches to ground is drawn as a ladder with wires, any other circuit in rows, joined by the names of its nets. If it is there, **every part must have its place**.

```json
{"rfnet": 1, "name": "drawn", "band": [1e9, 6e9],
 "parts": [
  {"name": "P1", "kind": "port", "number": 1, "nets": ["a"], "values": {"R": 50}},
  {"name": "R1", "kind": "R", "nets": ["a", "0"], "values": {"R": 50}}],
 "drawing": {
  "parts": {"P1": {"at": [0, 0],      "turn": 180, "pins": [[0, 0]]},
            "R1": {"at": [1000, 500], "turn": 90,  "pins": [[1000, 0], [1000, 1000]]}},
  "grounds": [{"at": [1000, 1000]}],
  "wires":   [{"points": [[0, 0], [1000, 0]]}]}}
```

- **Places** are `[x, y]` with x to the right and **y down**. The unit is arbitrary: a resistor is 1000 long.
- **`at`** is the middle of the symbol, **`turn`** 0, 90, 180 or 270 degrees clockwise, **`pins`** the place of each pin after turning, in the order of `nets`. A turn by 90 moves a pin from (x, y) to (−y, x), counted from `at`. There is no mirroring.
- **`grounds`** are the ground symbols: `at` is the place of the pin, `turn` is optional. **`wires`** are lines of two or more points; `net` can give a wire a name, and wires with the same name are connected. A wire that ends on another one is connected to it; two that only cross are not.
- **The `nets` of the parts decide what is connected, not the drawing.** If the two do not agree, or a symbol of the next program has its pins elsewhere, the circuit is laid out anew, and a note says so. So a wrong drawing gives an ugly sheet, never a wrong circuit.

Where the pins of a symbol are from its middle, at `turn` 0. Use these if the drawing shall stay as it is:

| Kinds | Pins, from `at` |
| --- | --- |
| `R` `L` `C` `ideal-line` `microstrip` `taper` `diode` `dc-voltage` `dc-current` `ammeter` | (-500, 0) (500, 0) |
| `coupled-lines` `ideal-coupled-lines` | (-500, -167) (-500, 167) (500, 167) (500, -167) |
| `tee` | (-333, 0) (333, 0) (0, 333) |
| `cross` | (-333, 0) (333, 0) (0, -333) (0, 333) |
| `bend` | (-333, 0) (0, 333) |
| `step` | (-333, 0) (333, 0) |
| `via` | (-333, 0) |
| `open-end` | (-167, 0) |
| `transformer` | (-333, -500) (333, -500) (-333, 500) (333, 500) |
| `npn` `pnp` `jfet-n` | (-333, 0) (333, -333) (333, 333) |
| `mosfet-n` | (-500, 0) (333, -333) (333, 333) (500, 0) |

Here 167 and 333 stand for 500/3 and 1000/3; write at least three decimals. A tee at (0, 0) with `turn` 90 has its pins at (0, -333), (0, 333) and (-333, 0). A port has its pin at `at`; the one at the left end of a line has `turn` 180, the one at the right end 0.

## Write one from your program

Any language that writes JSON will do. In Python:

```python
import json

def port(number, net, ohm=50):
    return {"name": "P%d" % number, "kind": "port", "number": number, "nets": [net], "values": {"R": ohm}}

def part(name, kind, nets, **values):
    return {"name": name, "kind": kind, "nets": nets, "values": values}

circuit = {"rfnet": 1, "made_by": "my program 1.0", "name": "lowpass", "band": [0.1e9, 5e9],
           "parts": [port(1, "in"), part("C1", "C", ["in", "0"], C=2e-12), part("L1", "L", ["in", "out"], L=5e-9),
                     part("C2", "C", ["out", "0"], C=2e-12), port(2, "out")]}
with open("lowpass.rfnet", "w", encoding="utf-8") as f:
    json.dump(circuit, f, indent=1, allow_nan=False)
```

Then call the translator. It is a program, not a library; [`translate.py`](translate.md#to-bring-along-translatepy) does the same with Python alone, and can be brought along:

```bash
rfsolve convert lowpass.rfnet --to qucs,kicad-sch --out made
```

- **The files** are in `made/<name of the .rfnet file>/<format>/`, and are themselves called after the `name` in it. Files that are there already stay, unless you say `--force`.
- **Exit status** 0: everything was made. 1: something was not. 2: the command was wrong.
- **Each file was checked** when it is there: read again and compared with your circuit, and with the other program's own netlist if that program is on the computer.
- **`made/report.csv`** (not from `translate.py`) lists every file with its state.

## Read one in your program

`rfsolve convert my_design.wsg --to netlist --out made` writes one from Genesys, Qucs-S, circuitRF or LTspice, or from a [layout](../rfsolve/README.md#translate-layouts-into-other-programs). A complete reader for circuits of R, L, C and single ideal lines:

```python
import json

KNOWN = {"port": (1, [{"R"}]), "R": (2, [{"R"}]), "L": (2, [{"L"}]), "C": (2, [{"C"}]),
         "ideal-line": (2, [{"Z", "E", "F"}, {"Z", "L", "K"}])}       # what this program can use: number of pins, values

def read(path):
    with open(path, encoding="utf-8-sig") as f:
        d = json.load(f)
    if d.get("rfnet") != 1 or d.get("needs"):
        raise ValueError("a newer kind of file, made by %s" % d.get("made_by", "an unknown program"))
    nets = {}
    for p in d["parts"]:
        if p["kind"] not in KNOWN:
            raise ValueError("%s is a %s, which this program does not have" % (p["name"], p["kind"]))
        pins, values = KNOWN[p["kind"]]
        if len(p["nets"]) != pins or set(p.get("values", {})) not in values:
            raise ValueError("%s has other pins or values than a %s here" % (p["name"], p["kind"]))
        for pin, net in enumerate(p["nets"], 1):
            net = int(net) if isinstance(net, float) else net
            net = "ground" if str(net).lower() in ("0", "gnd", "ground") else str(net)
            nets.setdefault(net, []).append((p["name"], pin))
    return d["parts"], nets
```

1. **Check `rfnet` and `needs` first**, and refuse what you do not know.
2. **Refuse an unknown kind or value.** Leaving a part out makes another circuit without saying so.
3. **Ignore entries that you do not know** in the file or in a part, best with a note.
4. **Ideal lines come in two forms;** be ready for both.
5. **You may ignore** `formulas`, `names`, `drawing`, `from`, `made_by`, `model` and `says`.

What `rfsolve` always does in the files that it writes: ground is called `ground`; every value has its number; diodes and transistors have all their parameters; there is a `drawing`; entries that would be empty are left out. The order of entries and parts may change.

## Errors

A wrong file is refused as a whole, before anything is written, and the message begins with the file and, where there is one, the part: `match.rfnet: C1: a C has 2 nets, not 1`. Refused are:

- text that is no JSON, an object with the same entry twice, a missing or newer `rfnet`, a word in `needs` that is not known;
- an unknown kind or name of a value, a missing value, a wrong number of nets, a name that is there twice;
- a value that is text, NaN or out of its range; a net that is neither text nor a whole number; a formula that does not give the number beside it;
- an entry that is almost a known one, such as `value` for `values`: it is taken for a typing mistake;
- ports that are missing or not numbered 1, 2, 3 …; microstrip without a board; `band` with the higher frequency first;
- a drawing in which a part has no place; a placeholder with another number of `pins` than nets.

Not checked, because it can be meant: a net with one pin (an open end), a part that is connected to nothing, two parts in parallel.

The [schema](schemas/rfnet-1.schema.json) finds kinds, nets, values and a missing board in your own tests, without `rfsolve`. **It does not see** formulas and names, names of parts that are there twice, gaps in the numbers of the ports, a reversed band, entries that are almost a known one, and parts without a place in a drawing.

## Versions and entries of your own

- **`"rfnet": 1`** goes up only when an old entry gets another meaning. The values that are taken when something is missing are a part of version 1: they will not change either. A newer `rfsolve` still reads the old files. [The rules](releases.md#file-formats).
- **Entries of your own** begin with `x_`, in the file and in a part, such as `"x_mychart": {"q": 3}`. `rfsolve` never uses such a name for itself. It ignores them and does **not** keep them in what it writes.
- **Other entries that are not known** give a note and are not used: they are of a newer program.
- **`"needs": ["word"]`** names what a reader must know to use the file. Whoever does not know a word must refuse the file. Today no word is defined. The rule for new entries: if a reader that ignores it would get another circuit, its word must be in `needs`.
- **New kinds of parts and new values** can come without a new version: a program that does not know them refuses the file and names them.

## What it does not hold

Copper shapes and layouts (use a KiCad board or a Sonnet project), S-parameter files as parts, lines with loss other than microstrip, coupled inductors, p-channel transistors, controlled sources, signals of sources, sub-circuits, results, and the settings of a simulation except `band`. An unknown part can go as a [placeholder](#placeholders).
Is one of these in your way? A new kind of part is a small change: see [`netlist.py`](../rfsolve/core/netlist.py) and [the rules](releases.md#file-formats).
