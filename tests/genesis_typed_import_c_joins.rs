#![forbid(unsafe_code)]
use durc::next::{
    genesis_typed as ir, genesis_typed_aux as aux, genesis_typed_import_c::import_c,
    genesis_typed_vm as vm,
};
use std::{fs, process::Command};
#[path = "support/temp_dir.rs"]
mod temp;
const SOURCE: &str = r#"#include <stdint.h>
#include <stdbool.h>
bool cond(bool b){return b;}
int64_t f(bool a,bool b,bool c,int64_t seed){
    int64_t x=INT64_C(40);
    int64_t y=seed;
    bool ready=false;
    const int64_t fixed=INT64_C(7);
    if(cond(a)){x+=INT64_C(2);y^=INT64_C(13);}else{x=INT64_C(42);y&=-INT64_C(9);}
    x*=INT64_C(2);
    if(cond(b)){x-=INT64_C(2);ready=true;}else{x+=INT64_C(2);ready=false;};
    y^=x;
    if(cond(c)){x=INT64_C(84);y|=INT64_C(8);}else{x=INT64_C(84);y&=fixed;}
    x/=INT64_C(2);
    if(ready){return y^x;}else{return y;}
}
int64_t main(void){return f(true,true,true,INT64_C(0));}
"#;
#[test]
#[ignore = "requires C11 compiler with UBSan; explicit native differential gate"]
fn c_conditional_root_writes_native_ir_recovery_and_oracle() {
    let dur = import_c(SOURCE).unwrap();
    assert!(dur.contains("mut int x"));
    assert!(dur.contains("mut bool ready"));
    assert!(!dur.contains("mut int fixed"));
    let module = ir::lower(&dur).unwrap();
    let wire = module.encode();
    assert_eq!(module, ir::decode(&wire).unwrap());
    assert_eq!(wire, ir::lower(&dur).unwrap().encode());
    let recovered = ir::lower(&aux::recover(&module).unwrap()).unwrap();
    let mut source = SOURCE.replace("int64_t main(void)", "int64_t dur_fragment_main(void)");
    source.push_str("#include <stdio.h>\n#include <inttypes.h>\nint main(void){\n");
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
                    let lit = match seed {
                        i64::MIN => "INT64_MIN".to_owned(),
                        i64::MAX => "INT64_MAX".to_owned(),
                        n if n < 0 => format!("(-INT64_C({}))", -n),
                        n => format!("INT64_C({n})"),
                    };
                    source.push_str(&format!(
                        "printf(\"%\" PRId64 \"\\n\", f({a},{b},{c},{lit}));\n"
                    ));
                    expected.push_str(&format!("{want}\n"));
                }
            }
        }
    }
    source.push_str("return 0;}\n");
    let root = temp::reserve("typed-c-joins");
    let file = root.join("native.c");
    fs::write(&file, source).unwrap();
    let cc = std::env::var_os("CC").unwrap_or_else(|| "cc".into());
    for mode in ["-O0", "-O2"] {
        let exe = root.join(format!("native-{mode}{}", std::env::consts::EXE_SUFFIX));
        let built = Command::new(&cc)
            .args([
                "-std=c11",
                "-pedantic-errors",
                "-Wall",
                "-Wextra",
                "-Werror",
                mode,
                "-fsanitize=undefined",
                "-fno-sanitize-recover=all",
            ])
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
        assert!(
            actual.status.success(),
            "{}",
            String::from_utf8_lossy(&actual.stderr)
        );
        assert_eq!(String::from_utf8(actual.stdout).unwrap(), expected);
    }
    fs::remove_dir_all(root).unwrap();
}
#[test]
fn c_conditional_fresh_arms_and_conservative_merge() {
    let header = "#include <stdint.h>\n#include <stdbool.h>\n";
    let source=format!("{header}int64_t main(void){{int64_t x=INT64_MAX-INT64_C(1);if(true){{x+=INT64_C(1);}}else{{x+=INT64_C(1);}}x-=INT64_C(1);return x;}}");
    let m = ir::lower(&import_c(&source).unwrap()).unwrap();
    assert_eq!(
        vm::execute(&m, "main", &[], 65_536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(i64::MAX - 1))
    );
    for body in [
        "int64_t x=INT64_C(0);if(a){x=INT64_MAX;}else{x=INT64_C(0);}x+=INT64_C(1);return x;",
        "int64_t x=INT64_C(0);if(a){x=INT64_C(0);}else{x=INT64_MAX;}x+=INT64_C(1);return x;",
        "int64_t x=INT64_C(0);if(a){x=seed;}else{x=INT64_C(0);}x+=INT64_C(1);return x;",
        "int64_t x=INT64_C(0);if(a){x=INT64_C(0);}else{x=seed;}x+=INT64_C(1);return x;",
        "int64_t x=INT64_C(0);if(a){x=INT64_C(0);}else{x/=INT64_C(0);}return x;",
        "int64_t x=INT64_MIN;if(a){x=INT64_C(0);}else{x/=-INT64_C(1);}return x;",
        "int64_t x=-INT64_C(1);if(a){x=INT64_C(0);}else{x>>=INT64_C(0);}return x;",
        "int64_t x=-INT64_C(1);if(a){x=INT64_C(0);}else{x<<=INT64_C(0);}return x;",
        "const int64_t x=INT64_C(0);if(a){x=INT64_C(1);}else{x=INT64_C(2);}return x;",
        "int64_t x=INT64_C(0);if(a){x=INT64_C(1);}return x;",
        "int64_t x=INT64_C(0);if(a){x=INT64_C(1);}else{}return x;",
        "int64_t x=INT64_C(0);if(a){x=INT64_C(1);}else{x=INT64_C(2);return x;}return x;",
        "int64_t x=INT64_C(0);if(a){x=INT64_C(1);}else{const int64_t z=INT64_C(2);x=z;}return x;",
        "int64_t x=INT64_C(0);if(a){x=INT64_C(1);if(a){x=INT64_C(2);}else{x=INT64_C(3);}}else{x=INT64_C(4);}return x;",
        "int64_t x=INT64_C(0);if(seed){x=INT64_C(1);}else{x=INT64_C(2);}return x;",
        "int64_t x=INT64_C(0);if(a){x=INT64_C(1);}else{x=true;}return x;",
        "int64_t x=INT64_C(0);if(a){x=INT64_C(1);}else{x=INT64_C(2);}if(a){x=INT64_C(3);}else{x=INT64_C(4);}if(a){x=INT64_C(5);}else{x=INT64_C(6);}if(a){x=INT64_C(7);}else{x=INT64_C(8);}return x;",
        "if(a){seed=INT64_C(1);}else{seed=INT64_C(2);}return seed;",
        "int64_t x=INT64_C(0);if(a){x=INT64_C(1);}else if(a){x=INT64_C(2);}else{x=INT64_C(3);}return x;",
        "int64_t x=INT64_C(0);if(a){x=INT64_C(1);}else{x=(x=INT64_C(2));}return x;",
    ] {
        let src=format!("{header}int64_t f(bool a,int64_t seed){{{body}}}int64_t main(void){{return f(true,INT64_C(0));}}");
        assert!(import_c(&src).is_err(),"admitted unsupported join: {src}");
    }
}
