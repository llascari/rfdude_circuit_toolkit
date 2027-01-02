"""`rf-start`: one window for all usual jobs. It shows the chosen design and opens the window of a job with it, as `rfsolve do <job> <design> --window` does. It calculates nothing itself.

The jobs are those of recipes.RECIPES. Each runs as a program of its own, so that it goes on when this window is closed.
"""
import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

import form_window
import recipes
from form_window import GREY, RED
from versions import HOME

HERE = Path(__file__).resolve().parent
JOBS = [n for n in recipes.RECIPES if n not in ("window", "start")]                               # rf-window is the window of rf-translate

LAST, KEEP = HOME / "last-designs.json", 10                                                       # only on this computer


def last():
    """The designs used last, newest first. One that is not there now, such as on a USB drive, stays in the file."""
    try:
        found = json.loads(LAST.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [f for f in found if isinstance(f, str)] if isinstance(found, list) else []


def remember(file):
    """No error if it cannot be written: the list is only a help."""
    file = str(Path(file).resolve())
    new = LAST.with_name("%s.%d" % (LAST.name, os.getpid()))
    try:
        LAST.parent.mkdir(parents=True, exist_ok=True)
        new.write_text(json.dumps([file, *(f for f in last() if f != file)][:KEEP], indent=1), encoding="utf-8")
        os.replace(new, LAST)
    except OSError:
        new.unlink(missing_ok=True)


def named(file):
    """A design as the menu shows it: its name first, then where it is."""
    f, home = Path(file), Path.home()
    return "%s   in %s" % (f.name, Path("~") / f.parent.relative_to(home) if f.parent.is_relative_to(home) else f.parent)


class Window(form_window.Previewed):
    def __init__(self, root, file=None):
        import tkinter as tk
        from tkinter import ttk
        self.root, self.recipe, self.buttons, self.text, self.rows, self.started = root, recipes.RECIPES["look"], {}, {}, {}, []
        root.title("rfsolve: start")
        root.protocol("WM_DELETE_WINDOW", self.close)
        f = ttk.Frame(root, padding=12)
        f.pack(side="left", fill="both", expand=True)
        f.columnconfigure(1, weight=1)
        ttk.Label(f, text="1. Choose a design", font=("TkDefaultFont", 11, "bold")).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 4))
        for row, a in enumerate(self.recipe.asks, 1):
            self.text[a.key] = v = tk.StringVar(value=file or "" if a.key == "file" else "")
            label, e = ttk.Label(f, text=a.text, wraplength=260, justify="left"), ttk.Entry(f, textvariable=v)
            label.grid(row=row, column=0, sticky="w", padx=(0, 10), pady=3)
            e.grid(row=row, column=1, sticky="ew", pady=3)
            self.rows[a.key] = (label, e)
            v.trace_add("write", self.edited)
        b = ttk.Frame(f)
        b.grid(row=1, column=2, padx=(8, 0))
        for key, label, do in (("browse", "File …", self.browse), ("folder", "Circuit folder …", self.browse_folder)):
            self.buttons[key] = ttk.Button(b, text=label, command=do)
            self.buttons[key].pack(side="left", padx=(0, 4))
        self.buttons["last"] = ttk.Menubutton(b, text="Last used")
        self.buttons["last"].pack(side="left")
        self.menu = tk.Menu(self.buttons["last"], tearoff=False, postcommand=self.fill)
        self.buttons["last"].configure(menu=self.menu, state="normal" if last() else "disabled")
        ttk.Label(f, text="2. Click what to do with it", font=("TkDefaultFont", 11, "bold")).grid(row=20, column=0, columnspan=3, sticky="w", pady=(16, 4))
        jobs = ttk.Frame(f)
        jobs.grid(row=21, column=0, columnspan=3, sticky="nsew")
        jobs.columnconfigure(1, weight=1)
        for row, n in enumerate(JOBS):
            r = recipes.RECIPES[n]
            self.buttons[n] = ttk.Button(jobs, text=n.capitalize(), width=12, command=lambda n=n: self.start(n))
            self.buttons[n].grid(row=row, column=0, sticky="w", pady=4)
            ttk.Label(jobs, text=r.about, wraplength=380, justify="left").grid(row=row, column=1, sticky="w", padx=10)
            if r.window != "form" and n not in recipes.OPENS:                                                          # its own window leaves some options out
                self.buttons[n + " form"] = ttk.Button(jobs, text="All options …", command=lambda n=n: self.start(n, True))
                self.buttons[n + " form"].grid(row=row, column=2, sticky="e")
        self.status = ttk.Label(f, foreground=GREY, wraplength=560, justify="left")
        self.status.grid(row=22, column=0, columnspan=3, sticky="w", pady=(14, 0))
        self.preview(ttk.Frame(root, padding=(0, 12, 12, 12)))
        for k in ("page design", "page result"):                                            # results are in the windows of the jobs
            self.buttons[k].pack_forget()
        self.edited()

    def choose(self, ask, **more):
        """The dialog begins at the chosen design, or at the one used last."""
        at = next((Path(f).parent for f in (self.known().get("file"), *last()) if f and Path(f).exists()), None)
        f = ask(parent=self.root, **({"initialdir": str(at.resolve())} if at else {}), **more)
        if f:
            self.text["file"].set(f)

    def browse(self):
        from tkinter import filedialog
        self.choose(filedialog.askopenfilename, filetypes=[("All files", "*")])

    def browse_folder(self):
        from tkinter import filedialog
        self.choose(filedialog.askdirectory)

    def fill(self):
        """The menu, new each time it opens: another start window may have added to it."""
        self.menu.delete(0, "end")
        for f in last():
            if Path(f).exists():
                self.menu.add_command(label=named(f), command=lambda f=f: self.text["file"].set(f))
        if self.menu.index("end") is not None:
            self.menu.add_separator()
        self.menu.add_command(label="Forget all", command=self.forget)

    def forget(self):
        LAST.unlink(missing_ok=True)
        self.buttons["last"].configure(state="disabled")

    def say(self, text, wrong=False):
        self.status.configure(text=text, foreground=RED if wrong else GREY)

    def known(self):
        g = {k: v.get().strip() for k, v in self.text.items() if v.get().strip()}
        return dict(g, file=os.path.expanduser(g["file"])) if "file" in g else g

    def edited(self, *_):
        g = self.known()
        for a in recipes.FLAT:
            for w in self.rows[a.key]:
                w.grid() if a.needed(g) else w.grid_remove()
        self.draw_soon()
        why = recipes.wrong(self.recipe, recipes.DESIGN, g["file"], g) if g.get("file") else ""
        for n in JOBS:                                                                      # without a design each job asks for its own
            r = recipes.RECIPES[n]
            no = "file" in {a.key for a in r.asks} and g.get("file") and recipes.wrong(r, recipes.DESIGN, g["file"], g)
            for b in (n, n + " form"):
                if b in self.buttons:
                    self.buttons[b].configure(state="disabled" if no else "normal")
        if g.get("file") and not why:
            import browse
            self.buttons["browse"].configure(state="normal" if browse.folders(g["file"]) else "disabled")
        self.say(why or ("Grey: that job cannot take this kind of file, or there is nothing to browse yet." if any(str(self.buttons[n].cget("state")) == "disabled" for n in JOBS) else ""), bool(why))

    def command(self, name, form=False):
        """The words behind `rfsolve`. Only the form takes the answers for a drawing."""
        g, r = self.known(), recipes.RECIPES[name]
        file = [str(Path(g["file"]).resolve())] if g.get("file") and "file" in {a.key for a in r.asks} else []
        if not file or name in recipes.OPENS:
            return ["do", name, *file, *([] if name in recipes.OPENS else ["--form" if form else "--window"])]
        flat = {a.key: g.get(a.key, "") if a.needed(g) else "" for a in recipes.FLAT}
        return ["do", name, *file, "--form" if form or any(flat.values()) else "--window", *recipes.drawing(flat)]

    def start(self, name, form=False):
        c, file = self.command(name, form), self.known().get("file")
        folder = (Path(file) if Path(file).is_dir() else Path(file).resolve().parent) if file else Path.cwd()       # where files without a path go: started from a menu, here is the home folder
        if file and not recipes.wrong(self.recipe, recipes.DESIGN, file, self.known()):
            remember(file)
            self.buttons["last"].configure(state="normal" if last() else "disabled")
        said = tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace")
        self.started.append((name, subprocess.Popen([sys.executable, str(HERE / "main.py"), *c], cwd=folder, stdin=subprocess.DEVNULL, stdout=said, stderr=said, env=dict(os.environ, PYTHONUTF8="1"), start_new_session=True), said))
        self.say("Opening: rfsolve %s" % shlex.join(c))
        if len(self.started) == 1:
            self.root.after(300, self.watch)

    def watch(self):
        """Say it if a window could not open. Its own messages are in itself."""
        for job in [j for j in self.started if j[1].poll() is not None]:
            self.started.remove(job)
            name, p, said = job
            with said:
                said.seek(0)
                lines = [x for x in said.read().splitlines() if x.strip()]
            if p.returncode > 0:
                self.say("%s: %s" % (name.capitalize(), lines[-1] if lines else "ended with status %d" % p.returncode), True)
        if self.started:
            self.root.after(300, self.watch)

    def close(self):
        self.close_preview()
        self.root.destroy()


def main(file=None):
    try:
        import tkinter as tk
    except ImportError:
        raise SystemExit("The window needs Tk. On Debian and Ubuntu: sudo apt install python3-tk. `rfsolve do` lists the jobs without it.")
    try:
        root = tk.Tk(className="rfsolve")
    except tk.TclError as e:
        raise SystemExit("No window can be opened here (%s). `rfsolve do` lists the jobs without one." % e)
    root.geometry("%dx%d" % (min(1240, root.winfo_screenwidth() - 60), min(700, root.winfo_screenheight() - 100)))
    Window(root, file)
    root.mainloop()
