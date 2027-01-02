"""The window of `rf-browse`: a table of all cases of a study or sweep, with the copper and the curves of the chosen ones. All that it shows comes from browse.py."""
import queue
import threading
from pathlib import Path

import browse
import command_line
import guard
import live
import part_values
import sonnet_run
import study
import system

RED, GREY, INK, PAPER, GRID = "#b3261e", "#5f5e5a", "#0b0b0b", "#fcfcfb", "#e1e0d9"
STYLES = ("-", "--", ":", "-.")                                             # one for each S-parameter
RAMP = ("#86b6ef", "#5598e7", "#2a78d6", "#1c5cab", "#0d366b")               # more cases than SLOTS: light to dark in the order of the table
DENSE = 12                                                                 # more curves than this have no legend: the one under the mouse is named
SLOTS = ("#2a78d6", "#eb6834", "#1baf7a")                                  # fixed order, never used twice: everybody can tell these three apart, and no more
NOMINAL = "#898781"
TYPED = "typed values"                                                     # the curve with other values for the parts: in INK, as no case is
STATES = {"running": ("●  RUNNING", "#1c5cab"), "stopping": ("●  STOPPING", "#9a5b00"), "writing": ("●  WRITING THE REPORT", "#1c5cab"), "stopped": ("■  STOPPED", "#9a5b00"), "failed": ("✖  ENDED WITHOUT A REPORT", RED), "sonnet": ("◌  WAITING FOR SONNET", "#9a5b00"),
          "done": ("✔  FINISHED", "#2f7d4f"), "partial": ("◐  REPORT ON A PART", "#9a5b00"), "": ("", GREY)}
LOOK = 1000                                                                # ms between two looks at a run


