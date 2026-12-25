#![forbid(unsafe_code)]
use durc::next::{genesis_typed::lower, genesis_typed_morph::emit};
use std::{fs, path::Path, process::Command};
#[path = "support/temp_dir.rs"]
mod temp;
const SOURCE: &str = include_str!("../examples/genesis/typed_javascript_demo.dur");
#[test]
fn cpp17_exact_and_fail_closed() {
    let m = lower(SOURCE).unwrap();
    let cpp = emit(&m, "cpp").unwrap();
    assert_eq!(cpp, emit(&m, "c++").unwrap());
    assert!(cpp.contains("inline std::int64_t dur_fn_main()"));
    assert!(cpp.contains("std::enable_if_t<!std::is_same_v"));
    assert!(cpp.contains("enum class TrapKind"));
    assert!(!cpp.contains("__int128"));
    let mut invalid = m;
    invalid.functions[0].ops.clear();
    assert!(emit(&invalid, "cpp").is_err());
}
fn build(cxx: &std::ffi::OsStr, source: &Path, exe: &Path, flags: &str) -> std::process::Output {
    Command::new(cxx)
        .args([
            "-std=c++17",
            "-pedantic-errors",
            "-Wall",
            "-Wextra",
            "-Werror",
            flags,
            "-fsanitize=undefined",
            "-fno-sanitize-recover=all",
        ])
        .arg(source)
        .arg("-o")
        .arg(exe)
        .output()
        .unwrap()
}
#[test]
#[ignore = "requires actual C++17 compiler and UBSan"]
fn cpp17_strict_calls_and_traps() {
    let root = temp::reserve("typed-morph-cpp");
    let target = root.join("module.cpp");
    fs::write(&target, emit(&lower(SOURCE).unwrap(), "cpp").unwrap()).unwrap();
    let cxx = std::env::var_os("CXX").unwrap_or_else(|| "g++".into());
    let exe = root.join("run");
    for opt in ["-O0", "-O2"] {
        let r = build(&cxx, &target, &exe, opt);
        assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
        let r = Command::new(&exe).output().unwrap();
        assert!(r.status.success());
        assert_eq!(r.stdout, b"42\n");
    }
    let driver = root.join("driver.cpp");
    fs::write(
        &driver,
        r#"#define DUR_GENESIS_NO_MAIN
#include "module.cpp"
#include <cassert>
using namespace dur_genesis;
template<class F> void expect(F f, TrapKind k) {
   try{ f(); assert(false); }
   catch(const DurTrap& trap){assert(trap.kind()==k);}
}
int main(){
 const I64 MIN=std::numeric_limits<I64>::min(),MAX=std::numeric_limits<I64>::max();
 assert(dur_fn_add(MAX-I64{1},I64{1})==MAX);
 assert(dur_fn_remi(I64{-7},I64{3})==-1);
 assert(dur_fn_shl(I64{-1},I64{63})==MIN);
 assert(dur_fn_shr(I64{-7},I64{1})==-4);
 assert(!dur_fn_lazyand(false,I64{0}));
 assert(dur_fn_lazyor(true,I64{0}));
 assert(!dur_fn_beq(true,false));
 expect([&]{dur_fn_add(MAX,I64{1});},TrapKind::overflow);
 expect([&]{dur_fn_divi(MIN,I64{-1});},TrapKind::overflow);
 expect([&]{dur_fn_remi(MIN,I64{-1});},TrapKind::overflow);
 expect([&]{dur_fn_divi(I64{1},I64{0});},TrapKind::division_by_zero);
 expect([&]{dur_fn_shr(I64{1},I64{-1});},TrapKind::invalid_shift);
 expect([&]{dur_fn_eager(MAX,I64{0});},TrapKind::overflow);
 std::cout<<"ok:strict-cpp17\n";
}
"#,
    )
    .unwrap();
    let r = build(&cxx, &driver, &exe, "-O2");
    assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
    let r = Command::new(&exe).output().unwrap();
    assert!(r.status.success());
    assert_eq!(r.stdout, b"ok:strict-cpp17\n");
    for bad in [
        "dur_fn_add(1,I64{2});",
        "dur_fn_add(true,I64{2});",
        "dur_fn_add(I64{1},I64{2},I64{3});",
        "dur_fn_add(I64{1});",
        "dur_fn_beq(I64{1},true);",
        "dur_fn_beq(1,true);",
        "struct X{operator I64() const{return 1;}};dur_fn_add(X{},I64{2});",
    ] {
        fs::write(&driver,format!("#define DUR_GENESIS_NO_MAIN\n#include \"module.cpp\"\nusing namespace dur_genesis; int main(){{{bad}}}\n")).unwrap();
        let r = Command::new(&cxx)
            .args(["-std=c++17", "-pedantic-errors", "-fsyntax-only"])
            .arg(&driver)
            .output()
            .unwrap();
        assert!(!r.status.success(), "wrong type accepted: {bad}");
        assert!(
            String::from_utf8_lossy(&r.stderr).contains("deleted"),
            "unexpected rejection: {}",
            String::from_utf8_lossy(&r.stderr)
        );
    }
    fs::write(&driver,"#define DUR_GENESIS_NO_MAIN\n#include \"module.cpp\"\nusing namespace dur_genesis; int main(){dur_fn_add({true},I64{2});}\n").unwrap();
    let r = Command::new(&cxx)
        .args(["-std=c++17", "-pedantic-errors", "-fsyntax-only"])
        .arg(&driver)
        .output()
        .unwrap();
    assert!(
        !r.status.success(),
        "braced list bypassed exact-type deduction"
    );
    let trap = root.join("trap.cpp");
    fs::write(
        &trap,
        emit(&lower("int main(){return 1/0;}").unwrap(), "cpp").unwrap(),
    )
    .unwrap();
    let r = build(&cxx, &trap, &exe, "-O2");
    assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
    let r = Command::new(&exe).output().unwrap();
    assert_eq!(r.status.code(), Some(1));
    assert!(r.stdout.is_empty());
    assert_eq!(r.stderr, b"DUR: arithmetic trap\n");
    fs::remove_dir_all(root).unwrap();
}
