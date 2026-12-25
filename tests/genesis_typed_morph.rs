#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;
use durc::next::{
    genesis_typed::{lower, Op},
    genesis_typed_morph::emit,
};
use std::{fs, process::Command};

fn fixtures() -> Vec<(String, Option<i64>)> {
    let mut cases:Vec<_> = [
        ("bool invert(bool b){return !b;} int main(){bool x = invert(false); if(x){return 42;}else{return 0;}}",Some(42)),
        ("bool eq(bool a,bool b){return a==b;} int main(){if(eq(true,false)){return 0;}else{return 17;}}",Some(17)),
        ("bool cmp(int a,int b){return a<b;} int main(){if(cmp(-4,1)){return 22;}else{return 0;}}",Some(22)),
        ("bool neg(bool x){return !x;} int main(){if(false && 1/0>0){return 0;}else{if(neg(false)){return 42;}else{return 0;}}}",Some(42)),
        ("bool ignored(bool b,int x){return b;} int main(){if(ignored(true,1/0)){return 1;}else{return 0;}}",None),
        ("bool f(int x){return x+1>0;} int main(){if(f(9223372036854775807)){return 1;}else{return 0;}}",None),
        ("int main(){bool unused = 1/0==0; return 42;}",None),
        ("bool f(bool x){return x;} int main(){if(f(true) || 1/0>0){return 42;}else{return 0;}}",Some(42)),
    ].into_iter().map(|(s,v)|(s.to_owned(),v)).collect();
    for (expr, v) in [
        ("-7 / 3", Some(-2)),
        ("-7 % 3", Some(-1)),
        ("-7 >> 1", Some(-4)),
        ("-1 << 63", Some(i64::MIN)),
        ("1 << 63", None),
        ("0 >> -1", None),
        ("(-9223372036854775807 - 1) % -1", None),
        ("~9223372036854775807", Some(i64::MIN)),
        ("(-7)^3", Some(-6)),
        ("7 & 3", Some(3)),
        ("7 | 8", Some(15)),
    ] {
        cases.push((
            format!("int main(){{bool x=true; if(x){{return {expr};}}else{{return 0;}}}}"),
            v,
        ));
    }
    cases
}
#[test]
fn typed_exports_and_refusal() {
    for (source, _) in fixtures() {
        let module = lower(&source).unwrap_or_else(|e| panic!("{source}: {e}"));
        for (target, marker) in [
            ("c", "int64_t dur_fn_main(void)"),
            ("rust", "fn dur_fn_main() -> i64"),
            ("python", "def dur_fn_main() -> int"),
            ("go", "func dur_fn_main() int64"),
        ] {
            let rendered = emit(&module, target).unwrap();
            assert!(rendered.contains(marker));
            assert!(rendered.contains("DUR: arithmetic trap"));
        }
        let js = emit(&module, "javascript").unwrap();
        assert_eq!(js, emit(&module, "js").unwrap());
        assert!(js.contains("export function dur_fn_main()"));
        let cpp = emit(&module, "cpp").unwrap();
        assert_eq!(cpp, emit(&module, "c++").unwrap());
        assert!(cpp.contains("inline std::int64_t dur_fn_main()"));
        let ts = emit(&module, "typescript").unwrap();
        assert_eq!(ts, emit(&module, "ts").unwrap());
        assert!(ts.contains("export function dur_fn_main(): bigint"));
        let java = emit(&module, "java").unwrap();
        assert!(java.contains("public static long dur_fn_main()"));
        let wat = emit(&module, "wat").unwrap();
        assert_eq!(wat, emit(&module, "webassembly").unwrap());
        assert!(wat.contains("(func (export \"dur_fn_main\") (result i64)"));
        let zig = emit(&module, "zig").unwrap();
        assert!(zig.contains("pub fn dur_fn_main() DurError!i64"));
        let kt = emit(&module, "kotlin").unwrap();
        assert!(kt.contains("fun dur_fn_main(): Long"));
        let swift = emit(&module, "swift").unwrap();
        assert!(swift.contains("public func dur_fn_main() throws -> Int64"));
        assert!(emit(&module, "unsupported-foreign-language").is_err());
    }
    let module =
        lower("bool f(bool x){return x;} int main(){if(f(true)){return 42;}else{return 0;}}")
            .unwrap();
    for (target, marker) in [
        ("c", "_Bool dur_fn_f(_Bool dur_arg_x)"),
        ("rust", "fn dur_fn_f(dur_arg_x: bool) -> bool"),
        ("python", "def dur_fn_f(dur_arg_x: bool) -> bool"),
        ("go", "func dur_fn_f(dur_arg_x bool) bool"),
    ] {
        assert!(emit(&module, target).unwrap().contains(marker));
    }
    let mut invalid = module;
    invalid.functions[0].ops = vec![Op::Const(1), Op::Ret];
    for target in [
        "c",
        "rust",
        "python",
        "go",
        "javascript",
        "cpp",
        "typescript",
        "java",
        "wat",
        "zig",
        "kotlin",
        "csharp",
        "swift",
    ] {
        assert!(emit(&invalid, target).is_err());
    }
}
#[test]
#[ignore = "requires native C11 compiler, rustc and python3; run explicitly"]
fn typed_native_c_rust_python() {
    native(&["c", "rust", "python"]);
}
#[test]
#[ignore = "requires native Go SDK at DUR_GO_PATH; run explicitly"]
fn typed_native_go() {
    native(&["go"]);
}
fn native(targets: &[&str]) {
    let dir = temp_dir::reserve("typed-morph");
    for (i, (program, want)) in fixtures().into_iter().enumerate() {
        let module = lower(&program).unwrap();
        for &target in targets {
            let ext = match target {
                "rust" => "rs",
                "python" => "py",
                x => x,
            };
            let path = dir.join(format!("case{i}.{ext}"));
            let binary = dir.join(format!("case{i}-{target}{}", std::env::consts::EXE_SUFFIX));
            fs::write(&path, emit(&module, target).unwrap()).unwrap();
            if target != "python" {
                let mut cmd = match target {
                    "c" => {
                        let mut cmd = Command::new("cc");
                        cmd.args([
                            "-std=c11",
                            "-Wall",
                            "-Wextra",
                            "-Werror",
                            "-Wno-error=unused-function",
                            "-fsanitize=undefined",
                        ]);
                        cmd.arg(&path).arg("-o").arg(&binary);
                        cmd
                    }
                    "rust" => {
                        let mut cmd = Command::new("rustc");
                        cmd.arg(&path).arg("-o").arg(&binary);
                        cmd
                    }
                    "go" => {
                        let mut cmd = Command::new(
                            std::env::var_os("DUR_GO_PATH").expect("DUR_GO_PATH required"),
                        );
                        cmd.env("GOTOOLCHAIN", "local")
                            .env("GOENV", "off")
                            .env("GOFLAGS", "")
                            .env("GO111MODULE", "off")
                            .env("GOWORK", "off")
                            .env("GOPROXY", "off")
                            .env("GOSUMDB", "off")
                            .env("CGO_ENABLED", "0")
                            .env("GOCACHE", dir.join("gocache"))
                            .env("GOPATH", dir.join("gopath"))
                            .env_remove("GOOS")
                            .env_remove("GOARCH")
                            .args(["build", "-o"])
                            .arg(&binary)
                            .arg(&path);
                        cmd
                    }
                    _ => unreachable!(),
                };
                let out = cmd.output().unwrap();
                assert!(out.status.success(), "{target}: {program}: {out:?}");
            }
            let out = if target == "python" {
                Command::new("python3")
                    .arg("-I")
                    .arg(&path)
                    .output()
                    .unwrap()
            } else {
                Command::new(&binary).output().unwrap()
            };
            match want {
                Some(n) => {
                    assert!(out.status.success(), "{target}: {program}: {out:?}");
                    assert_eq!(out.stdout, format!("{n}\n").as_bytes());
                    assert!(out.stderr.is_empty());
                }
                None => {
                    assert_eq!(out.status.code(), Some(1), "{target}: {program}: {out:?}");
                    assert!(out.stdout.is_empty());
                    assert_eq!(out.stderr, b"DUR: arithmetic trap\n");
                }
            }
        }
    }
    fs::remove_dir_all(dir).unwrap();
}
