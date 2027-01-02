"""`rfsolve window`: `rfsolve convert` with a window. It edits a job, runs the same command and shows the results. It has no translation of its own.

The job of each run is job.toml in the output folder: `rfsolve convert job.toml` repeats it without the window.
"""
import math
import os
import queue
import re
import subprocess
import sys
import threading
from pathlib import Path

import command_line
import convert
import guard
from formats import table
from formats.records import EXACT, Message
import system
from picture import STATES

HERE = Path(__file__).resolve().parent
EXAMPLES = [HERE.parents[1] / "circuits" / n for n in ("open-stub", "coupled-line-filter", "diplexer-kband", "format-test", "coupled-line-filter/native/genesys.wsg")]
FIELDS = (("unit", "Unit of the drawing", "mil"), ("er", "Dielectric constant", "3.6"), ("height", "Dielectric height", "0.254 mm"), ("tand", "Loss tangent", "0.0015"), ("copper", "Copper thickness", "18 um"),
          ("port", "Ports, x,y in mm", "11.5,3.75  16.7,0.25"), ("band", "Band in GHz", "0.1:5"))
MARK = "# Written by the window of rfsolve, and written again by it. Save a job under another name to keep it."
SHORT = {"ok": "ok", "losses": "ok, losses", "question": "answer?", "refused": "refused", "kept": "kept", "wrong": "WRONG", "failed": "failed", "skipped": "not in it"}


def as_text(key, value):
    """An answer as a person types it."""
    if value in (None, [], ""):
        return ""
    if key in ("height", "copper"):
        return "%.9g mm" % value
    if key == "band":
        return "%.9g:%.9g" % tuple(value)
    return "  ".join(p.replace(" ", "") for p in value) if key == "port" else "%s" % value


def as_answers(texts, where):
    """Checked answers from what was typed. SystemExit says what is wrong."""
    given = {k: v.strip() for k, v in texts.items() if v.strip()}
    if "port" in given:
        given["port"] = re.split(r"[\s;]+", re.sub(r"\s*,\s*", ",", given["port"]))
    convert.answers(given, where)
    return given


class Tip:
    """A line of help while the pointer is on something."""

    def __init__(self, widget, text):
        self.widget, self.text, self.top = widget, text, None
        widget.bind("<Enter>", self.show, add="+")
        widget.bind("<Leave>", self.hide, add="+")

    def show(self, _):
        import tkinter as tk
        if self.top or not self.text:
            return
        self.top = tk.Toplevel(self.widget)
        self.top.wm_overrideredirect(True)
        self.top.wm_geometry("+%d+%d" % (self.widget.winfo_rootx() + 12, self.widget.winfo_rooty() + self.widget.winfo_height() + 4))
        tk.Label(self.top, text=self.text, bg="#fffbe6", fg="#0b0b0b", relief="solid", bd=1, padx=6, pady=3, wraplength=420, justify="left").pack()

    def hide(self, _):
        if self.top:
            self.top.destroy()
            self.top = None


