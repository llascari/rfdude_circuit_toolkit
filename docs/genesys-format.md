# The Genesys workspace file (.wsg)

Worked out on 2026-12-28 from files of Genesys 2020. Keysight does not publish the format as far as we know, so this
is what the files show, not a specification. The reader is [`read_genesys.py`](../rfsolve/core/read_genesys.py); the command is
[`rfsolve from-genesys`](../rfsolve/README.md#start-from-a-genesys-workspace).

Results of Genesys and Momentum [are not shown here](commercial-programs.md). Where this page says "checked", it was done on the maintainer's computer with designs of their own.

## The tree

XML with `<!DOCTYPE GENESYSV1.00>`. Everything is an `<Item Type="..." XName="...">` inside another one. A value is `<Name><T>type</T><D>data</D></Name>`, or plain text.

| Item | Holds |
| --- | --- |
| `Equation` | `Text`: the equations. Also used inside results and plots |
| `Substrate` | `Param` items Er, Height, Tand, Thick, Sr (roughness), Rho |
| `Design` | `Part` items, `Nexus` items (nets) one `Layout` and one `CSchematic`, the drawing |
| `Part` | `Model`, `Netlist` (`pin,net?object`, one for each pin, divided by a bar; the object is the part or wire that touches it; a pin can have a name such as `anode`) and `PartParam` items: `DataEntry` is a formula, `Data` a number |
| `Momentum Analysis`, `Linear Analysis`, `Sweep`, ... | settings; `LayoutEM` or `DesignName`, `BaseAnalysis` and `DataName` tell what belongs together |
| `DataSet` | `Variable` items: F, S, ZPORT, and for a sweep `Equation_<name>_Swp_F` with the swept value at each frequency |

## Numbers in arrays

`2;6;101;a;b;...` means 2 dimensions of 6 and 101, then the values, the first dimension running fastest. An empty value is 0. Complex numbers are pairs, so S of a
three-port is `3;6;3;101`.

A number is written in base 64 with the digits `0-9 A-Q S R T-Z a-z { }`, **lowest digit first. R and S are exchanged.** Reading them in the usual order gives
numbers that look right and are up to some percent wrong.

- `Array_I64`: zeros at the high end are left out. `a1` is 100.
- `Array_Dbl64`, `Array_Cplx64`: the 64 bits of the number as 11 digits; zeros at the low end are left out. `914` is 50.0.

## Units

Genesys can have another unit in every field, so each value is read by the `Unit` code beside it, and never by a default of the program. A formula or number that
somebody typed (`DataEntry`) is multiplied by that unit. The name of an equation is too, [if the equations are not in SI](#units): then `w50` = 1.1 is 1.1 m in a field with metres. `Data` is the SI value that
Genesys worked out. It stands alone, or beside the entry, and then the two give the unit.

The thousands of a code are the quantity, the rest the unit. 32768 more is a flag that changes nothing (38769 is 6001). `Data` divided by the entry gives the factor:

| Quantity | Codes |
| --- | --- |
| length | 6001 mm, 6002 mil, 6003 in, 6004 m |
| capacitance | 5001 pF, 5002 µF, 5004 nF, 5006 F |
| inductance | 4001 nH, 4003 H, 4004 µH |
| resistance | 2001 ohm, 2002 kohm (not seen with a stored value or a label) |
| time, voltage, current | 7001 ns, 7004 s; 9001 V; 10001 A, 10002 mA |
| frequency, for later | 1001 Hz, 1002 kHz, 1003 MHz, 1004 GHz |

**A unit that is not in this table** is not guessed: the value is left out, and the message gives its number. Type it in another unit in Genesys, for example nH, pF, ohm or mm.

The widths and lengths of lines also agree with the layouts, where there is one.

**Best check of all: the label.** Genesys writes the value that it uses beside each symbol, in the `Text` of the `DrawParams`: `C=1.5 pF [Ca]`. The values that `rfsolve` works out were compared
with all labels of the maintainer's own workspaces (2026-12-31): 50710 of 51708 agreed, after the repair of equations in metres. The rest is being sorted.

**Equations are in SI, or in the unit of the field.** `UnitUse` of the equation block tells which. With 2, `w50=0.52` in a field with mm is 0.52 mm. With 1, or without `UnitUse` (older files), the equations are in metres, henries and farads:
`w50=.52e-3` in the same field is 0.52 mm too, and the unit of the field is only shown. A number typed into the field itself is always in its unit. Found on 2026-12-31 in the maintainer's own files: all 11007 labels with the value of such an equation that fit either reading fit this rule; 151 more fit neither, and are probably older than the last change.
Before that, `rfsolve` multiplied by the unit in both cases.

**A length or L or C with no unit in the file is not guessed.** If the field has no unit code that `rfsolve` knows and the equations do not tell the unit, the value is left out and named ("NO UNIT" in the notes, or the part left out with "its size cannot be worked out"). Earlier versions took mm or m from the size of the number; that could be wrong by a factor of 25.4 or 1000. In the maintainer's own files (597 workspaces, 2026-12-31), 157 labels that agreed with a guessed value are now left out, because the value has no unit in the file; 12 labels that disagreed are no longer compared.

**A variable can have its own unit:** `setunits("Cx","pF")` in the equations. Then `Cx` alone in a field is in SI already, and the unit of the field is only the one that is shown. It is a `Variable` item with a `Creator` and a `Unit`.

**A transistor** (`BIPNPN`) has lead inductances `Lb`, `Lc`, `Le` in itself, and its substrate is on ground. A parameter with `Default` 1 or no value has the usual one of SPICE (Bf 100, Is 1e-16 A); `Rbm` is then `Rb`. `BIPNPN4` has the substrate as its fourth pin.

**Other devices and networks** (diodes, field effect and PNP transistors, current sources, crystals, coupled ideal lines) are in none of the maintainer's workspaces, so they are left out and named. Of the networks only `SRX` (R, L and C in series) is drawn.

**A part that is a design:** its `Model` is the name of the design, with or without `@Library`. Pin k of the part is the port with number k inside (b = 1, c = 2, e = 3 for a transistor). A two-port with a third pin has ground there. Its `ParamSet` holds the usual values of its parameters, and the `ParamSet` of the part those of this one; an empty `DataEntry` means the usual one. A design from a library has parts and nets but no `SchPart`, so no drawing.

**A transformer** `TRF` has pins 1 and 3 at the primary with `P` turns, 2 and 4 at the secondary with `S` turns; 1 and 2 have the same sign. `S` is no length there. `TRFCT` has two secondaries, `S1` from pin 2 to the tap 5 and `S2` from 5 to 4. `OPTION` was always 0 or empty.

**`Default` 1** at the `ZO` of a port: it has 50 ohm, whatever number stands there.

**No unit named.** x000 (6000, 5000, ...) means the default unit of the program when the value was typed, and the workspace does not say which that was. The reader looks for it, in this order:

1. the SI value that Genesys stored beside the entry;
2. another field with the same equation and a unit: `w50` is in m in one line, so it is in m in the tee beside it;
3. the size of the part in the layout;
4. other fields of the workspace with the same default unit.

Nearly every value names its unit, and most of the others are found in this way. Only for the rest the size decides: a length below 0.02, a C or L below 0.001 is in
m, F or H, else in mm, pF or nH. A NOTE says so, and the value is multiplied by a constant with a name, such as `scale_mm`. A size that is out of the question for an RF board (a line 1.1 m
wide) is read as the file says, with a WARNING and a constant of 1. The constants are equations of the new schematics and can be changed there.
`rfsolve from-genesys X --scale scale_mm=2.54e-5` reads the workspace again with another value, for the board too.

**Equations:** `?` before a number marks a value that can be tuned (`w=?1.2`), `PI` is known, and names have no upper and lower case. An equation block inside a design holds for that design only.

A part can have a parameter twice, left over from an earlier model. The last one counts.

## The layout

`OLDDATA` of the `Layout` is an array of 32-bit words: the length in bytes, then a binary block, little end first. A text is a 16-bit length and its characters.
Older files can have it as `Array_Int`, plain decimal numbers with a sign.

**The layout can be older than the schematic.** In Genesys, *select all*, *connect selected parts* and *center selected on board* snap the parts together after a change; sweeps with the field solver do it by themselves. If a size is
tuned and nobody does it again, the layout keeps the old size. (Told by the maintainer.) `rfsolve` compares the two and says so.

| Part | Content |
| --- | --- |
| after `LOD\0` and 5 bytes | number of the design's own layers (16 bits) |
| each layer | name, kind (1 silk, 2 mask, 3 metal, 4 substrate), 10 bytes of colour and flags, thickness as typed (text, often empty), a number (mostly 1.0), thickness, roughness, an integer, er, ur, height, tan d; name of the substrate; 4 bytes. 13 general layers follow the own ones |
| unit (64-bit number) | the unit of the drawing in mm: 1, 0.0254 (mil) or 1000 (m). Thickness, roughness and height of the layers are in it. Some files say 1 and have those in m all the same |
| box | width and depth, mm |
| settings | not understood; they end with a number and the names of two substrates, often empty |
| 2 bytes, number (16 bits) | how many records follow |
| the records | each begins with its kind (8 bits), layer (8 bits, from 0) and 16 bits of flags |
| `DEFAULT.TBL` | a text, with letters of any size and sometimes a name before it. Only if the records end here were they read right |

| Kind of record | Content after the first 4 bytes |
| --- | --- |
| 1, a shape | x, y, angle, scale; shape; sizes as text; 6 bytes; name of the part, empty if no schematic belongs to it |
| 4, a line drawn by hand | x, y, x, y of its ends; width; 8 bytes |
| 5, a polygon drawn by hand | number of points (16 bits); x, y of each, the last one is the first again; 16 bits, 0 or 1. On a metal layer it is refused for now: no own layout has one |
| 8, a point | x, y and 18 bytes; its meaning is not known |
| 9 | not known; seen in layouts with special vias |
| 11, a port of the field solver | x, y, 2 numbers, angle, width; 4 bytes; port number from 0 (16 bits), its kind (16 bits) |

Kinds of ports: 0 at the edge, 1 without its line taken out, 2 inside; 3 differential, 4 common mode, 5 ground reference, 6 coplanar. Only 0 and 2 are between the copper and the ground below, and only those are read. `rfsolve` refuses a layout with the others; 1, 3, 4 and 6 are in none of the maintainer's own layouts (2026-12-31).

**Layers that are switched off:** bit 3 (value 8) of the same fifth byte says that the field solver does not use the layer. Seen on 2026-12-29: silk, mask and bottom metal have it, a top metal never; the substrate of dipoles in free space has it,
and so does a mask in a design that says "without mask" in its name. A dielectric on the copper that is switched off is left out, with a NOTE.

**Slot layers:** of the 10 bytes of a metal layer, the highest bit of the fifth marks a slot layer. In two examples of one coplanar line, one with strips and one with slots, the shapes on such a layer are the gaps between the strips. Other files
seem to have plain copper there, so `rfsolve` refuses it.

Lengths of shapes, and the box, are mm whatever the unit is, and y points down. Along a shape is (cos, -sin) of its angle.

| Shape | Sizes |
| --- | --- |
| `*Line` | 1 1 width length |
| `*Taper` | 1 1 width width length |
| `*CPN ` (coupled lines) | 1 2 number width length and the gaps between them; the next strip at +y. Pins: the near ends in this order, then the far ends in the opposite order |
| `*Curve` | 1 2 width angle radius (to the middle of the line); it turns to +y |
| `*NewRadStub` | 1 1 radius angle width at its beginning; as wide to both sides of its axis |
| `*Bend+` | 2 2 1 0 angle 0 width ?; origin at the end of one arm, arms half a width long, the other arm goes to +y. The outer corner is cut from end to end |
| `*Tee3` | 1 2 width width side-width 0; a piece as long as the side line is wide |
| `*PortA` | 1 1 number (from 0) ... |
| `*Cross` | 2 2 width-1 width-2: a piece as long as width-2; pins 3 and 4 in its middle, at -y and +y |
| `*Via` | 1 6 0 249 hole pad |
| `*Gap` | 1 1 width length; carries no copper |
| a library and a name | no sizes: the pads are not in the workspace. Pin 1 is at the origin. Some have 14 or more bytes in addition, not understood, before the name of the part |

## The drawing of the schematic

A tee, bend, cross, step or open end takes a width that is not typed (`DataEntry` empty and no `Data`) from the parts that it joins. A typed width wins. `rfsolve` does the same, also through a bend. In a cross, `WT` is the width at pins 1
and 2 and `WC` that at pins 3 and 4.

`CSchematic` has a `SchPart` for each part and a `SchConnector` for each wire. A part turns around (PosX + CenterX, PosY + CenterY) by `Rotate` degrees, y down, clockwise on
the screen. A wire is a list of points, `Coords`, from its PosX and PosY. Pins that are one or two units apart are joined all the same.

`Mirror` of a `SchPart`: 1 is left to right. **First it is mirrored, then turned.** Checked with the maintainer's own mirrored parts (mode 1, 25 workspaces). Modes 2 (upside down) and 3 (both) are not in the maintainer's own files, so `rfsolve` leaves such a part out and says so, until a file shows how they are drawn.

Pins at 0 degrees, from the point that the part turns around:

| Part | Pins |
| --- | --- |
| line, taper, resistor | (0, 0), (1000, 0) |
| coupled pair | (0, 0), (0, 333), (1000, 333), (1000, 0) |
| tee | (0, 0), (667, 0), side line (333, 333) |
| bend | (0, 0), (333, 333) |
| step | (0, 0), (667, 0) |
| open end | (0, 0) |
| capacitor, inductor, PIN diode (anode first) | (0, 0), (1000, 0) |
| cross | (0, 0), (667, 0), (333, -333), (333, 333) |
| via | (0, 0), (667, 0) |
| ground | (0, 0) |

[`genesys_drawing.py`](../rfsolve/core/genesys_drawing.py) reads it into a `Schematic`, the record that all programs share; `write_qucs.py`, `write_kicad.py`, `write_circuitrf.py` and `write_genesys.py` beside it draw the same picture again. A place at 0, and a pin that nothing is joined to, can be missing in the file.

**Wires and the list of connections**, as [`write_genesys.py`](../rfsolve/core/write_genesys.py) writes them:

- A wire is a `SchConnector` named `Connect#`. `Coords` is an array `1;4;x1;y1;x2;y2` from its `PosX`, `PosY`. `eLeft` and `eRight` say how many things are joined at each end: 0, 1 or 2 (2 also for more).
- Pins that touch need no wire.
- `Netlist` of a part: `Port_1,net?object|Port_2,net?object`. The object is what touches the pin.
- `DesignTopology` has one `Nexus` for each net, with a `PartPin` for each pin and a `ConnEndpoint` for each wire.
- Units: 6004 m, 2001 ohm, 4003 H, 5006 F, 1001 Hz.
- Form of the file: line ends CR LF, each field in one line, a line end inside a text as `&#x000A;`, other letters outside ASCII in the same way.

## How sure this is

| Statement | Check |
| --- | --- |
| Order of the digits | all 64 digits, against the known frequencies of linear sweeps: no exception. S-parameters became passive, and symmetrical to 1e-14 |
| Shapes and positions | they join within 0.001 mm, and their sizes agree with the values of the equations |
| Board, stackup, box and ports together | three circuits solved again with open solvers, and compared |
| Height and copper thickness | read by the unit code of the substrate, and by the rule for `Data`. The layout has only a bare number: there the size decides, below 10 mm (height) or 1 mm (copper) as a bare number means m |
| Lines, tapers, coupled pairs, tees, bends, positions | the layout of the [K-band diplexer](../circuits/diplexer-kband/README.md), 33 shapes, against the DXF that Genesys exported: the same copper within 0.002 mm |
| Places and pins of the drawing | five designs drawn again: the netlists that Qucs-S, KiCad and circuitRF make have the connections that Genesys stored. Mirrored parts: see above |
| Substrate of a layout | the layout has a copy that can be old. In one design it had εr 2.2 and the substrate 3.6; 3.6 was right. One case |
| Tees of unequal lines, bends of other angles, square bends in a layout, lengths of `*Gap` | not seen, or not checked |
| S21 and S12 not exchanged | not checked: all results there were reciprocal |
| Vias, crosses, library parts | in four designs the pins fall on the ends of the lines with the same net |
| Capacitors, inductors, PIN diode as four parts, `if` in the equations | two tunable filters, compared |
| Polygons | copper drawn by hand: refused for now, not read (2026-12-31); no own layout of the maintainer has one |
| More copper layers | refused |

**The automatic check** compares each complete schematic with the newest `Linear Analysis` result that the workspace itself holds (`DesignName`; `NeedRun` 1 is taken as out of date), on your computer. Mistakes made on purpose in one tunable filter were seen: diodes in the wrong state, a via left out, a capacitor of half its value, a wrong substrate.

**When the check says "similar" or "no", look first for:**

- a stored result that is older than the last change of the design;
- inductors and capacitors with losses or parasitics, which are ideal here;
- another model of a cross, a tee or coupled lines;
- a filter so narrow that its peaks do not fall on the same frequencies.

**Drawing without the layout:** a size in a formula can differ from the layout, in one design 11.7 mm and 5.7 mm for the same line. So the layout is the first choice for a size.
