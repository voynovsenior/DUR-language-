"""Produce a tiny caller-seeded transaction and canonical input snapshot."""
import struct
import sys
from pathlib import Path


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: python3 examples/dur3_transaction.py NEW_DIRECTORY")
    directory = Path(sys.argv[1])
    directory.mkdir()
    u32 = lambda value: struct.pack("<I", value)
    i64 = lambda value: struct.pack("<q", value)

    # Given state [41, 7]: read first slot, add one, store, return.
    increment = (
        b"DUR3" + u32(2)
        + b"\x07" + u32(0)
        + b"\x01" + i64(1)
        + b"+" + u32(0) + u32(1)
        + b"\x08" + u32(0) + u32(2)
        + b"\x06" + u32(2)
        + b"\x00"
    )
    state = b"D3S1" + u32(2) + i64(41) + i64(7)
    for name, body in {"increment.durb": increment, "input.d3s": state}.items():
        with (directory / name).open("xb") as file:
            file.write(body)


if __name__ == "__main__":
    main()
