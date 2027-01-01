"""rfsolve as an installed package. The program itself is in core/, which runs from a copy of the repository in the same way."""
import os
import runpy
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def named():
    """The commands rf-solve, rf-translate and so on, by the name that was typed: `rfsolve do solve`. Their list: core/recipes.py."""
    sys.argv[1:1] = ["do", Path(sys.argv[0]).stem.removeprefix("rf-")]
    main()


def main():
    """The command `rfsolve`. Where `rfsolve install solvers` made the environment of the solvers, it runs there: some solvers are Python packages."""
    home = Path(os.environ.get("RFSOLVE_HOME", "~/.local/share/rfsolve")).expanduser() / "main"
    program, made, python = str(HERE / "core" / "main.py"), home / ".version", home / "bin" / "python"
    if os.name == "posix" and made.is_file() and made.read_text(encoding="utf-8").strip() != "convert" and python.exists() and Path(sys.prefix).resolve() != home.resolve():
        os.execve(python, [str(python), program, *sys.argv[1:]], {k: v for k, v in os.environ.items() if k != "PYTHONPATH"})
    if os.name == "nt" and not sys.flags.utf8_mode:            # else Windows reads and writes text in its own old code page
        raise SystemExit(subprocess.run([sys.executable, program, *sys.argv[1:]], env=dict(os.environ, PYTHONUTF8="1")).returncode)
    sys.argv[0] = "rfsolve"
    runpy.run_path(program, run_name="__main__")
