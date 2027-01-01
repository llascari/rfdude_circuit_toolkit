"""The record in the middle of every translation. Lengths in mm, x to the right and y up, frequencies in GHz, roughness in um."""
from collections import Counter
from dataclasses import dataclass, field

EXACT, NOTE, APPROXIMATED, LOST, REFUSED = LEVELS = ("exact", "note", "approximated", "lost", "refused")


class Refused(SystemExit):
    """A design that a format cannot hold, or a file that cannot be read. The text says why."""


class Question(Refused):
    """Something that the file does not say and a person must answer. needs: names of the answers; layout: what is known already, for a picture."""

    def __init__(self, text, needs, layout=None):
        super().__init__(text)
        self.needs, self.layout = list(needs), layout


@dataclass
class Message:
    code: str                  # short and fixed, so that the same thing on 300 files can be counted
    level: str                 # one of LEVELS
    text: str
    about: str = ""            # the part, port or layer
    size: float = 0.0          # of an approximation, mm

    def __str__(self):
        return "%s: %s%s" % (self.level, self.about + ": " if self.about else "", self.text)


def pads_added(reach):
    """What a writer says when its via pads are larger than the copper of the source."""
    return [Message("via-pads", APPROXIMATED, "the round pads around the vias reach up to %.2g um beyond the copper of the source" % (1000 * reach), size=reach)] if reach > 0.004 else []


@dataclass
class Port:
    x: float                   # the middle of the edge where the line ends; results hold there
    y: float
    w: float                   # width of that edge
    z0: float = 50.0


@dataclass
class Via:                     # from the signal layer to the ground
    x: float
    y: float
    drill: float


@dataclass
class Dielectric:
    t: float
    er: float
    tand: float


@dataclass
class Part:                    # R, L or C; the first letter of the name says which
    name: str
    value: float               # ohm, H, F
    package: str
    pads: list                 # [(x, y, width, height)] of the two pads


@dataclass
class Signal:
    """A layer with lines, and the dielectrics under it, down to the next layer or the ground."""
    copper: object             # shapely Polygon or MultiPolygon
    thickness: float
    under: list                # [Dielectric], from the top
    rough: float | None = None
    name: str = "F.Cu"


@dataclass
class Box:                     # a closed metal box
    walls: tuple               # x0, y0, x1, y1
    cover: float               # air above the top layer


@dataclass
class Layout:
    name: str
    signals: list              # [Signal], from the top. Ground is under the last one
    ports: list = field(default_factory=list)
    vias: list = field(default_factory=list)
    parts: list = field(default_factory=list)
    box: Box | None = None
    band: tuple | None = None  # start, stop
    source: str = ""
    mask: list = field(default_factory=list)      # [Dielectric] on the copper, from the top: a solder mask

    @property
    def top(self):
        """The only signal layer. Whoever can handle just one asks for it here."""
        if len(self.signals) != 1:
            raise Refused("%s has %d signal layers. Only one above its ground can be translated today." % (self.name, len(self.signals)))
        return self.signals[0]

    @property
    def height(self):
        return sum(d.t for d in self.top.under)


@dataclass
class Element:
    """A part of a schematic. Places are in units of which a line is 1000 long; x to the right and y down, as on the screen."""
    name: str
    kind: str                  # a key of SHAPE in schematic.py, or PORT
    nets: list
    deg: int                   # clockwise on the screen
    at: tuple                  # middle of the symbol
    pins: list                 # where its pins were, in the order of `nets`
    sizes: dict                # {parameter: (part and parameter that own it, formula, mm)}
    ohm: float = 0.0           # of a port or a resistor
    num: int = 0
    value: tuple = ()          # of R, L and C: formula or None, number in ohm, H or F
    square: bool = False       # a bend with its outer corner, not mitred
    line: dict = field(default_factory=dict)      # of an ideal line: {name in IDEAL: (formula, number)} in ohm, degrees, Hz and m
    mirrored: bool = False     # in the file that it comes from. Here it never is: `upright` has put its pins in order
    model: tuple = ()          # of a placeholder (BOX): name of the model, {parameter: text}, [name of each pin]. Of a diode, transistor or source: what did not fit in
    common_edge: bool = False  # a step whose two lines share an edge, as a layout showed. Otherwise it is taken as centred
    device: dict = field(default_factory=dict)    # of those: {parameter in devices.USUAL: (formula, number)}, in SI units and degrees Celsius


@dataclass
class Board:
    """What the lines of a schematic are on. mm; `formulas` has its values as they were typed: Er, Height, Tand, Thick, Sr."""
    name: str
    under: list                # [(height, er, tan d)], from the top
    copper: float
    rough: float               # mm
    formulas: dict = field(default_factory=dict)


FROM_LAYOUT = "rfsolve, from the elements of a layout"      # the source of a schematic that nobody drew: a writer may move its parts


@dataclass
class Schematic:
    name: str
    parts: list                # [Element], and (text, place) where a part had to be left out
    wires: list                # [([points], label)]
    count: Counter             # {net: how many pins are on it}, with those of parts that were left out
    formulas: dict             # {name: (formula, value)}, lengths in m
    board: Board | None
    band: tuple                # start and stop, GHz
    notes: list = field(default_factory=list)
    source: str = ""
    unknown: list = field(default_factory=list)   # [(Element, its note, its (text, place) in `parts`)]: what was left out, ready to be drawn as a placeholder
    volts: dict = field(default_factory=dict)     # {port: (text, volt)}: direct voltages of its sources that are not drawn yet

    @property
    def origin(self):
        return "a Genesys workspace" if self.source == "Genesys" else "a schematic of " + self.source
