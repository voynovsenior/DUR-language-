#![forbid(unsafe_code)]
use durc::next::{genesis_typed::lower, genesis_typed_morph::emit};
use std::{
    fs,
    path::Path,
    process::{Command, Output},
};
#[path = "support/temp_dir.rs"]
mod temp;
const SOURCE: &str = include_str!("../examples/genesis/typed_javascript_demo.dur");
#[test]
fn java_exact_and_fail_closed() {
    let m = lower(SOURCE).unwrap();
    let java = emit(&m, "java").unwrap();
    assert!(java.contains("public final class DurProgram"));
    assert!(java.contains("public static long dur_fn_main()"));
    assert!(java.contains("public static boolean dur_fn_beq(Boolean dur_arg_a, Boolean dur_arg_b)"));
    assert!(java.contains("private static long dur_impl_add(long dur_arg_a, long dur_arg_b)"));
    assert!(java.contains("Math.addExact"));
    let mut invalid = m;
    invalid.functions[0].ops.clear();
    assert!(emit(&invalid, "java").is_err());
}
fn javac(java: &std::ffi::OsStr, root: &Path, files: &[&str], out: &str) -> Output {
    Command::new(java)
        .current_dir(root)
        .args([
            "-m",
            "jdk.compiler/com.sun.tools.javac.Main",
            "-Xlint:all",
            "-Werror",
            "-d",
            out,
        ])
        .args(files)
        .output()
        .unwrap()
}
#[test]
#[ignore = "requires actual javac module and Java runtime"]
fn javac_strict_boxed_boundary_and_runtime() {
    let root = temp::reserve("typed-morph-java");
    let target = root.join("DurProgram.java");
    fs::write(&target, emit(&lower(SOURCE).unwrap(), "java").unwrap()).unwrap();
    let java = std::env::var_os("DUR_JAVA_PATH").unwrap_or_else(|| "java".into());
    let r = javac(&java, &root, &["DurProgram.java"], "classes");
    assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
    let r = Command::new(&java)
        .current_dir(&root)
        .args(["-cp", "classes", "DurProgram"])
        .output()
        .unwrap();
    assert!(r.status.success());
    assert_eq!(r.stdout, b"42\n");
    fs::write(
        root.join("Driver.java"),
        r#"public final class Driver {
   private static void trap(Runnable f, DurProgram.TrapKind k) {
      try {f.run();throw new AssertionError("missing trap");}
      catch(DurProgram.DurTrap t){if(t.kind!=k)throw t;}
   }
   private static void check(boolean b){if(!b)throw new AssertionError("mismatch");}
   public static void main(String[] args) {
     check(DurProgram.dur_fn_add(Long.MAX_VALUE-1L,1L)==Long.MAX_VALUE);
     check(DurProgram.dur_fn_remi(-7L,3L)==-1L);
     check(DurProgram.dur_fn_shl(-1L,63L)==Long.MIN_VALUE);
     check(DurProgram.dur_fn_shr(-7L,1L)==-4L);
     check(!DurProgram.dur_fn_lazyand(false,0L));
     check(DurProgram.dur_fn_lazyor(true,0L));
     check(!DurProgram.dur_fn_beq(true,false));
     trap(()->DurProgram.dur_fn_add(Long.MAX_VALUE,1L),DurProgram.TrapKind.overflow);
     trap(()->DurProgram.dur_fn_divi(Long.MIN_VALUE,-1L),DurProgram.TrapKind.overflow);
     trap(()->DurProgram.dur_fn_remi(Long.MIN_VALUE,-1L),DurProgram.TrapKind.overflow);
     trap(()->DurProgram.dur_fn_divi(1L,0L),DurProgram.TrapKind.division_by_zero);
     trap(()->DurProgram.dur_fn_shr(1L,-1L),DurProgram.TrapKind.invalid_shift);
     trap(()->DurProgram.dur_fn_eager(Long.MAX_VALUE,0L),DurProgram.TrapKind.overflow);
     try{DurProgram.dur_fn_add(null,1L);throw new AssertionError("null accepted");}
     catch(NullPointerException expected){}
     try{DurProgram.dur_fn_beq(null,true);throw new AssertionError("null accepted");}
     catch(NullPointerException expected){}
     System.out.println("ok:strict-java");
   }
}"#,
    )
    .unwrap();
    let r = javac(&java, &root, &["DurProgram.java", "Driver.java"], "classes");
    assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
    for flags in [vec![], vec!["-Xint"]] {
        let r = Command::new(&java)
            .current_dir(&root)
            .args(flags)
            .args(["-cp", "classes", "Driver"])
            .output()
            .unwrap();
        assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
        assert_eq!(r.stdout, b"ok:strict-java\n");
    }
    for (i, bad) in [
        "DurProgram.dur_fn_add(1,2L);",
        "DurProgram.dur_fn_add(true,2L);",
        "DurProgram.dur_fn_add(1L);",
        "DurProgram.dur_fn_add(1L,2L,3L);",
        "DurProgram.dur_fn_beq(1L,true);",
        "DurProgram.dur_fn_add(Integer.valueOf(1),2L);",
        "Number n=Long.valueOf(1L);DurProgram.dur_fn_add(n,2L);",
        "int wrong=DurProgram.dur_fn_add(1L,2L);",
    ]
    .into_iter()
    .enumerate()
    {
        let file = format!("Bad{i}.java");
        fs::write(
            root.join(&file),
            format!("final class Bad{i}{{void bad(){{{bad}}}}}"),
        )
        .unwrap();
        let r = javac(
            &java,
            &root,
            &["DurProgram.java", &file],
            &format!("bad{i}"),
        );
        assert!(!r.status.success(), "implicit conversion accepted: {bad}");
        let diag = String::from_utf8_lossy(&r.stderr);
        assert!(
            diag.contains("incompatible types") || diag.contains("cannot be applied"),
            "unexpected rejection: {diag}"
        );
    }
    fs::write(
        &target,
        emit(&lower("int main(){return 1/0;}").unwrap(), "java").unwrap(),
    )
    .unwrap();
    let r = javac(&java, &root, &["DurProgram.java"], "trapclasses");
    assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
    let r = Command::new(&java)
        .current_dir(&root)
        .args(["-cp", "trapclasses", "DurProgram"])
        .output()
        .unwrap();
    assert_eq!(r.status.code(), Some(1));
    assert!(r.stdout.is_empty());
    assert_eq!(r.stderr, b"DUR: arithmetic trap\n");
    fs::remove_dir_all(root).unwrap();
}
