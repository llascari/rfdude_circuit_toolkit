"""The command that a window runs, in words that somebody can copy, change and learn from. All windows show it, and all take it from here.

A window gives its command a settings file, because that holds everything. Here the same is said with options. It is read again as the command reads it, and if it would not be exactly the same,
the line names the settings file.
"""
from pathlib import Path

import recipes
import study
import sweep

ONLY_STUDY = ("box", "corners", "random", "distribution", "seed", "close_gaps", "allow_gaps")          # `rfsolve sweep` has no option for these


class Line:
    """The line itself, with a button to copy it. Grid `frame`. script: gives the commands for a Python script, and then there is a button for that too; say: where the window tells something."""
    def __init__(self, parent, label="The command", script=None, say=None):
        import tkinter as tk
        from tkinter import ttk
        self.frame, self.text = ttk.Frame(parent), tk.StringVar(parent)
        self.frame.columnconfigure(1, weight=1)
        ttk.Label(self.frame, text=label).grid(row=0, column=0, padx=(0, 6))
        ttk.Entry(self.frame, textvariable=self.text, state="readonly").grid(row=0, column=1, sticky="ew")
        self.copy = ttk.Button(self.frame, text="Copy", width=6, command=lambda: copy(parent, self.text.get()))
        self.copy.grid(row=0, column=2, padx=(6, 0))
        self.script, self.say, self.parent = script, say, parent
        if script:
            self.python = ttk.Button(self.frame, text="Python script …", command=self.save)
            self.python.grid(row=0, column=3, padx=(6, 0))
            self.text.trace_add("write", lambda *_: self.python.configure(state="normal" if self.text.get() else "disabled"))
            self.python.configure(state="disabled")

    def show(self, words):
        self.text.set(recipes.shown([str(w) for w in words]) if words else "")
        self.copy.configure(state="normal" if words else "disabled")


    def save(self, file=None):
        """This job as a Python script. file: in place of the question where to."""
        import job_script
        try:
            commands = self.script()
            near = job_script.proposed(commands[0][1])
            if not file:
                from tkinter import filedialog
                file = filedialog.asksaveasfilename(parent=self.parent, title="This job as a Python script", initialdir=str(near.parent), initialfile=near.name, defaultextension=".py", filetypes=[("Python", "*.py")])
            if file:
                self.say("Written: %s. To run it: python %s" % ((f := job_script.write(commands, file, force=True)), f.name))       # the dialog asked before it writes over a file
        except (SystemExit, OSError) as e:
            self.say(str(e), True)


def copy(widget, text):
    widget.clipboard_clear()
    widget.clipboard_append(text)


def option(name, value):
    """One that begins with a minus is tied to its option, or it would look like an option itself."""
    return ["%s=%s" % (name, value)] if str(value).startswith("-") else [name, str(value)]


def chosen(s, kind):
    """{name: text} of what is switched on."""
    part, key = ("sweep", "values") if kind == "sweep" else ("tolerance", "plus_minus")
    return {n: str(v[key]).replace(" ", "") for n, v in s[part].items() if v["on"]}


def same(a, b, kind):
    plain = lambda s: {k: v for k, v in s.items() if k not in ("tolerance", "sweep")}
    return plain(a) == plain(b) and chosen(a, kind) == chosen(b, kind)


def of_study(kind, target, s, out, usual, band=None):
    """The words behind `rfsolve` for a study or sweep. s: its settings. usual: the output folder that the command takes by itself. band: of circuit.toml."""
    tool, file = sweep if kind == "sweep" else study, Path(target) / (kind + ".toml")
    file = file if file.exists() else None                                                       # the command takes it by itself
    own = tool.settings(file)
    own["band"] = own["band"] or band
    words, typed = [kind, target], {}
    if s["band"] != own["band"]:
        typed["band"] = s["band"]
        words += option("--band", s["band"])
    name, mine, there = "vary" if kind == "sweep" else "tolerance", chosen(s, kind), chosen(own, kind)
    new = ["%s=%s" % (n, v) for n, v in mine.items() if there.get(n) != v]
    for x in new:
        words += option("--" + name, x)
    typed[name] = new
    if set(there) - set(mine):
        typed["only"] = list(mine)
        words += ["--only", ",".join(mine)]
    for k in (*study.KEYS, *(["grid"] if kind == "sweep" else [])):
        if k == "band" or s[k] == own[k] or kind == "sweep" and k in ONLY_STUDY:
            continue
        typed[k], flag = s[k], k.replace("_", "-")
        if isinstance(s[k], bool):
            words.append("--" + flag if s[k] else "--no-" + flag)
        else:
            words += option("--" + flag, ",".join("%g" % x if isinstance(x, float) else x for x in s[k]) if isinstance(s[k], list) else s[k])
    try:
        again = tool.settings(file, **typed)
        again["band"] = again["band"] or band
        exact = same(again, s, kind)
    except SystemExit:
        exact = False
    if not exact:
        words = [kind, target, "--settings", Path(out) / (kind + ".toml")]
    return words + ([] if Path(out) == Path(usual) else ["--out", out])


def of_convert(job, files, file):
    """The words for a job of `rfsolve convert`. files: all its designs. file: the job file, for answers that differ between them."""
    if not job["inputs"] or not job["to"]:
        return []
    rules = job["answer"]
    if rules and (len(rules) > 1 or set(rules[0]["files"]) != set(files)):
        return ["convert", file]
    words = ["convert", *job["inputs"], "--to", ",".join(job["to"]), "--out", job["out"]]
    words += ["--allow", ",".join(job["allow"])] if job["allow"] else []
    words += ["--minutes", "%g" % job["minutes"]] if job["minutes"] != 5 else []
    for k, v in (rules[0] if rules else {}).items():
        if k != "files":
            for x in v if isinstance(v, list) else [v]:
                words += option("--" + k, str(x).replace(" ", "") if k in ("height", "copper", "band", "port") else x)
    return words
