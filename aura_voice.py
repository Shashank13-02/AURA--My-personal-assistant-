"""Compatibility launcher for the modular AURA voice interface."""

import sys

from aura.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["--voice", *sys.argv[1:]]))
