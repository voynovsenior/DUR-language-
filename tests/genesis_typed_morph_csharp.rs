use std::{fs, process::Command};
#[test]
fn typed_csharp_emitter_and_alias_are_strict() {
    let compiler=env!("CARGO_BIN_EXE_dur-genesis");
    let src=std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/genesis/typed_javascript_demo.dur");
    let run=|target:&str| Command::new(compiler).arg("typed").arg("convert").arg(&src).args(["--to",target]).output().unwrap();
    let output=run("csharp");assert!(output.status.success());assert_eq!(output.stdout,run("cs").stdout);
    let text=String::from_utf8(output.stdout).unwrap();
    for observed in ["public static class DurProgram", "checked(a+b)", "long.MinValue", "DUR: exact long required", "DUR: exact bool required", "private static long dur_impl_add", "public static long dur_fn_add", "dur_impl_add(dur_i64(", "DurError.DivisionByZero"] {assert!(text.contains(observed),"{observed}");}
    let dir=std::env::temp_dir().join(format!("dur-csharp-negative-{}",std::process::id()));fs::create_dir(&dir).unwrap();let target=dir.join("DurProgram.cs");let dest=dir.join("forbidden.dur");fs::write(&target,text).unwrap();
    let output=Command::new(compiler).args(["typed","import-source"]).arg(&target).args(["--from","csharp","--out"]).arg(&dest).output().unwrap();assert!(!output.status.success()&&!dest.exists()); fs::remove_dir_all(dir).unwrap();
}
