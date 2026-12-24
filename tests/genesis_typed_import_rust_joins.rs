#![forbid(unsafe_code)]
use durc::next::{
    genesis_typed as ir, genesis_typed_aux as aux, genesis_typed_import_rust::import_rust,
    genesis_typed_vm as vm,
};
use std::{fs, process::Command};
#[path = "support/temp_dir.rs"]
mod temp;
const SOURCE: &str = r#"
fn cond(b:bool)->bool { b }
fn f(a:bool,b:bool,c:bool,seed:i64)->i64 {
    let mut x:i64=40i64;
    let mut y:i64=seed;
    let mut ready:bool=false;
    if cond(a) { x+=2i64; y^=13i64; } else { x=42i64; y&=-9i64; }
    x*=2i64;
    if cond(b) { x-=2i64; ready=true; } else { x+=2i64; ready=false; };
    y^=x;
    if cond(c) { x=21i64; y|=8i64; } else { x=21i64; y&=7i64; }
    x*=2i64;
    if ready { y^x } else { y }
}
fn main()->i64 { f(true,true,true,0i64) }
"#;
#[test]
fn rust_conditional_root_writes_native_ir_recovery_and_oracle() {
    let dur = import_rust(SOURCE).unwrap();
    let module = ir::lower(&dur).unwrap();
    let wire = module.encode();
    assert_eq!(module, ir::decode(&wire).unwrap());
    assert_eq!(wire, ir::lower(&dur).unwrap().encode());
    let recovered = ir::lower(&aux::recover(&module).unwrap()).unwrap();
    let mut source = SOURCE.replace("fn main()->i64", "fn dur_fragment_main()->i64");
    source.push_str("fn main(){\n");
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
                    source.push_str(&format!("println!(\"{{}}\",f({a},{b},{c},{seed}i64));\n"));
                    expected.push_str(&format!("{want}\n"));
                }
            }
        }
    }
    source.push_str("}\n");
    let root = temp::reserve("typed-rust-joins");
    let file = root.join("native.rs");
    fs::write(&file, source).unwrap();
    for mode in ["yes", "no"] {
        let exe = root.join(format!("native-{mode}{}", std::env::consts::EXE_SUFFIX));
        let built = Command::new("rustc")
            .arg("--edition=2024")
            .args(["-C", &format!("overflow-checks={mode}")])
            .arg(&file)
            .arg("-o")
            .arg(&exe)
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
    }
    fs::remove_dir_all(root).unwrap();
}
#[test]
fn rust_conditional_fresh_arms_and_conservative_merge() {
    let dur=import_rust("fn main()->i64{let mut x:i64=9223372036854775806i64;if true{x+=1i64;}else{x+=1i64;}x-=1i64;x}").unwrap();
    let r = vm::execute(&ir::lower(&dur).unwrap(), "main", &[], 65_536, 0).unwrap();
    assert_eq!(r.outcome, vm::Outcome::Value(vm::Value::Int(i64::MAX - 1)));
    for body in [
        "let mut x:i64=0i64;if a{x=9223372036854775807i64;}else{x=0i64;}x+=1i64;x",
        "let mut x:i64=0i64;if a{x=0i64;}else{x=9223372036854775807i64;}x+=1i64;x",
        "let mut x:i64=0i64;if a{x=seed;}else{x=0i64;}x+=1i64;x",
        "let mut x:i64=0i64;if a{x=0i64;}else{x=seed;}x+=1i64;x",
        "let mut x:i64=0i64;if a{x=0i64;}else{x/=0i64;}x",
        "let x:i64=0i64;if a{x=1i64;}else{x=2i64;}x",
        "let mut x:i64=0i64;if a{x=1i64;}x",
        "let mut x:i64=0i64;if a{x=1i64;}else{}x",
        "let mut x:i64=0i64;if a{x=1i64;}else{x=2i64;x}x",
        "let mut x:i64=0i64;if a{x=1i64;}else{x=2i64;return x;}x",
        "let mut x:i64=0i64;if a{x=1i64;}else{let z:i64=2i64;x=z;}x",
        "let mut x:i64=0i64;if a{x=1i64;if a{x=2i64;}else{x=3i64;}}else{x=4i64;}x",
        "let mut x:i64=0i64;if seed{x=1i64;}else{x=2i64;}x",
        "let mut x:i64=0i64;if a{x=1i64;}else{x=true;}x",
        "let mut x:i64=0i64;if a{x=1i64;}else{x=2i64;}if a{x=3i64;}else{x=4i64;}if a{x=5i64;}else{x=6i64;}if a{x=7i64;}else{x=8i64;}x"
    ] {
        let source=format!("fn f(a:bool,seed:i64)->i64{{{body}}}fn main()->i64{{f(true,0i64)}}");
        assert!(import_rust(&source).is_err(),"admitted unsupported join: {source}");
    }
}
