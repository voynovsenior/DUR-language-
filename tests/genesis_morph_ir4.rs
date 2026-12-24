#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use durc::next::{
    genesis::{lower, Op},
    genesis_morph, genesis_python,
};
use std::fs;
use std::process::Command;

const TREE: &str = "
int pick(int x) {
    int pivot = plus(2);
    if (x < pivot) {
        if (x == 0) { return 11; } else { return plus(x); }
    } else {
        if (x == pivot) { return 33; } else { return 9223372036854775807 + 1; }
    }
}
int plus(int x) { return x + 1; }
";

#[test]
fn nested_branches_via_dur_convert_run_on_each_real_target() {
    let dir = temp_dir::reserve("genesis-ir4-morph");
    let source = dir.join("tree.dur");
    for (x, expected) in [(0, Some(11)), (1, Some(2)), (3, Some(33)), (4, None)] {
        fs::write(
            &source,
            format!("{TREE} int main() {{ return pick({x}); }}"),
        )
        .unwrap();
        for (target, ext) in [("c", "c"), ("rust", "rs"), ("python", "py")] {
            let code = dir.join(format!("tree_{x}.{ext}"));
            let exe = dir.join("tree");
            let convert = Command::new(env!("CARGO_BIN_EXE_dur"))
                .arg("convert")
                .arg(&source)
                .args(["--to", target, "--out"])
                .arg(&code)
                .output()
                .unwrap();
            assert!(convert.status.success(), "{target}: {convert:?}");
            let run = if target == "python" {
                Command::new("python3").arg(&code).output().unwrap()
            } else {
                let (compiler, flags) = if target == "c" {
                    (
                        "cc",
                        &[
                            "-std=c11",
                            "-O2",
                            "-pedantic-errors",
                            "-Wall",
                            "-Wextra",
                            "-Werror",
                            // Clang diagnoses unused canonical static-inline helpers.
                            // Keep the warning, not an error: changing generated C bytes
                            // would invalidate exact sidecar imports from older profiles.
                            "-Wno-error=unused-function",
                        ][..],
                    )
                } else {
                    (
                        "rustc",
                        &["--edition=2021", "-Copt-level=2", "-Dwarnings"][..],
                    )
                };
                let compile = Command::new(compiler)
                    .args(flags)
                    .arg(&code)
                    .arg("-o")
                    .arg(&exe)
                    .output()
                    .unwrap();
                assert!(compile.status.success(), "{target}: {compile:?}");
                Command::new(&exe).output().unwrap()
            };
            if let Some(value) = expected {
                assert!(run.status.success(), "{target}: {run:?}");
                assert!(run.stderr.is_empty());
                assert_eq!(run.stdout, format!("{value}\n").as_bytes());
            } else {
                assert_eq!(run.status.code(), Some(1), "{target}: {run:?}");
                assert!(run.stdout.is_empty());
                assert_eq!(run.stderr, b"DUR: arithmetic trap: overflow\n");
            }
        }
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn invalid_nested_split_must_not_generate_any_target() {
    let module = lower(&format!("{TREE} int main() {{ return pick(3); }}")).unwrap();
    let fi = module
        .functions
        .iter()
        .position(|f| f.name == "pick")
        .unwrap();
    let splits: Vec<_> = module.functions[fi]
        .ops
        .iter()
        .enumerate()
        .filter_map(|(i, op)| match op {
            Op::BranchFalse(t) => Some((i, *t)),
            _ => None,
        })
        .collect();
    assert_eq!(splits.len(), 3);
    for target in [0, splits[1].0, splits[0].1, splits[2].1, usize::MAX] {
        let mut bad = module.clone();
        bad.functions[fi].ops[splits[1].0] = Op::BranchFalse(target);
        assert!(bad.validate().is_err(), "{target}");
        assert!(genesis_morph::emit(&bad, "c").is_err());
        assert!(genesis_morph::emit(&bad, "rust").is_err());
        assert!(genesis_python::emit(&bad).is_err());
    }
}
