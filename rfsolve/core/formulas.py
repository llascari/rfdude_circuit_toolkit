"""Formulas with names, as Genesys and other programs have them: worked out without running anything."""
import ast
import math
import operator
import re

UNITS = {"m": 1, "mil": 25.4e-6, "in": 25.4e-3, "Hz": 1, "Ohm": 1, "F": 1, "H": 1, "V": 1, "A": 1, "s": 1, "": 1}
PREFIX = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3, "c": 1e-2, "k": 1e3, "M": 1e6, "G": 1e9, "": 1}
NUMBER = r"([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)"

OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow}
CALLS = {"tune": lambda x: x, "sqrt": math.sqrt, "abs": abs, "floor": math.floor, "round": lambda x: math.copysign(math.floor(abs(x) + 0.5), x),
         "mod": lambda a, b: a - b * math.floor(a / b)}
TESTS = {"==": operator.eq, "~=": operator.ne, "!=": operator.ne, "<=": operator.le, ">=": operator.ge, "<": operator.lt, ">": operator.gt}


def plain(text):
    """A formula without the mark of Genesys for a value that can be tuned, `?`, and with the number for its constant PI."""
    return re.sub(r"\bPI\b(?!\s*\()", "%.15g" % math.pi, re.sub(r"\?(?=\s*[-+.\d])", "", text))


def number(text, names):
    def go(n):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            return n.value
        if isinstance(n, ast.Name):
            return names[n.id.lower()]
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            return -go(n.operand) if isinstance(n.op, ast.USub) else go(n.operand)
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            a, b = go(n.left), go(n.right)
            if isinstance(n.op, ast.Pow) and abs(b) > 100:
                raise ValueError("power too large")
            return OPS[type(n.op)](a, b)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and not n.keywords:
            return CALLS[n.func.id.lower()](*map(go, n.args))
        raise ValueError("not a plain formula")
    text = re.sub(r"\?(?=\s*[-+.\d])", "", text)
    try:
        return go(ast.parse(text.strip().lstrip("=").replace("^", "**"), mode="eval").body)
    except (SyntaxError, ValueError, KeyError, TypeError, ArithmeticError, RecursionError):
        return None


def holds(text, names):
    """Is a condition true? None if it is more than one plain comparison."""
    m = re.fullmatch(r"\s*\(?([^=~!<>]+)(==|~=|!=|<=|>=|<|>)([^=~!<>()]+)\)?\s*", text)
    a, b = (number(m[1], names), number(m[3], names)) if m else (None, None)
    return None if a is None or b is None else TESTS[m[2]](a, b)


def assignments(text, names=(), formulas=None, chosen=None):
    """Values of the plain assignments, over those in `names`. `formulas` gets {name: (formula, value)}, `chosen` the names that an `if` decides.

    What a loop, a function or a condition that is not understood would change is not known afterwards, so it is taken out."""
    names, inside = dict(names), []                                         # for each open block: [is this branch taken, was one taken before]
    for line in text.splitlines():
        for part in re.split(r"[%']", line)[0].split(";"):
            word = re.match(r"\s*(if|elseif|else|end|endif|for|while|switch|function)\b(.*)", part, re.I)
            if word:
                kind, rest = word[1].lower(), re.sub(r"\bthen\b.*", "", word[2], flags=re.I)
                if kind == "if":
                    v = holds(rest, names)
                    inside.append([v, v])
                elif kind in ("for", "while", "switch", "function"):
                    inside.append([None, None])
                elif kind.startswith("end"):
                    del inside[-1:]
                elif inside and inside[-1][1] is not None:                  # else, elseif
                    v = False if inside[-1][1] else True if kind == "else" else holds(rest, names)
                    inside[-1] = [v, None if v is None else inside[-1][1] or v]
                continue
            m = re.fullmatch(r"\s*(\w+)\s*=([^=].*)", part)
            if not m or any(b[0] is False for b in inside):
                continue
            k, text = m[1].lower(), m[2] if "pi" in names else plain(m[2])
            v = number(text, names) if all(b[0] for b in inside) else None
            if v is None:                                                   # what it was before is not its value any more
                names.pop(k, None)
                if formulas:
                    formulas.pop(k, None)
                continue
            names[k] = v
            if formulas is not None:
                formulas[k] = ("%.9g" % v if inside else text.strip(), v)
            if inside and chosen is not None:
                chosen.setdefault(k)
    return names


