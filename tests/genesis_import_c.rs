use durc::next::genesis::lower;
use durc::next::genesis_import_c::import_c;
use durc::next::genesis_vm::{execute, Outcome, TrapKind};

fn run(c: &str, function: &str, args: &[i64]) -> Outcome {
    let dur = import_c(c).unwrap();
    let m = lower(&dur).unwrap();
    execute(&m, function, args, 10000, 0).unwrap().outcome
}

#[test]
fn metadata_free_editable_conversion_and_execution() {
    let c = "#include <stdint.h>\nint64_t square(int64_t x){return x*x;} int64_t main(void){ const int64_t a=7;return square(a);}";
    let out = import_c(c).unwrap();
    assert!(out.contains("int square(int x)"));
    assert!(out.contains("int a = 7;"));
    assert_eq!(run(c, "main", &[]), Outcome::Value(49));
    let c="int64_t g(int64_t x,int64_t y){return x-y;} int64_t f(int64_t x){int64_t const a=x*2;return g(a,1+2);} int64_t main(){return f(4);}";
    assert_eq!(run(c, "main", &[]), Outcome::Value(5));
    assert_eq!(run(c, "f", &[-5]), Outcome::Value(-13));
}

#[test]
fn comparisons_and_checked_i64_extension() {
    let c =
        "int64_t h(int64_t x){if((x<0)){return -x;}else{return x;}} int64_t main(){return h(-7);}";
    assert_eq!(run(c, "main", &[]), Outcome::Value(7));
    let Outcome::Trap(t) = run(c, "h", &[i64::MIN]) else {
        panic!("expected overflow")
    };
    assert_eq!(t.kind, TrapKind::Overflow);
    let c = "int64_t main(){if(1<2){return 1;}else{return 9223372036854775807+1;}}";
    assert_eq!(run(c, "main", &[]), Outcome::Value(1));
    let c = "int64_t main(){return (1000000000+1000000000)*3 + 3000000000;}";
    assert!(import_c(c).is_err()); // C int32 sub-expression overflow
    assert_eq!(
        run("int64_t main(){return 3000000000+3000000000;}", "main", &[]),
        Outcome::Value(6000000000)
    );
}

#[test]
fn unsupported_c_and_host_effects_fail_closed() {
    for s in [
        "#define A 1\nint64_t main(){return A;}",
        "#include <stdlib.h>\nint64_t main(){return 0;}",
        "#include <stdint.h>\n#include <stdio.h>\nint64_t main(){return 0;}",
        "int64_t main(){return system(1);}",
        "int64_t main(){return 1U;}",
        "int64_t main(){return 010;}",
        "int64_t main(){return 9223372036854775808;}",
        "int64_t main(){return INT64_MAX;}",
        "int64_t main(){return (int64_t)1;}",
        "int64_t main(){int64_t *a=0;return *a;}",
        "int64_t main(){int64_t a=1;a=2;return a;}",
        "int64_t main(){int64_t a=1;return --a;}",
        "int64_t main(){return (1<<2);}",
        "int64_t main(){return 1%0;}",
        "int64_t main(){return 1==2;}",
        "int64_t main(){if(1){return 1;}else{return 0;}}",
        "int64_t main(){while(1){return 1;}return 0;}",
        "int64_t main(){int64_t a=a;return a;}",
        "int64_t f(int64_t x){return x;} int64_t main(){int64_t f=f(1);return f;}",
        "int64_t main(){return f(1);} int64_t f(int64_t x){return x;}",
        "int64_t main(){return main();}",
        "int64_t main(){return 2000000000+2000000000;}",
        "int64_t main(){return -(-2147483647-1);}",
        "int64_t INT64_MAX(){return 1;} int64_t main(){return INT64_MAX();}",
        "int64_t uintptr_t(){return 1;} int64_t main(){return uintptr_t();}",
        "int64_t main(){return 1;}//\\\n",
        "int64_t main(){return 1;}??/",
        "int64_t main(){return 1;} /*",
        "int64_t main(){return 1;} int64_t x=3;",
        "int64_t main(int64_t x){return x;}",
    ] {
        assert!(import_c(s).is_err(), "{s:?}");
    }
}

#[test]
fn bounded_parser_and_reproducibility() {
    let c = "/*comment*/int64_t main(void){ // nothing\n return 1- -2; }";
    assert_eq!(import_c(c).unwrap(), import_c(c).unwrap());
    assert!(import_c("int64_t main(){return 1;} // hidden\r int64_t other(){return 2;}").is_err());
    assert!(import_c("#include <stdint.h>\r\nint64_t main(){return 1;}\r\n").is_ok());
    assert_eq!(run(c, "main", &[]), Outcome::Value(3));
    let deep = format!(
        "int64_t main(){{return {}1{};}}",
        "(".repeat(60),
        ")".repeat(60)
    );
    assert!(import_c(&deep).is_err());
    assert!(import_c(&" ".repeat(65537)).is_err());
}
