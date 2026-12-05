#!/usr/bin/env python3
"""NEXUS — Personal Command Center. Your world, in one place."""
import sys

if sys.version_info < (3, 10):
    sys.exit("NEXUS needs Python 3.10 or newer.")

try:
    from nexus.app import main
except ImportError as e:  # pragma: no cover
    sys.exit(f"NEXUS is missing a dependency ({e.name}). Run ./install.sh first.")

if __name__ == "__main__":
    sys.exit(main())
