"""The form of `rf-look --window`, `rf-solve --window` and the others that have no window of their own. Its fields are the questions of the recipe. It shows the command, starts it and shows what it says.

Translating, tolerances and sizes have better windows already: window.py and study_window.py.
"""
import argparse
import os
import queue
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import guard
import command_line
import recipes
import system
from window import Tip

HERE = Path(__file__).resolve().parent
RED, GREY = "#b3261e", "#5f5e5a"
LEFT_OUT = ("--help", "--window")
REPORTS = ("report.pdf", "report.md", "check.png")
CURVES = ("compare.png", "curves.png", "overview.png")
TOLD = re.compile(r"Signal layer|  dielectric|Stackup from|  P\d|  \d+ vias|  closed metal box|WARNING|  (same|note|NOT EXACT): |NOTE")          # what stands under the preview
WAIT = 400                      # ms after the last key before the preview is drawn


def lasts(seconds):
    return "%d s" % seconds if seconds < 90 else "%d min" % round(seconds / 60)


class Option:
    """A field for one option of a command, and the words that it stands for."""
    def __init__(self, action, tk):
        self.action, self.name = action, max(action.option_strings, key=lambda n: (not n.startswith("--no-"), len(n)))
        self.both = isinstance(action, argparse.BooleanOptionalAction)
        self.tick = action.nargs == 0 and not self.both
        self.many = isinstance(action, argparse._AppendAction)
        self.choices = ["", "yes", "no"] if self.both else ["", *action.choices] if action.choices else None
        self.var = tk.BooleanVar(value=False) if self.tick else tk.StringVar()
        usual = action.default if not self.tick and action.default not in (None, [], argparse.SUPPRESS) else ""
        self.help = (action.help or "") % dict(vars(action), prog="rfsolve") + (" (usual: %s)" % usual if usual != "" and "default" not in (action.help or "") else "")

    def words(self):
        v = self.var.get()
        if self.tick:
            return [self.name] if v else []
        v = v.strip()
        if not v:
            return []
        if self.both:
            return [self.name if v == "yes" else "--no-" + self.name[2:]]
        return [w for x in (shlex.split(v) if self.many else [v]) for w in (["%s=%s" % (self.name, x)] if x.startswith("-") else [self.name, x])]

    def take(self, value):
        """A value from the command line."""
        self.var.set(True if self.tick else " ".join(filter(None, (self.var.get(), shlex.quote(value)))) if self.many else value)


def options(name):
    """The options of the command that a recipe starts, without those that the recipe asks for or sets itself."""
    import main
    r = recipes.RECIPES[name]
    first = r.steps({a.key: "x" for a in r.asks})[0]
    known = {a.option for a in r.asks} | {w for w in first if w.startswith("--")} | set(LEFT_OUT)
    return [a for a in main.parser()[1][first[0]]._actions if a.option_strings and a.help != argparse.SUPPRESS and not known & set(a.option_strings)]


def made(line):
    """A file or folder that a line of a command names, or None. Paths may have spaces, so the rest of the line is tried first."""
    for m in re.finditer(r"(?:^|(?<=: )|(?<= in )|(?<=\s))\S", line):
        rest = line[m.start():].strip()
        for t in dict.fromkeys((rest, re.split(r" in \d+ s|: ", rest)[0], rest.split()[0])):
            t = t.strip().rstrip(":,.;")
            if (os.sep in t or "/" in t or Path(t).suffix in (".png", ".pdf", ".kicad_pcb")) and len(t) > 1 and Path(t).exists():
                return Path(t).resolve()
    return None


