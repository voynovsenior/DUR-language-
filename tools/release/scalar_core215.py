#!/usr/bin/env python3
"""Verify the explicitly partial scalar core, not the full stable specification."""
import sys

from native_draft215 import main


if __name__ == "__main__":
    sys.exit(main("scalar-core"))
