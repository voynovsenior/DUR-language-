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
int64_t f(int64_t seed,bool b){
    int64_t x=INT64_C(20);
    const int64_t fixed=x;
    x+=INT64_C(22);
    x-=INT64_C(1);
    x*=INT64_C(2);
    x/=INT64_C(2);
    x%=INT64_C(43);
    x|=INT64_C(2);
    x&=INT64_C(63);
    x^=INT64_C(1);
    x<<=INT64_C(1);
    x>>=INT64_C(1);
    x=x-fixed;
    int64_t y=seed;
    y^=INT64_C(13);
    y&=-INT64_C(9);
    y|=INT64_C(8);
    bool ready=b;
    ready=!ready;
    if(ready){return y^x;}else{return y;}
}
int64_t main(void){return f(INT64_C(0),false);}
"#;
#[test]
#[ignore = "requires actual C11 compiler with UBSan; explicit native differential gate"]
fn c_linear_root_writes_native_ir_recovery_and_oracle() {
    let dur = import_c(SOURCE).unwrap();
    assert!(dur.contains("mut int x"));
    assert!(dur.contains("mut bool ready"));
    assert!(dur.contains("x /= 2;"));
    assert!(!dur.contains("mut int fixed"));
    let module = ir::lower(&dur).unwrap();
    let wire = module.encode();
    assert_eq!(module, ir::decode(&wire).unwrap());
    assert_eq!(wire, ir::lower(&dur).unwrap().encode());
    let recovered = ir::lower(&aux::recover(&module).unwrap()).unwrap();
    let mut source = SOURCE.replace("int64_t main(void)", "int64_t dur_fragment_main(void)");
    source.push_str("#include <stdio.h>\n#include <inttypes.h>\nint main(void){\n");
    let mut expected = String::new();
    for b in [false, true] {
        for seed in [i64::MIN, i64::MAX, -42, -1, 0, 1, 42] {
            let y = ((seed ^ 13) & -9) | 8;
            let want = if b { y } else { y ^ 22 };
            let args = [vm::Value::Int(seed), vm::Value::Bool(b)];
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
            source.push_str(&format!("printf(\"%\" PRId64 \"\\n\", f({lit},{b}));\n"));
            expected.push_str(&format!("{want}\n"));
        }
    }
    source.push_str("return 0;}\n");
    let root = temp::reserve("typed-c-mutation");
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
fn c_mutation_witness_reset_and_refusal() {
    let header = "#include <stdint.h>\n#include <stdbool.h>\n";
    let source=format!("{header}int64_t f(int64_t seed){{int64_t x=seed;const int64_t old=x;x^=INT64_C(1);x=INT64_C(21);x*=INT64_C(2);return old^x;}} int64_t main(void){{return f(INT64_C(0));}}");
    let m = ir::lower(&import_c(&source).unwrap()).unwrap();
    assert_eq!(
        vm::execute(&m, "main", &[], 65_536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(42))
    );
    let source = format!(
        "{header}int64_t main(void){{int64_t x=-INT64_C(7);x/=INT64_C(3);x%=INT64_C(2);return x;}}"
    );
    let m = ir::lower(&import_c(&source).unwrap()).unwrap();
    assert_eq!(
        vm::execute(&m, "main", &[], 65_536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(0))
    );
    for body in [
        "int64_t x=INT64_MAX;x+=INT64_C(1);x=INT64_C(0);return x;",
        "int64_t x=INT64_MIN;x/=-INT64_C(1);return x;",
        "int64_t x=INT64_MIN;x%=-INT64_C(1);return x;",
        "int64_t x=-INT64_C(1);x<<=INT64_C(0);return x;",
        "int64_t x=-INT64_C(1);x>>=INT64_C(0);return x;",
        "int64_t x=INT64_C(1);x<<=INT64_C(63);return x;",
        "int64_t x=INT64_C(0);x>>=INT64_C(64);return x;",
        "int64_t x=INT64_C(42);x/=INT64_C(0);return x;",
        "int64_t x=INT64_C(1);x=true;return x;",
        "bool x=true;x&=false;return INT64_C(0);",
        "int64_t x=INT64_C(1);x=seed;x+=INT64_C(1);return x;",
        "int64_t x=INT64_C(1);x^=seed;x*=INT64_C(0);return x;",
        "int64_t x=INT64_C(42);x+=1;return x;",
        "int64_t x=INT64_C(42);x++;return x;",
        "int64_t x=INT64_C(42);x=x++;return x;",
        "int64_t x=INT64_C(42);return x;",
        "const int64_t x=INT64_C(42);x=INT64_C(0);return x;",
        "seed=INT64_C(1);return seed;",
        "int64_t x; x=INT64_C(1);return x;",
        "int64_t x=INT64_C(1);if(true){x=INT64_C(2);return x;}else{return x;}",
        "int64_t x=INT64_C(1);x=(x=INT64_C(0));return x;",
        "int64_t x=INT64_C(1);x=INT64_C(0);int64_t x=INT64_C(2);return x;",
    ] {
        let src = format!(
            "{header}int64_t f(int64_t seed){{{body}}}int64_t main(void){{return f(INT64_C(0));}}"
        );
        assert!(
            import_c(&src).is_err(),
            "admitted unsupported assignment: {src}"
        );
    }
}
