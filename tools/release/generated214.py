#!/usr/bin/env python3
"""Bounded deterministic generative testing of the scalar DUR check-json entry point.

Seed, size and trial index fully reproduce every input. This tests static behavior
and parser response contracts; it is not a security audit or completeness claim.
"""
import argparse
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile

import spec214


def expression(rng, ty, depth):
    if depth == 0:
        return (rng.choice(("true", "false", "flag")) if ty == "bool"
                else rng.choice(("x", "y", "0", "1", "2", "7", "9")))
    if ty == "int":
        return "(" + expression(rng, "int", depth - 1) + rng.choice((" + ", " - ", " * ")) + expression(rng, "int", depth - 1) + ")"
    if rng.randrange(3) == 0:
        return "(!" + expression(rng, "bool", depth - 1) + ")"
    domain = rng.choice(("int", "bool"))
    op = rng.choice(("<", "==", "!=") if domain == "int" else ("&&", "||", "=="))
    return "(" + expression(rng, domain, depth - 1) + " " + op + " " + expression(rng, domain, depth - 1) + ")"


def trials(seed, count):
    rng = random.Random(seed)
    for i in range(count):
        ty = rng.choice(("bool", "int"))
        rhs = expression(rng, ty, rng.randint(1, 4))
        pre = "int main() { int x = 5; int y = 8; bool flag = true; "
        rest = " value = " + rhs + "; return 17; }"
        normal = pre + ty + rest
        # The same expression is required to type-check in one type and fail at the other.
        yield i, "valid", normal
        yield i, "wrong-type", pre + ("bool" if ty == "int" else "int") + rest
        yield i, "unclosed-block", normal[:-1]
        # Bounded insertion/deletion with no predetermined semantic oracle. Only ordinary
        # success/rejection with consistent JSON is acceptable. A timeout is a failed case.
        pos = rng.randrange(len(normal))
        edited = (normal[:pos] + normal[pos+1:] if rng.randrange(2)
                  else normal[:pos] + rng.choice("(){}=;?*!_") + normal[pos:])
        yield i, "syntax-mutation", edited


def inspect(out, category):
    spec214.demand(not out.stderr, "unexpected checker stderr: " + out.stderr[:200])
    report = spec214.legacy.parse(out.stdout)
    spec214.demand(isinstance(report, dict) and type(report.get("ok")) is bool,
                   "expected a checker result with Boolean ok")
    if report["ok"]:
        spec214.demand(out.returncode == 0 and report.get("diagnostic", True) is None, "malformed success")
    else:
        d = report.get("diagnostic")
        spec214.demand(out.returncode == 1 and isinstance(d, dict) and d.get("severity") == "error"
                       and isinstance(d.get("message"), str) and d["message"].strip(), "malformed rejection")
    wanted = {"valid": True, "wrong-type": False, "unclosed-block": False, "syntax-mutation": None}[category]
    spec214.demand(wanted is None or report["ok"] is wanted, f"category={category}: unexpected result: {report}")
    return report["ok"]


def main(args=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--compiler", required=True, type=Path)
    cli.add_argument("--seed", type=int, default=214)
    cli.add_argument("--trials", type=int, default=64)
    cli.add_argument("--suite", choices=("2.1.4-dev", "2.1.5-dev"), default="2.1.4-dev")
    opt = cli.parse_args(args)
    if not (1 <= opt.trials <= 4096 and 0 <= opt.seed < 2**32):
        cli.error("--trials must be 1..4096 and --seed must be an unsigned 32-bit integer")
    try:
        tool = opt.compiler.resolve(strict=True)
        with tempfile.TemporaryDirectory(prefix="dur214-generated-") as tmp:
            root = Path(tmp)
            env = dict(os.environ)
            for name in ("DUR_NET_ADDR", "DUR_STORAGE_ROOT"):
                env.pop(name, None)
            version = spec214.invoke([tool, "--version"], root, env)
            spec214.demand(version.returncode == 0 and version.stdout.strip() == "DUR Next " + opt.suite,
                           "wrong compiler version")
            accepted = rejected = 0
            src = root / "typed.dur"
            for index, category, code in trials(opt.seed, opt.trials):
                src.write_text(code, encoding="utf-8")
                try:
                    yes = inspect(spec214.invoke([tool, "check-json", src], root, env, 10), category)
                except (ValueError, OSError, subprocess.SubprocessError) as err:
                    print(json.dumps({"passed":False, "seed":opt.seed, "trial":index, "kind":category,
                                      "source":code, "error":str(err)}))
                    return 1
                accepted += int(yes)
                rejected += int(not yes)
        print(json.dumps({"passed":True, "seed":opt.seed, "trials":opt.trials, "inputs":accepted+rejected,
                          "accepted":accepted, "rejected":rejected}))
        return 0
    except (ValueError, OSError, subprocess.SubprocessError) as err:
        print(json.dumps({"passed":False, "setup_error":str(err)}))
        return 2

if __name__ == "__main__":
    sys.exit(main())
