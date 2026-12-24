#!/usr/bin/env python3
"""Read-only Genesis VM snapshot navigation. It never mutates or executes a VM."""

import argparse
import json
from pathlib import Path
import re
import sys

MAX_REPORT = 32 * 1024 * 1024
MAX_EVENTS = 4096
MAX_CELLS = 65536
MAX_STACK = 4096
MAX_LOCALS = 4096
MAX_ARGS = 16
MAX_DEPTH = 32
MAX_FUEL = 1_000_000
I64_MIN, I64_MAX = -(1 << 63), (1 << 63) - 1
NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9]{0,127}\Z")
DECIMAL = re.compile(r"(?:0|-?[1-9][0-9]{0,18})\Z")


class TraceError(ValueError):
    """An invalid report or unavailable snapshot."""


def require(condition, message):
    if not condition:
        raise TraceError(message)


def integer(value, maximum, field, minimum=0):
    require(type(value) is int and minimum <= value <= maximum,
            f"invalid {field}")
    return value


def i64(value, field):
    require(type(value) is str and DECIMAL.fullmatch(value) is not None,
            f"invalid canonical i64 in {field}")
    require(I64_MIN <= int(value) <= I64_MAX, f"i64 out of range in {field}")
    return value


def text(value, field, limit=1024):
    require(type(value) is str and 0 < len(value) <= limit and value.isprintable(),
            f"invalid {field}")
    return value


def name(value, field):
    require(type(value) is str and NAME.fullmatch(value) is not None,
            f"invalid {field}")
    return value


def fields(obj, required, optional=()):
    require(type(obj) is dict, "expected JSON object")
    keys = set(obj)
    require(set(required) <= keys <= set(required) | set(optional),
            f"unexpected or missing fields: {sorted(keys ^ set(required))}")


def vector(values, limit, field):
    require(type(values) is list and len(values) <= limit, f"invalid {field}")
    for value in values:
        i64(value, field)


def position(obj):
    name(obj["function"], "function")
    integer(obj["pc"], MAX_STACK - 1, "pc")
    span = obj["span"]
    require(type(span) is list and len(span) == 2, "invalid span")
    integer(span[0], 65535, "span start")
    integer(span[1], 65536, "span end", span[0] + 1)


def typed_cell(cell, field):
    require(type(cell) is dict and len(cell) == 1, f"invalid typed {field} cell")
    if "int" in cell:
        i64(cell["int"], f"{field} int")
    else:
        require("bool" in cell and type(cell["bool"]) is bool, f"invalid {field} Boolean")


def typed_vector(values, limit, field):
    require(type(values) is list and len(values) <= limit, f"invalid {field}")
    for cell in values:
        typed_cell(cell, field)


def event(obj, typed=False):
    fields(obj, ("function", "pc", "span", "op", "phase", "depth", "fuel_used", "stack", "locals"), ("args",))
    position(obj)
    op = text(obj["op"], "op", 128)
    if typed and op in ("Bool(true)","Bool(false)","Not"):
        pass
    elif op not in ("Add", "Sub", "Mul", "Div", "Rem", "Neg", "BitAnd", "BitOr", "BitXor", "BitNot", "Shl", "Shr", "Eq", "Ne", "Lt", "Le", "Gt", "Ge", "Ret"):
        match = re.fullmatch(r"(Const|Arg|Bind|Local|Call|BranchFalse)\(([^()]+)\)", op)
        require(match is not None, "invalid IR op")
        tag, num = match.groups()
        if tag == "Const":
            i64(num, "Const")
        else:
            require(re.fullmatch(r"(?:0|[1-9][0-9]{0,3})", num) is not None, "invalid op index")
            limit = MAX_ARGS - 1 if tag == "Arg" else 127 if tag == "Call" else MAX_STACK - 1
            integer(int(num), limit, "op index")
    require(obj["phase"] in ("before", "after"), "unknown event phase")
    integer(obj["depth"], MAX_DEPTH, "depth", 1)
    integer(obj["fuel_used"], MAX_FUEL, "fuel_used")
    stack = obj["stack"]
    require(type(stack) is list and len(stack) <= MAX_STACK, "invalid stack")
    for cell in stack:
        require(type(cell) is dict and len(cell) == 1, "invalid typed stack cell")
        if "int" in cell:
            i64(cell["int"], "stack int")
        else:
            require("bool" in cell and type(cell["bool"]) is bool, "invalid stack Boolean")
    vector_fn = typed_vector if typed else vector
    vector_fn(obj["locals"], MAX_LOCALS, "locals")
    if "args" in obj:
        vector_fn(obj["args"], MAX_ARGS, "args")


def unique_pairs(pairs):
    obj = {}
    for k, v in pairs:
        require(k not in obj, f"duplicate key: {k}")
        obj[k] = v
    return obj


