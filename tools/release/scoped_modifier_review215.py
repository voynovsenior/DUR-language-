#!/usr/bin/env python3
"""Compare ADR 0020's scoped function modifier language with the real front end."""
import argparse
import itertools
import json
from pathlib import Path
import subprocess
import tempfile


def expected(words):
    """First violated cardinality, independent of the order of the two slots."""
    seen = set()
    for word in words:
        slot = "purity" if word == "pure" else "visibility"
        if slot in seen:
            return ("duplicate pure modifier" if slot == "purity"
                    else "duplicate or conflicting visibility modifier")
        seen.add(slot)
    return None


def run(compiler):
    grammar = (Path(__file__).resolve().parents[2] / "specifications/GRAMMAR.ebnf").read_text()
    # This is explicitly a drift review. If the umbrella production is revised,
    # revisit the interpretation rather than reporting the old mismatch forever.
    productions = {" ".join(line.split()) for line in grammar.splitlines()}
    for rule in ('module = "module", path, ";" ;',
                 'function = { modifier }, type, identifier, [ generics ], "(", [ parameters ], ")", block ;',
                 'modifier = "pub" | "private" | "pure" | "async" | "deterministic" ;'):
        if rule not in productions:
            raise ValueError(f"grammar changed; review witness mapping for {rule}")
    accepted = rejected = 0
    with tempfile.TemporaryDirectory(prefix="dur-modifiers-") as tmp:
        path = Path(tmp) / "main.dur"
        for size in range(4):
            for words in itertools.product(("pub", "private", "pure"), repeat=size):
                prefix = " ".join(words)
                # Use a helper: public main is independently forbidden.
                path.write_text(f"module app scoped; {prefix} int helper(){{return 42;}} "
                                "int main(){return helper();}\n", encoding="utf-8")
                result = subprocess.run([compiler, "check", path.name], cwd=tmp,
                                        capture_output=True, timeout=15)
                reason = expected(words)
                if reason is None:
                    if (result.returncode, result.stdout, result.stderr) != (0, b"OK\n", b""):
                        raise ValueError(f"{words}: expected acceptance; {result!r}")
                    accepted += 1
                else:
                    if result.returncode != 1 or result.stdout or reason.encode() not in result.stderr:
                        raise ValueError(f"{words}: expected {reason!r}; {result!r}")
                    rejected += 1
    return {"scope": "ADR-0020 scoped ordinary function prefixes through length three",
            "accepted": accepted, "rejected": rejected, "stable_evidence": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.compiler.resolve(strict=True)), sort_keys=True))
    except (ValueError, OSError, subprocess.SubprocessError) as err:
        parser.exit(1, f"scoped modifier review failed: {err}\n")
