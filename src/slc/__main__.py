"""Frozen-friendly entry point (no relative imports)."""
import sys

from slc.cli import main

if __name__ == "__main__":
    sys.exit(main())
