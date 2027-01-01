"""No run ends by accident: the one question before a run is stopped, for all windows. The safe answer is the one that Enter, Escape and closing the question give."""
KEEP, AFTER, NOW = "keep", "after", "now"


def ask(root, lost, after=False):
    """KEEP, AFTER (the case that is being solved) or NOW. lost: what stopping costs. To stop at once takes a tick and a click."""
    import tkinter as tk
    from tkinter import ttk
    w, answer = tk.Toplevel(root), [KEEP]
    w.title("Stop the run?")
    w.transient(root)
    w.resizable(False, False)
    f = ttk.Frame(w, padding=16)
    f.pack()
    ttk.Label(f, text="The run is still working.", font=("TkDefaultFont", 11, "bold")).pack(anchor="w")
    ttk.Label(f, text=lost, wraplength=440, justify="left").pack(anchor="w", pady=(6, 10))
    sure = tk.BooleanVar(w)

    def give(x):
        answer[0] = x
        w.destroy()
    tick = ttk.Checkbutton(f, text="Yes, give up what is being solved now", variable=sure, command=lambda: now.configure(state="normal" if sure.get() else "disabled"))
    tick.pack(anchor="w", pady=(0, 12))
    row = ttk.Frame(f)
    row.pack(anchor="e")
    keep = ttk.Button(row, text="Keep running", command=lambda: give(KEEP), default="active")
    now = ttk.Button(row, text="Stop now", command=lambda: give(NOW), state="disabled")
    now.pack(side="left", padx=(0, 20))
    if after:
        ttk.Button(row, text="Stop after this case", command=lambda: give(AFTER)).pack(side="left", padx=(0, 8))
    keep.pack(side="left")
    for k in ("<Return>", "<KP_Enter>", "<Escape>"):
        w.bind(k, lambda e: give(KEEP))
    w.protocol("WM_DELETE_WINDOW", lambda: give(KEEP))
    w.parts = dict(keep=keep, now=now, tick=tick)
    w.wait_visibility()
    w.grab_set()
    keep.focus_set()
    root.wait_window(w)
    return answer[0]