class Window:
    def __init__(self, root, place=None):
        import tkinter as tk
        from tkinter import ttk
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
        from matplotlib.figure import Figure
        self.root, self.results, self.filters, self.order, self.slots, self.buttons, self.saved, self.found = root, None, [], (None, False), {}, {}, None, []
        root.title("rfsolve: browse cases")
        root.protocol("WM_DELETE_WINDOW", root.destroy)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(3, weight=2)
        root.rowconfigure(7, weight=3)
        pad = dict(padx=8, sticky="ew")
        top = ttk.Frame(root)
        top.grid(row=0, column=0, pady=(8, 4), **pad)
        top.columnconfigure(1, weight=1)
        ttk.Label(top, text="Report").grid(row=0, column=0, padx=(0, 6))
        self.which = tk.StringVar(root)
        self.reports = ttk.Combobox(top, textvariable=self.which, state="readonly")
        self.reports.grid(row=0, column=1, sticky="ew")
        self.reports.bind("<<ComboboxSelected>>", lambda e: self.load(self.found[self.reports.current()]))
        for i, (key, label, do) in enumerate((("open", "Results folder …", self.choose), ("report", "Open the report", self.open_report)), 2):
            self.buttons[key] = ttk.Button(top, text=label, command=do)
            self.buttons[key].grid(row=0, column=i, padx=(6, 0))

        s = ttk.Frame(root)                                                 # always in sight: what the run does
        s.grid(row=1, column=0, pady=4, **pad)
        s.columnconfigure(2, weight=1)
        self.started = None                                                 # a run that the button for Sonnet began
        self.badge = ttk.Label(s, font=("TkDefaultFont", 11, "bold"))
        self.badge.grid(row=0, column=0, padx=(0, 12))
        self.bar = ttk.Progressbar(s, length=200, mode="determinate")
        self.bar.grid(row=0, column=1, padx=(0, 12))
        self.says = ttk.Label(s, foreground=INK)
        self.says.grid(row=0, column=2, sticky="w")
        for i, (key, label, do) in enumerate((("sonnet", "Solve in Sonnet", self.solve), ("now", "Report now", self.report_now), ("stop", "Stop the run …", self.stop)), 3):
            self.buttons[key] = ttk.Button(s, text=label, command=do)
            self.buttons[key].grid(row=0, column=i, padx=(6, 0))

        f = ttk.Frame(root)                                                 # one row of filters, above all that they act on
        f.grid(row=2, column=0, pady=4, **pad)
        self.column, self.low, self.high, self.change = tk.StringVar(root), tk.StringVar(root), tk.StringVar(root), tk.BooleanVar(root)
        ttk.Label(f, text="Only cases with").pack(side="left")
        self.columns = ttk.Combobox(f, textvariable=self.column, state="readonly", width=34)
        self.columns.pack(side="left", padx=6)
        for text, v in (("from", self.low), ("to", self.high)):
            ttk.Label(f, text=text).pack(side="left")
            e = ttk.Entry(f, textvariable=v, width=8)
            e.pack(side="left", padx=4)
            e.bind("<Return>", lambda _: self.add_filter())
        self.buttons["filter"] = ttk.Button(f, text="Filter", command=self.add_filter)
        self.buttons["filter"].pack(side="left", padx=(4, 8))
        self.chips = ttk.Frame(f)
        self.chips.pack(side="left")
        ttk.Checkbutton(f, text="Results as change against the nominal case", variable=self.change, command=self.fill).pack(side="right")

        t = ttk.Frame(root)
        t.grid(row=3, column=0, padx=8, sticky="nsew")
        t.columnconfigure(0, weight=1)
        t.rowconfigure(0, weight=1)
        self.table = ttk.Treeview(t, show="tree headings", selectmode="extended", height=8)
        self.table.grid(row=0, column=0, sticky="nsew")
        for way, place_ in (("y", dict(row=0, column=1, sticky="ns")), ("x", dict(row=1, column=0, sticky="ew"))):
            bar = ttk.Scrollbar(t, orient="vertical" if way == "y" else "horizontal", command=getattr(self.table, way + "view"))
            bar.grid(**place_)
            self.table.configure(**{way + "scrollcommand": bar.set})
        self.table.bind("<<TreeviewSelect>>", lambda e: self.chosen())

        b = ttk.Frame(root)
        b.grid(row=4, column=0, pady=4, **pad)
        for key, label, do in (("save", "Use this one: save as a new design …", self.save), ("edit", "Open the new design", self.edit)):
            self.buttons[key] = ttk.Button(b, text=label, command=do, state="disabled")
            self.buttons[key].pack(side="left", padx=(0, 6))
        for key, label, do in (("all", "Choose all", lambda: self.table.selection_set(self.table.get_children())), ("none", "Only nominal", lambda: self.table.selection_set(self.table.get_children()[:1]))):
            self.buttons[key] = ttk.Button(b, text=label, command=do)
            self.buttons[key].pack(side="left", padx=(0, 6))
        self.nominal_too = tk.BooleanVar(root, True)
        c = ttk.Frame(root)
        c.grid(row=5, column=0, pady=(0, 4), **pad)
        ttk.Label(c, text="Curves").pack(side="left", padx=(0, 4))
        self.path_row, self.shown_paths = ttk.Frame(c), {}
        self.path_row.pack(side="left")
        ttk.Checkbutton(c, text="Nominal too", variable=self.nominal_too, command=self.draw).pack(side="left", padx=(16, 0))
        self.status = ttk.Label(root, foreground=GREY)
        self.status.grid(row=6, column=0, **pad)
        self.command = command_line.Line(root, "The command of this run")
        self.command.frame.grid(row=8, column=0, pady=(0, 8), **pad)

        self.book = ttk.Notebook(root)
        self.book.grid(row=7, column=0, padx=8, pady=(4, 8), sticky="nsew")
        p, g = ttk.Frame(self.book), ttk.Frame(self.book)
        self.book.add(p, text="Copper and curves")
        self.book.add(g, text="Solver log")
        self.log_page = g
        self.book.bind("<<NotebookTabChanged>>", lambda e: self.show_log())
        row = ttk.Frame(g)
        row.pack(fill="x", pady=4)
        self.log_of, self.log_file = ttk.Label(row), tk.StringVar(root)
        self.log_of.pack(side="left", padx=(4, 8))
        self.log_files = ttk.Combobox(row, textvariable=self.log_file, state="readonly", width=50)
        self.log_files.pack(side="left")
        self.log_files.bind("<<ComboboxSelected>>", lambda e: self.show_log(True))
        self.follow = tk.BooleanVar(root, True)
        self.follows = ttk.Checkbutton(row, text="Follow the case that is being solved", variable=self.follow, command=self.show_log)
        self.follows.pack(side="right", padx=4)
        self.table.bind("<ButtonRelease-1>", lambda e: self.pick_log(), add="+")
        roll = ttk.Scrollbar(g)
        roll.pack(side="right", fill="y")
        self.log = tk.Text(g, wrap="none", state="disabled", font="TkFixedFont", height=10, yscrollcommand=roll.set)
        self.log.pack(fill="both", expand=True)
        roll.configure(command=self.log.yview)
        self.log_shown, self.news, self.working, self.tried = None, queue.Queue(), False, None
        self.figure = Figure(figsize=(12, 4.4), dpi=90, facecolor=PAPER, layout="constrained")
        self.board, self.plot = self.figure.subplots(1, 2, width_ratios=(1, 1.35))
        self.panel = Parts(self, p)
        self.canvas = FigureCanvasTkAgg(self.figure, master=p)
        bar = NavigationToolbar2Tk(self.canvas, p, pack_toolbar=False)
        bar.pack(side="bottom", fill="x")
        self.canvas.get_tk_widget().pack(side="top", fill="both", expand=True)
        self.canvas.mpl_connect("motion_notify_event", self.hover)
        self.lines, self.cross, self.near, self.cache = {}, None, None, {}
        self.look(place)
        self.tick()

    def say(self, text, wrong=False):
        self.status.configure(text=text, foreground=RED if wrong else GREY)

    # ---- which report

    def names(self):
        """The reports as the list shows them: folder and time, and what is special."""
        out = []
        for f in self.found:
            if browse.is_run(f):
                out.append("%s   one run of rf-solve: try other values of its parts" % f.name)
            elif not (f / "results.csv").exists():
                out.append("%s   is working, or has no report yet" % f.name)
            elif f.name.startswith("report_"):
                t = f.name[7:]
                out.append("%s   %s-%s-%s %s:%s%s" % (f.parent.name, t[:4], t[4:6], t[6:8], t[8:10], t[10:12], "   on a part of the cases" if (f / browse.PARTIAL).exists() else ""))
            else:
                out.append(f.name)
        return out

    def look(self, place):
        try:
            self.found = browse.folders(place or ".")
        except SystemExit as e:
            return self.say(str(e), True)
        self.reports.configure(values=self.names())
        if not self.found:
            self.results = None
            self.fill()
            self.draw()
            return self.say("No finished study or sweep here. Choose its results folder." if place else "Choose a results folder, *_study or *_sweep.")
        self.reports.current(0)
        self.load(self.found[0])

    def choose(self):
        from tkinter import filedialog
        f = filedialog.askdirectory(parent=self.root)
        if f:
            self.look(f)

    def load(self, report):
        try:
            self.results = browse.opened(report)
        except SystemExit as e:
            self.results = None
            self.say(str(e), True)
        r = self.results
        self.filters, self.order, self.slots, self.saved = [], (None, False), {}, None
        self.panel.typed = {}
        self.choices()
        self.show_filters()
        self.show_state()
        if r:
            self.say("")
            self.table.selection_set(self.table.get_children()[:1])

    def choices(self):
        r, column = self.results, self.column.get()
        run = live.read(r.out) if r and (isinstance(r, browse.Live) or study.reports(r.out)[-1:] == [r.report]) else None      # of an older report it is not known
        self.command.show(run["argv"] if run else [])
        self.columns.configure(values=[browse.title(c) for c in r.columns] if r else [])
        names = [browse.title(c) for c in r.columns] if r else []
        self.column.set(column if column in names else names[0] if names else "")
        self.choose_paths(r.curves if r else [], r.paths[:1] if r else [])

    def choose_paths(self, every, first):
        """A box to tick for each S-parameter; a menu of them from four ports on. What was chosen stays."""
        import tkinter as tk
        from tkinter import ttk
        if list(self.shown_paths) == every:
            return
        was = [p for p, v in self.shown_paths.items() if v.get() and p in every] or [p for p in first if p in every] or every[:1]
        self.shown_paths = {p: tk.BooleanVar(self.root, p in was) for p in every}
        for w in self.path_row.winfo_children():
            w.destroy()
        menu = None
        if len(every) > 9:
            m = ttk.Menubutton(self.path_row, text="Choose …")
            menu = m["menu"] = tk.Menu(m, tearoff=True)
            m.pack(side="left")
        for i, (p, v) in enumerate(self.shown_paths.items()):
            if len(every) > 9:
                m.nametowidget(menu).add_checkbutton(label=p, variable=v, command=self.draw, columnbreak=i and not i % round(len(every) ** 0.5))
            else:
                ttk.Checkbutton(self.path_row, text=p, variable=v, command=self.draw).pack(side="left", padx=3)

    # ---- a run that is working

    def tick(self):
        """Look again and again, whatever goes wrong in one look."""
        try:
            self.look_again()
        finally:
            self.root.after(LOOK, self.tick)

    def look_again(self):
        """When a run has ended and its report is there, that one is shown."""
        r = self.results
        try:
            if isinstance(r, browse.Live):
                done = next((f for f in browse.folders(r.out) if (f / "results.csv").exists() and not (f / browse.PARTIAL).exists()), None) if not r.running and not browse.unfinished(r.out) else None
                if done:
                    chosen = self.table.selection()
                    self.look(r.out)
                    self.table.selection_set([n for n in chosen if self.table.exists(n)])
                elif r.refresh():
                    self.choices()
                    self.fill()
                    self.draw()
                else:
                    self.show_states()
                self.show_state()
                self.show_log()
            elif r and live.running(r.out) and self.found and r.out not in self.found:      # not pulled away from what somebody looks at
                now = self.results.report
                self.found.insert(0, r.out)
                self.reports.configure(values=self.names())
                self.reports.current(self.found.index(now))
                self.say("A run is working in this folder now. Choose it above under Report to follow it.")
        except (SystemExit, OSError, ValueError, KeyError) as e:                            # read while it was being written: the next look
            self.say(str(e), True)
        while not self.news.empty():
            how, x = self.news.get()
            self.working = False
            self.show_state()
            if how == "made":
                was = self.results.out
                self.found.insert(1 if self.found and self.found[0] == was else 0, x)
                self.reports.configure(values=self.names())
                if isinstance(self.results, browse.Live) and self.results.running:
                    self.reports.current(0)
                self.saved = None
                self.say("The report is made: %s. Choose it above, or open it there." % x.name)
                f = next((f for f in (x / (x.name + ".pdf"), x / "report.pdf", x / "report.md") if f.exists()), None) or next(iter(sorted(x.glob("*.pdf"))), None)
                if f:
                    system.show(f)
            else:
                self.say(x, True)

    def show_state(self):
        r = self.results
        key, words, n, of = "", "", 0, 1
        if isinstance(r, browse.Live):
            key, words = r.state()
            n, of = r.counts()[0] + r.counts()[1], len(r.states)
            if r.odd:
                words += ". NOT PHYSICAL (more power out than in): " + ", ".join(r.odd[:3])
        elif r:
            part = r.part
            key, words, n, of = ("partial", "%d of %d cases were solved when it was made" % (part["solved"], part["of"]), part["solved"], part["of"]) if part else ("done", "one run with mom25d, %s GHz" % r.how.get("band", "") if r.kind == "run" else "%d cases" % len(r.cases), 1, 1)
        self.badge.configure(text=STATES[key][0], foreground=STATES[key][1])
        self.says.configure(text=words)
        self.bar.configure(maximum=of, value=n)
        on = isinstance(r, browse.Live)
        self.buttons["stop"].configure(state="normal" if on and r.running and not r.progress["fleet"] else "disabled")
        for_sonnet = on and not r.running and r.progress["solver"] == "sonnet" and key in ("sonnet", "stopped", "failed") and r.counts()[0] < len(r.states) and sonnet_run.program()
        if self.started and (self.started[0].poll() is not None or on and r.running):       # it works, or it could not begin
            p, said = self.started
            if p.poll():
                self.say((browse.tail(said).strip().splitlines() or ["It ended with status %d" % p.poll()])[-1], True)
            elif on and r.running:
                self.say("")
            self.started = None if p.poll() is not None else self.started
        if for_sonnet:
            self.buttons["sonnet"].grid()
        else:
            self.buttons["sonnet"].grid_remove()
        self.buttons["sonnet"].configure(state="disabled" if self.started else "normal")
        self.buttons["now"].configure(state="normal" if on and r.states.get("nominal", ("",))[0] == browse.SOLVED and not self.working else "disabled", text="Making a report …" if self.working else "Report now")

    def solve(self):
        """Sonnet solves what waits, with the licence of whoever presses this."""
        try:
            self.started = self.results.solve()
        except OSError as e:
            return self.say(str(e), True)
        self.say("Sonnet is starting …")
        self.show_state()

    def show_states(self):
        for n in self.table.get_children():
            self.table.set(n, "state", self.state_of(n))

    def state_of(self, n):
        import time
        r = self.results
        s, why = r.states[n]
        if s == browse.SOLVED:
            t = r.seconds(n)
            return ("✔ solved" + (", %s" % browse.lasts(t) if t else "")) if n not in r.odd else "✖ solved, NOT PHYSICAL"
        if s == browse.WORKS:
            return "● solving" + (", %s" % browse.lasts(time.time() - r.progress["since"]) if r.progress["since"] else "")
        return "✖ FAILED: " + why if s == browse.FAILED else "waiting"

    def report_now(self):
        """Made from a copy, in the background. The run goes on, and makes its own report at the end."""
        out = self.results.out
        self.working = True
        self.show_state()

        def make():
            try:
                self.news.put(("made", browse.partial(out)))
            except (SystemExit, OSError) as e:
                self.news.put(("failed", str(e)))
        threading.Thread(target=make, daemon=True).start()

    def stop(self):
        r = self.results
        p = r.progress
        import time
        n, _, waits = r.counts()
        how = guard.ask(self.root, "%d of %d cases are solved. They stay, and the same command goes on from there.%s" % (
            n, len(r.states), "\nNow: %s, for %s. To stop now gives that up. %d more are waiting." % (p["now"], browse.lasts(time.time() - p["since"]), waits) if p["now"] else ""), after=True)
        if how != guard.KEEP and live.running(r.out):
            live.stop(r.out, how)
        self.show_state()

    def pick_log(self):
        """A click on a case while the log is open shows the log of that case."""
        if self.book.select() == str(self.log_page) and self.table.selection():
            self.follow.set(False)
            self.show_log()

    def show_log(self, file=False):
        """The log of the case that is being solved, or of the chosen one. It follows the end unless somebody scrolled up."""
        r = self.results
        if not r or self.book.select() != str(self.log_page):
            return
        chosen, now = self.table.selection(), r.progress["now"] if isinstance(r, browse.Live) and r.running else None
        self.follows.configure(state="normal" if now else "disabled")
        name = now if now and (self.follow.get() or not chosen) else chosen[0] if chosen else None
        files = browse.logs_of(r.out, name) if name else []
        names = [str(f.relative_to(r.out)) for f in files]
        self.log_of.configure(text="Case %s" % name if name else "Choose a case")
        self.log_files.configure(values=names)
        if self.log_file.get() not in names or not file and self.log_shown != name:
            self.log_file.set(names[0] if names else "")
        text = browse.tail(files[names.index(self.log_file.get())]) if names else ""
        if not text and name:
            text = "%s has said nothing yet." % r.progress["solver"] if isinstance(r, browse.Live) and name == r.progress["now"] else "There is no log of this case."
        end, same = self.log.yview()[1] >= 0.999, self.log_shown == name
        self.log_shown = name
        if text != self.log.get("1.0", "end-1c"):
            top = self.log.yview()[0]
            self.log.configure(state="normal")
            self.log.delete("1.0", "end")
            self.log.insert("end", text)
            self.log.configure(state="disabled")
            self.log.see("end") if end or not same else self.log.yview_moveto(top)

    # ---- the table

    def add_filter(self):
        if not self.results:
            return
        try:
            a, b = (float(x.get().replace(",", ".")) if x.get().strip() else None for x in (self.low, self.high))
        except ValueError:
            return self.say("From and to are numbers, in the unit of the column.", True)
        if a is None and b is None:
            return self.say("Give a lowest value, a highest value, or both.", True)
        c = self.results.columns[self.columns.current()]
        self.filters = [f for f in self.filters if f[0] != c.name] + [(c.name, a, b)]
        self.low.set(""), self.high.set("")
        self.show_filters()

    def show_filters(self):
        from tkinter import ttk
        for w in self.chips.winfo_children():
            w.destroy()
        for f in self.filters:
            n, a, b = f
            ttk.Button(self.chips, text="%s %s  ×" % (n, "%g to %g" % (a, b) if None not in (a, b) else "from %g" % a if b is None else "to %g" % b), command=lambda f=f: (self.filters.remove(f), self.show_filters())).pack(side="left", padx=2)
        self.fill()

    def sort(self, name):
        self.order = (name, self.order[0] == name and not self.order[1])
        self.fill()

    def fill(self):
        t, r, was = self.table, self.results, self.table.selection()
        t.delete(*t.get_children())
        if not r:
            return t.configure(columns=())
        import tkinter.font
        on = isinstance(r, browse.Live)
        names, font = ["state"] * on + [c.name for c in r.columns], tkinter.font.nametofont("TkDefaultFont")
        t.configure(columns=names)
        t.heading("#0", text="Case", command=lambda: self.sort(None))
        t.column("#0", width=max(150, 30 + max(font.measure(c.name) for c in r.cases)), stretch=False)
        if on:
            t.heading("state", text="State", command=lambda: self.sort(None))
            t.column("state", width=190, anchor="w", stretch=False)
        for c in r.columns:
            head = browse.title(c, self.change.get()) + ("  ▼" if self.order == (c.name, True) else "  ▲" if self.order[0] == c.name else "")
            t.heading(c.name, text=head, command=lambda n=c.name: self.sort(n))
            t.column(c.name, width=font.measure(head) + 24, anchor="e", stretch=False)
        rows = [c for c in r.cases if browse.keeps(c, self.filters)]
        if self.order[0]:                                                   # no value: always last
            there = sorted((c for c in rows if c.values[self.order[0]] is not None), key=lambda c: c.values[self.order[0]], reverse=self.order[1])
            rows = there + [c for c in rows if c.values[self.order[0]] is None]
        for c in rows:
            v = [self.state_of(c.name)] if on else []
            for k in r.columns:
                x, base = c.values[k.name], r.nominal.values[k.name]
                v.append("" if x is None or self.change.get() and not k.given and base is None else "%+.4g" % (x - base) if self.change.get() and not k.given else browse.shown(x))
            t.insert("", "end", iid=c.name, text=c.name, values=v)
        t.selection_set([n for n in was if t.exists(n)])
        if self.filters:
            self.say("%d of %d cases" % (len(rows), len(r.cases)))

    def chosen(self):
        """A case keeps its colour as long as it is chosen."""
        now = [n for n in self.table.selection() if n != "nominal"]
        self.slots = {n: c for n, c in self.slots.items() if n in now}
        for n in now:
            free = [c for c in SLOTS if c not in self.slots.values()]
            if n not in self.slots and free:
                self.slots[n] = free[0]
        one = self.table.selection()[0] if len(self.table.selection()) == 1 else None
        why = "Choose one case."
        if one:
            try:
                self.results.design(one)
                why = ""
            except SystemExit as e:
                why = str(e)
        self.buttons["save"].configure(state="disabled" if why else "normal")
        self.say(why if one else "")
        self.draw()
        self.show_log()

    # ---- the pictures

    def color(self, name, many):
        """Of a case: its own colour among a few; among many its place in the table of all cases, from light to dark."""
        if name == "nominal":
            return NOMINAL
        if not many:
            return self.slots[name]
        from matplotlib.colors import LinearSegmentedColormap
        every = [c.name for c in self.results.cases if c.name != "nominal"]
        return LinearSegmentedColormap.from_list("cases", RAMP)(every.index(name) / max(1, len(every) - 1))

    def curve(self, name, path):
        """Fine enough for the screen, and kept: a hundred cases are drawn again at every click."""
        net = self.results.net(name)[0]
        had = self.cache.get((name, path))
        if not had or had[0] is not net:
            f, y = self.results.curve(name, path)
            had = self.cache[name, path] = net, f[::10], y[::10]
        return had[1:]

    def draw(self):
        from matplotlib.lines import Line2D
        a, b, r = self.board, self.plot, self.results
        paths = [p for p, v in self.shown_paths.items() if v.get()]
        a.clear(), b.clear()
        self.lines, self.cross, self.near = {}, None, None
        a.axis("off")
        if r and paths:
            gone, now = [], [n for n in self.table.get_children() if n in self.table.selection()]
            cases, many = [n for n in now if n != "nominal"], len([n for n in now if n != "nominal"]) > len(SLOTS)
            order = list(dict.fromkeys([*r.paths, *self.shown_paths]))      # S21 is solid, whatever else is shown
            style = lambda n, p: ("--" if n == "nominal" else "-") if len(paths) == 1 else STYLES[order.index(p) % len(STYLES)]
            if "nominal" in now or self.nominal_too.get() or not now:
                cases.insert(0, "nominal")
            for n in cases:
                for p in paths:
                    try:
                        f, y = self.curve(n, p)
                    except SystemExit as e:
                        if not isinstance(r, browse.Live) and str(e) not in gone:   # of a run that is working it may still come
                            gone.append(str(e))
                        continue
                    self.lines[n, p] = b.plot(f, y, color=self.color(n, many), lw=1.2 if many and n != "nominal" else 2, ls=style(n, p), label=n)[0]
            last = self.table.focus()
            last = last if last in now else now[-1] if now else "nominal"
            self.copper(a, last)
            self.panel.show(last)
            if self.panel.net is not None:
                for p in paths:
                    f, y = study.curve(self.panel.net, p)
                    self.lines[TYPED, p] = b.plot(f[::10], y[::10], color=INK, lw=2, ls=style(TYPED, p), label=TYPED, zorder=3)[0]
            b.set(xlabel="GHz", title="%s in dB" % ", ".join("|%s|" % p for p in paths))
            b.title.set_size(10)
            b.grid(color=GRID, lw=0.7)
            b.set_facecolor(PAPER)
            b.spines[["top", "right"]].set_visible(False)
            if self.lines:
                ys = [l.get_ydata() for l in self.lines.values()]
                b.set_ylim(max(min(y.min() for y in ys), -60) - 2, max(y.max() for y in ys) + 2)
                b.set_xlim(next(iter(self.lines.values())).get_xdata()[[0, -1]])
                seen = list(dict.fromkeys(n for n, _ in self.lines))
                key = [Line2D([], [], color=INK if n == TYPED else self.color(n, many), lw=2, ls=style(n, paths[0]) if len(paths) == 1 else "-", label=n) for n in seen] if len(seen) <= DENSE else []
                key += [Line2D([], [], color=GREY, lw=1.5, ls=style("", p), label=p) for p in paths] if len(paths) > 1 else []
                if key:
                    b.legend(handles=key, frameon=False, fontsize=9, ncols=1 + len(key) // 7)
            if gone:
                self.say(gone[0], True)
        else:
            b.axis("off")
            self.panel.show(None)
        self.canvas.draw_idle()

    def copper(self, a, name):
        import report
        from picture import patch
        try:
            copper, ports, vias = self.results.copper(name)
            a.axis("on")
            a.set_facecolor(PAPER)
            report.draw(a, copper, ports, vias)
            if name != "nominal":                                           # how it was, as an outline
                for g in getattr((n := self.results.copper("nominal")[0]), "geoms", [n]):
                    a.add_patch(patch(g, fc="none", ec=INK, lw=0.9, ls="--"))
            a.set_title("Copper of %s, mm%s" % (name, "" if name == "nominal" else ". Dashed: nominal"), fontsize=10)
        except SystemExit as e:
            a.axis("off")
            a.text(0.5, 0.5, str(e), ha="center", va="center", color=GREY, wrap=True, transform=a.transAxes)

    def hover(self, e):
        """The numbers under the mouse."""
        if self.cross:
            for x in self.cross:
                x.remove()
            self.cross = None
        if self.near:
            self.near.set(linewidth=self.near.was, zorder=2)
            self.near = None
        if e.inaxes is self.plot and self.lines:
            import numpy as np
            at = {k: float(np.interp(e.xdata, l.get_xdata(), l.get_ydata())) for k, l in self.lines.items()}
            near = min(at, key=lambda k: abs(at[k] - e.ydata))
            self.near = self.lines[near]
            self.near.was = self.near.get_linewidth()
            self.near.set(linewidth=self.near.was + 1.8, zorder=4)
            several = len({p for _, p in self.lines}) > 1
            say = lambda k: "%s%s  %.3g dB" % (k[0], " " + k[1] if several else "", at[k])
            rows = ["%.4g GHz" % e.xdata] + ([("▸ " if k == near else "   ") + say(k) for k in at] if len(at) <= DENSE else [say(near)])
            lo, hi = self.plot.get_xlim()
            right = e.xdata > (lo + hi) / 2
            self.cross = [self.plot.axvline(e.xdata, color=NOMINAL, lw=0.8),
                          self.plot.annotate("\n".join(rows), (e.xdata, e.ydata), (-10 if right else 10, 0), textcoords="offset points", ha="right" if right else "left", va="center", fontsize=9, color=INK,
                                             bbox=dict(boxstyle="round,pad=0.4", fc="white", ec=GRID), annotation_clip=False)]
            self.cross[1].set_in_layout(False)
        elif e.inaxes is None and not self.lines:
            return
        self.canvas.draw_idle()

    # ---- go on with one

    def save(self):
        from tkinter import filedialog
        name = self.table.selection()[0]
        own = self.results.proposed(name)
        f = filedialog.asksaveasfilename(parent=self.root, title="A new folder for this design", initialdir=str(own.parent), initialfile=own.name)
        if f:
            self.save_to(name, f)

    def save_to(self, name, folder):
        try:
            self.saved = self.results.save(name, folder)
        except (SystemExit, OSError) as e:
            return self.say(str(e), True)
        self.buttons["edit"].configure(state="normal")
        self.say("Saved: %s" % self.saved)

    def edit(self):
        system.show(self.saved)

    def open_report(self):
        if self.results:
            f = next((f for f in (self.results.report / n for n in (self.results.report.name + ".pdf", "report.pdf", "report.md")) if f.exists()), None) or next(iter(sorted(self.results.report.glob("*.pdf"))), None)
            system.show(f) if f else self.say("There is no report file here.", True)


class Parts:
    """Beside the curves: R, L and C of the chosen case. Another value draws its curve at once, because only the parts are added to the copper again. What was typed stays when another case is chosen."""
    def __init__(self, window, parent):
        import tkinter as tk
        from tkinter import ttk
        self.w, self.typed, self.net, self.has, self.fields, self.later, self.about = window, {}, None, {}, {}, None, None
        self.frame = ttk.LabelFrame(parent, padding=6)
        c = self.room = tk.Canvas(self.frame, highlightthickness=0, width=10, height=10, bg=ttk.Style(window.root).lookup("TFrame", "background"))
        c.grid(row=0, column=0, sticky="nsew")
        self.bar = ttk.Scrollbar(self.frame, command=c.yview)
        c.configure(yscrollcommand=self.bar.set)
        self.rows = ttk.Frame(c)
        c.create_window(0, 0, window=self.rows, anchor="nw")
        self.result = ttk.Treeview(self.frame, columns=("case", "typed"), height=5, selectmode="none")
        for k, text, width in (("#0", "Result", 235), ("case", "Case", 75), ("typed", "Typed", 75)):
            self.result.heading(k, text=text)
            self.result.column(k, width=width, anchor="w" if k == "#0" else "e", stretch=k == "#0")
        self.result.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(6, 4))
        self.frame.rowconfigure(1, weight=1)
        self.says = ttk.Label(self.frame, foreground=GREY, wraplength=375, justify="left")
        self.says.grid(row=2, column=0, columnspan=2, sticky="w")
        b = ttk.Frame(self.frame)
        b.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        self.back, self.copy = ttk.Button(b, text="Values of the case", command=self.forget), ttk.Button(b, text="Copy as --part", command=lambda: self.copied())
        self.back.pack(side="left"), self.copy.pack(side="left", padx=6)

    def show(self, name):
        """The parts of this case, if its copper is there without them, and the curve with what was typed."""
        r = self.w.results
        self.net = None
        try:
            has = r.parts(name) if r and name else {}
        except (SystemExit, OSError, ValueError, KeyError):                                  # of a study in another solver, or a board without parts: there is nothing to type
            has = {}
        if not has:
            self.about = None
            return self.frame.pack_forget()
        if (r, name, has) != self.about or set(has) != set(self.has):
            self.about, self.has = (r, name, has), has
            self.list()
        self.typed = {n: t for n, t in self.typed.items() if n in has}
        self.frame.configure(text="Try other values of the parts: " + name)
        if not self.frame.winfo_ismapped():
            self.frame.pack(side="right", fill="y", padx=(6, 0), pady=4, before=self.w.canvas.get_tk_widget())
        why = ""
        if self.typed:
            try:
                self.net = r.tried(name, self.typed)
            except SystemExit as e:
                why = str(e).removeprefix("--part ")
        was, now = r.measured(r.net(name)[0]), r.measured(self.net) if self.net is not None else {}
        self.result.delete(*self.result.get_children())
        for k, v in was.items():
            unit = r._what[k][4]
            self.result.insert("", "end", text="%s, %s" % (k, unit), values=[" " if x is None else "%.4g" % x for x in (v, now.get(k))])
        self.says.configure(text=why or "Calculated from the solved copper, without a new solution. Arrow keys: the next value of the E24 series.", foreground=RED if why else GREY)
        for b in (self.back, self.copy):
            b.configure(state="normal" if self.typed else "disabled")

    def list(self):
        import tkinter as tk
        from tkinter import ttk
        for x in self.rows.winfo_children():
            x.destroy()
        self.fields = {}
        for i, (n, (words, kind)) in enumerate(self.has.items()):
            v = self.fields[n] = tk.StringVar(self.w.root, self.typed.get(n, words.replace(" ", "") if kind else words))
            ttk.Label(self.rows, text=n).grid(row=i, column=0, sticky="w")
            ttk.Label(self.rows, text=words, foreground=GREY, width=14).grid(row=i, column=1, sticky="w", padx=8)
            e = ttk.Spinbox(self.rows, textvariable=v, width=14)
            e.grid(row=i, column=2, pady=1)
            e.bind("<<Increment>>", lambda _, n=n: self.step(n, True))
            e.bind("<<Decrement>>", lambda _, n=n: self.step(n, False))
            ttk.Button(self.rows, text="…", width=2, command=lambda n=n: self.file(n)).grid(row=i, column=3, padx=(4, 0))
            v.trace_add("write", self.edited)
        self.rows.update_idletasks()
        w, h = self.rows.winfo_reqwidth(), self.rows.winfo_reqheight()
        self.room.configure(width=w, height=min(h, 120), scrollregion=(0, 0, w, h))
        self.bar.grid(row=0, column=1, sticky="ns") if h > 120 else self.bar.grid_remove()

    def edited(self, *_):
        """A moment later, so that 4.7pF is not calculated for 4, 4. and 4.7."""
        if self.later:
            self.w.root.after_cancel(self.later)
        self.later = self.w.root.after(300, self.take)

    def take(self):
        self.later = None
        shown = {n: words.replace(" ", "") for n, (words, _) in self.has.items()}
        self.typed = {n: t for n, v in self.fields.items() if (t := v.get().strip()) and t.replace(" ", "") != shown[n]}
        self.w.draw()

    def step(self, n, up):
        t = part_values.next_value(self.fields[n].get(), self.has[n][1] or None, up)
        if t:
            self.fields[n].set(t)
        return "break"

    def file(self, n):
        from tkinter import filedialog
        f = filedialog.askopenfilename(parent=self.w.root, title="S-parameter file for %s" % n, filetypes=[("S-parameters of a part", "*.s1p *.s2p *.S1P *.S2P"), ("All files", "*")])
        if f:
            self.fields[n].set(f)

    def forget(self):
        for n, (words, kind) in self.has.items():
            self.fields[n].set(words.replace(" ", "") if kind else words)
        self.take()

    def copied(self):
        import shlex
        text = shlex.join(x for n, t in self.typed.items() for x in ("--part", "%s=%s" % (n, t)))
        command_line.copy(self.w.root, text)
        self.w.say("Copied, for rf-solve and rfsolve run: " + text)


def main(place=None):
    try:
        import tkinter as tk
    except ImportError:
        raise SystemExit("The window needs Tk. On Debian and Ubuntu: sudo apt install python3-tk. `rfsolve browse --list` shows the table without it.")
    try:
        root = tk.Tk(className="rfsolve")
    except tk.TclError as e:
        raise SystemExit("No window can be opened here (%s). `rfsolve browse --list` shows the table without one." % e)
    root.geometry("%dx%d" % (min(1300, root.winfo_screenwidth() - 60), min(860, root.winfo_screenheight() - 100)))
    Window(root, place)
    root.mainloop()