class Window:
    def __init__(self, root, files=()):
        import tkinter as tk
        from tkinter import font, ttk
        self.root, self.tk, self.ttk = root, tk, ttk
        self.names, self.texts, self.rows, self.records, self.minutes = [], {}, [], {}, 5     # inputs as given; {path: {answer: text}}; [(path, label)]
        self.extra = {}                                            # {path: answers of an opened job that have no field here: the layer of a DXF}
        self.process, self.said, self.last, self.filling, self.image, self.picking = None, queue.Queue(), "", False, None, False
        self.done = self.count = 0
        root.title("rfsolve: translate layouts and schematics")
        root.minsize(980, 640)
        style = ttk.Style(root)
        style.theme_use("clam")
        line = font.nametofont("TkDefaultFont").metrics("linespace")
        style.configure("Treeview", rowheight=int(1.45 * line))
        style.configure("Go.TButton", font=(font.nametofont("TkDefaultFont").actual("family"), font.nametofont("TkDefaultFont").actual("size"), "bold"))
        style.map("TEntry", fieldbackground=[("disabled", "#d3d1ca")])
        root.columnconfigure(0, weight=1)
        root.rowconfigure(2, weight=1)
        root.rowconfigure(3, weight=6)

        bar = ttk.Frame(root, padding=(8, 8, 8, 2))
        bar.grid(row=0, column=0, sticky="ew")
        self.buttons = {}
        for name, text, call in (("files", "Add files…", self.add_files), ("folder", "Add folder…", self.add_folder), ("remove", "Remove", self.remove), ("examples", "Try the examples", self.examples),
                                 ("open", "Open job…", self.open_job), ("save", "Save job…", self.save_job)):
            self.buttons[name] = ttk.Button(bar, text=text, command=call)
            self.buttons[name].pack(side="left", padx=(0, 6) if name != "examples" else (0, 24))

        to = ttk.Frame(root, padding=(8, 4))
        to.grid(row=1, column=0, sticky="ew")
        self.to, self.checks = {}, {}
        row = {}
        for i, (what, says) in enumerate((("layout", "Layouts to:"), ("schematic", "Schematics to:"))):
            ttk.Label(to, text=says).grid(row=i, column=0, sticky="w", padx=(0, 6), pady=1)
            row[what] = ttk.Frame(to)
            row[what].grid(row=i, column=1, sticky="w")
        for key, f in table.FORMATS.items():
            if f.writes:
                why = table.missing(key)
                self.to[key] = tk.BooleanVar(root, value=key == "dxf")
                self.checks[key] = ttk.Checkbutton(row[f.takes], text=f.name + (" (not here)" if why else ""), variable=self.to[key], command=self.show_rows, state="disabled" if why else "normal")
                n = len(row[f.takes].winfo_children()) - 1                       # four beside each other: more ran out of the window with a wide font
                self.checks[key].grid(row=n // 4, column=n % 4, sticky="w", padx=6)
                lost = [t for t in table.THINGS if t not in f.holds] if f.takes == "layout" else []
                Tip(self.checks[key], (why + ". " if why else "") + ("It cannot hold: %s. " % ", ".join(lost) if lost else "It can hold everything. " if f.takes == "layout" else
                                                                       "Microstrip parts, R, L, C, vias and ports, with their names and formulas. ") + f.note)
                if why:
                    self.to[key].set(False)
        self.allow = {k: tk.BooleanVar(root, value=False) for k in ("vias", "parts", "mask", "placeholders")}
        out = ttk.Frame(to)
        out.grid(row=2, column=0, columnspan=2, sticky="w", pady=1)              # a row of its own: beside the formats it ran out of the window
        ttk.Label(out, text="Leave out, where a format cannot hold them:").pack(side="left", padx=(0, 4))
        for k, v in self.allow.items():
            c = ttk.Checkbutton(out, text=k if k != "placeholders" else "or placeholders", variable=v)
            c.pack(side="left", padx=4)
            Tip(c, "A box with the right pins and nets for each part that is not known, and for each place of a layout that has no circuit model. A simulation stops at it: you finish it." if k == "placeholders" else "Without its %s it is another circuit. If this is off, such a file is refused for that format." % k)

        upper = ttk.Frame(root, padding=(8, 2))
        upper.grid(row=2, column=0, sticky="nsew")
        upper.columnconfigure(0, weight=1)
        upper.rowconfigure(0, weight=1)
        self.table = ttk.Treeview(upper, columns=("kind", *self.to), height=6, selectmode="extended")
        self.table.heading("#0", text="Design", anchor="w")
        self.table.column("#0", width=260, minwidth=180)
        self.table.heading("kind", text="From", anchor="w")
        self.table.column("kind", width=130, stretch=False)
        for key in self.to:
            name = table.FORMATS[key].name.replace(" schematic", " sch.").replace(" board", "").replace(" layout", "")
            self.table.heading(key, text=name, anchor="w")
            self.table.column(key, width=max(92, font.nametofont("TkHeadingFont").measure(name) + 22), stretch=False)
        for state, (color, _) in STATES.items():
            self.table.tag_configure(state, foreground=color)
        self.table.grid(row=0, column=0, sticky="nsew")
        roll = ttk.Scrollbar(upper, command=self.table.yview)
        roll.grid(row=0, column=1, sticky="ns")
        across = self.across = ttk.Scrollbar(upper, orient="horizontal", command=self.table.xview)      # with all formats ticked the columns are wider than the window
        across.grid(row=1, column=0, sticky="ew")
        self.table.configure(yscrollcommand=roll.set, xscrollcommand=across.set)
        self.table.bind("<<TreeviewSelect>>", lambda _: self.show_selected())
        self.hint = tk.Label(upper, text="Add design files or a folder, or try the examples.\nIt reads KiCad boards, DXF, Sonnet .sonx, circuitRF layouts, Genesys .wsg and Qucs-S schematics.",
                             bg="white", fg="#5f5e5a", justify="center")

        lower = ttk.Frame(root, padding=(8, 2))
        lower.grid(row=3, column=0, sticky="nsew")
        lower.columnconfigure(1, weight=1)
        lower.rowconfigure(0, weight=1)
        side = ttk.LabelFrame(lower, text="What the file does not say itself", padding=8)
        side.grid(row=0, column=0, sticky="ns", padx=(0, 8))
        self.about = ttk.Label(side, wraplength=290, justify="left")
        self.about.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        self.fields, self.entries = {}, {}
        for i, (key, name, example) in enumerate(FIELDS, 1):
            ttk.Label(side, text=name).grid(row=2 * i, column=0, sticky="w")
            self.fields[key] = tk.StringVar(root)
            self.entries[key] = ttk.Entry(side, textvariable=self.fields[key], width=22)
            self.entries[key].grid(row=2 * i, column=1, sticky="ew", padx=(8, 0), pady=1)
            Tip(self.entries[key], "For example %s" % example)
            self.fields[key].trace_add("write", lambda *_, k=key: self.typed(k))
        self.pick = ttk.Button(side, text="Pick the ports in the picture", command=self.start_picking)
        self.pick.grid(row=20, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self.wrong = ttk.Label(side, wraplength=290, justify="left", foreground=STATES["wrong"][0])
        self.wrong.grid(row=21, column=0, columnspan=2, sticky="w", pady=(6, 0))
        right = ttk.Frame(lower)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(0, weight=3)
        right.rowconfigure(1, weight=1)
        self.canvas = tk.Canvas(right, bg="white", highlightthickness=1, highlightbackground="#c9c8c2", height=260)
        self.canvas.grid(row=0, column=0, columnspan=2, sticky="nsew")
        self.canvas.bind("<Configure>", lambda _: self.draw())
        self.canvas.bind("<Button-1>", self.clicked)
        self.canvas.bind("<Double-Button-1>", lambda _: None if self.picking else self.open_file("picture"))
        self.text = tk.Text(right, height=7, font="TkDefaultFont", wrap="word", state="disabled", bg="white", relief="flat", highlightthickness=1, highlightbackground="#c9c8c2", padx=6, pady=4)
        self.text.grid(row=1, column=0, sticky="nsew", pady=(4, 0))
        roll = ttk.Scrollbar(right, command=self.text.yview)
        roll.grid(row=1, column=1, sticky="ns", pady=(4, 0))
        self.text.configure(yscrollcommand=roll.set)
        for state, (color, _) in STATES.items():
            self.text.tag_configure(state, foreground=color)

        foot = ttk.Frame(root, padding=8)
        foot.grid(row=4, column=0, sticky="ew")
        foot.columnconfigure(1, weight=1)
        ttk.Label(foot, text="Output folder").grid(row=0, column=0, sticky="w")
        self.out = tk.StringVar(root)
        self.own_out = False                                       # whether a person chose it
        e = ttk.Entry(foot, textvariable=self.out)
        e.grid(row=0, column=1, sticky="ew", padx=6)
        e.bind("<Key>", lambda _: setattr(self, "own_out", True))
        ttk.Button(foot, text="Choose…", command=self.choose_out).grid(row=0, column=2)
        for i, (what, text) in enumerate((("folder", "Open folder"), ("report", "Open report"), ("overview", "Open overview"))):
            ttk.Button(foot, text=text, command=lambda w=what: self.open_file(w)).grid(row=0, column=3 + i, padx=(6, 0))
        self.bar = ttk.Progressbar(foot, mode="determinate")
        self.bar.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        self.go = ttk.Button(foot, text="Translate", style="Go.TButton", command=self.run)
        self.go.grid(row=1, column=3, sticky="ew", padx=(6, 0), pady=(8, 0))
        self.stop = ttk.Button(foot, text="Stop …", command=self.ask_stop, state="disabled")
        self.stop.grid(row=1, column=4, sticky="ew", padx=(6, 0), pady=(8, 0))
        self.again = ttk.Button(foot, text="Write all again…", command=self.run_again)
        self.again.grid(row=1, column=5, sticky="ew", padx=(6, 0), pady=(8, 0))
        Tip(self.again, "Also replaces files that you changed by hand")
        self.status = ttk.Label(foot, text="", anchor="w")
        self.status.grid(row=2, column=0, columnspan=6, sticky="ew", pady=(6, 0))
        self.command = command_line.Line(foot, script=self.commands, say=lambda t, wrong=False: self.say(t, "wrong") if wrong else self.say(t))
        self.command.frame.grid(row=3, column=0, columnspan=6, sticky="ew", pady=(6, 0))
        for v in (self.out, *self.to.values(), *self.allow.values()):
            v.trace_add("write", self.show_command)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.show_rows()
        files = [str(Path(f).resolve()) for f in files]
        if len(files) == 1 and files[0].endswith(".toml"):
            self.load(files[0])
        elif files:
            self.add(files)

    # ---- the inputs

    def say(self, text, state=None):
        self.status.configure(text=text, foreground=STATES[state][0] if state else "#0b0b0b")

    def add(self, names):
        before = list(self.names)
        self.names += [n for n in names if n not in self.names]
        if not self.own_out and self.names:
            first = Path(self.names[0])
            inside = HERE.parents[1] in first.parents                               # the examples: not among the files of the program
            self.out.set(str((Path.home() / "rfsolve-examples") if inside else first.parent / "converted"))
        try:
            self.rows = convert.inputs(self.names, "/", Path(self.out.get()).expanduser().resolve())
        except SystemExit as e:
            self.names = before
            return self.say(str(e), "wrong")
        self.say("%d designs or files to translate." % len(self.rows))
        self.remember()
        self.show_rows()

    def add_files(self):
        from tkinter import filedialog
        kinds = "*.kicad_pcb *.dxf *.sonx *.clay *.wsg *.wsx *.sch"
        self.add(filedialog.askopenfilenames(parent=self.root, title="Design files", filetypes=[("Designs", kinds), ("Designs", kinds.upper()), ("All files", "*")]))

    def add_folder(self):
        from tkinter import filedialog
        name = filedialog.askdirectory(parent=self.root, title="A folder with design files", mustexist=True)
        if name:
            self.add([name])

    def examples(self):
        native = table.missing("kicad", True)                        # without KiCad their Sonnet files show the same circuits
        if not any(p.exists() for p in EXAMPLES):
            return self.say("The examples are in the folder circuits of https://github.com/llascari/rfdude_circuit_toolkit", "wrong")
        self.add([str(p) for p in (e / "native" / "sonnet.sonx" if native and e.is_dir() else e for e in EXAMPLES) if p.exists()])
        for key in self.to:
            self.to[key].set(not table.missing(key))
        self.show_rows()

    def remove(self):
        gone = {str(p) for p in self.selected()}
        keep = [str(p) for p, _ in self.rows if str(p) not in gone]
        self.names, self.rows = [], []                                              # a folder of which one file goes becomes its other files
        for p in gone:
            self.texts.pop(p, None)
        if keep:
            self.add(keep)
        self.show_rows()

    def job(self):
        """The job as `convert` wants it. SystemExit says what is wrong with an answer."""
        rules = []
        for path, label in self.rows:
            given = {k: v for k, v in self.texts.get(str(path), {}).items() if table.kind(path) == "dxf" or k not in convert.DXF_ONLY}
            given = dict(self.extra.get(str(path), {}), **as_answers(given, label))
            same = next((x for x in rules if {k: v for k, v in x.items() if k != "files"} == given), None)
            if same:
                same["files"].append(str(path))
            elif given:
                rules.append(dict(given, files=[str(path)]))
        return dict(inputs=list(self.names), to=[k for k, v in self.to.items() if v.get()], out=str(self.folder()), allow=[k for k, v in self.allow.items() if v.get()],
                    minutes=self.minutes, answer=rules)

    def commands(self):
        """For a Python script. Answers that differ between the designs stay in the job file, which is written as Translate does it."""
        job, out = self.job(), self.folder()
        file = self.job_file(out)
        words = [str(w) for w in command_line.of_convert(job, [str(p) for p, _ in self.rows], file)]
        if words[1:] == [str(file)]:
            out.mkdir(parents=True, exist_ok=True)
            convert.save(file, job, "/", replace=True, first=MARK)
        return [words]

    def show_command(self, *_):
        try:
            job = self.job()
            self.command.show(command_line.of_convert(job, [str(p) for p, _ in self.rows], self.job_file(self.folder())))
        except (SystemExit, OSError):                                               # an answer that is not right yet
            self.command.show([])

    def folder(self):
        """The output folder as a full path: what somebody types may begin with ~, or count from where the window was started."""
        if not self.out.get().strip():
            raise SystemExit("Choose an output folder.")
        return Path(self.out.get().strip()).expanduser().resolve()

    def load(self, name):
        """Take over a job file."""
        try:
            base, job = Path(name).resolve().parent, dict(dict(to=[], out="converted", allow=[], minutes=5, answer=[]), **convert.load(name))
            out = Path(base, job["out"]).resolve()
            found = convert.settled(job, base, out)
        except (SystemExit, OSError) as e:
            return self.say(str(e), "wrong")
        listed = lambda x: [t.strip() for t in x.split(",")] if isinstance(x, str) else x
        self.names = [os.path.abspath(Path(base, n)) for n in job["inputs"]]
        self.rows, self.minutes, self.own_out = [(p, l) for p, l, _, _ in found], job["minutes"], True
        self.texts = {str(p): {k: as_text(k, v) for k, v in given.items() if k in self.fields} for p, _, given, _ in found}
        self.extra = {str(p): {k: v for k, v in given.items() if k not in self.fields} for p, _, given, _ in found}
        self.out.set(str(out))
        for k, v in self.to.items():
            v.set(k in listed(job["to"]) and not table.missing(k))
        for k, v in self.allow.items():
            v.set(k in listed(job["allow"]))
        self.say("%s: %d designs or files." % (Path(name).name, len(self.rows)))
        self.remember()
        self.show_rows()

    def open_job(self):
        from tkinter import filedialog
        name = filedialog.askopenfilename(parent=self.root, title="Job file", filetypes=[("Job files", "*.toml")])
        if name:
            self.load(name)

    def save_job(self):
        from tkinter import filedialog
        if not self.rows:
            return self.say("Add a design first.", "wrong")
        name = filedialog.asksaveasfilename(parent=self.root, title="Save the job", defaultextension=".toml", filetypes=[("Job files", "*.toml")])   # it asks before replacing
        if name:
            try:
                convert.save(name, self.job(), "/", replace=True)
                self.say("%s saved. Without the window: rfsolve convert %s" % (name, name))
            except (SystemExit, OSError) as e:
                self.say(str(e), "wrong")

    def choose_out(self):
        from tkinter import filedialog
        name = filedialog.askdirectory(parent=self.root, title="Output folder")
        if name:
            self.own_out = True
            self.out.set(name)
            self.remember()
            self.show_rows()

    # ---- the table

    def remember(self):
        """The results that are in the output folder already."""
        out = Path(self.out.get().strip() or ".").expanduser()
        self.records = {}
        for path, label in self.rows:
            r = convert.remembered(out, label)
            if r.get("input") == str(path):
                self.records[str(path)] = r

    def show_rows(self):
        chosen, seen = self.table.selection(), self.table.yview()[0]
        self.table.delete(*self.table.get_children())
        shown = ("kind", *[k for k in self.to if self.to[k].get()])
        self.table.configure(displaycolumns=shown)                              # the first column takes what is left
        self.table.column("#0", width=max(220, self.table.winfo_width() - 4 - sum(self.table.column(k, "width") for k in shown)))
        for path, label in self.rows:
            record = self.records.get(str(path), {})
            designs = record.get("designs", [])
            kind = table.FORMATS[table.kind(path)].name if path.exists() else "gone"
            one = designs[0] if len(designs) == 1 else None
            worst = min((d["state"] for d in designs), key=convert.WORST.index, default="")
            self.table.insert("", "end", str(path), text=label, open=True, values=(kind, *self.states(one)), tags=(worst,))
            for i, d in enumerate(designs if not one else []):
                self.table.insert(str(path), "end", "%s\n%d" % (path, i), text=d["name"] + (" (schematic)" if d.get("what") == "schematic" else ""), values=("", *self.states(d)), tags=(d["state"],))
        chosen = [c for c in chosen if self.table.exists(c)] or ([str(self.rows[0][0])] if self.rows else [])
        self.table.selection_set(chosen)
        self.table.yview_moveto(seen)
        if self.rows:
            self.hint.place_forget()
        else:
            self.hint.place(relx=0.5, rely=0.55, anchor="center")
        self.again.configure(state="normal" if self.records and not self.process else "disabled")
        self.show_selected()
        self.show_command()

    def states(self, d):
        if not d:
            return [""] * len(self.to)
        return [SHORT[d["targets"][k]["state"]] if k in d["targets"] else SHORT[d["state"]] if not d["targets"] and self.to[k].get() else "" for k in self.to]

    def selected(self):
        """The files of the selected lines."""
        return list(dict.fromkeys(Path(i.split("\n")[0]) for i in self.table.selection()))

    def shown(self):
        """The design whose picture is shown, or None."""
        for i in self.table.selection()[:1]:
            path, _, number = i.partition("\n")
            designs = self.records.get(path, {}).get("designs", [])
            if designs:
                return designs[int(number)] if number else min(designs, key=lambda d: convert.WORST.index(d["state"]))
        return None

    # ---- answers

    def show_selected(self):
        paths = self.selected()
        dxf = [p for p in paths if table.kind(p) == "dxf"]
        self.filling = True
        for key, var in self.fields.items():
            use = dxf if key in convert.DXF_ONLY else paths
            values = {self.texts.get(str(p), {}).get(key, "") for p in use}
            var.set(values.pop() if len(values) == 1 else "")
            self.entries[key].configure(state="normal" if use else "disabled")
        self.filling = False
        d = self.shown()
        ask = d and (d["needs"] or [n for t in d["targets"].values() for n in t["needs"]])
        self.about.configure(text="Select a design in the table." if not paths else ("%d designs are selected. An answer goes to all of them." % len(paths)) if len(paths) > 1 else
                             "Still needed: %s." % ", ".join(dict((k, n) for k, n, _ in FIELDS)[k].split(",")[0].split(" in ")[0].lower() for k in dict.fromkeys(ask)) if ask else
                             "A DXF holds no stackup. A length needs its unit." if dxf else "This file says the rest itself. A band is needed only if it has none.")
        self.picking = bool(d and "port" in d["needs"] and len(paths) == 1)
        self.pick.configure(state="normal" if len(dxf) == len(paths) == 1 and d and d.get("scale") else "disabled")
        self.check()
        self.show_text(d)
        self.draw()

    def typed(self, key):
        if self.filling:
            return
        for p in self.selected():
            if key not in convert.DXF_ONLY or table.kind(p) == "dxf":
                self.texts.setdefault(str(p), {})[key] = self.fields[key].get()
        self.check()
        self.show_command()
        if key == "port":
            self.draw()

    def check(self):
        try:
            for p in self.selected():
                as_answers(self.texts.get(str(p), {}), p.name)
            self.wrong.configure(text="")
        except SystemExit as e:
            self.wrong.configure(text=str(e))

    def start_picking(self):
        self.picking = True
        self.fields["port"].set("")
        self.say("Click the end of each line in the drawing of the source, P1 first.")
        self.draw()

    def clicked(self, event):
        d = self.shown()
        if not (self.picking and d and d.get("scale") and self.image):
            return
        x0, y0, x1, y1 = d["scale"]["pixels"]
        u0, v0, u1, v1 = d["scale"]["mm"]
        x, y = ((event.x - self.corner[0]) / self.zoom - x0) / (x1 - x0), ((event.y - self.corner[1]) / self.zoom - y0) / (y1 - y0)
        if 0 <= x <= 1 and 0 <= y <= 1:
            digits = max(2, 2 - int(math.floor(math.log10(u1 - u0))) + 1)
            here = "%.*f,%.*f" % (digits, u0 + x * (u1 - u0), digits, v0 + y * (v1 - v0))
            self.fields["port"].set("  ".join(t for t in (self.fields["port"].get().strip(), here) if t))

    # ---- the picture and the words

    def draw(self):
        c, d = self.canvas, self.shown()
        c.delete("all")
        self.image = None
        w, h = c.winfo_width(), c.winfo_height()
        file = Path(self.out.get()) / d["picture"] if d and d.get("picture") else None
        if not file or not file.exists() or w < 20:
            c.create_text(w / 2, h / 2, text="The picture comes with the translation." if self.rows else "", fill="#5f5e5a")
            return
        from PIL import Image, ImageTk
        try:
            with Image.open(file) as p:
                p.load()
                self.zoom = min((w - 8) / p.width, (h - 8) / p.height)
                small = p.convert("RGB").resize((max(1, int(p.width * self.zoom)), max(1, int(p.height * self.zoom))), Image.LANCZOS)
        except OSError:                                                             # it is being written now
            return
        self.image = ImageTk.PhotoImage(small, master=self.root)
        self.corner = ((w - small.width) // 2, (h - small.height) // 2)
        c.create_image(*self.corner, image=self.image, anchor="nw")
        if not self.picking:
            c.create_text(w - 8, h - 6, anchor="se", fill="#8a8984", text="Double-click: full size")
        else:
            c.create_text(8, h - 6, anchor="sw", fill=STATES["question"][0], text="Click the end of each line, P1 first. Then press Translate again.")
            for i, (x, y) in enumerate(self.picked(), 1):
                c.create_oval(x - 5, y - 5, x + 5, y + 5, outline=STATES["question"][0], width=2)
                c.create_text(x, y - 13, text="P%d" % i, fill=STATES["question"][0])

    def picked(self):
        """Where the typed or picked ports are on the canvas."""
        s = self.shown()["scale"]
        (x0, y0, x1, y1), (u0, v0, u1, v1) = s["pixels"], s["mm"]
        try:
            at = [tuple(map(float, p.split(","))) for p in as_answers({"port": self.fields["port"].get()}, "").get("port", [])]
        except SystemExit:
            return []
        return [(self.corner[0] + self.zoom * (x0 + (x - u0) / (u1 - u0) * (x1 - x0)), self.corner[1] + self.zoom * (y0 + (y - v0) / (v1 - v0) * (y1 - y0))) for x, y in at]

    def show_text(self, d):
        t = self.text
        t.configure(state="normal")
        t.delete("1.0", "end")
        if d:
            t.insert("end", d["name"] + (": %s. %s" % (STATES[d["state"]][1], d["text"]) if d["text"] else "") + "\n", d["state"])
            for m in d["messages"]:
                t.insert("end", "  %s\n" % Message(**m))
            for key, x in d["targets"].items():
                t.insert("end", "%s: %s%s\n" % (table.FORMATS[key].name, STATES[x["state"]][1], ". " + x["text"] if x["text"] else ""), x["state"])
                for m in sorted(x["messages"], key=lambda m: m["level"] == EXACT, reverse=True):
                    t.insert("end", "    %s\n" % Message(**m))
        t.configure(state="disabled")

    def open_file(self, what):
        out, d = Path(self.out.get() or "."), self.shown()
        pages = sorted(out.glob("overview*.png"))
        file = dict(folder=out / d["folder"] if d else out, report=out / "report.md", overview=pages[0] if pages else out / "overview.png", picture=out / (d or {}).get("picture", "") if d else None)[what]
        if not file or not file.exists():
            return self.say("There is nothing to open yet. Press Translate first.", "wrong")
        convert.show(file)

    # ---- the run

    def job_file(self, out):
        """job.toml in the output folder, but never in place of a file that a person wrote."""
        for name in ["job.toml"] + ["job_%d.toml" % i for i in range(2, 100)]:
            f = out / name
            if not f.exists() or f.read_text(encoding="utf-8", errors="replace").startswith(MARK):
                return f
        raise SystemExit("There are too many job files in %s." % out)

    def run(self, force=False):
        if self.process:
            return
        try:
            if not self.rows:
                raise SystemExit("Add a design first.")
            job, out = self.job(), self.folder()
            if not job["to"]:
                raise SystemExit("Choose at least one format to translate to.")
            out.mkdir(parents=True, exist_ok=True)
            file = self.job_file(out)
            convert.save(file, job, "/", replace=True, first=MARK)
        except (SystemExit, OSError) as e:
            return self.say(str(e), "wrong")
        self.out.set(str(out))
        env = dict(os.environ, PYTHONUNBUFFERED="1")
        self.process = subprocess.Popen([sys.executable, str(HERE / "main.py"), "convert", str(file)] + ["--force"] * force, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, text=True, env=env, start_new_session=True)
        threading.Thread(target=self.listen, args=(self.process,), daemon=True).start()
        self.done, self.count, self.last = 0, len(self.rows), ""
        self.bar.configure(maximum=self.count, value=0)
        self.go.configure(state="disabled")
        self.again.configure(state="disabled")
        self.stop.configure(state="normal")
        self.say("Working …")
        self.root.after(100, self.poll)

    def run_again(self):
        from tkinter import messagebox
        if messagebox.askyesno("Write all again", "Write all files in the output folder again?\nFiles that you changed by hand are replaced too.", parent=self.root):
            self.run(force=True)

    def listen(self, process):
        for line in process.stdout:
            self.said.put(line.rstrip())
        self.said.put(process.wait())

    def poll(self):
        news = False
        while True:
            try:
                x = self.said.get_nowait()
            except queue.Empty:
                break
            if isinstance(x, int):
                return self.finished(x)
            m = re.match(r"\s*(\d+)/(\d+)\s", x)
            if m:
                self.done, news = int(m[1]), True
            elif x.strip():
                self.last = x.strip()
        if news:
            self.bar.configure(value=self.done)
            self.say("Working … %d of %d" % (self.done, self.count))
            self.remember()
            self.show_rows()
        self.root.after(100, self.poll)

    def finished(self, code):
        self.process = None
        if code < 0:                                                                # ended before it had begun
            self.last = "Stopped. The same command again goes on from here."
        self.bar.configure(value=self.count if code in (0, 1) and not self.last.startswith("Stopped") else self.done)
        self.go.configure(state="normal")
        self.stop.configure(state="disabled")
        self.remember()
        self.show_rows()
        self.say("Done. Everything was translated." if code == 0 else self.last or "The command ended with status %d." % code, None if code == 0 else "question" if "answer" in self.last else "refused")

    def end(self):
        if self.process:
            system.end(self.process) if system.WINDOWS else self.process.terminate()                                                # it stops its own programs, and what is done stays
            self.say("Stopping …")

    def sure(self):
        return guard.ask(self.root, "What is translated stays, and the same command goes on from there.") == guard.NOW

    def ask_stop(self):
        if self.process and self.sure():
            self.end()

    def close(self):
        """Closing the window would end the run, so it asks too."""
        if self.process and not self.sure():
            return
        self.end()
        self.root.destroy()


def main(files=()):
    try:
        import tkinter as tk
    except ImportError:
        raise SystemExit("The window needs Tk. On Debian and Ubuntu: sudo apt install python3-tk. `rfsolve convert` works without it.")
    try:
        root = tk.Tk(className="rfsolve")
    except tk.TclError as e:
        raise SystemExit("No window can be opened here (%s). `rfsolve convert` does the same without one." % e)
    import update
    update.in_window(Window(root, files))
    root.geometry("%dx%d" % (min(1400, root.winfo_screenwidth() - 60), min(900, root.winfo_screenheight() - 100)))
    root.mainloop()
