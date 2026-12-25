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
fn typescript_esm_exact_and_fail_closed() {
    let m = lower(SOURCE).unwrap();
    let ts = emit(&m, "typescript").unwrap();
    assert_eq!(ts, emit(&m, "ts").unwrap());
    assert!(ts.contains("export function dur_fn_main(): bigint"));
    assert!(
        ts.contains("export function dur_fn_beq(dur_arg_a: boolean, dur_arg_b: boolean): boolean")
    );
    assert!(ts.contains("const durMin: bigint"));
    assert!(ts.contains("export type DurTrapKind"));
    assert!(!ts.contains("import process"));
    let mut invalid = m;
    invalid.functions[0].ops.clear();
    assert!(emit(&invalid, "ts").is_err());
}
fn tsc(
    node: &std::ffi::OsStr,
    tsc: &std::ffi::OsStr,
    root: &Path,
    files: &[&str],
    no_emit: bool,
) -> Output {
    let mut c = Command::new(node);
    c.arg(tsc).current_dir(root).args([
        "--strict",
        "--target",
        "ES2020",
        "--module",
        "NodeNext",
        "--moduleResolution",
        "NodeNext",
        "--noEmitOnError",
        "--pretty",
        "false",
    ]);
    if no_emit {
        c.arg("--noEmit");
    } else {
        c.args(["--outDir", "out"]);
    }
    c.args(files).output().unwrap()
}
#[test]
#[ignore = "requires actual pinned tsc and Node; run explicitly"]
fn strict_typecheck_and_node_runtime() {
    let root = temp::reserve("typed-morph-ts");
    fs::write(
        root.join("module.mts"),
        emit(&lower(SOURCE).unwrap(), "ts").unwrap(),
    )
    .unwrap();
    let node = std::env::var_os("DUR_NODE_PATH").unwrap_or_else(|| "node".into());
    let compiler = std::env::var_os("DUR_TSC_PATH").expect("DUR_TSC_PATH required");
    let version = Command::new(&node)
        .arg(&compiler)
        .arg("--version")
        .output()
        .unwrap();
    assert!(version.status.success());
    assert!(!version.stdout.is_empty());
    fs::write(root.join("entry.mts"),r#"import { dur_fn_main, dur_fn_add, dur_fn_beq, DurTrap, type DurTrapKind } from './module.mjs';
 const n: bigint=dur_fn_main();
 const b: boolean=dur_fn_beq(true,false);
 if(n!==42n || b!==false || dur_fn_add(2n,3n)!==5n) throw new Error('typed result mismatch');
 try {dur_fn_add(9223372036854775807n,1n);throw new Error('missing trap');}
 catch(e:unknown){if(!(e instanceof DurTrap)) throw e;const k:DurTrapKind=e.kind;if(k!=='overflow')throw e;}
 console.log(n.toString());
 "#).unwrap();
    let r = tsc(&node, &compiler, &root, &["module.mts", "entry.mts"], false);
    assert!(
        r.status.success(),
        "{} {}",
        String::from_utf8_lossy(&r.stdout),
        String::from_utf8_lossy(&r.stderr)
    );
    let r = Command::new(&node)
        .arg(root.join("out/entry.mjs"))
        .output()
        .unwrap();
    assert!(r.status.success());
    assert_eq!(r.stdout, b"42\n");
    for bad in [
        "dur_fn_add(2,3n);",
        "dur_fn_add(true,3n);",
        "dur_fn_add(2n);",
        "dur_fn_add(2n,3n,4n);",
        "dur_fn_beq(1n,true);",
        "const wrong:number=dur_fn_main();",
        "const wrong:boolean=dur_fn_add(2n,3n);",
        "const wrong:DurTrapKind='fuel_exhausted';",
    ] {
        fs::write(root.join("bad.mts"),format!("import {{dur_fn_add,dur_fn_main,dur_fn_beq,type DurTrapKind}} from './module.mjs';\n{bad}\n")).unwrap();
        let r = tsc(&node, &compiler, &root, &["module.mts", "bad.mts"], true);
        assert!(!r.status.success(), "wrong type accepted: {bad}");
        let stderr = String::from_utf8_lossy(&r.stdout);
        assert!(
            stderr.contains("error TS2345")
                || stderr.contains("error TS2554")
                || stderr.contains("error TS2322"),
            "unexpected diagnostic: {stderr}"
        );
    }
    fs::write(root.join("out/runtime.mjs"),r#"import assert from 'node:assert/strict';
 import * as d from './module.mjs';
 assert.equal(d.dur_fn_add(9007199254740993n,2n),9007199254740995n);
 assert.equal(d.dur_fn_remi(-7n,3n),-1n);
 assert.equal(d.dur_fn_shl(-1n,63n),-9223372036854775808n);
 assert.equal(d.dur_fn_lazyand(false,0n),false);
 assert.throws(()=>d.dur_fn_add(9223372036854775807n,1n),e=>e instanceof d.DurTrap && e.kind==='overflow');
 assert.throws(()=>d.dur_fn_divi(1n,0n),e=>e instanceof d.DurTrap && e.kind==='division_by_zero');
 assert.throws(()=>d.dur_fn_shr(1n,-1n),e=>e instanceof d.DurTrap && e.kind==='invalid_shift');
 assert.throws(()=>d.dur_fn_add(2,3n),TypeError);
 assert.throws(()=>d.dur_fn_add(2n),TypeError);
 assert.throws(()=>d.dur_fn_add(2n,3n,4n),TypeError);
 assert.throws(()=>d.dur_fn_add(9223372036854775808n,0n),RangeError);
 assert.throws(()=>d.dur_fn_beq(1n,true),TypeError);
 console.log('ok:strict-tsc-bigint');
 "#).unwrap();
    let r = Command::new(&node)
        .arg(root.join("out/runtime.mjs"))
        .output()
        .unwrap();
    assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
    assert_eq!(r.stdout, b"ok:strict-tsc-bigint\n");
    fs::remove_dir_all(root).unwrap();
}
