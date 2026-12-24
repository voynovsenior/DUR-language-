#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
use durc::next::{
    genesis_typed::{Op, decode, lower},
    genesis_typed_import_c::import_c,
};
use std::{fs, process::Command};

const HEADER: &str = "#include <stdbool.h>\n";
fn fixtures() -> Vec<(String, i64)> {
    let mut cases = Vec::new();
    for (a, b) in [
        ("true", "true"),
        ("true", "false"),
        ("false", "true"),
        ("false", "false"),
    ] {
        let va = a == "true";
        let vb = b == "true";
        cases.push((format!("{HEADER}bool flip(bool x){{return !x;}} bool equal(bool a,bool b){{return a==b;}} int main(void){{const bool y=flip({a}); const bool z=equal(y,{b}); if(z){{return 42;}}else{{return 7;}}}}"),if !va==vb{42}else{7}));
        cases.push((format!("{HEADER}_Bool unequal(_Bool x,_Bool y){{return x!=y;}} int main(void){{if(unequal({a},{b})){{return 17;}}else{{return 0;}}}}"),if va!=vb{17}else{0}));
    }
    cases.extend([
        ("_Bool invert(_Bool x){return !x;} int main(void){return 32767;}".to_owned(),32767),
        (format!("{HEADER}bool zero(void){{return false;}} bool pair(bool x){{if(x){{return true;}}else{{return !zero();}}}} int main(void){{if(pair(false)){{return 42;}}else{{return 0;}}}}"),42),
        (format!("{HEADER}bool compare(bool x,bool y,bool z){{return (x!=y)==z;}} int main(void){{if(compare(true,false,true)){{return 31;}}else{{return 2;}}}}"),31),
        (format!("{HEADER}bool recursefree(bool x){{return !!x;}} int main(void){{if(recursefree(false)){{return 1;}}else{{if(!false){{return 9;}}else{{return 2;}}}}}}"),9),
        (format!("{HEADER}bool left(bool x){{return x;}} bool right(bool y){{return left(y);}} int main(void){{if(right(!true)==false){{return 99;}}else{{return 0;}}}}"),99),
        (format!("{HEADER}int main(void){{const bool flag=true; if(flag){{return 0;}}else{{return 1;}}}}"),0),
    ]);
    for a in [false, true] {
        for b in [false, true] {
            for c in [false, true] {
                cases.push((format!("{HEADER}bool gate(bool a,bool b,bool c){{return a || b && c;}} int main(void){{if(gate({a},{b},{c})){{return 42;}}else{{return 7;}}}}"),if a||(b&&c){42}else{7}));
                cases.push((format!("{HEADER}bool gate(bool a,bool b,bool c){{return !(a || b) && c;}} int main(void){{if(gate({a},{b},{c})){{return 13;}}else{{return 0;}}}}"),if !(a||b)&&c{13}else{0}));
            }
        }
    }
    cases.push((format!("{HEADER}bool helper(bool x){{return !x;}} bool gate(bool a,bool b){{return a==b && helper(false);}} int main(void){{if(false || gate(true,true) && !false){{return 42;}}else{{return 0;}}}}"),42));
    cases
}
#[test]
fn typed_c_roundtrip_canonical_and_real_boolean_ir() {
    for (source, want) in fixtures() {
        let dur = import_c(&source).unwrap_or_else(|e| panic!("{source}: {e}"));
        let ir = lower(&dur).unwrap();
        assert!(ir.encode().starts_with("DURIR 8 i64-bool-checked\n"));
        assert_eq!(decode(&ir.encode()).unwrap(), ir);
        use durc::next::genesis_typed_vm::{Outcome, Value, execute};
        assert_eq!(
            execute(&ir, "main", &[], 65536, 0).unwrap().outcome,
            Outcome::Value(Value::Int(want))
        );
    }
    let source = format!(
        "{HEADER}bool flip(bool x){{return !x;}} int main(void){{if(flip(false)){{return 42;}}else{{return 0;}}}}"
    );
    let ir = lower(&import_c(&source).unwrap()).unwrap();
    assert!(ir.functions.iter().any(|f| f.ops.contains(&Op::Not)));
    assert!(
        ir.functions
            .iter()
            .any(|f| f.ops.contains(&Op::Bool(false)))
    );
    assert!(durc::next::genesis_import_c::import_c(&source).is_err());
}
#[test]
fn typed_c_fail_closed_unsafe_or_ambiguous() {
    for fragment in [
        "bool f(bool x){return x;} int main(void){return 0;}",
        "_Bool f(_Bool x){return 1;} int main(void){return 0;}",
        "_Bool f(_Bool x){return true;} int main(void){return 0;}",
        "int main(void){if(1){return 1;}else{return 0;}}",
        "int main(void){return 01;}",
        "int main(void){return 32768;}",
        "int main(void){return -1;}",
        "int main(){return 0;}",
        "int main(int x){return 0;}",
        "int f(void){return 0;}int main(void){return 0;}",
        "int main(void){return 1+2;}",
        "int main(void){return (_Bool)1;}",
        "int main(void){return 0;} int main(void){return 1;}",
        "_Bool f(_Bool x){return x;}",
        "#define A 1\nint main(void){return 0;}",
        "??=include <stdbool.h>\nint main(void){return 0;}",
        "int ma\\\nin(void){return 0;}",
        "%:include <stdbool.h>\nint main(void){return 0;}",
        "int main(void){/*x*/return 0;}",
        "int main(void){return 0;}\0",
        "_Bool printf(_Bool x){return x;} int main(void){return 0;}",
        "_Bool __reserved(_Bool x){return x;} int main(void){return 0;}",
        "_Bool malloc(_Bool x){return x;} int main(void){return 0;}",
        "_Bool sqrtf(_Bool x){return x;} int main(void){return 0;}",
    ] {
        assert!(import_c(fragment).is_err(), "admitted {fragment}");
    }
    for fragment in [
        "bool f(bool x){return x==1;}int main(void){return 0;}",
        "bool f(bool x){return x==true==false;}int main(void){return 0;}",
        "bool f(bool x){return x<true;}int main(void){return 0;}",
        "bool f(bool x){const bool y=x&&true;return y;}int main(void){return 0;}",
        "bool f(bool x){return x==(true&&false);}int main(void){return 0;}",
        "bool f(bool x){return (x||true)!=false;}int main(void){return 0;}",
        "bool f(bool x){return x;}bool g(bool x){return f(x||false);}int main(void){return 0;}",
        "bool f(bool x){return x;}int main(void){if(f(true&&false)){return 1;}else{return 0;}}",
        "bool f(bool x){return x||1;}int main(void){return 0;}",
        "bool f(bool x){return 0&&x;}int main(void){return 0;}",
        "bool f(bool x){return x&true;}int main(void){return 0;}",
        "int main(void){return true||false;}",
        "bool f(bool x){return x|true;}int main(void){return 0;}",
        "bool f(bool x){return x++;}int main(void){return 0;}",
        "bool f(bool x){return (bool)1;}int main(void){return 0;}",
        "bool f(bool *x){return *x;}int main(void){return 0;}",
        "bool f(bool x){return f(x);}int main(void){return 0;}",
        "bool f(bool x){return g(x);}bool g(bool x){return x;}int main(void){return 0;}",
        "bool f(bool x){return x;}int main(void){if(f(1)){return 1;}else{return 0;}}",
        "bool f(bool x){return x;}int main(void){if(f()){return 1;}else{return 0;}}",
        "bool f(bool x){return x;}int main(void){if(f(true,false)){return 1;}else{return 0;}}",
        "bool f(bool x){bool y=x;return y;}int main(void){return 0;}",
        "bool f(bool x){const bool y=y;return y;}int main(void){return 0;}",
        "bool f(bool x){const bool x=false;return x;}int main(void){return 0;}",
        "bool f(bool x){return x;}bool g(bool f){return f;}int main(void){return 0;}",
        "int main(void){return true;}",
        "int main(void){return false==false;}",
        "bool f(bool x){if(x){return true;}}int main(void){return 0;}",
        "bool f(bool x){if(x){return true;}else{return false;}return false;}int main(void){return 0;}",
        "#define F true\nint main(void){return 0;}",
    ] {
        let source = format!("{HEADER}{fragment}");
        assert!(import_c(&source).is_err(), "admitted {source}");
    }
    let depth = format!(
        "{HEADER}bool f(bool x){{return {}x;}}int main(void){{return 0;}}",
        "!".repeat(100)
    );
    assert!(import_c(&depth).is_err());
    assert!(import_c(&" ".repeat(65_537)).is_err());
}
#[test]
#[ignore = "requires native C11 compiler with UBSan; explicit execution gate"]
fn typed_c_native_differential() {
    let dir = temp_dir::reserve("typed-c-import");
    for (i, (source, want)) in fixtures().into_iter().enumerate() {
        let dur = import_c(&source).unwrap();
        let ir = lower(&dur).unwrap();
        // Compare function return rather than OS truncation of C process
        // exit status; the wrapping code is a trusted test-only harness.
        let wrapped = format!(
            "#define main foreign_main\n{source}\n#undef main\n#include <stdio.h>\nint main(void){{printf(\"%d\\n\",foreign_main());return 0;}}\n"
        );
        let input = dir.join(format!("case{i}.c"));
        let native = dir.join(format!("case{i}{}", std::env::consts::EXE_SUFFIX));
        fs::write(&input, wrapped).unwrap();
        let build = Command::new("cc")
            .args([
                "-std=c11",
                "-pedantic-errors",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-Wno-error=parentheses", // Deliberately test C precedence without parens.
                "-fsanitize=undefined",
            ])
            .arg(&input)
            .arg("-o")
            .arg(&native)
            .output()
            .unwrap();
        assert!(build.status.success(), "{source}: {build:?}");
        let out = Command::new(&native).output().unwrap();
        assert!(out.status.success());
        assert!(out.stderr.is_empty());
        assert_eq!(out.stdout, format!("{want}\n").as_bytes());
        let generated = durc::next::genesis_typed_morph::emit(&ir, "c").unwrap();
        let exported = dir.join(format!("export{i}.c"));
        let executable = dir.join(format!("export{i}{}", std::env::consts::EXE_SUFFIX));
        fs::write(&exported, generated).unwrap();
        let build = Command::new("cc")
            .args([
                "-std=c11",
                "-pedantic-errors",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-Wno-error=unused-function",
                "-fsanitize=undefined",
            ])
            .arg(&exported)
            .arg("-o")
            .arg(&executable)
            .output()
            .unwrap();
        assert!(build.status.success(), "{dur}: {build:?}");
        let result = Command::new(&executable).output().unwrap();
        assert!(result.status.success());
        assert_eq!(result.stdout, out.stdout);
        assert!(result.stderr.is_empty());
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn prior_rendering_exact_and_lazy_branches_skip_calls() {
    let source = format!(
        "{HEADER}bool flip(bool x){{return !x;}} int main(void){{if(flip(false)){{return 42;}}else{{return 0;}}}}"
    );
    assert_eq!(
        import_c(&source).unwrap(),
        "bool flip(bool x) {\n    return !(x);\n}\nint main() {\n    if (flip(false)) {\n        return 42;\n    } else {\n        return 0;\n    }\n}\n"
    );
    use durc::next::genesis_typed_vm::{Outcome, Value, execute};
    for (expr, expected, visits) in [
        ("false && helper(true)", false, false),
        ("true || helper(true)", true, false),
        ("true && helper(true)", false, true),
        ("false || helper(false)", true, true),
        ("!(false && helper(true))", true, false),
    ] {
        let source = format!(
            "{HEADER}bool helper(bool x){{return !x;}} bool gate(void){{return {expr};}} int main(void){{if(gate()){{return 42;}}else{{return 0;}}}}"
        );
        let ir = lower(&import_c(&source).unwrap()).unwrap();
        let report = execute(&ir, "gate", &[], 65536, 4096).unwrap();
        assert_eq!(
            report.outcome,
            Outcome::Value(Value::Bool(expected)),
            "{expr}"
        );
        assert_eq!(
            report.trace.iter().any(|e| e.function == "helper"),
            visits,
            "{expr}"
        );
        assert!(
            ir.functions
                .iter()
                .find(|f| f.name == "gate")
                .unwrap()
                .ops
                .iter()
                .any(|op| matches!(op, Op::BranchFalse(_)))
        );
    }
}

#[test]
fn typed_c_i64_bitwise_comparisons_and_lazy_calls() {
    use durc::next::genesis_typed_vm::{Outcome, Value, execute};
    let source = "#include <stdint.h>
#include <stdbool.h>
int64_t bits(int64_t a,int64_t b,int64_t c){const int64_t x=a | b ^ c & a;return ~x;}
int64_t mask(int64_t x,int64_t y){return x & y;}
bool compare(int64_t x,int64_t y){return x <= y && mask(x,y) != INT64_C(0);}
int64_t choose(bool flag,int64_t x){if(flag){return x;}else{return ~x;}}
int64_t main(void){return choose(compare(-INT64_C(1),INT64_C(42)),INT64_C(42));}";
    let dur = import_c(source).unwrap();
    let m = lower(&dur).unwrap();
    assert_eq!(decode(&m.encode()).unwrap(), m);
    assert_eq!(import_c(source).unwrap(), dur);
    let grid = [i64::MIN, -42, -1, 0, 1, 42, i64::MAX];
    for a in grid {
        for b in grid {
            let args = [Value::Int(a), Value::Int(b)];
            let report = execute(&m, "compare", &args, 65536, 256).unwrap();
            assert_eq!(
                report.outcome,
                Outcome::Value(Value::Bool(a <= b && (a & b) != 0))
            );
            assert_eq!(report.trace.iter().any(|e| e.function == "mask"), a <= b);
            for c in grid {
                let args = [Value::Int(a), Value::Int(b), Value::Int(c)];
                let report = execute(&m, "bits", &args, 65536, 0).unwrap();
                // C precedence &: above ^, above |.
                assert_eq!(
                    report.outcome,
                    Outcome::Value(Value::Int(!(a | (b ^ (c & a)))))
                );
            }
        }
    }
    assert_eq!(
        execute(&m, "main", &[], 65536, 0).unwrap().outcome,
        Outcome::Value(Value::Int(42))
    );
}

#[test]
fn typed_c_literal_arithmetic_and_explicit_width_headers() {
    use durc::next::genesis_typed_vm::{Outcome, Value, execute};
    for (expr, want) in [
        ("INT64_C(1)+INT64_C(2)*INT64_C(3)", 7),
        ("(-INT64_C(7)+INT64_C(3))*(INT64_C(2)^INT64_C(1))", -12),
        ("INT64_C(2)+INT64_C(3) & INT64_C(1)", 1),
        ("INT64_C(7) & INT64_C(2)*INT64_C(3)", 6),
        ("~INT64_MIN", i64::MAX),
        ("~INT64_MAX", i64::MIN),
        ("-(INT64_C(1)+INT64_C(2))", -3),
        ("+(-INT64_C(42))", -42),
        ("- -INT64_C(1)", 1),
        ("INT64_MAX-INT64_C(1)", i64::MAX - 1),
        ("INT64_MIN+INT64_C(1)", i64::MIN + 1),
        ("INT64_MIN & ~INT64_MIN", 0),
    ] {
        let source = format!(
            "#include <stdint.h>
int64_t main(void){{return {expr};}}"
        );
        let m = lower(&import_c(&source).unwrap()).unwrap();
        assert_eq!(
            execute(&m, "main", &[], 65536, 0).unwrap().outcome,
            Outcome::Value(Value::Int(want)),
            "{expr}"
        );
    }
    for source in [
        "#include <stdint.h>
int main(void){return 42;}",
        "#include <stdbool.h>
#include <stdint.h>
int64_t main(void){return INT64_C(42);}",
        "#include <stdint.h>
#include <stdbool.h>
int64_t main(void){return INT64_C(42);}",
        "#include <stdint.h>
_Bool f(int64_t a){return a>=INT64_C(0);} int main(void){if(f(INT64_C(1))){return 42;}else{return 0;}}",
    ] {assert!(import_c(source).is_ok(),"{source}");}
}

#[test]
fn typed_c_refuses_unsafe_promotions_and_signed_ub() {
    let hdr = "#include <stdint.h>
#include <stdbool.h>
";
    for body in [
        "int64_t f(int64_t x){return x+INT64_C(1);} int64_t main(void){return INT64_C(0);}",
        "int64_t f(int64_t x,int64_t y){return x-y;} int64_t main(void){return INT64_C(0);}",
        "int64_t f(int64_t x){return x*INT64_C(0);} int64_t main(void){return INT64_C(0);}",
        "int64_t f(int64_t x){return -x;} int64_t main(void){return INT64_C(0);}",
        "int64_t f(int64_t x){return +x;} int64_t main(void){return INT64_C(0);}",
        "int64_t f(void){return INT64_C(1);} int64_t main(void){return f()+INT64_C(1);}",
        "int64_t main(void){const int64_t v=INT64_MAX;return v+INT64_C(1);}",
        "int64_t main(void){return INT64_MAX+INT64_C(1);}",
        "int64_t main(void){return (INT64_MAX+INT64_C(1))-INT64_C(1);}",
        "int64_t main(void){return INT64_MIN-INT64_C(1);}",
        "int64_t main(void){return -INT64_MIN;}",
        "int64_t main(void){return INT64_MIN*(-INT64_C(1));}",
        "int64_t main(void){return INT64_C(9223372036854775808);}",
        "int64_t main(void){return INT64_C(-42);}",
        "int64_t main(void){return INT64_C(042);}",
        "int64_t main(void){return INT64_C(1U);}",
        "int64_t main(void){return UINT64_C(1);}",
        "int64_t main(void){return 42;}",
        "int64_t main(void){return (int64_t)42;}",
        "int64_t main(void){return INT64_C(1)--INT64_C(2);}",
        "int64_t main(void){return INT64_C(1)++INT64_C(2);}",
        "int64_t main(void){return INT64_C(1)<<INT64_C(63);}",
        "int64_t main(void){return -INT64_C(4)>>INT64_C(1);}",
        "int64_t main(void){return INT64_C(4)/INT64_C(0);}",
        "int64_t main(void){return INT64_MIN%(-INT64_C(1));}",
        "int64_t f(int64_t a){return a&true;} int64_t main(void){return INT64_C(0);}",
        "int64_t f(int64_t a,int64_t b){return a & b == INT64_C(0);} int64_t main(void){return INT64_C(0);}",
        "bool f(int64_t a){return a==true;} int64_t main(void){return INT64_C(0);}",
        "bool f(bool a){return a>true;} int64_t main(void){return INT64_C(0);}",
        "bool f(int64_t a){return !a;} int64_t main(void){return INT64_C(0);}",
        "bool f(int64_t a){return a;} int64_t main(void){return INT64_C(0);}",
        "bool f(int64_t a){return (a==INT64_C(0)&&a<INT64_C(1))==true;} int64_t main(void){return INT64_C(0);}",
        "int64_t main(void){if(INT64_C(1)){return INT64_C(1);}else{return INT64_C(0);}}",
        "int64_t f(int64_t a){return a;} int64_t main(void){return f(true);}",
        "uint64_t f(uint64_t a){return a;} int64_t main(void){return INT64_C(0);}",
        "bool int32_t(bool a){return a;} int64_t main(void){return INT64_C(0);}",
        "int main(void){return INT64_C(42);}",
    ] {
        let source = format!("{hdr}{body}");
        assert!(import_c(&source).is_err(), "admitted {source}");
    }
    for source in [
        "int64_t main(void){return INT64_C(0);}",
        "#include <stdint.h>
#include <stdint.h>
int64_t main(void){return INT64_C(0);}",
        "#include <stdbool.h>
#include <stdint.h>
#include <stdbool.h>
int64_t main(void){return INT64_C(0);}",
        "#include <stdint.h>
#include <limits.h>
int64_t main(void){return INT64_C(0);}",
    ] {
        assert!(import_c(source).is_err(), "{source}");
    }
}

#[test]
fn typed_c_local_witnesses_keep_arithmetic_and_precise_precedence() {
    let source = "#include <stdint.h>\nint64_t main(void){const int64_t a=INT64_C(20)+INT64_C(1);const int64_t b=a*INT64_C(2);const int64_t c=b/a;const int64_t d=b%a;const int64_t shift=c-INT64_C(1);const int64_t shifted=a<<shift;const int64_t restored=shifted>>shift;return -(-restored)+(b-a)+d;}";
    let text = import_c(source).unwrap();
    let m = ir::lower(&text).unwrap();
    let f = &m.functions[0];
    assert_eq!(
        f.ops
            .iter()
            .filter(|o| matches!(o, ir::Op::Bind(_)))
            .count(),
        7
    );
    for op in [
        ir::Op::Add,
        ir::Op::Sub,
        ir::Op::Mul,
        ir::Op::Div,
        ir::Op::Rem,
        ir::Op::Shl,
        ir::Op::Shr,
        ir::Op::Neg,
        ir::Op::Local(0),
    ] {
        assert!(f.ops.contains(&op), "lost {op:?}");
    }
    assert_eq!(
        vm::execute(&m, "main", &[], 65536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(42))
    );
    assert_eq!(text, import_c(source).unwrap());
    for (expr, value) in [
        ("INT64_C(3)+INT64_C(2)<<INT64_C(1)", 10),
        ("INT64_C(16)>>INT64_C(1)+INT64_C(1)", 4),
        ("INT64_C(21)/INT64_C(3)*INT64_C(6)", 42),
        ("INT64_C(18)%INT64_C(7)+INT64_C(2)", 6),
        ("INT64_C(7)<<INT64_C(1)&INT64_C(6)", 6),
        ("INT64_C(16)>>INT64_C(1)>>INT64_C(1)", 4),
    ] {
        let source = format!("#include <stdint.h>\nint64_t main(void){{return {expr};}}");
        let m = ir::lower(&import_c(&source).unwrap()).unwrap();
        assert_eq!(
            vm::execute(&m, "main", &[], 65536, 0).unwrap().outcome,
            vm::Outcome::Value(vm::Value::Int(value)),
            "{expr}"
        );
    }
}
#[test]
fn typed_c_signed_local_boundaries_and_negative_shift_refusals() {
    for (expr, value) in [
        ("-INT64_C(7)/INT64_C(3)", -2),
        ("-INT64_C(7)%INT64_C(3)", -1),
        ("INT64_C(7)/-INT64_C(3)", -2),
        ("INT64_C(7)%-INT64_C(3)", 1),
        ("INT64_MIN/INT64_C(1)", i64::MIN),
        ("INT64_MIN%INT64_C(1)", 0),
        ("INT64_C(0)<<INT64_C(63)", 0),
        ("INT64_MAX>>INT64_C(63)", 0),
        ("INT64_MAX<<INT64_C(0)", i64::MAX),
        ("INT64_C(1)<<INT64_C(62)", 1i64 << 62),
    ] {
        let source = format!("#include <stdint.h>\nint64_t main(void){{return {expr};}}");
        let m = ir::lower(&import_c(&source).unwrap()).unwrap();
        assert_eq!(
            vm::execute(&m, "main", &[], 65536, 0).unwrap().outcome,
            vm::Outcome::Value(vm::Value::Int(value))
        );
    }
    for body in [
        "return -INT64_C(1)<<INT64_C(0);",
        "return -INT64_C(1)>>INT64_C(0);",
        "return INT64_C(1)<<INT64_C(63);",
        "return INT64_C(0)<<INT64_C(64);",
        "return INT64_C(1)>>-INT64_C(1);",
        "return INT64_MIN/-INT64_C(1);",
        "return INT64_MIN%-INT64_C(1);",
        "return INT64_C(1)/INT64_C(0);",
        "const int64_t a=INT64_MIN;return a%-INT64_C(1);",
        "const int64_t a=-INT64_C(1);return a>>INT64_C(1);",
        "const int64_t a=INT64_MAX;return a<<INT64_C(1);",
        "const int64_t a=INT64_C(0);return INT64_C(10)/a;",
        "const int64_t a=INT64_C(1);a=INT64_C(2);return a;",
        "return INT64_C(42)/*comment*/;",
        "return INT64_C(42)//comment\n;",
        "return INT64_C(1)%>INT64_C(2);",
        "return INT64_C(1)<%INT64_C(2);",
    ] {
        let source = format!("#include <stdint.h>\nint64_t main(void){{{body}}}");
        assert!(import_c(&source).is_err(), "admitted {body}");
    }
    for source in [
        "#include <stdint.h>\nint64_t f(int64_t x){const int64_t v=x;return v+INT64_C(1);} int64_t main(void){return INT64_C(0);}",
        "#include <stdint.h>\nint64_t f(int64_t x){return x/INT64_C(1);} int64_t main(void){return INT64_C(0);}",
        "#include <stdint.h>\nint64_t f(void){return INT64_C(1);} int64_t main(void){const int64_t v=f();return v+INT64_C(1);}",
        "#include <stdint.h>\nint64_t main(void){const int64_t a=INT64_C(1);const int64_t a=INT64_C(2);return a;}",
    ] {
        assert!(import_c(source).is_err(), "admitted {source}");
    }
}