class Timeline:
    def __init__(self, report):
        fields(report, ("profile", "outcome", "fuel_used", "trace_truncated", "trace"), ("value", "trap"))
        require(report["profile"] in ("genesis-vm-v1", "genesis-typed-vm-v1"), "unsupported VM report profile")
        self.typed = report["profile"] == "genesis-typed-vm-v1"
        require(report["outcome"] in ("returned", "trapped"), "invalid VM outcome")
        if report["outcome"] == "returned":
            require("value" in report and "trap" not in report, "returned outcome requires value only")
            if self.typed:
                typed_cell(report["value"], "return value")
            else:
                i64(report["value"], "return value")
        else:
            require("trap" in report and "value" not in report, "trapped outcome requires trap only")
            trap = report["trap"]
            fields(trap, ("kind", "function", "pc", "span"))
            require(trap["kind"] in ("overflow", "division_by_zero", "invalid_shift", "fuel_exhausted"), "invalid trap kind")
            position(trap)
        integer(report["fuel_used"], MAX_FUEL, "report fuel_used")
        require(type(report["trace_truncated"]) is bool, "invalid trace_truncated flag")
        trace = report["trace"]
        require(type(trace) is list and len(trace) <= MAX_EVENTS, "invalid trace list")
        last = 0
        cells = 0
        for obj in trace:
            event(obj, self.typed)
            require(last <= obj["fuel_used"] <= report["fuel_used"], "non-monotonic event fuel_used")
            last = obj["fuel_used"]
            cells += len(obj["stack"]) + len(obj["locals"]) + len(obj.get("args", []))
            require(cells <= MAX_CELLS, "trace cell bound exceeded")
        self.report = report
        self.trace = trace
        self.index = 0 if trace else None

    @classmethod
    def load(cls, path):
        require(Path(path).is_file(), "expected a regular JSON report file")
        with open(path, "rb") as handle:
            raw = handle.read(MAX_REPORT + 1)
        require(len(raw) <= MAX_REPORT, "report exceeds 32 MiB")
        try:
            obj = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs,
                             parse_constant=lambda x: (_ for _ in ()).throw(TraceError(f"invalid JSON constant {x}")))
            return cls(obj)
        except (UnicodeError, RecursionError, ValueError, TypeError) as err:
            raise TraceError(f"invalid trace report: {err}") from err

    def move(self, index):
        require(type(index) is int and 0 <= index < len(self.trace),
                "snapshot unavailable (end of recorded trace; no event invented)")
        self.index = index
        return self.trace[index]

    def step(self):
        require(self.index is not None, "no recorded snapshots")
        return self.move(self.index + 1)

    def back(self):
        require(self.index is not None, "no recorded snapshots")
        return self.move(self.index - 1)

    def find(self, function, pc, occurrence=0, phase=None):
        name(function, "function")
        integer(pc, MAX_STACK - 1, "pc")
        integer(occurrence, MAX_EVENTS - 1, "occurrence")
        require(phase is None or phase in ("before", "after"), "invalid phase")
        found = [i for i, ev in enumerate(self.trace) if ev["function"] == function and
                 ev["pc"] == pc and (phase is None or ev["phase"] == phase)]
        require(occurrence < len(found), "matching recorded snapshot unavailable")
        return self.move(found[occurrence])

    @staticmethod
    def format_cell(cell):
        return f"i64:{cell['int']}" if "int" in cell else f"bool:{str(cell['bool']).lower()}"

    def render(self):
        truncation = " (TRUNCATED; only recorded prefix is available)" if self.report["trace_truncated"] else ""
        header = f"Genesis Time Machine | {len(self.trace)} snapshots{truncation} | outcome: {self.report['outcome']}"
        if self.report["outcome"] == "returned":
            value = self.report['value']
            header += f" ({self.format_cell(value) if self.typed else value})"
        else:
            trap = self.report["trap"]
            header += f" ({trap['kind']} at {trap['function']} pc={trap['pc']})"
        if self.index is None:
            return header + "\nNo recorded snapshots."
        ev = self.trace[self.index]
        stack = [self.format_cell(x) for x in ev["stack"]]
        locals_text = [self.format_cell(x) for x in ev["locals"]] if self.typed else ev["locals"]
        rows = [header, f"event {self.index} | {ev['function']} pc={ev['pc']} {ev['phase']} | {ev['op']}",
                f"source bytes {ev['span'][0]}..{ev['span'][1]} | depth={ev['depth']} | fuel={ev['fuel_used']}",
                "stack: [" + ", ".join(stack) + "]", "locals: [" + ", ".join(locals_text) + "]"]
        if "args" in ev:
            args_text = [self.format_cell(x) for x in ev["args"]] if self.typed else ev["args"]
            rows.append("args: [" + ", ".join(args_text) + "]")
        return "\n".join(rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("show", "step", "back", "find"):
        command = sub.add_parser(action)
        command.add_argument("file", type=Path)
        if action != "find":
            command.add_argument("--at", type=int, default=0, help="starting snapshot index")
        else:
            command.add_argument("--function", required=True)
            command.add_argument("--pc", type=int, required=True)
            command.add_argument("--occurrence", type=int, default=0)
            command.add_argument("--phase", choices=("before", "after"))
    args = parser.parse_args(argv)
    try:
        timeline = Timeline.load(args.file)
        if args.action == "find":
            timeline.find(args.function, args.pc, args.occurrence, args.phase)
        else:
            if timeline.trace or args.at != 0:
                timeline.move(args.at)
            if args.action == "step":
                timeline.step()
            elif args.action == "back":
                timeline.back()
        print(timeline.render())
        return 0
    except (TraceError, OSError) as exc:
        print(f"Time Machine: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
