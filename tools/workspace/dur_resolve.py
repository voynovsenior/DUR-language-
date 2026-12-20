#!/usr/bin/env python3
"""Resolve bounded version requirements from an explicitly pinned offline DUR index."""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import sys

from dur_workspace import (VERSION, check_pin, external_package, identifier, keys, node,
                           object_pairs, pin_bytes, read, require, snapshot)

MAX_PACKAGES = 64
MAX_VERSIONS = 32
MAX_STATES = 8192
MAX_READ_BYTES = 64 * 1024 * 1024


def version(text):
    require(isinstance(text, str) and len(text) <= 29 and VERSION.fullmatch(text),
            f"invalid stable semantic version: {text!r}")
    segments = text.split(".")
    require(all(len(s) <= 9 for s in segments), f"version component too long: {text!r}")
    return tuple(map(int, segments))


@dataclass(frozen=True)
class Range:
    low: tuple
    high: tuple | None

    def includes(self, value):
        return value == self.low if self.high is None else self.low <= value < self.high


def requirement(value):
    require(isinstance(value, str) and len(value) <= 64, "invalid version requirement")
    if value.startswith("^"):
        lower = version(value[1:])
        a, b, c = lower
        upper = (a + 1, 0, 0) if a else ((0, b + 1, 0) if b else (0, 0, c + 1))
        return Range(lower, upper)
    if value.startswith(">="):
        pair = value.split(" ")
        require(len(pair) == 2 and pair[1].startswith("<"), "expected '>=X.Y.Z <A.B.C'")
        low, high = version(pair[0][2:]), version(pair[1][1:])
        require(low < high, "empty version interval")
        return Range(low, high)
    return Range(version(value.removeprefix("=")), None)


def registry(path, pin):
    check_pin(pin, "offline index")
    raw = read(path, 1024 * 1024)
    require(pin_bytes(raw) == pin, "offline index pin mismatch")
    v = json.loads(raw.decode("utf-8"), object_pairs_hook=object_pairs)
    keys(v, "format packages", "offline index")
    require(v["format"] == "dur-offline-index/1", "unknown offline index format")
    packages = v["packages"]
    require(isinstance(packages, dict) and len(packages) < MAX_PACKAGES, "offline index package limit")
    result = {}
    for name, entries in packages.items():
        require(identifier(name), f"invalid indexed package: {name!r}")
        require(isinstance(entries, dict) and 1 <= len(entries) <= MAX_VERSIONS,
                f"offline index version limit for {name}")
        values = []
        for label, digest in entries.items():
            check_pin(digest, f"{name}@{label}")
            values.append((version(label), label, digest))
        result[name] = sorted(values, reverse=True)
    return result


def closes_cycle(name, dependencies, selected_edges):
    """Only edges from fixed versions can prove the branch impossible."""
    pending = list(dependencies)
    seen = set()
    while pending:
        dep = pending.pop()
        if dep == name:
            return True
        if dep not in seen:
            seen.add(dep)
            pending.extend(selected_edges.get(dep, ()))
    return False


