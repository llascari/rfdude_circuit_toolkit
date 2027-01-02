"""`rfsolve study --window` and `rfsolve sweep --window`: one window for both. It edits a study.toml or a sweep.toml, runs the same command and shows its pictures. It calculates nothing itself.

The settings of each run are in the output folder: `rfsolve study <design> --settings <that file>`, or `sweep`, repeats it without the window.
"""
import fnmatch
import json
import os
import queue
import re
import subprocess
import sys
import threading
import tomllib
from pathlib import Path

import command_line
import freecad
import guard
import live
import part_values
import settings_file
import study
import sweep
import system
from window import Tip

HERE = Path(__file__).resolve().parent
RED, GREY = "#b3261e", "#5f5e5a"
BEGIN = {"height": ("5%", True), "er": ("0.05", True), "etch": ("0.025 mm", True), "tand": ("10%", False), "copper": ("10%", False),
         "shift": ("0.075 mm", False), "drill": ("0.05 mm", False), "scatter": ("0.05 mm", False)}      # only to begin with: the board maker knows better
PAGES = (("geometry", "What changes"), ("curves", "Curves"), ("sensitivity", "Sensitivity"), ("yield", "Yield"), ("results", "Results over the value"))
MODES = (("study", "Tolerances", "What the limits of the board maker do to the design"),
         ("sweep", "Sizes and parts", "Other values on purpose, for sizes that have a name in a Qucs-S schematic or a FreeCAD model, or for R, L and C of a board"))
ONLY = {"study": ("random", "distribution", "box", "corners", "sensitivity", "yield"), "sweep": ("grid", "results")}             # what the other mode does not have
OPTIONS = (("box", "In the metal box of the circuit", "Only for a circuit folder whose circuit.toml has a [box]"),
           ("corners", "Also all limits at the same time", "Every combination of the lowest and highest values: the worst case, but many more cases"),
           ("grid", "Every combination of the values", "Usual is one name at a time, the others as they are: that is faster"),
           ("mesh_check", "Mesh check", "The nominal board once more with other cells. A shift smaller than that means nothing. Only mom25d"))


def begin(n):
    return BEGIN.get(n, ("5%", False))                                                      # R, L and C of the board: what most of them are sold with


def lasts(seconds):
    return "%.0f s" % seconds if seconds < 90 else "%.0f minutes" % (seconds / 60) if seconds < 5400 else "%.1f hours" % (seconds / 3600)


