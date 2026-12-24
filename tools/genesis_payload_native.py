"""Smoke-check immutable enum payload across the actual emitted backends."""
import argparse
import os
from pathlib import Path
import subprocess as sp
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--go", required=True, type=Path)
    args = parser.parse_args()
    compiler, go = args.compiler.resolve(), args.go.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for label, inputs, want in [
            ("runtime", "42,true", 42),
            ("negative", "-7,false", -7),
            ("overflow", "9223372036854775807+1,true", None),
            ("divzero", "1/0,false", None),
        ]:
            src = root / "main.dur"
            src.write_text("enum E{V(int,bool),None} int id(int v){return v;} "
                           "int main(){E e=E::V(id("+inputs.split(",")[0]+"),"+inputs.split(",")[1]+");"
                           "match(e){E::None=>{return 1/0;},E::V(x,_)=>{return x;}}}")
            for target, ext in [("c","c"), ("rust","rs"), ("python","py"), ("go","go")]:
                cmd = [compiler, "typed", "convert", src, "--to", target]
                code = sp.check_output(cmd)
                native = root / ("case." + ext)
                native.write_bytes(code)
                exe = root / "run"
                env = dict(os.environ, GOTOOLCHAIN="local", GO111MODULE="off",
                           GOWORK="off", GOPROXY="off", GOSUMDB="off", CGO_ENABLED="0")
                compile_cmd = {"c":["cc","-std=c11","-fsanitize=undefined",native,"-o",exe],
                               "rust":["rustc",native,"-o",exe],
                               "go":[go,"build","-o",exe,native]}.get(target)
                if compile_cmd:
                    sp.run(compile_cmd,check=True,env=env)
                out = sp.run([exe] if compile_cmd else ["python3","-I",native],
                             capture_output=True,env=env)
                expected = (1,b"",b"DUR: arithmetic trap\n") if want is None else (
                    0, f"{want}\n".encode(), b"")
                if (out.returncode,out.stdout,out.stderr) != expected:
                    raise RuntimeError(f"{label} {target}: {out}")
                print(f"{label}: {target} OK")


if __name__ == "__main__":
    main()