class Solver:
    def __init__(self, root, index, app):
        self.root, self.index, self.app = root, index, app
        self.local = {}
        self.read_bytes = 0
        self.states = 0

    def dependencies(self, name, candidate):
        _, label, pin = candidate
        key = name, label
        if key not in self.local:
            obj, _filename, raw = external_package(self.root, name, label, pin)
            self.read_bytes += len(raw)
            require(self.read_bytes <= MAX_READ_BYTES, "offline resolver source metadata budget exceeded")
            deps = obj["dependencies"]
            require(isinstance(deps, dict) and len(deps) < MAX_PACKAGES, "invalid package dependency list")
            for dep, value in deps.items():
                require(identifier(dep), f"invalid dependency name: {dep!r}")
                version(value)  # Existing pinned source objects use exact transitive requirements.
            self.local[key] = deps
        return self.local[key]

    def acyclic(self, selected):
        active, visited = set(), set()
        def visit(name):
            if name in active:
                return False
            if name in visited:
                return True
            active.add(name)
            success = all(visit(dep) for dep in self.dependencies(name, selected[name]))
            active.remove(name)
            visited.add(name)
            return success
        return all(visit(name) for name in sorted(selected))

    def solve(self, selected, needed, selected_edges):
        self.states += 1
        require(self.states <= MAX_STATES, "offline resolver state budget exceeded")
        if self.app in needed or len(needed) >= MAX_PACKAGES:
            return None
        for name, choice in selected.items():
            if not all(rule.includes(choice[0]) for rule in needed[name]):
                return None
        pending = set(needed) - set(selected)
        if not pending:
            return selected if self.acyclic(selected) else None
        name = min(pending)
        choices = ()
        # A pinned index has all available versions. No package object can
        # make a currently impossible requirement possible deeper in search.
        # Keep the existing package order and version preference for success.
        for other in sorted(pending):
            candidates = self.index.get(other, ())
            rules = needed[other]
            if other == name:
                choices = [candidate for candidate in candidates
                           if all(rule.includes(candidate[0]) for rule in rules)]
                possible = bool(choices)
            else:
                possible = any(all(rule.includes(candidate[0]) for rule in rules)
                               for candidate in candidates)
            if not possible:
                return None
        for choice in choices:
            dependencies = self.dependencies(name, choice)
            if closes_cycle(name, dependencies, selected_edges):
                continue
            next_needed = {dep: list(rules) for dep, rules in needed.items()}
            for dep, label in dependencies.items():
                next_needed.setdefault(dep, []).append(Range(version(label), None))
            decision = self.solve(
                {**selected, name: choice}, next_needed,
                {**selected_edges, name: tuple(dependencies)},
            )
            if decision is not None:
                return decision
        return None


def resolve(root, needs_path, index_path, index_pin):
    node(root, True)
    manifest = json.loads(read(needs_path, 65536).decode("utf-8"), object_pairs_hook=object_pairs)
    keys(manifest, "format root version path sources dependencies", "workspace requirements")
    require(manifest["format"] == "dur-requirements/1", "invalid requirements format")
    app = manifest["root"]
    require(identifier(app), "invalid root package")
    version(manifest["version"])
    wanted = manifest["dependencies"]
    require(isinstance(wanted, dict) and len(wanted) < MAX_PACKAGES, "invalid root dependencies")
    for name in wanted:
        require(identifier(name) and name != app, f"invalid direct dependency: {name!r}")
    solver = Solver(root, registry(index_path, index_pin), app)
    selected = solver.solve({}, {name: [requirement(value)] for name, value in wanted.items()}, {})
    require(selected is not None, "no compatible acyclic solution in the pinned offline index")
    packages = {name: {"pin": row[2], "version": row[1]} for name, row in sorted(selected.items())}
    packages[app] = {
        "path": manifest["path"], "version": manifest["version"], "sources": manifest["sources"],
        "dependencies": {name: selected[name][1] for name in sorted(wanted)},
    }
    resolved = {"format": 3, "root": app, "packages": packages}
    # Reuse the existing strict source, total-byte, and lock graph validator.
    snapshot(root, configuration=resolved)
    # The source list is an inventory, not module evaluation order. Canonicalize
    # only after validation, without dropping duplicates or coercing bad types.
    packages[app]["sources"] = sorted(manifest["sources"])
    return resolved


def cli():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--requirements", type=Path, required=True)
    p.add_argument("--index", type=Path, required=True)
    p.add_argument("--index-pin", required=True)
    a = p.parse_args()
    try:
        resolved = resolve(a.root.absolute(), a.requirements, a.index, a.index_pin)
    except (OSError, ValueError, RecursionError) as err:
        print(f"DUR offline resolver: {err}", file=sys.stderr)
        return 1
    # This stream is also direct input to dur_workspace.py, not terminal prose.
    sys.stdout.buffer.write((json.dumps(resolved, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