def factor(unit):
    """What a unit is in SI, or None."""
    if unit in UNITS:
        return UNITS[unit]
    return PREFIX[unit[0]] * UNITS[unit[1:]] if unit[:1] in PREFIX and unit[1:] in UNITS else None


def si(text):
    """A value as a formula in SI units: '40 mil' is 0.001016, and 'w/2' stays."""
    def one(m):
        f = factor(m[2])
        return m[0] if f is None else "%.12g" % (float(m[1]) * f)
    return re.sub(r"(?<![\w.])" + NUMBER.replace("[-+]?(", "(", 1) + r"\s*([a-zA-Zµ]*)", one, text.strip())


def equations(lines):
    """{name: (formula, value)} of the equations. Their order on the sheet does not matter."""
    left, known, out = {}, {}, {}
    for text in lines:
        k, _, v = text.partition("=")
        k = k.strip()
        if not re.fullmatch(r"[A-Za-z_]\w*", k):
            continue
        if k.lower() in left and left[k.lower()][0] != k:
            raise SystemExit("The equations have both %s and %s. The other programs may not tell them apart: rename one." % (left[k.lower()][0], k))
        left[k.lower()] = (k, si(v))
    while True:
        new = {k: (t, v) for k, (_, t) in left.items() for v in [number(t, known)] if v is not None}
        if not new:
            return out                                                      # what is left are results, such as dB(S[1,1])
        for k, (t, v) in new.items():
            known[k], out[k] = v, (t, v)
            del left[k]


COMPONENT = re.compile(r"^\s*<(Eqn|SUBST|M[A-Z]+) .*$", re.M)
PROPERTY = r'"([^"]*)"(?=\s+[01])'


def qucs_names(text, given=None):
    """{name: (formula, value)} of the equations of a Qucs-S schematic, lengths in m. given: other values for some names."""
    lines = [p for m in COMPONENT.finditer(text) if m[1] == "Eqn" for p in re.findall(PROPERTY, m[0])]
    given = {k.lower(): v for k, v in (given or {}).items()}
    lines = ["%s=%.12g" % (p.partition("=")[0].strip(), given[k]) if (k := p.partition("=")[0].strip().lower()) in given else p for p in lines]
    spelled = {n.lower(): n for n in (p.partition("=")[0].strip() for p in lines)}
    return {spelled[k]: v for k, v in equations(lines).items()}


def with_values(text, given):
    """The schematic with other values for some names, in SI units, in its own equations. Everything else stays as it was drawn, also what depends on them."""
    given = {k.lower(): v for k, v in given.items()}

    def line(m):
        if m[1] != "Eqn":
            return m[0]
        return re.sub(PROPERTY, lambda p: '"%s=%.9g"' % (p[1].partition("=")[0].strip(), given[k]) if (k := p[1].partition("=")[0].strip().lower()) in given and "=" in p[1] else p[0], m[0])
    return COMPONENT.sub(line, text)


def with_numbers(text, given=None):
    """The schematic with a number for each name or formula at its microstrip parts and its substrate."""
    names = {k.lower(): v for k, (_, v) in qucs_names(text, given).items()}

    def line(m):
        if m[1] == "Eqn":
            return m[0]
        place = iter(range(99))

        def one(p):
            i, words = next(place), re.findall(r"(?<![\w.])[A-Za-z_]\w*", si(p[1]))
            if not any(w.lower() in names for w in words):
                return p[0]
            v = number(si(p[1]), names)
            return p[0] if v is None else '"%.9g"' % v if m[1] == "SUBST" and i in (0, 3, 4) else '"%.9g mm"' % (v * 1e3)      # er, tan d and rho are no lengths
        return re.sub(PROPERTY, one, m[0])
    return COMPONENT.sub(line, text) if names else text


def scale(v):
    """The prefix that suits a positive value, and its factor: ("n", 1e-9)."""
    return next(((p, float("1e%d" % e)) for p, e in (("G", 9), ("M", 6), ("k", 3), ("", 0), ("m", -3), ("u", -6), ("n", -9), ("p", -12)) if v >= 10.0 ** e * 0.9999999), ("f", 1e-15))


def scaled(v, unit, digits=9):
    """A positive value for people: 8.2 nH."""
    p, factor = scale(v)
    return "%.*g %s%s" % (digits, v / factor, p, unit)
