#![forbid(unsafe_code)]
use durc::next::{
    genesis_typed as ir, genesis_typed_aux as aux, genesis_typed_import_go::import_go,
    genesis_typed_vm as vm,
};
use std::{fs, process::Command};
#[path = "support/temp_dir.rs"]
mod temp;
const SOURCE: &str = r#"
package main
func cond(b bool) bool { return b }
func f(a bool,b bool,c bool,seed int64) int64 {
    var x int64=40
    var y int64=seed
    var ready bool=false
    var fixed int64=7
    if cond(a) { x+=2; y^=13 } else { x=42; y&^=8 }
    x*=2
    if cond(b) { x-=2; ready=true } else { x+=2; ready=false };
    y^=x
    if cond(c) { x=21; y|=8 } else { x=21; y&=fixed }
    x*=2
    if ready { return y^x } else { return y }
}
func main() int64 { return f(true,true,true,0) }
"#;
#[test]
#[ignore = "requires actual Go compiler; explicit native differential gate"]
fn go_conditional_root_writes_native_ir_recovery_and_oracle() {
    let dur = import_go(SOURCE).unwrap();
    assert!(dur.contains("mut int x"));
    assert!(dur.contains("y &= (~8);"));
    assert!(dur.contains("int fixed = 7;"));
    assert!(!dur.contains("mut int fixed"));
    let module = ir::lower(&dur).unwrap();
    let wire = module.encode();
    assert_eq!(module, ir::decode(&wire).unwrap());
    assert_eq!(wire, ir::lower(&dur).unwrap().encode());
    let recovered = ir::lower(&aux::recover(&module).unwrap()).unwrap();
    let mut source = SOURCE
        .replace("func main() int64", "func dur_fragment_main() int64")
        .replacen("package main\n", "package main\nimport \"fmt\"\n", 1);
    source.push_str("func main(){\n");
    let mut expected = String::new();
    for a in [false, true] {
        for b in [false, true] {
            for c in [false, true] {
                for seed in [i64::MIN, i64::MAX, -42, -1, 0, 1, 42] {
                    let mut y = if a { seed ^ 13 } else { seed & -9 };
                    y ^= if b { 82 } else { 86 };
                    y = if c { y | 8 } else { y & 7 };
                    let want = if b { y ^ 42 } else { y };
                    let args = [
                        vm::Value::Bool(a),
                        vm::Value::Bool(b),
                        vm::Value::Bool(c),
                        vm::Value::Int(seed),
                    ];
                    for m in [&module, &recovered] {
                        let found = vm::execute(m, "f", &args, 65_536, 0).unwrap();
                        assert_eq!(found.outcome, vm::Outcome::Value(vm::Value::Int(want)));
                    }
                    source.push_str(&format!("fmt.Println(f({a},{b},{c},{seed}))\n"));
                    expected.push_str(&format!("{want}\n"));
                }
            }
        }
    }
    source.push_str("}\n");
    let root = temp::reserve("typed-go-joins");
    let file = root.join("native.go");
    fs::write(&file, source).unwrap();
    let exe = root.join(format!("native{}", std::env::consts::EXE_SUFFIX));
    let built = Command::new("go")
        .args(["build", "-trimpath", "-o"])
        .arg(&exe)
        .arg(&file)
        .env("GOTOOLCHAIN", "local")
        .env("GO111MODULE", "off")
        .env("GOPROXY", "off")
        .env("GOSUMDB", "off")
        .env(
            "GOCACHE",
            std::env::var_os("GOCACHE")
                .map(std::path::PathBuf::from)
                .unwrap_or_else(|| root.join("cache")),
        )
        .output()
        .unwrap();
    assert!(
        built.status.success(),
        "{}",
        String::from_utf8_lossy(&built.stderr)
    );
    let actual = Command::new(&exe).output().unwrap();
    assert!(actual.status.success());
    assert_eq!(String::from_utf8(actual.stdout).unwrap(), expected);
    fs::remove_dir_all(root).unwrap();
}
#[test]
fn go_conditional_fresh_arms_and_conservative_merge() {
    let dur=import_go("package main\nfunc main() int64{var x int64=9223372036854775806;if true{x+=1}else{x+=1};x-=1;return x}").unwrap();
    let r = vm::execute(&ir::lower(&dur).unwrap(), "main", &[], 65_536, 0).unwrap();
    assert_eq!(r.outcome, vm::Outcome::Value(vm::Value::Int(i64::MAX - 1)));
    for body in [
        "var x int64=0;if a{x=9223372036854775807}else{x=0};x+=1;return x",
        "var x int64=0;if a{x=0}else{x=9223372036854775807};x+=1;return x",
        "var x int64=0;if a{x=seed}else{x=0};x+=1;return x",
        "var x int64=0;if a{x=0}else{x=seed};x+=1;return x",
        "var x int64=0;if a{x=0}else{x/=0};return x",
        "var x int64=-9223372036854775808;if a{x=0}else{x/=-1};return x",
        "var x int64=0;if a{x=1};return x",
        "var x int64=0;if a{x=1}else{};return x",
        "var x int64=0;if a{x=1}else{x=2;return x};return x",
        "var x int64=0;if a{x=1}else{var z int64=2;x=z};return x",
        "var x int64=0;if a{x=1;if a{x=2}else{x=3}}else{x=4};return x",
        "var x int64=0;if seed{x=1}else{x=2};return x",
        "var x int64=0;if a{x=1}else{x=true};return x",
        "var x int64=0;if a{x=1}else{x=2};if a{x=3}else{x=4};if a{x=5}else{x=6};if a{x=7}else{x=8};return x",
        "var x int64=0;if a{x=1}\nelse{x=2};return x",
        "var x int64=0;if a{x=1}else{x=2}return x",
        "var x int64=0;if a{x=1\n+2}else{x=2};return x",
        "var x int64=0;if a{x=1}else{x=2};return 0",
        "if a{seed=1}else{seed=2};return seed"
    ] {
        let source=format!("package main\nfunc f(a bool,seed int64) int64{{{body}}}\nfunc main() int64{{return f(true,0)}}");
        assert!(import_go(&source).is_err(),"admitted unsupported join: {source}");
    }
    let valid = "package main\nfunc main() int64{var x int64=0;if true {x+=1} else {x=2};return 0}";
    assert!(
        import_go(valid).is_ok(),
        "compound read is a syntactic Go use"
    );
}
