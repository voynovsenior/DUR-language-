#!/usr/bin/env python3
"""Check named-place loan acceptance, rejection and native output on one host.

Usage: python3 tools/release/check_named_loans214.py /absolute/path/to/dur-next
Requires rustc and the declared DUR host Cargo dependencies for the Bytes case.
This covers named int, bool, and Bytes, not general lifetime or projection rules.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

cases=[
('break_then_return', '''ref int inspect(mut ref int source, bool on) from source {
 mut int i=0; while(i<2){mut ref int inner=mut ref source; *inner=*inner+1;
 if(on){break;} i+=1; continue;} return ref source;
} int main(){mut int number=41; ref int observed=inspect(mut ref number,true);return *observed;}''','42'),
('call_reborrow_last_use','''int set(mut ref int x){*x=40;return 2;} int main(){mut int x=20; mut ref int p=mut ref x; *p=set(mut ref p)+*p;return x;}''','42'),
('mut_alias_let','''int main(){mut int x=40;mut ref int first=mut ref x;mut ref int next=first;*next=41;*first=*first+1;return x;}''','42'),
('shared_downgrade','''ref bool freeze(mut ref bool p, bool on) from p { mut ref bool q=p; if(on){*q=true;return ref q;}return ref p;}int main(){mut bool x=false;ref bool v=freeze(mut ref x,true);if(*v){return 42;}return 0;}''','42'),
('split_move_reinit','''int main(){mut own Bytes x=own_bytes(bytes_from_hex("01"));mut int i=0;while(i<2){own Bytes y=move x; x=own_bytes(bytes_from_hex("2a"));i+=1;if(i==1){continue;}break;}return bytes_get(borrow_bytes(ref x),0);}''','42'),
('join_live','''int test(bool choose){mut int x=0; ref int p=ref x;if(choose){x=42;}return *p;}int main(){return test(false);}''','DUR-O002'),
('move_join','''int main(){own Bytes x=own_bytes(bytes_from_hex("2a"));mut bool flag=false;if(flag){own Bytes alt=move x;}return bytes_get(borrow_bytes(ref x),0);}''','DUR-O001'),
('wrong_origin','''ref bool pick(ref bool a,ref bool b,bool on) from a{if(on){return a;}return b;}int main(){return 0;}''','DUR-O005'),
('two_call_inputs','''int read2(ref int p,mut ref int q){return *p+*q;}int main(){mut int x=21;return read2(ref x,mut ref x);}''','DUR-O002'),
]


def main(cli):
    cli = str(Path(cli).resolve(strict=True))
    with tempfile.TemporaryDirectory(prefix="dur-214-named-loans-") as work:
        for name, source, expected in cases:
            entry = Path(work) / (name + ".dur")
            entry.write_text(source, encoding="utf-8")
            check = subprocess.run(
                [cli, "check-json", str(entry)], capture_output=True, text=True,
                env={**os.environ, "PATH": str(Path(work) / "no-tools")},
                check=False, timeout=30,
            )
            result = json.loads(check.stdout)
            if expected.isdigit():
                if check.returncode != 0 or result != {"ok": True, "diagnostic": None}:
                    raise RuntimeError(f"{name}: accepted case failed: {result}")
                run = subprocess.run(
                    [cli, "run", str(entry)], capture_output=True, text=True,
                    check=False, timeout=300,
                )
                if run.returncode != 0 or run.stdout != expected + "\n":
                    raise RuntimeError(f"{name}: native mismatch: {run.stdout!r} {run.stderr}")
            else:
                diagnostic = result.get("diagnostic") or {}
                if (check.returncode == 0 or result.get("ok") is not False
                        or diagnostic.get("stage") != "ownership"
                        or diagnostic.get("code") != "DUR-E-OWNERSHIP"
                        or expected + ":" not in diagnostic.get("message", "")):
                    raise RuntimeError(f"{name}: expected {expected}, got {result}")
            print(f"PASS {name}", flush=True)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