class Previewed:
    """A window that shows the chosen design. It has root, recipe, buttons, and text: {"file": StringVar} and the answers for a drawing."""
    canvas = image = drawer = later = folder_ = design = None
    instead = ""

    def preview(self, f):
        import tkinter as tk
        from tkinter import ttk
        self.news, self.pages = queue.Queue(), {}
        f.pack(side="right", fill="both", expand=True)
        bar = ttk.Frame(f)
        bar.pack(fill="x")
        self.shown = tk.StringVar(value="design")
        for key, label in (("design", "The design"), ("result", "The result")):
            self.buttons["page " + key] = ttk.Radiobutton(bar, text=label, value=key, variable=self.shown, command=self.paint)
            self.buttons["page " + key].pack(side="left", padx=(0, 10))
        self.canvas = tk.Canvas(f, width=520, height=390, background="#fcfcfb", highlightthickness=1, highlightbackground="#d0cfca")
        self.canvas.pack(fill="both", expand=True, pady=6)
        self.canvas.bind("<Configure>", lambda e: self.paint())
        self.canvas.bind("<Double-Button-1>", lambda e: self.pages.get(self.shown.get()) and system.show(self.pages[self.shown.get()]))
        self.facts = tk.Text(f, height=11, width=62, wrap="word", state="disabled", font="TkSmallCaptionFont", relief="flat", background="#fcfcfb")
        self.facts.pack(fill="x")
        self.folder_ = tempfile.TemporaryDirectory(prefix="rfsolve-preview-")

    def draw_soon(self):
        """A new picture when the design or an answer about it has changed, and nobody is typing any more."""
        if not self.canvas:
            return
        g = {k: self.text[k].get().strip() for k in ("file", *(a.key for a in recipes.FLAT)) if k in self.text}
        if g == self.design:
            return
        self.design = g
        if self.later:
            self.root.after_cancel(self.later)
        self.later = self.root.after(WAIT, self.draw_design)

    def draw_design(self):
        """`rfsolve check` in a temporary folder: exactly what the solvers will get. Nothing beside the design is written."""
        self.later = None
        if self.drawer:
            system.end(self.drawer)
            self.drawer = None
        self.pages.pop("design", None)
        g = dict(self.design, file=os.path.expanduser(self.design["file"]))
        self.shown.set("design")
        if not g["file"] or recipes.wrong(self.recipe, next(a for a in self.recipe.asks if a.key == "file"), g["file"], g):
            return self.tell([], "Choose a design to see it here.")
        g.update((a.key, "") for a in recipes.FLAT if g.get(a.key) and recipes.wrong(self.recipe, a, g[a.key], g))
        out = Path(tempfile.mkdtemp(dir=self.folder_.name))
        self.tell([], "Drawing …")
        self.drawer = p = subprocess.Popen([sys.executable, str(HERE / "main.py"), "check", g["file"], "--out", str(out), *recipes.drawing(g)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                           text=True, encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONUTF8="1", RFSOLVE_NO_UPDATE_CHECK="1"), start_new_session=True)
        threading.Thread(target=lambda: self.news.put((p, out, p.communicate()[0].splitlines())), daemon=True).start()
        self.root.after(100, self.design_drawn)

    def design_drawn(self):
        while not self.news.empty():
            p, out, lines = self.news.get()
            if p is self.drawer:                                                    # not one that was replaced
                self.drawer = None
                picture = out / "check.png"
                if p.returncode or not picture.exists():                            # a drawing without a stackup still has its copper
                    picture = next(iter(sorted(out.rglob("picture.png"))), None)
                    return self.tell([x for x in lines if x.strip()][-1:], "No picture: see below.", picture)
                return self.tell([x for x in lines if TOLD.match(x)], "", picture)
        if self.drawer:
            self.root.after(100, self.design_drawn)

    def tell(self, lines, instead, picture=None):
        self.instead = instead
        if picture:
            self.pages["design"] = picture
        self.facts.configure(state="normal")
        self.facts.delete("1.0", "end")
        self.facts.insert("end", "\n".join(lines))
        self.facts.configure(state="disabled")
        self.paint()

    def paint(self):
        c, page = self.canvas, self.pages.get(self.shown.get())
        self.buttons["page result"].configure(state="normal" if "result" in self.pages else "disabled")
        c.delete("all")
        self.image = None
        w, h = c.winfo_width(), c.winfo_height()
        if w < 20:
            return
        if not page:
            c.create_text(w / 2, h / 2, text=self.instead, fill=GREY, width=w - 20)
            return
        from PIL import Image, ImageTk
        try:
            with Image.open(page) as p:
                zoom = min((w - 8) / p.width, (h - 8) / p.height)
                small = p.convert("RGB").resize((max(1, int(p.width * zoom)), max(1, int(p.height * zoom))), Image.LANCZOS)
        except OSError:
            return
        self.image = ImageTk.PhotoImage(small, master=self.root)
        c.create_image(w // 2, h // 2, image=self.image)

    def close_preview(self):
        if self.drawer:
            system.end(self.drawer)
        if self.folder_:
            shutil.rmtree(self.folder_.name, ignore_errors=True)


class Window(Previewed):
    def __init__(self, root, name, given=(), extra=()):
        import tkinter as tk
        from tkinter import ttk
        self.root, self.name, self.recipe = root, name, recipes.RECIPES[name]
        self.process, self.todo, self.said, self.last, self.worst, self.result, self.stopped = None, [], queue.Queue(), "", 0, None, False
        self.buttons = {}
        root.title("rf-%s" % name)
        root.protocol("WM_DELETE_WINDOW", self.close)
        f = ttk.Frame(root, padding=12)
        f.pack(side="left", fill="both", expand=True)
        if any(a.key == "file" for a in self.recipe.asks):
            self.preview(ttk.Frame(root, padding=(0, 12, 12, 12)))
        f.columnconfigure(1, weight=1)
        ttk.Label(f, text=self.recipe.about, font=("TkDefaultFont", 11, "bold")).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 10))
        self.text, self.entries, self.rows, self.ticks, self.absent, row = {}, {}, {}, {}, {}, 1
        given = dict(given)
        for a in self.recipe.asks:
            self.text[a.key] = v = tk.StringVar(value=given.get(a.key) or a.usual)
            label = ttk.Label(f, text=a.text.split(",")[0].split(":")[0] if a.choices else a.text, wraplength=260, justify="left")
            label.grid(row=row, column=0, sticky="w", padx=(0, 10), pady=3)
            if a.choices:
                e = self.tick_boxes(f, a, v)
                e.grid(row=row, column=1, columnspan=2, sticky="ew", pady=3)
            else:
                self.entries[a.key] = e = ttk.Entry(f, textvariable=v)
                e.grid(row=row, column=1, sticky="ew", pady=3)
            self.rows[a.key] = (label, e)
            if a.example and not a.choices:
                Tip(e, "For example " + a.example)
            if a.key == "file":
                b = ttk.Frame(f)
                b.grid(row=row, column=2, padx=(8, 0))
                for key, label, do in (("browse", "File …", self.browse), ("folder", "Circuit folder …", self.browse_folder)):
                    self.buttons[key] = ttk.Button(b, text=label, command=do)
                    self.buttons[key].pack(side="left", padx=(0, 4))
            row += 1
        self.extra = tk.StringVar()
        line = self.line = command_line.Line(f, script=self.commands if name not in ("script", "new") else None, say=self.say)
        line.frame.grid(row=row + 1, column=0, columnspan=3, sticky="ew", pady=(10, 3))
        self.command = line.text
        bar = ttk.Frame(f)
        bar.grid(row=row + 2, column=0, columnspan=3, sticky="w", pady=8)
        for key, label, do in (("go", "Start", self.run), ("sonnet", "Solve in Sonnet", lambda: self.run(True)), ("stop", "Stop …", self.stop), ("report", "Open the result", self.open_report), ("out", "Open its folder", self.open_folder)):
            self.buttons[key] = ttk.Button(bar, text=label, command=do)
            self.buttons[key].pack(side="left", padx=(0, 8))
        self.status = ttk.Label(f, foreground=GREY, wraplength=560, justify="left")
        self.status.grid(row=row + 3, column=0, columnspan=3, sticky="w")
        self.bar = ttk.Progressbar(bar, length=150, mode="indeterminate")
        self.bar.pack(side="left", padx=8)
        self.book = ttk.Notebook(f)
        self.book.grid(row=row + 4, column=0, columnspan=3, sticky="nsew", pady=(8, 0))
        self.log = tk.Text(self.book, height=16, width=60, wrap="word", state="disabled", font="TkFixedFont")
        self.book.add(self.log, text="What it says")
        self.more = ttk.Frame(self.book)
        self.book.add(self.more, text="More options")
        self.solver = tk.Text(self.book, height=16, width=60, wrap="none", state="disabled", font="TkFixedFont")
        self.book.add(self.solver, text="Solver log")
        self.solver_log, self.began, self.done, self.of = None, 0, 0, 0
        self.options = {}
        self.option_fields(self.more)
        self.take(extra)
        if "solvers" in self.text:                                                  # words for several: their boxes are ticked
            words = {"quick": recipes.quick, "all": lambda: [k for k in recipes.SOLVERS if k not in main.ON_REQUEST and not recipes.lacking(k)]}
            if (v := self.text["solvers"].get()) in words:
                import main
                self.text["solvers"].set(",".join(words[v]()))
        f.rowconfigure(row + 4, weight=1)
        for v in (*self.text.values(), self.extra, *(o.var for o in self.options.values())):
            v.trace_add("write", self.edited)
        self.lock(False)
        self.edited()

    def say(self, text, wrong=False):
        self.status.configure(text=text, foreground=RED if wrong else GREY)

    def tick_boxes(self, f, a, v):
        """A box for each format, solver or step of a script, in rows by kind. The answer stays what somebody types at the command line, "kicad,sonnet"."""
        import tkinter as tk
        from tkinter import ttk
        box, ticks, groups = ttk.Frame(f), {}, {}
        self.ticks.update({a.key: ticks})
        about = {k: self.about(a, k) for k in a.choices}                            # (row, name, what it is, why it is not here)
        for k, (what, *_) in about.items():
            groups.setdefault(what, []).append(k)
        for row, (what, keys) in enumerate(groups.items()):
            if len(groups) > 1:
                ttk.Label(box, text=what).grid(row=row, column=0, sticky="nw", padx=(0, 8), pady=2)
            g = ttk.Frame(box)
            g.grid(row=row, column=1, sticky="w", pady=2)
            for i, k in enumerate(keys):
                _, name, note, why = about[k]
                ticks[k] = on = tk.BooleanVar(self.root)
                c = ttk.Checkbutton(g, text=name + (" (not here)" if why else ""), variable=on, command=lambda: v.set(",".join(k for k, on in ticks.items() if on.get())))
                c.grid(row=i // 3, column=i % 3, sticky="w", padx=(0, 10))
                Tip(c, (why + ". " if why else "") + note)
                if why and a.key != "solvers":
                    c.configure(state="disabled")
                    continue
                self.entries["%s:%s" % (a.key, k)] = c                              # switched off while it works
                if why:
                    self.absent[k] = c

        def follow(*_):                                                             # what was given at the command line
            for k, on in ticks.items():
                if on.get() != (k in v.get().split(",")):
                    on.set(not on.get())
        v.trace_add("write", follow)
        follow()
        return box

    @staticmethod
    def about(a, k):
        from formats import table
        if a.key == "solvers":
            return *recipes.SOLVERS[k], recipes.lacking(k)
        if a.key == "steps":
            return "", k.capitalize(), recipes.STEPS[k].capitalize(), ""
        return {"layout": "Layouts", "schematic": "Schematics"}[table.FORMATS[k].takes], table.FORMATS[k].name, table.FORMATS[k].note, table.missing(k)

    def absent_solvers(self):
        """Grey, unless the fleet can have it. Sonnet stays where its licence is. One that is ticked can always be taken away."""
        o = self.options.get("fleet")
        for k, c in self.absent.items():
            c.configure(state="normal" if self.ticks["solvers"][k].get() or k != "sonnet" and o and o.var.get() else "disabled")

    def option_fields(self, f):
        """Every other option of the command, in a list that scrolls."""
        import tkinter as tk
        from tkinter import ttk
        c = tk.Canvas(f, highlightthickness=0, height=260, width=560)
        bar = ttk.Scrollbar(f, command=c.yview)
        bar.pack(side="right", fill="y")
        c.pack(side="left", fill="both", expand=True)
        c.configure(yscrollcommand=bar.set)
        inner = ttk.Frame(c, padding=6)
        it = c.create_window(0, 0, window=inner, anchor="nw")
        inner.bind("<Configure>", lambda e: c.configure(scrollregion=c.bbox("all")))
        c.bind("<Configure>", lambda e: c.itemconfigure(it, width=e.width))
        inner.columnconfigure(2, weight=1)
        told = []
        for row, action in enumerate(options(self.name)):
            o = self.options[action.dest] = Option(action, tk)
            ttk.Label(inner, text=o.name).grid(row=row, column=0, sticky="nw", padx=(0, 8), pady=3)
            e = ttk.Checkbutton(inner, variable=o.var) if o.tick else ttk.Combobox(inner, textvariable=o.var, values=o.choices, state="readonly", width=14) if o.choices else ttk.Entry(inner, textvariable=o.var, width=16)
            e.grid(row=row, column=1, sticky="nw", pady=3)
            e.bind("<FocusIn>", lambda _, e=e: self.scroll_to(c, e))
            self.entries["--" + action.dest] = e
            t = ttk.Label(inner, text=o.help, foreground=GREY, justify="left", wraplength=280)
            t.grid(row=row, column=2, sticky="nw", padx=(8, 0), pady=3)
            told.append(t)
        row = len(self.options)
        ttk.Label(inner, text="as typed").grid(row=row, column=0, sticky="nw", pady=3)
        self.entries["extra"] = ttk.Entry(inner, textvariable=self.extra, width=16)
        self.entries["extra"].grid(row=row, column=1, columnspan=2, sticky="ew", pady=3)
        inner.bind("<Configure>", lambda e: [t.configure(wraplength=max(150, e.width - 330)) for t in told], add="+")

        def wheel(e):
            c.yview_scroll(-1 if e.num == 4 or e.delta > 0 else 1, "units")
            return "break"                                                          # a turn of the wheel never changes a choice
        for w in (c, inner, *inner.winfo_children()):
            for k in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                w.bind(k, wheel)

    @staticmethod
    def scroll_to(c, w):
        """With the Tab key too, the field is in sight."""
        whole = max(1, c.bbox("all")[3])
        top, low = (x * whole for x in c.yview())
        if not top <= w.winfo_y() <= low - w.winfo_height():
            c.yview_moveto(max(0, w.winfo_y() - 20) / whole)

    def take(self, words):
        """Options from the command line go to their fields, and what has none stays as it was typed."""
        words, rest = list(words), []
        fields = {n: o for o in self.options.values() for n in o.action.option_strings}
        asks = {a.option: a for a in self.recipe.asks if a.option}
        while words:
            w = words.pop(0)
            n, tied, v = w.partition("=")
            o, a = fields.get(n), asks.get(n)
            if o and (o.tick or o.both):
                o.take("no" if n.startswith("--no-") and o.both else "yes")
            elif (o or a) and (tied or words):
                v = v if tied else words.pop(0)
                if o:
                    o.take(v)
                else:
                    self.text[a.key].set(a.join.join(filter(None, (self.text[a.key].get() if a.many else "", v))))
            else:
                rest.append(w)
        self.extra.set(shlex.join(rest))

    def browse(self):
        from tkinter import filedialog
        ends = self.recipe.takes
        f = filedialog.askopenfilename(parent=self.root, filetypes=([("Designs", " ".join("*" + e for e in ends))] if ends else []) + [("All files", "*")])
        if f:
            self.text["file"].set(f)

    def browse_folder(self):
        from tkinter import filedialog
        f = filedialog.askdirectory(parent=self.root)
        if f:
            self.text["file"].set(f)

    def answers(self):
        """(what is typed, more options). SystemExit says what is missing or wrong."""
        g = {k: v.get().strip() for k, v in self.text.items() if v.get().strip()}
        if "file" in g:
            g["file"] = os.path.expanduser(g["file"])
        try:
            extra = [w for o in self.options.values() for w in o.words()] + shlex.split(self.extra.get(), posix=not system.WINDOWS)
        except ValueError as e:
            raise SystemExit("More options: %s" % e)
        for a in self.recipe.asks:                                                  # typed as an option: that one counts
            if recipes.given_as_option(a, extra):
                g.pop(a.key, None)
        recipes.check(self.recipe, g)
        gone = recipes.missing(self.recipe, g, extra) + [a for a in self.recipe.asks if a.key == "solvers" and self.name == "solve" and not g.get(a.key) and not recipes.given_as_option(a, extra)]
        if gone:
            if gone[0].choices:
                raise SystemExit("Missing: tick at least one " + {"solvers": "solver", "steps": "step"}.get(gone[0].key, "format"))
            raise SystemExit("Missing: %s%s" % (gone[0].text, ", for example " + gone[0].example if gone[0].example else ""))
        return g, extra

    def commands(self):
        g, extra = self.answers()
        return recipes.commands(self.name, g, extra)

    def edited(self, *_):
        """Say what is missing. The command is complete only when Start is pressed, because the quick solvers are looked for then."""
        if self.process:
            return
        n = sum(bool(o.words()) for o in self.options.values()) + bool(self.extra.get().strip())
        self.book.tab(self.more, text="More options" + " (%d used)" % n * bool(n))
        known = {k: v.get().strip() for k, v in self.text.items()}
        for a in self.recipe.asks if self.name == "script" else recipes.FLAT:        # only for a drawing that does not say it, or a step that is ticked
            for w in self.rows.get(a.key, ()):
                w.grid() if a.needed(known) else w.grid_remove()
        if self.for_sonnet():
            self.buttons["sonnet"].pack(side="left", padx=(0, 8), after=self.buttons["go"])
        else:
            self.buttons["sonnet"].pack_forget()
        self.absent_solvers()
        self.draw_soon()
        try:
            g, extra = self.answers()
            self.command.set("  &&  ".join(recipes.shown(c) for c in recipes.commands(self.name, g, extra)))
            self.say("Ready. Files without a path go to %s" % Path.cwd())
        except SystemExit as e:
            self.command.set("")
            self.say(str(e))

    def lock(self, busy):
        for w in (*self.entries.values(), self.buttons["go"], self.buttons["sonnet"], *(self.buttons[k] for k in ("browse", "folder") if k in self.buttons)):
            w.configure(state="disabled" if busy else "readonly" if str(w.winfo_class()) == "TCombobox" else "normal")
        if not busy:
            self.absent_solvers()
        self.buttons["stop"].configure(state="normal" if busy else "disabled")
        for k in ("report", "out"):
            self.buttons[k].configure(state="normal" if self.result and not busy else "disabled")

    def for_sonnet(self):
        """Can the Sonnet of this computer solve what is asked here?"""
        import sonnet_run
        o = self.options.get("solver")
        return "solve" in self.options and (self.text["file"].get().strip().lower().endswith(".sonx") and (not o or o.var.get().strip() in ("", "sonnet")) or o and o.var.get().strip() == "sonnet") and bool(sonnet_run.program())

    def run(self, sonnet=False):
        """sonnet: it solves too, and the browser opens to follow it."""
        if self.process:
            return
        try:
            g, extra = self.answers()
            self.todo = recipes.commands(self.name, g, extra + [w for w in ("--solve", "--browse") if sonnet and w not in extra])
        except SystemExit as e:
            return self.say(str(e), True)
        self.command.set("  &&  ".join(recipes.shown(c) for c in self.todo))
        self.result, self.worst, self.stopped = None, 0, False
        self.book.select(self.log)
        self.solver_log, self.began, self.done, self.of = None, time.time(), 0, 0
        self.bar.start(15)
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self.next()

    def next(self):
        c = self.todo.pop(0)
        self.write("$ " + recipes.shown(c))
        self.process = subprocess.Popen([sys.executable, str(HERE / "main.py"), *c], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                        env=dict(os.environ, PYTHONUNBUFFERED="1", PYTHONUTF8="1"), start_new_session=True)
        threading.Thread(target=self.listen, args=(self.process,), daemon=True).start()
        self.lock(True)
        self.root.after(100, self.poll)

    def write(self, line):
        self.log.configure(state="normal")
        self.log.insert("end", line + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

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
            self.write(x)
            if x.strip():
                self.last = x.strip()
                self.result = made(self.last) or self.result
                self.follow(x)
        self.say("Working for %s%s" % (lasts(time.time() - self.began), ". %d of %d solvers have ended" % (self.done, self.of) if self.of else ""))
        self.show_solver_log()
        self.root.after(100, self.poll)

    def follow(self, line):
        """How far `rfsolve run` is, from its own lines."""
        m = re.match(r"Solving .* with ([\w, -]+?) (?:here|on the fleet)", line)
        if m:
            self.of = len(m[1].split(", "))
        m = re.match(r"  Log of \S+ while it runs: (.+)", line)
        if m:
            self.solver_log = Path(m[1])
        elif self.of and re.match(r"  [a-z][\w-]*(: \d+ s| FAILED| skipped)", line):
            self.done += 1

    def show_solver_log(self):
        import browse
        text = (browse.tail(self.solver_log) or "The solver has said nothing yet.") if self.solver_log else ""
        if text != self.solver.get("1.0", "end-1c"):
            end, top = self.solver.yview()[1] >= 0.999, self.solver.yview()[0]
            self.solver.configure(state="normal")
            self.solver.delete("1.0", "end")
            self.solver.insert("end", text)
            self.solver.configure(state="disabled")
            self.solver.see("end") if end else self.solver.yview_moveto(top)

    def finished(self, code):
        self.process.stdout.close()
        self.process = None
        self.worst = code or self.worst
        if self.todo and not self.stopped:
            return self.next()
        self.bar.stop()
        self.show_solver_log()
        self.lock(False)
        page = next((p for p in (self.folder() / n for n in CURVES) if p.exists()), self.result if self.result.suffix == ".png" else None) if self.result and not self.worst else None
        if page and self.canvas:
            self.pages["result"] = page
            self.shown.set("result")
            self.paint()
        self.say("Stopped." if self.stopped else "Done." if not self.worst else self.last or "The command ended with status %d." % self.worst, bool(self.worst) and not self.stopped)

    def stop(self):
        """True if nothing runs any more."""
        if self.process and guard.ask(self.root, "What is finished stays. The command does not go on from here: it would begin again.") == guard.NOW:
            self.end()
            return True
        return not self.process

    def end(self):
        if self.process:
            self.stopped = True
            system.end(self.process, now=False)
            self.say("Stopping …")

    def folder(self):
        return self.result if self.result.is_dir() else self.result.parent

    def report(self):
        """The report in the folder of the result, or else the result itself."""
        if self.result.suffix == ".kicad_pcb":
            return self.result
        return next((f for f in (self.folder() / n for n in REPORTS) if f.exists()), self.result)

    def open_report(self):
        system.show(self.report())

    def open_folder(self):
        system.show(self.folder())

    def close(self):
        """Closing the window would end the run, so it asks too."""
        if not self.stop():
            return
        self.close_preview()
        self.root.destroy()


def main(name, given=(), extra=()):
    try:
        import tkinter as tk
    except ImportError:
        raise SystemExit("The window needs Tk. On Debian and Ubuntu: sudo apt install python3-tk. `rf-%s` works without it." % name)
    try:
        root = tk.Tk(className="rfsolve")
    except tk.TclError as e:
        raise SystemExit("No window can be opened here (%s). `rf-%s` does the same without one." % (e, name))
    root.geometry("%dx%d" % (min(1240, root.winfo_screenwidth() - 60), min(700, root.winfo_screenheight() - 100)))
    Window(root, name, given, extra)
    root.mainloop()
