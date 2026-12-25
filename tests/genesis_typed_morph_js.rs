#![forbid(unsafe_code)]
use durc::next::{genesis_typed::lower, genesis_typed_morph::emit};
use std::{fs, process::Command};
#[path = "support/temp_dir.rs"]
mod temp;
const SOURCE: &str = include_str!("../examples/genesis/typed_javascript_demo.dur");
#[test]
fn javascript_esm_exact_and_fail_closed() {
    let m = lower(SOURCE).unwrap();
    let js = emit(&m, "javascript").unwrap();
    assert_eq!(js, emit(&m, "js").unwrap());
    assert!(js.contains("export function dur_fn_main()"));
    assert!(js.contains("9223372036854775807n"));
    assert!(js.contains("typeof value !== 'bigint'"));
    assert!(js.contains("typeof value !== 'boolean'"));
    assert!(!js.contains("Number("));
    let mut invalid = m;
    invalid.functions[0].ops.clear();
    assert!(emit(&invalid, "js").is_err());
}
#[test]
#[ignore = "requires actual Node ESM; execute explicit qualification"]
fn native_esm_and_checked_argument_traps() {
    let root = temp::reserve("typed-morph-js");
    let m = lower(SOURCE).unwrap();
    let target = root.join("module.mjs");
    fs::write(&target, emit(&m, "js").unwrap()).unwrap();
    let node = std::env::var_os("DUR_NODE_PATH").unwrap_or_else(|| "node".into());
    let run = Command::new(&node).arg(&target).output().unwrap();
    assert!(
        run.status.success(),
        "{}",
        String::from_utf8_lossy(&run.stderr)
    );
    assert_eq!(run.stdout, b"42\n");
    let driver = root.join("driver.mjs");
    fs::write(
        &driver,
        r#"import assert from 'node:assert/strict';
 import * as d from './module.mjs';
 const MIN=-9223372036854775808n, MAX=9223372036854775807n;
 assert.equal(d.dur_fn_add(MAX-1n,1n),MAX);
 assert.equal(d.dur_fn_remi(-7n,3n),-1n);
 assert.equal(d.dur_fn_shl(-1n,63n),MIN);
 assert.equal(d.dur_fn_shr(-7n,1n),-4n);
 assert.equal(d.dur_fn_lazyand(false,0n),false);
 assert.equal(d.dur_fn_lazyor(true,0n),true);
 assert.equal(d.dur_fn_beq(true,false),false);
 assert.throws(()=>d.dur_fn_add(MAX,1n),e=>e instanceof d.DurTrap && e.kind==='overflow');
 assert.throws(()=>d.dur_fn_divi(MIN,-1n),e=>e instanceof d.DurTrap && e.kind==='overflow');
 assert.throws(()=>d.dur_fn_remi(MIN,-1n),e=>e instanceof d.DurTrap && e.kind==='overflow');
 assert.throws(()=>d.dur_fn_divi(1n,0n),e=>e instanceof d.DurTrap && e.kind==='division_by_zero');
 assert.throws(()=>d.dur_fn_shr(1n,-1n),e=>e instanceof d.DurTrap && e.kind==='invalid_shift');
 assert.throws(()=>d.dur_fn_eager(MAX,0n),e=>e instanceof d.DurTrap && e.kind==='overflow');
 assert.throws(()=>d.dur_fn_add(2,3n),TypeError);
 assert.throws(()=>d.dur_fn_add(true,3n),TypeError);
 assert.throws(()=>d.dur_fn_add(2n),TypeError);
 assert.throws(()=>d.dur_fn_add(2n,3n,4n),TypeError);
 assert.throws(()=>d.dur_fn_add(MAX+1n,0n),RangeError);
 assert.throws(()=>d.dur_fn_beq(1n,true),TypeError);
 console.log('ok:strict-bigint-esm');
 "#,
    )
    .unwrap();
    let run = Command::new(&node).arg(&driver).output().unwrap();
    assert!(
        run.status.success(),
        "{}",
        String::from_utf8_lossy(&run.stderr)
    );
    assert_eq!(run.stdout, b"ok:strict-bigint-esm\n");
    let trap = root.join("trap.mjs");
    fs::write(
        &trap,
        emit(&lower("int main(){return 1/0;}").unwrap(), "js").unwrap(),
    )
    .unwrap();
    let r = Command::new(&node).arg(trap).output().unwrap();
    assert_eq!(r.status.code(), Some(1));
    assert!(r.stdout.is_empty());
    assert_eq!(r.stderr, b"DUR: arithmetic trap\n");
    fs::remove_dir_all(root).unwrap();
}

#[cfg(unix)]
#[test]
#[ignore = "requires actual Node and symlink-capable filesystem"]
fn standalone_and_import_through_symlinks() {
    use std::os::unix::fs::symlink;
    let root = temp::reserve("typed-morph-js-symlink");
    let real = root.join("real");
    fs::create_dir(&real).unwrap();
    let alias = root.join("linked-dir");
    symlink(&real, &alias).unwrap();
    let normal = real.join("entry.mjs");
    fs::write(
        &normal,
        emit(&lower("int main(){return 42;}").unwrap(), "js").unwrap(),
    )
    .unwrap();
    let direct_alias = root.join("entry-link.mjs");
    symlink(&normal, &direct_alias).unwrap();
    let node = std::env::var_os("DUR_NODE_PATH").unwrap_or_else(|| "node".into());
    for path in [&normal, &alias.join("entry.mjs"), &direct_alias] {
        for flags in [vec![], vec!["--preserve-symlinks-main"]] {
            let r = Command::new(&node).args(flags).arg(path).output().unwrap();
            assert!(
                r.status.success(),
                "{:?}: {}",
                path,
                String::from_utf8_lossy(&r.stderr)
            );
            assert_eq!(
                r.stdout,
                b"42
",
                "{:?}",
                path
            );
        }
    }
    let trap = real.join("trap.mjs");
    fs::write(
        &trap,
        emit(&lower("int main(){return 1/0;}").unwrap(), "js").unwrap(),
    )
    .unwrap();
    for path in [&trap, &alias.join("trap.mjs")] {
        let r = Command::new(&node).arg(path).output().unwrap();
        assert_eq!(r.status.code(), Some(1));
        assert!(r.stdout.is_empty());
        assert_eq!(
            r.stderr,
            b"DUR: arithmetic trap
"
        );
    }
    let driver = root.join("driver.mjs");
    fs::write(&driver,"import {dur_fn_main} from './linked-dir/entry.mjs'; console.log('import-only',dur_fn_main().toString());").unwrap();
    let r = Command::new(&node).arg(driver).output().unwrap();
    assert!(r.status.success());
    assert_eq!(
        r.stdout,
        b"import-only 42
"
    );
    let r = Command::new(&node)
        .current_dir(&root)
        .args([
            "--input-type=module",
            "-e",
            "await import('./linked-dir/entry.mjs'); console.log('eval-only')",
        ])
        .arg(&direct_alias)
        .output()
        .unwrap();
    assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
    assert_eq!(
        r.stdout,
        b"eval-only
"
    );
    fs::remove_dir_all(root).unwrap();
}
