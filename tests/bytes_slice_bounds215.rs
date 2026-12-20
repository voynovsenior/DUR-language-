#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;
use std::{fs, process::Command};

#[test]
fn cli_reports_the_failing_byte_operation_for_all_range_shapes() {
    let dir = temp_dir::reserve("dur-byte-bounds");
    let cli = env!("CARGO_BIN_EXE_dur-next");
    let mut batch = Command::new(cli);
    batch.args(["build-batch", "--profile", "speed"]);
    let mut runs = Vec::new();
    for (name, expression, code, stdout, stderr) in [
        ("ok", "bytes_get(bytes_slice(b,0,1),0)+bytes_len(bytes_slice(b,0,0))+bytes_len(bytes_slice(b,1,1))", 0, "42\n", ""),
        ("neg_start", "bytes_len(bytes_slice(b,-1,0))", 1, "", "DUR runtime error: bytes slice out of bounds\n"),
        ("neg_end", "bytes_len(bytes_slice(b,0,-1))", 1, "", "DUR runtime error: bytes slice out of bounds\n"),
        ("high_end", "bytes_len(bytes_slice(b,0,9223372036854775807))", 1, "", "DUR runtime error: bytes slice out of bounds\n"),
        ("reversed", "bytes_len(bytes_slice(b,1,0))", 1, "", "DUR runtime error: bytes slice out of bounds\n"),
        ("index", "bytes_get(b,-1)", 1, "", "DUR runtime error: bytes index out of bounds\n"),
    ] {
        let input = dir.join(format!("{name}.dur"));
        let output = dir.join(format!("{name}{}", std::env::consts::EXE_SUFFIX));
        fs::write(&input, format!("int main(){{Bytes b=bytes_from_hex(\"2a\");return {expression};}}")).unwrap();
        batch.arg(input).arg(&output);
        runs.push((name, output, code, stdout, stderr));
    }
    let built = batch.output().unwrap();
    assert!(built.status.success(), "{built:?}");
    for (name, path, code, stdout, stderr) in runs {
        let run = Command::new(path).output().unwrap();
        assert_eq!(run.status.code(), Some(code), "{name}: {run:?}");
        assert_eq!(String::from_utf8_lossy(&run.stdout).replace("\r\n", "\n"), stdout, "{name}");
        assert_eq!(String::from_utf8_lossy(&run.stderr).replace("\r\n", "\n"), stderr, "{name}");
    }
    fs::remove_dir_all(dir).unwrap();
}
