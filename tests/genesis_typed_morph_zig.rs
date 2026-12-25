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
fn zig_exact_and_fail_closed() {
    let m = lower(SOURCE).unwrap();
    let zig = emit(&m, "zig").unwrap();
    assert!(zig.contains("pub fn dur_fn_main() DurError!i64"));
    assert!(zig.contains("pub const DurError"));
    assert!(zig.contains("@addWithOverflow"));
    assert!(zig.contains("@TypeOf"));
    let mut invalid = m;
    invalid.functions[0].ops.clear();
    assert!(emit(&invalid, "zig").is_err());
}
fn build(zig: &std::ffi::OsStr, root: &Path, input: &str, exe: &str, mode: &str) -> Output {
    Command::new(zig)
        .current_dir(root)
        .args(["build-exe", input, "-O", mode, "--cache-dir", "cache", "--global-cache-dir", "global-cache"])
        .arg(format!("-femit-bin={exe}"))
        .output()
        .unwrap()
}
#[test]
#[ignore = "requires actual pinned Zig compiler; run explicit gate"]
fn zig_native_strict_types_and_error_union() {
    let root = temp::reserve("typed-morph-zig");
    fs::write(
        root.join("module.zig"),
        emit(&lower(SOURCE).unwrap(), "zig").unwrap(),
    )
    .unwrap();
    let zig = std::env::var_os("DUR_ZIG_PATH").expect("DUR_ZIG_PATH required");
    for mode in ["Debug", "ReleaseFast"] {
        let r = build(&zig, &root, "module.zig", "entry", mode);
        assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
        let r = Command::new(root.join("entry")).output().unwrap();
        assert!(r.status.success());
        assert_eq!(r.stdout, b"42\n");
    }
    fs::write(root.join("driver.zig"),r#"const std=@import("std");
const d=@import("module.zig");
fn check(b:bool) void { if(!b) @panic("mismatch"); }
pub fn main() !void {
 const MIN=std.math.minInt(i64);
 const MAX=std.math.maxInt(i64);
 check((try d.dur_fn_add(@as(i64,MAX-1),@as(i64,1)))==MAX);
 check((try d.dur_fn_remi(@as(i64,-7),@as(i64,3)))==-1);
 check((try d.dur_fn_shl(@as(i64,-1),@as(i64,63)))==MIN);
 check((try d.dur_fn_shr(@as(i64,-7),@as(i64,1)))==-4);
 check(!(try d.dur_fn_lazyand(false,@as(i64,0))));
 check(try d.dur_fn_lazyor(true,@as(i64,0)));
 check(!(try d.dur_fn_beq(true,false)));
 if(d.dur_fn_add(@as(i64,MAX),@as(i64,1))) |_| @panic("missing overflow") else |e| check(e==error.Overflow);
 if(d.dur_fn_divi(@as(i64,MIN),@as(i64,-1))) |_| @panic("missing overflow") else |e| check(e==error.Overflow);
 if(d.dur_fn_remi(@as(i64,MIN),@as(i64,-1))) |_| @panic("missing overflow") else |e| check(e==error.Overflow);
 if(d.dur_fn_divi(@as(i64,1),@as(i64,0))) |_| @panic("missing div0") else |e| check(e==error.DivisionByZero);
 if(d.dur_fn_shr(@as(i64,1),@as(i64,-1))) |_| @panic("missing invalid shift") else |e| check(e==error.InvalidShift);
 if(d.dur_fn_eager(@as(i64,MAX),@as(i64,0))) |_| @panic("wrong trap order") else |e| check(e==error.Overflow);
 try std.io.getStdOut().writer().writeAll("ok:strict-zig\n");
}
"#).unwrap();
    for mode in ["Debug", "ReleaseFast"] {
        let r = build(&zig, &root, "driver.zig", "driver", mode);
        assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
        let r = Command::new(root.join("driver")).output().unwrap();
        assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
        assert_eq!(r.stdout, b"ok:strict-zig\n");
    }
    for (i, bad) in [
        "_=d.dur_fn_add(2,@as(i64,3)) catch unreachable;",
        "_=d.dur_fn_add(@as(i32,2),@as(i64,3)) catch unreachable;",
        "_=d.dur_fn_add(true,@as(i64,3)) catch unreachable;",
        "_=d.dur_fn_add(@as(i64,2)) catch unreachable;",
        "_=d.dur_fn_add(@as(i64,2),@as(i64,3),@as(i64,4)) catch unreachable;",
        "_=d.dur_fn_beq(@as(i64,1),true) catch unreachable;",
        "_=d.dur_fn_beq(@as(u1,1),true) catch unreachable;",
    ]
    .into_iter()
    .enumerate()
    {
        let file = format!("bad{i}.zig");
        fs::write(
            root.join(&file),
            format!("const d=@import(\"module.zig\");pub fn main() void{{{bad}}}"),
        )
        .unwrap();
        let r = build(&zig, &root, &file, &format!("bad{i}"), "ReleaseFast");
        assert!(!r.status.success(), "wrong type accepted: {bad}");
        let diag = String::from_utf8_lossy(&r.stderr);
        assert!(
            diag.contains("DUR: exact") || diag.contains("argument(s)"),
            "unexpected rejection: {diag}"
        );
    }
    fs::write(
        root.join("trap.zig"),
        emit(&lower("int main(){return 1/0;}").unwrap(), "zig").unwrap(),
    )
    .unwrap();
    let r = build(&zig, &root, "trap.zig", "trap", "ReleaseFast");
    assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
    let r = Command::new(root.join("trap")).output().unwrap();
    assert_eq!(r.status.code(), Some(1));
    assert!(r.stdout.is_empty());
    assert_eq!(r.stderr, b"DUR: arithmetic trap\n");
    fs::remove_dir_all(root).unwrap();
}
