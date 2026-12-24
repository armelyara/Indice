"""
__main__.py -- entry point for `python -m indice` and the PyInstaller bundle.

When frozen (the Mac .app) is launched with no arguments, default to the desktop
window; otherwise behave exactly like the `indice` CLI.
"""
import sys

from indice.cli import main

if __name__ == "__main__":
    argv = sys.argv[1:]
    if getattr(sys, "frozen", False) and not argv:
        argv = ["app"]
    sys.exit(main(argv))
