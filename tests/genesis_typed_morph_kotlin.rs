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
fn kotlin_exact_and_fail_closed() {
    let m = lower(SOURCE).unwrap();
    let kt = emit(&m, "kotlin").unwrap();
    assert!(kt.contains("object DurProgram"));
    assert!(kt.contains("fun dur_fn_main(): Long"));
    assert!(kt.contains("fun dur_fn_beq(dur_arg_a: Boolean, dur_arg_b: Boolean): Boolean"));
    assert!(kt.contains("Math.addExact"));
    let mut invalid = m;
    invalid.functions[0].ops.clear();
    assert!(emit(&invalid, "kotlin").is_err());
}
fn compile(
    kotlinc: &std::ffi::OsStr,
    root: &Path,
    files: &[&str],
    out: &str,
    cp: Option<&str>,
) -> Output {
    let mut c = Command::new(kotlinc);
    c.current_dir(root)
        .args(["-Werror", "-jvm-target", "21", "-d", out]);
    if let Some(cp) = cp {
        c.args(["-classpath", cp]);
    }
    c.args(files).output().unwrap()
}
#[test]
#[ignore = "requires actual pinned kotlinc JVM and Java runtime"]
fn kotlin_strict_types_and_checked_jvm() {
    let root = temp::reserve("typed-morph-kotlin");
    let target = root.join("DurProgram.kt");
    fs::write(&target, emit(&lower(SOURCE).unwrap(), "kotlin").unwrap()).unwrap();
    let compiler = std::env::var_os("DUR_KOTLINC_PATH").expect("DUR_KOTLINC_PATH required");
    let java = std::env::var_os("DUR_JAVA_PATH").unwrap_or_else(|| "java".into());
    let stdlib = Path::new(&compiler)
        .parent()
        .unwrap()
        .parent()
        .unwrap()
        .join("lib/kotlin-stdlib.jar");
    let r = compile(&compiler, &root, &["DurProgram.kt"], "classes", None);
    assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
    let cp = std::env::join_paths([root.join("classes"), stdlib.clone()]).unwrap();
    let r = Command::new(&java)
        .current_dir(&root)
        .arg("-cp")
        .arg(&cp)
        .arg("DurProgram")
        .output()
        .unwrap();
    assert!(r.status.success());
    assert_eq!(r.stdout, b"42\n");
    fs::write(
        root.join("Driver.kt"),
        r#"private fun trap(kind:DurProgram.TrapKind, f:()->Unit) {
    try {f(); error("missing trap")}
    catch (e:DurProgram.DurTrap) {check(e.kind==kind)}
}
object Driver {
    @JvmStatic fun main(args:Array<String>) {
        check(DurProgram.dur_fn_add(Long.MAX_VALUE-1L,1L)==Long.MAX_VALUE)
        check(DurProgram.dur_fn_remi(-7L,3L)==-1L)
        check(DurProgram.dur_fn_shl(-1L,63L)==Long.MIN_VALUE)
        check(DurProgram.dur_fn_shr(-7L,1L)==-4L)
        check(!DurProgram.dur_fn_lazyand(false,0L))
        check(DurProgram.dur_fn_lazyor(true,0L))
        check(!DurProgram.dur_fn_beq(true,false))
        // Exactly representable literals have contextual Kotlin Long type.
        check(DurProgram.dur_fn_add(1,2)==3L)
        trap(DurProgram.TrapKind.overflow){DurProgram.dur_fn_add(Long.MAX_VALUE,1L)}
        trap(DurProgram.TrapKind.overflow){DurProgram.dur_fn_divi(Long.MIN_VALUE,-1L)}
        trap(DurProgram.TrapKind.overflow){DurProgram.dur_fn_remi(Long.MIN_VALUE,-1L)}
        trap(DurProgram.TrapKind.division_by_zero){DurProgram.dur_fn_divi(1L,0L)}
        trap(DurProgram.TrapKind.invalid_shift){DurProgram.dur_fn_shr(1L,-1L)}
        trap(DurProgram.TrapKind.overflow){DurProgram.dur_fn_eager(Long.MAX_VALUE,0L)}
        println("ok:strict-kotlin")
    }
}"#,
    )
    .unwrap();
    let r = compile(
        &compiler,
        &root,
        &["DurProgram.kt", "Driver.kt"],
        "classes",
        None,
    );
    assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
    for flags in [vec![], vec!["-Xint"]] {
        let r = Command::new(&java)
            .current_dir(&root)
            .args(flags)
            .arg("-cp")
            .arg(&cp)
            .arg("Driver")
            .output()
            .unwrap();
        assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
        assert_eq!(
            r.stdout,
            b"ok:strict-kotlin
"
        );
    }
    for (i, bad) in [
        "val i:Int=1;DurProgram.dur_fn_add(i,2L)",
        "DurProgram.dur_fn_add(true,2L)",
        "DurProgram.dur_fn_add(1L)",
        "DurProgram.dur_fn_add(1L,2L,3L)",
        "DurProgram.dur_fn_beq(1L,true)",
        "DurProgram.dur_fn_add(null,2L)",
        "val n:Number=1L;DurProgram.dur_fn_add(n,2L)",
        "val wrong:Int=DurProgram.dur_fn_add(1L,2L)",
    ]
    .into_iter()
    .enumerate()
    {
        let file = format!("Bad{i}.kt");
        fs::write(root.join(&file), format!("fun bad{i}(){{{bad}}}")).unwrap();
        let r = compile(
            &compiler,
            &root,
            &[&file],
            &format!("bad{i}"),
            Some("classes"),
        );
        assert!(!r.status.success(), "wrong type accepted: {bad}");
        let diag = String::from_utf8_lossy(&r.stderr);
        assert!(diag.contains("error:"), "unexpected rejection: {diag}");
    }
    fs::write(
        &target,
        emit(&lower("int main(){return 1/0;}").unwrap(), "kotlin").unwrap(),
    )
    .unwrap();
    let r = compile(&compiler, &root, &["DurProgram.kt"], "trapclasses", None);
    assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
    let cp = std::env::join_paths([root.join("trapclasses"), stdlib]).unwrap();
    let r = Command::new(&java)
        .current_dir(&root)
        .arg("-cp")
        .arg(cp)
        .arg("DurProgram")
        .output()
        .unwrap();
    assert_eq!(r.status.code(), Some(1));
    assert!(r.stdout.is_empty());
    assert_eq!(
        r.stderr,
        b"DUR: arithmetic trap
"
    );
    fs::remove_dir_all(root).unwrap();
}