class Window:
    def __init__(self, root, design=None, settings=None, mode="study"):
        import tkinter as tk
        from tkinter import font, ttk
        from main import SOLVERS
        self.solvers, self.mode, self.names, self.kept, self.can, self.files = list(SOLVERS), mode, {}, {}, set(ONLY), {}
        self.root, self.tk = root, tk
        self.design, self.process, self.said, self.image, self.page = None, None, queue.Queue(), None, "geometry"
        self.filling, self.changed, self.last, self.limits, self.paths, self.points, self.listing = False, True, "", [], [], study.KEYS["points"], False
        root.title("rfsolve: tolerances and sizes")
        root.minsize(980, 640)
        style = ttk.Style(root)
        style.theme_use("clam")
        usual = font.nametofont("TkDefaultFont").actual()
        style.configure("Go.TButton", font=(usual["family"], usual["size"], "bold"))
        root.columnconfigure(1, weight=1)
        root.rowconfigure(1, weight=1)

        bar = ttk.Frame(root, padding=(8, 8, 8, 2))
        bar.grid(row=0, column=0, columnspan=2, sticky="ew")
        bar.columnconfigure(4, weight=1)
        self.buttons = {}
        for i, (name, text, call) in enumerate((("folder", "Open circuit folder…", self.open_folder), ("board", "Open board or schematic…", self.open_board), ("save", "Save settings…", self.save))):
            self.buttons[name] = ttk.Button(bar, text=text, command=call)
            self.buttons[name].grid(row=0, column=i, padx=(0, 6))
        self.name = ttk.Label(bar, text="Open a circuit folder or a KiCad board.", foreground=GREY)
        self.name.grid(row=0, column=4, sticky="w", padx=8)

        left = ttk.Frame(root)                                                      # the settings, with a bar beside them on a screen that is too low for all
        left.grid(row=1, column=0, sticky="ns")
        left.rowconfigure(0, weight=1)
        self.room = tk.Canvas(left, highlightthickness=0, bg=style.lookup("TFrame", "background"), yscrollincrement=20)
        self.room.grid(row=0, column=0, sticky="ns")
        self.room_bar = ttk.Scrollbar(left, command=self.room.yview)
        self.room.configure(yscrollcommand=self.room_bar.set)
        side = self.side = ttk.Frame(self.room, padding=(8, 4))
        self.room.create_window(0, 0, window=side, anchor="nw")
        side.bind("<Configure>", self.fits), self.room.bind("<Configure>", self.fits)
        for event, way in (("<Button-4>", -2), ("<Button-5>", 2), ("<MouseWheel>", None)):
            root.bind(event, lambda e, way=way: self.wheel(e, way), add="+")
        modes = ttk.Frame(side)
        modes.grid(row=0, column=0, sticky="w", pady=(0, 4))
        self.which, self.switches = tk.StringVar(root, value=mode), {}
        for key, name, tip in MODES:
            self.switches[key] = ttk.Radiobutton(modes, text=name, value=key, variable=self.which, style="Toolbutton", command=self.switch)
            self.switches[key].pack(side="left", padx=(0, 4))
            Tip(self.switches[key], tip)
        self.sizes = ttk.LabelFrame(side, text="What varies", padding=8)
        self.sizes.grid(row=1, column=0, sticky="ew")
        self.size_on, self.size_values, self.size_widgets = {}, {}, []
        what = self.what = ttk.LabelFrame(side, text="What varies", padding=8)
        what.grid(row=1, column=0, sticky="ew")
        for i, t in enumerate(("Nominal", "Plus and minus")):
            ttk.Label(what, text=t, foreground=GREY).grid(row=0, column=1 + i, sticky="w", padx=(8, 0))
        self.on, self.amount, self.nominal, self.entries, self.boxes, self.holes = {}, {}, {}, {}, {}, True
        for i, (key, (name, unit, _, says)) in enumerate(study.PARAMETERS.items(), 1):
            self.on[key], self.amount[key] = tk.BooleanVar(root, value=BEGIN[key][1]), tk.StringVar(root, value=BEGIN[key][0])
            box = ttk.Checkbutton(what, text=name[0].upper() + name[1:], variable=self.on[key], command=self.edited)
            box.grid(row=i, column=0, sticky="w", pady=1)
            self.boxes[key] = box
            Tip(box, says[0].upper() + says[1:] + ".")
            self.nominal[key] = ttk.Label(what, text="")
            self.nominal[key].grid(row=i, column=1, sticky="w", padx=(8, 0))
            self.entries[key] = ttk.Entry(what, textvariable=self.amount[key], width=11)
            self.entries[key].grid(row=i, column=2, sticky="ew", padx=(8, 0))
            Tip(self.entries[key], "For example %s" % ("0.02 or 2%" if not unit else "0.025 mm, 1 mil" + ("" if key in ("etch", "shift", "scatter") else " or 5%")))
            self.amount[key].trace_add("write", self.edited)
        self.parts, self.more = ttk.LabelFrame(what, text="R, L and C of the board", padding=4), {}
        study.known({})
        how = ttk.LabelFrame(side, text="How", padding=8)
        how.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        how.columnconfigure(1, weight=1)
        self.fields = {}
        self.text = {k: tk.StringVar(root) for k in ("band", "levels", "solver", "quality", "random", "distribution")}
        for i, (key, name, tip) in enumerate((("band", "Band, GHz", "For example 18:33. Empty: the band of the circuit folder"),
                                              ("levels", "Follow the edges at, dB", "So many dB below the best nominal value. For example 3, 10, 20"),
                                              ("solver", "Solver", "sonnet: writes one project for each case, to solve with your own licence. The browser has a button for it"),
                                              ("quality", "Mesh", "Narrow gaps and circuits above 20 GHz need the fine mesh"),
                                              ("random", "Random boards", "0 is the fastest: only the limits. Or so many boards on which everything that is ticked has a random value, for the spread. Each hole on its own needs them: 10 if this is 0"),
                                              ("distribution", "Their distribution", "normal: a bell curve with the limits at 3 sigma. uniform: every value inside the limits as likely"))):
            label = ttk.Label(how, text=name)
            label.grid(row=i, column=0, sticky="w")
            values = {"solver": self.solvers, "quality": ["fast", "normal", "fine"], "distribution": ["normal", "uniform"]}.get(key)
            e = ttk.Combobox(how, textvariable=self.text[key], values=values, state="readonly", width=12) if values else ttk.Entry(how, textvariable=self.text[key], width=14)
            e.grid(row=i, column=1, sticky="ew", padx=(8, 0), pady=1)
            self.fields[key] = (label, e)
            Tip(e, tip)
            self.text[key].trace_add("write", self.edited)
        self.option, self.checks = {}, {}
        for i, (key, name, tip) in enumerate(OPTIONS, 10):
            self.option[key] = tk.BooleanVar(root)
            self.checks[key] = ttk.Checkbutton(how, text=name, variable=self.option[key], command=self.edited)
            self.checks[key].grid(row=i, column=0, columnspan=2, sticky="w", pady=1)
            self.fields[key] = (self.checks[key],)
            Tip(self.checks[key], tip)
        self.cost = ttk.Label(side, wraplength=330, justify="left")
        self.cost.grid(row=3, column=0, sticky="w", pady=(8, 0))
        self.wrong = ttk.Label(side, wraplength=330, justify="left", foreground=RED)
        self.wrong.grid(row=4, column=0, sticky="w", pady=(4, 0))

        right = ttk.Frame(root, padding=(0, 4, 8, 4))
        right.grid(row=1, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=4)
        right.rowconfigure(2, weight=1)
        tabs = ttk.Frame(right)
        tabs.grid(row=0, column=0, sticky="w")
        self.shown = tk.StringVar(root, value=self.page)
        for key, name in PAGES:
            b = ttk.Radiobutton(tabs, text=name, value=key, variable=self.shown, style="Toolbutton", command=self.draw)
            b.grid(row=0, column=len(self.fields), padx=(0, 4))
            self.fields[key] = (b,)
        self.over = tk.StringVar(root)
        self.over_box = ttk.Combobox(tabs, textvariable=self.over, state="readonly", width=12)
        self.over_box.grid(row=0, column=len(self.fields))
        self.over_box.bind("<<ComboboxSelected>>", lambda _: (self.shown.set("results"), self.draw()))
        self.fields["results"] += (self.over_box,)
        self.canvas = tk.Canvas(right, bg="white", highlightthickness=1, highlightbackground="#c9c8c2")
        self.canvas.grid(row=1, column=0, columnspan=2, sticky="nsew")
        self.canvas.bind("<Configure>", lambda _: self.draw())
        self.canvas.bind("<Double-Button-1>", lambda _: self.open_file(self.picture()))
        self.log = tk.Text(right, height=7, font="TkDefaultFont", wrap="word", state="disabled", bg="white", relief="flat", highlightthickness=1, highlightbackground="#c9c8c2", padx=6, pady=4)
        self.log.grid(row=2, column=0, sticky="nsew", pady=(4, 0))
        roll = ttk.Scrollbar(right, command=self.log.yview)
        roll.grid(row=2, column=1, sticky="ns", pady=(4, 0))
        self.log.configure(yscrollcommand=roll.set)

        foot = ttk.Frame(root, padding=8)
        foot.grid(row=2, column=0, columnspan=2, sticky="ew")
        foot.columnconfigure(1, weight=1)
        ttk.Label(foot, text="Output folder").grid(row=0, column=0, sticky="w")
        self.out = tk.StringVar(root)
        ttk.Entry(foot, textvariable=self.out).grid(row=0, column=1, sticky="ew", padx=6)
        self.out.trace_add("write", self.edited)
        ttk.Button(foot, text="Choose…", command=self.choose_out).grid(row=0, column=2)
        ttk.Button(foot, text="Open folder", command=lambda: self.open_file(".")).grid(row=0, column=3, padx=(6, 0))
        self.report = ttk.Button(foot, text="Open report", command=lambda: self.open_file("report"))
        self.report.grid(row=0, column=4, padx=(6, 0))
        self.browse = ttk.Button(foot, text="Browse the cases", command=self.open_browser)
        self.browse.grid(row=0, column=5, padx=(6, 0))
        Tip(self.browse, "All cases in a table, with the copper and the curves of each. Opens by itself after a run")
        self.browse_after, self.browser = False, None
        self.bar = ttk.Progressbar(foot, mode="determinate")
        self.bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0), padx=(0, 6))
        self.look = ttk.Button(foot, text="Show changes", command=lambda: self.run(listing=True))
        self.look.grid(row=1, column=2, sticky="ew", pady=(8, 0))
        Tip(self.look, "Draw the changed copper. Nothing is solved")
        self.go = ttk.Button(foot, text="Start", style="Go.TButton", command=self.run)
        self.go.grid(row=1, column=3, sticky="ew", padx=(6, 0), pady=(8, 0))
        self.stop = ttk.Button(foot, text="Stop …", command=self.ask_stop, state="disabled")
        self.stop.grid(row=1, column=4, columnspan=2, sticky="ew", padx=(6, 0), pady=(8, 0))
        Tip(self.stop, "Solved cases stay. Start goes on from there")
        self.status = ttk.Label(foot, text="", anchor="w")
        self.status.grid(row=2, column=0, columnspan=6, sticky="ew", pady=(6, 0))
        self.command = command_line.Line(foot, script=self.commands, say=self.say)
        self.command.frame.grid(row=3, column=0, columnspan=6, sticky="ew", pady=(6, 0))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.show_mode()
        self.fill(self.tool.settings())
        if design:
            self.open(design, settings, mode)

    @property
    def tool(self):
        return sweep if self.mode == "sweep" else study

    @property
    def toml(self):
        return self.mode + ".toml"

    # ---- the two modes

    def show_mode(self):
        self.which.set(self.mode)
        for mode, keys in ONLY.items():
            for w in (w for k in keys for w in self.fields[k]):
                w.grid() if mode == self.mode else w.grid_remove()
        (self.sizes if self.mode == "sweep" else self.what).grid()
        (self.what if self.mode == "sweep" else self.sizes).grid_remove()
        self.fields["solver"][1].configure(values=self.solvers + ["sonnet"] * (self.mode == "study"))
        if self.shown.get() in ONLY["study" if self.mode == "sweep" else "sweep"]:
            self.shown.set("geometry")

    def switch(self):
        """The other mode, for the same design. What was typed in this one is kept."""
        if self.which.get() == self.mode or self.process:
            return self.which.set(self.mode)
        try:
            self.kept[self.mode] = (self.settings(), self.out.get())
        except SystemExit:
            self.kept.pop(self.mode, None)
        self.mode = self.which.get()
        self.show_mode()
        self.say("")
        if self.design:
            self.load()
        else:
            self.edited()

    def fits(self, _=None):
        w, h = self.side.winfo_reqwidth(), self.side.winfo_reqheight()
        if (int(self.room.cget("width")), int(self.room.cget("height"))) != (w, h):
            self.room.configure(width=w, height=h)
        self.room.configure(scrollregion=(0, 0, w, h))
        if 1 < self.room.winfo_height() < h - 2:
            self.room_bar.grid(row=0, column=1, sticky="ns")
        else:
            self.room_bar.grid_remove()
            self.room.yview_moveto(0)

    def wheel(self, e, way):
        """Over the settings, but not over a list that has a bar of its own."""
        if self.room_bar.winfo_ismapped() and str(e.widget).startswith(str(self.room)) and not isinstance(e.widget, self.tk.Canvas):
            self.room.yview_scroll(way or (-2 if e.delta > 0 else 2), "units")

    def list_names(self):
        """A row for each name of the schematic or model that changes the board."""
        tk, ttk = self.tk, __import__("tkinter.ttk").ttk
        for w in self.sizes.winfo_children():
            w.destroy()
        self.size_on, self.size_values, self.size_widgets = {}, {}, []
        c = tk.Canvas(self.sizes, highlightthickness=0, bg=ttk.Style(self.root).lookup("TFrame", "background"))
        c.grid(row=0, column=0, sticky="nsew")
        rows = ttk.Frame(c)
        c.create_window(0, 0, window=rows, anchor="nw")
        for i, t in enumerate(("Now", "Values")):
            ttk.Label(rows, text=t, foreground=GREY).grid(row=0, column=1 + i, sticky="w", padx=(8, 0))
        for i, (n, (formula, value, length, *kind)) in enumerate(self.names.items(), 1):
            self.size_on[n], self.size_values[n] = tk.BooleanVar(self.root, value=i == 1), tk.StringVar(self.root, value=sweep.usual(value, length, *kind))
            box = ttk.Checkbutton(rows, text=n, variable=self.size_on[n], command=self.edited)
            box.grid(row=i, column=0, sticky="w", pady=1)
            Tip(box, "%s = %s in %s" % (n, formula, self.source.name))
            ttk.Label(rows, text="%.4g mm" % (value * 1e3) if length else formula if kind else "%.4g" % value).grid(row=i, column=1, sticky="w", padx=(8, 0))
            e = ttk.Entry(rows, textvariable=self.size_values[n], width=20)
            e.grid(row=i, column=2, sticky="ew", padx=(8, 0))
            Tip(e, "A list, or start:stop:step. For example %s" % ("0.8, 1, 1.3 mm or 0.8:1.2:0.1 mm" if length else "%s, or files of its maker: a.s2p, b.s2p" % {"L": "6.8, 8.2, 10 nH", "C": "3.3, 3.9, 4.7 pF"}.get(kind[0], "47, 50, 56 ohm") if kind else "3.5, 3.6 or 3.5:3.8:0.1"))
            self.size_values[n].trace_add("write", self.edited)
            self.size_widgets += [box, e]
        self.rolled(c, rows, self.sizes, 300)

    def rolled(self, c, rows, frame, most):
        """So high as its rows, with a bar beside it when they are too many."""
        rows.update_idletasks()
        w, h = rows.winfo_reqwidth(), rows.winfo_reqheight()
        c.configure(width=w, height=min(h, most), scrollregion=(0, 0, w, h))
        if h > most:
            roll = __import__("tkinter.ttk").ttk.Scrollbar(frame, command=c.yview)
            roll.grid(row=0, column=1, sticky="ns")
            c.configure(yscrollcommand=roll.set)

    def list_parts(self, parts):
        """A row for each R, L and C of the board, as soon as the command has read it. parts: as in parts.json."""
        if set(parts) == set(study.PART):
            return
        tk, ttk = self.tk, __import__("tkinter.ttk").ttk
        typed = {**self.more, **{n: dict(plus_minus=self.amount[n].get(), on=self.on[n].get()) for n in study.PART}}
        for n in study.PART:
            for d in (self.on, self.amount, self.nominal, self.entries, self.boxes):
                d.pop(n)
        for w in self.parts.winfo_children():
            w.destroy()
        study.known(parts)
        self.more = {}
        if not parts:
            return self.parts.grid_remove()
        self.parts.grid(row=30, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        c = tk.Canvas(self.parts, highlightthickness=0, bg=ttk.Style(self.root).lookup("TFrame", "background"))
        c.grid(row=0, column=0, sticky="nsew")
        rows = ttk.Frame(c)
        c.create_window(0, 0, window=rows, anchor="nw")
        for i, n in enumerate(parts):
            t = typed.get(n) or next((t for k, t in typed.items() if fnmatch.fnmatchcase(n, k)), dict(plus_minus=begin(n)[0], on=begin(n)[1]))
            self.on[n], self.amount[n] = tk.BooleanVar(self.root, value=t["on"]), tk.StringVar(self.root, value=str(t["plus_minus"]))
            self.boxes[n] = ttk.Checkbutton(rows, text=n, variable=self.on[n], command=self.edited)
            self.boxes[n].grid(row=i, column=0, sticky="w")
            Tip(self.boxes[n], "The value of %s. With mom25d the copper is not solved again for it." % n)
            self.nominal[n] = ttk.Label(rows, text="", width=12)
            self.nominal[n].grid(row=i, column=1, sticky="w", padx=(8, 0))
            self.entries[n] = ttk.Entry(rows, textvariable=self.amount[n], width=11)
            self.entries[n].grid(row=i, column=2, sticky="ew", padx=(8, 0))
            Tip(self.entries[n], "For example 5%% or 0.2 %s" % parts[n][2])
            self.amount[n].trace_add("write", self.edited)
        self.rolled(c, rows, self.parts, 84)

    def say(self, text, wrong=False):
        self.status.configure(text=text, foreground=RED if wrong else "#0b0b0b")

    # ---- the design and its settings

    def open_folder(self):
        from tkinter import filedialog
        f = filedialog.askdirectory(parent=self.root, title="A folder with a circuit.toml")
        if f:
            self.open(f)

    def open_board(self):
        from tkinter import filedialog
        f = filedialog.askopenfilename(parent=self.root, title="A KiCad board, a Qucs-S schematic or a FreeCAD model", filetypes=[("Board, schematic or model", "*.kicad_pcb *.sch *.FCStd")])
        if f:
            self.open(f)

    def open(self, design, settings=None, mode=None):
        """Take a design, the settings beside it, and draw what changes. A board has tolerances, a schematic with names has sizes, a circuit folder may have both."""
        if self.process:
            return self.say("Stop the run first.", True)
        p, mode = Path(design).resolve(), mode or self.mode
        try:
            c = {}
            if p.is_dir():
                if not (p / "circuit.toml").exists():
                    raise SystemExit("%s has no circuit.toml. Open its .kicad_pcb, .sch or .FCStd instead." % p.name)
                c = settings_file.load(p / "circuit.toml", "circuit", lambda n: self.say(n))
                board = p / c.get("board", p.name + ".kicad_pcb")
            elif p.suffix not in (".kicad_pcb", ".sch") and not freecad.is_model(p) or not p.exists():
                raise SystemExit("%s is no circuit folder, KiCad board, Qucs-S schematic or FreeCAD model." % p.name)
            else:
                board = p.with_suffix(".kicad_pcb")
            source = p if freecad.is_model(p) else next((f for f in (board.with_suffix(e) for e in (".sch", ".FCStd")) if f.exists()), None)
            own = settings if mode == "sweep" and settings else p / "sweep.toml" if (p / "sweep.toml").exists() else None
            names = sweep.sizes_of(source, sweep.settings(own)["board"]) if source else {}
            if not names and board.exists() and part_values.on_board(board):
                self.say("Reading the parts of the board …"), self.root.update_idletasks()
                try:
                    names = sweep.parts_of(board, c)
                    source = board if names else source
                except SystemExit:                                                              # no KiCad: the command says it
                    pass
            can = {m for m, ok in (("study", p.is_dir() or board.exists()), ("sweep", names)) if ok}
            if p == source and not sweep.is_board(p) and "study" in can and names:            # a schematic was chosen: for its sizes
                mode = "sweep"
            if not can:
                raise SystemExit("%s has no named sizes and no board beside it. Put the sizes into an equation, for example W1=1.1 mm, and use W1 as the width of a line. In FreeCAD: into a VarSet." % p.name)
            if settings:
                {"study": study, "sweep": sweep}[mode].settings(settings)
        except (SystemExit, OSError) as e:
            return self.say(str(e), True)
        self.list_parts({})
        self.design, self.circuit, self.board, self.source, self.names, self.can, self.kept, self.files = p, c, board, source, names, can, {}, {mode: settings}
        self.mode = mode if mode in can else next(iter(can))
        self.show_mode()
        self.list_names()
        self.load()

    def target(self):
        """What the command gets."""
        return self.design if self.design.is_dir() else self.source if self.mode == "sweep" else self.board

    def load(self):
        """The settings of this mode: as they were left, or from the file beside the design, or some to begin with."""
        p, c = self.design, self.circuit
        s, out = self.kept.get(self.mode, (None, None))
        file = self.files.get(self.mode) or (p / self.toml if p.is_dir() and (p / self.toml).exists() else None)
        if s is None:
            try:
                s = self.tool.settings(file)
            except (SystemExit, OSError) as e:
                return self.say(str(e), True)
        self.filling = True
        self.fill(s, bool(file) or out is not None)
        self.text["band"].set(s["band"] or c.get("band", ""))
        self.out.set(out or str(self.usual()))
        self.checks["box"].configure(state="normal" if "box" in c else "disabled")
        if "box" not in c:
            self.option["box"].set(False)
        for v in self.nominal.values():
            v.configure(text="")
        begin = "values to begin with, 10 % less and more" if self.mode == "sweep" else "limits to begin with, put in those of your board maker"
        self.name.configure(text="%s: %s" % (c.get("title", p.stem), "settings of its " + self.toml if file else begin), foreground="#0b0b0b")
        self.filling = False
        self.lock(False)
        self.edited()
        if not self.wrong.cget("text"):
            self.run(listing=True)

    def fill(self, s, own=False):
        before, self.filling = self.filling, True
        by = {n.lower(): v for n, v in s.get("sweep", {}).items()}
        for n in self.size_on if by else ():
            self.size_on[n].set(by.get(n.lower(), {"on": False})["on"])
            if n.lower() in by:
                self.size_values[n].set(str(by[n.lower()]["values"]))
        for n in study.PARAMETERS if self.mode == "study" else ():
            t = s["tolerance"].get(n)
            self.on[n].set(t["on"] if t else begin(n)[1] and not own)
            self.amount[n].set(str(t["plus_minus"]) if t else begin(n)[0])
        self.more = {n: t for n, t in s["tolerance"].items() if n not in study.PARAMETERS}        # parts of a board that is not read yet
        for k in ("solver", "quality", "distribution", "random"):
            self.text[k].set(str(s[k]))
        self.seed, self.gaps = s["seed"], {k: s[k] for k in ("close_gaps", "allow_gaps") if k in s}      # not in the window; kept from the file
        self.text["levels"].set(", ".join("%g" % x for x in s["levels"]))
        for k, v in self.option.items():
            v.set(s.get(k, False))
        self.limits, self.paths, self.points, self.given = s["limits"], s["paths"], s["points"], s.get("board", {})        # kept, but without a field here
        self.filling = before
        self.edited()

    def settings(self):
        """What the window says, as the command wants it. SystemExit says what is wrong."""
        try:
            levels = [float(x) for x in re.split(r"[\s,;]+", self.text["levels"].get().strip()) if x]
        except ValueError:
            raise SystemExit("Edges: numbers of dB, for example 3, 10, 20")
        band = self.text["band"].get().strip()
        if band and not re.fullmatch(r"\d+\.?\d*\s*:\s*\d+\.?\d*", band):
            raise SystemExit("Band: two numbers in GHz, for example 18:33")
        if not re.fullmatch(r"\d*", self.text["random"].get().strip()):
            raise SystemExit("Random boards: how many, 0 for none")
        same = dict(levels=levels, band=band.replace(" ", "") or None, points=self.points, solver=self.text["solver"].get(), quality=self.text["quality"].get(), mesh_check=self.option["mesh_check"].get())
        if self.mode == "sweep":
            if not self.names:
                raise SystemExit("Open a schematic or a FreeCAD model with named sizes.")
            s = sweep.settings(vary=["%s=%s" % (n, v.get()) for n, v in self.size_values.items() if v.get().strip()], grid=self.option["grid"].get(), **same)
            for n, v in self.size_on.items():
                if v.get() and n not in s["sweep"]:
                    raise SystemExit("%s: which values?" % n)
                if n in s["sweep"]:
                    s["sweep"][n]["on"] = v.get()
            if not any(v.get() for v in self.size_on.values()):
                raise SystemExit("Switch on at least one name.")
            sweep.cases(s, self.names)
            s["limits"], s["paths"], s["board"] = self.limits, self.paths, self.given
            return s
        s = study.settings(random=int(self.text["random"].get().strip() or 0), distribution=self.text["distribution"].get(), seed=self.seed, **self.gaps, tolerance=["%s=%s" % (n, v.get()) for n, v in self.amount.items() if v.get().strip()],
                           box=self.option["box"].get(), corners=self.option["corners"].get(), **same)
        for n, v in self.on.items():
            if v.get() and n not in s["tolerance"]:
                raise SystemExit("%s: how much, plus and minus?" % study.PARAMETERS[n][0].capitalize())
            if n in s["tolerance"]:
                s["tolerance"][n]["on"] = v.get()
                if v.get() and study.amount(s["tolerance"][n]["plus_minus"], 0 if n in ("etch", "shift", "scatter") else 1.0, n) <= 0:
                    raise SystemExit("%s: a tolerance must be above 0. Switch it off instead." % study.PARAMETERS[n][0].capitalize())
        s["tolerance"].update(self.more)
        if not any(v.get() for v in self.on.values()) and not any(t["on"] for t in self.more.values()):
            raise SystemExit("Switch on at least one parameter.")
        s["limits"], s["paths"] = self.limits, self.paths
        return s

    def edited(self, *_):
        """Something was typed or ticked: is it right, and what does it cost?"""
        if self.filling:
            return
        self.changed = True
        n, words = 0, []
        try:
            s = self.settings()
            words = self.words(s)
            n = sweep.how_many(s, self.names) if self.mode == "sweep" else study.how_many(s)
            self.wrong.configure(text="")
        except SystemExit as e:
            self.wrong.configure(text=str(e))
        on = [n for n, v in self.size_on.items() if v.get()]
        if hasattr(self, "over_box"):
            self.over_box.configure(values=on)
            if self.over.get() not in on:
                self.over.set(on[0] if on else "")
        each = self.seconds()
        self.cost.configure(text="%d cases%s" % (n, ". About %s if none is solved yet" % lasts(n * each) if each else ". The time is known after the first one") if n else "")
        if hasattr(self, "status"):
            self.command.show(words)
            self.draw()

    def commands(self):
        """For a Python script. What no option can say stays in the settings file, which is written as Start does it."""
        s = self.settings()
        words = [str(w) for w in self.words(s)]
        if "--settings" in words:
            file = Path(words[words.index("--settings") + 1])
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(self.tool.as_toml(s), encoding="utf-8")
        return [words]

    def usual(self):
        """The output folder that the command takes by itself."""
        p = self.design
        return (p if p.is_dir() else p.parent) / (self.board.stem + "_" + self.mode)

    def words(self, s):
        """What Start runs, for the command line. Nothing until all that it needs is there."""
        if not self.design or not s["band"] or not hasattr(self, "out") or not self.out.get().strip():
            return []
        return command_line.of_study(self.mode, self.target(), s, Path(self.out.get()).expanduser().resolve(), self.usual(), self.circuit.get("band"))

    def seconds(self):
        """How long the nominal case took here with this solver and mesh, or None."""
        out = Path(self.out.get() or "/nowhere") if hasattr(self, "out") else Path("/nowhere")
        try:
            was = tomllib.loads((out / self.toml).read_text(encoding="utf-8"))["study"]
            m = re.search(r"(\d+(?:\.\d+)?) s\b", (out / "cases/nominal/run.txt").read_text(encoding="utf-8"))
        except (OSError, KeyError, tomllib.TOMLDecodeError):
            return None
        return float(m[1]) if m and (was["solver"], was["quality"]) == (self.text["solver"].get(), self.text["quality"].get()) else None

    def save(self):
        from tkinter import filedialog
        try:
            text = self.tool.as_toml(self.settings())
        except SystemExit as e:
            return self.say(str(e), True)
        d = self.design
        f = filedialog.asksaveasfilename(parent=self.root, initialdir=str(d if d and d.is_dir() else d.parent if d else Path.home()), initialfile=self.toml, defaultextension=".toml")
        if f:
            Path(f).write_text(text, encoding="utf-8")
            self.say("Saved: %s" % f)

    def choose_out(self):
        from tkinter import filedialog
        f = filedialog.askdirectory(parent=self.root, title="Output folder", mustexist=False)
        if f:
            self.out.set(f)

    # ---- pictures

    def picture(self):
        return ("results_%s" % self.over.get() if self.shown.get() == "results" else self.shown.get()) + ".png"

    def draw(self):
        c, page = self.canvas, self.shown.get()
        c.delete("all")
        self.image = None
        w, h = c.winfo_width(), c.winfo_height()
        if w < 20 or not self.design:
            return
        out = Path(self.out.get() or "/nowhere")
        done = self.result()
        file, says = (done or out) / self.picture(), None
        if page != "geometry" and not done:
            says = "No result for these settings yet. Press Start."
        elif self.changed and not done and not self.process:
            says = "The settings changed. Press Show changes or Start."
        elif page == "yield" and not file.exists():
            says = "No band edge could be estimated here. The report says why."
        elif not file.exists():
            says = "The picture is being drawn …" if self.process else "No picture yet. Press Show changes."
        if says:
            return c.create_text(w / 2, h / 2, text=says, fill=GREY)
        from PIL import Image, ImageTk
        try:
            with Image.open(file) as p:
                p.load()
                zoom = min((w - 8) / p.width, (h - 8) / p.height)
                small = p.convert("RGB").resize((max(1, int(p.width * zoom)), max(1, int(p.height * zoom))), Image.LANCZOS)
        except OSError:                                                             # it is being written now
            return
        self.image = ImageTk.PhotoImage(small, master=self.root)
        c.create_image(w // 2, h // 2, image=self.image)
        c.create_text(w - 8, h - 6, anchor="se", fill="#8a8984", text="Double-click: full size")

    def result(self):
        """The folder of the newest report with exactly the settings in the window, or None. So an earlier choice shows its result again. Not if the design was changed after it."""
        try:
            now, src = self.tool.as_toml(self.settings()), self.source if self.mode == "sweep" else self.board
            return next((f for f in reversed(study.reports(Path(self.out.get() or "/nowhere"))) if (f / self.toml).exists() and (f / self.toml).read_text(encoding="utf-8") == now
                         and (f / self.toml).stat().st_mtime >= src.stat().st_mtime), None)
        except (SystemExit, OSError, AttributeError):
            return None

    def open_file(self, what):
        import convert
        out, done = Path(self.out.get() or "/nowhere"), self.result()
        if what == "report":
            f = next((f for e in (".pdf", ".md") if done for f in [done / (done.name + e)] if f.exists()), None)
        else:
            f = (done or out) / what
        if f and f.exists() and self.design:
            return convert.show(f)
        self.say("There is nothing to open yet for these settings.", True)

    def open_browser(self):
        """A program of its own: it stays when this window is closed."""
        import browse
        out = Path(self.out.get()).expanduser() if self.out.get().strip() else None
        here = None if not out or not out.is_dir() else out if live.running(out) else self.result() or next(iter(browse.folders(out)), None)
        if not here:
            return self.say("There are no solved cases yet. Press Start.", True)
        self.browser = browse.beside(here)

    # ---- the run

    def run(self, listing=False):
        if self.process:
            return
        try:
            if not self.design:
                raise SystemExit("Open a design first.")
            s = self.settings()
            if not s["band"]:
                raise SystemExit("The band in GHz is missing, for example 5:7")
            if not self.out.get().strip():
                raise SystemExit("Choose an output folder.")
            out = Path(self.out.get()).expanduser().resolve()
            out.mkdir(parents=True, exist_ok=True)
            (out / self.toml).write_text(self.tool.as_toml(s), encoding="utf-8")
            (out / "geometry.png").unlink(missing_ok=True)                          # of the settings before
        except (SystemExit, OSError) as e:
            return self.say(str(e), True)
        self.listing, self.changed, self.last, self.times = listing, False, "", []
        self.process = subprocess.Popen([sys.executable, str(HERE / "main.py"), self.mode, str(self.target()), "--settings", str(out / self.toml), "--out", str(out)] + ["--list"] * listing,
                                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=dict(os.environ, PYTHONUNBUFFERED="1"), start_new_session=True)
        threading.Thread(target=self.listen, args=(self.process,), daemon=True).start()
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self.bar.configure(maximum=1, value=0)
        self.lock(True)
        self.say("Drawing what changes …" if listing else "Working …")
        self.draw()
        self.root.after(100, self.poll)

    def lock(self, busy):
        """No changes while it runs: the pictures would belong to other settings."""
        for w in (*self.entries.values(), *self.boxes.values(), *self.size_widgets, self.go, self.look, *self.buttons.values()):
            w.configure(state="disabled" if busy else "normal")
        for n in study.HOLES if not self.holes else ():                             # nothing to move
            self.boxes[n].configure(state="disabled")
            self.entries[n].configure(state="disabled")
        for m, w in self.switches.items():
            w.configure(state="normal" if m in self.can and not busy else "disabled")
        self.stop.configure(state="normal" if busy else "disabled")

    def listen(self, process):
        for line in process.stdout:
            self.said.put(line.rstrip())
        self.said.put(process.wait())

    def poll(self):
        while True:
            try:
                x = self.said.get_nowait()
            except queue.Empty:
                break
            if isinstance(x, int):
                return self.finished(x)
            if x.strip():
                self.last = x.strip()
                self.log.configure(state="normal")
                self.log.insert("end", x + "\n")
                self.log.see("end")
                self.log.configure(state="disabled")
            m = re.match(r"\s*(\d+)/(\d+)\s+\S+\s+(?:([\d.]+) s)?", x)
            if m:
                done, all_ = int(m[1]), int(m[2])
                if not self.image:
                    self.draw()
                self.times += [float(m[3])] if m[3] else []
                self.bar.configure(maximum=all_, value=done)
                left = (all_ - done) * sum(self.times) / len(self.times) if self.times else 0
                self.say("Working … %d of %d solved%s" % (done, all_, ". About %s left" % lasts(left) if left else ""))
            elif " cases with " in x:
                self.values()
                self.draw()
        self.root.after(100, self.poll)

    def values(self):
        """The nominal values, which the command wrote after it had read the board."""
        if self.mode == "sweep":
            return                                                                  # they stand in the schematic
        try:
            now = json.loads((Path(self.out.get()) / "nominal.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        try:
            self.list_parts(json.loads((Path(self.out.get()) / "parts.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        self.holes = bool(now.get("drill"))
        for n, label in self.nominal.items():
            label.configure(text="no holes" if n in study.HOLES and not self.holes else "%.4g %s" % (now[n], study.PARAMETERS[n][1]) if n in now and n != "etch" else "as drawn")
        self.lock(bool(self.process))

    def finished(self, code):
        self.process.stdout.close()
        self.process = None
        self.lock(False)
        live.was_stopped(Path(self.out.get()).expanduser())
        stopped = code < 0 or self.last.startswith("Stopped by you")
        self.values()
        if code == 0 and not self.listing:
            self.bar.configure(value=self.bar.cget("maximum"))
        if code == 0 and not self.listing and self.result():
            self.shown.set("curves")
            self.say("Done. %s" % self.last)
            if self.browse_after and not (self.browser and self.browser.poll() is None):      # one that is open shows the report by itself
                self.open_browser()
        elif code == 0 and not self.listing and (live.read(Path(self.out.get()).expanduser()) or {}).get("ended") == live.WAITING:
            self.say("The Sonnet projects are written. The browser shows the cases that wait, with a button to solve them if Sonnet is here")
            if self.browse_after and not (self.browser and self.browser.poll() is None):
                self.open_browser()
        elif code == 0:
            self.say("This is what changes. Press Start to solve." if self.listing else self.last)
        else:
            self.say("Stopped. Solved cases stay: Start goes on from here." if stopped else self.last or "The command ended with status %d." % code, not stopped)
        changed = self.changed
        self.edited()                                                               # the time may be known now
        self.changed = changed
        self.draw()

    def ask_stop(self):
        """True if nothing runs any more."""
        if not self.process:
            return True
        out = Path(self.out.get()).expanduser()
        how = guard.ask(self.root, "Solved cases stay, and Start goes on from there. To stop now gives up the case that is being solved.", after=live.running(out))
        if how == guard.AFTER and live.running(out):
            live.stop(out, how)
            self.say("Stops after this case …")
        elif how == guard.NOW:
            self.end()
            return True
        return not self.process

    def end(self):
        if self.process:
            system.end(self.process, now=False)                                     # the command and its solver
            self.say("Stopping …")

    def close(self):
        """Closing the window would end the run, so it asks too."""
        if not self.ask_stop():
            return
        self.root.destroy()


def main(design=None, settings=None, mode="study"):
    try:
        import tkinter as tk
    except ImportError:
        raise SystemExit("The window needs Tk. On Debian and Ubuntu: sudo apt install python3-tk. `rfsolve study` works without it.")
    try:
        root = tk.Tk(className="rfsolve")
    except tk.TclError as e:
        raise SystemExit("No window can be opened here (%s). `rfsolve study` does the same without one." % e)
    root.geometry("%dx%d" % (min(1400, root.winfo_screenwidth() - 60), min(900, root.winfo_screenheight() - 100)))
    import update
    w = Window(root, design, settings, mode)
    w.browse_after = True
    update.in_window(w)
    root.mainloop()
