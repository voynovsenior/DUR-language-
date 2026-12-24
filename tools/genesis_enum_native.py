"""Smoke-check fieldless enum selection across the actual emitted backends."""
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
        for label, inputs, want in [("ready", "true,41", 42),
                                    ("idle", "false,41", 77),
                                    ("overflow", "true,9223372036854775807", None)]:
            src = root / "main.dur"
            src.write_text("enum E{Fail,Idle,Ready} int choose(bool b,int x){"
                           "mut E e=E::Fail;if(b){e=E::Ready;}else{e=E::Idle;}"
                           "match(e){E::Ready=>{return x+1;},E::Fail=>{return 1/0;},"
                           "_=>{return 77;}}}int main(){return choose(" + inputs + ");}")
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
