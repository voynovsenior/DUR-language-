#![forbid(unsafe_code)]
use durc::next::{genesis_typed::lower, genesis_typed_morph::emit};
use std::{fs, process::Command};
#[path = "support/temp_dir.rs"]
mod temp;
const SOURCE: &str = include_str!("../examples/genesis/typed_javascript_demo.dur");
#[test]
fn wat_exact_and_fail_closed() {
    let m = lower(SOURCE).unwrap();
    let wat = emit(&m, "wat").unwrap();
    assert_eq!(wat, emit(&m, "webassembly").unwrap());
    assert!(wat.contains("(func (export \"dur_fn_main\") (result i64)"));
    assert!(wat.contains(
        "(func (export \"dur_fn_beq\") (param $arg0 i32) (param $arg1 i32) (result i32)"
    ));
    assert!(wat.contains("global $dur_trap_code"));
    assert!(!wat.contains("(import "));
    assert!(!wat.contains("(memory "));
    let mut invalid = m;
    invalid.functions[0].ops.clear();
    assert!(emit(&invalid, "wat").is_err());
}
#[test]
#[ignore = "requires actual pinned WABT and Node WebAssembly engine"]
fn wat_native_checked_scalar_abi() {
    let root = temp::reserve("typed-morph-wat");
    let wat = root.join("module.wat");
    let wasm = root.join("module.wasm");
    fs::write(&wat, emit(&lower(SOURCE).unwrap(), "wat").unwrap()).unwrap();
    let node = std::env::var_os("DUR_NODE_PATH").unwrap_or_else(|| "node".into());
    let compiler = std::env::var_os("DUR_WAT2WASM_PATH").expect("DUR_WAT2WASM_PATH required");
    let r = Command::new(&node)
        .arg(compiler)
        .arg(&wat)
        .arg("-o")
        .arg(&wasm)
        .output()
        .unwrap();
    assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
    fs::write(
        root.join("driver.mjs"),
        r#"import assert from 'node:assert/strict';
 import fs from 'node:fs';
 const module = await WebAssembly.compile(fs.readFileSync(process.argv[2]));
 assert.deepEqual(WebAssembly.Module.imports(module),[]);
 assert(WebAssembly.Module.exports(module).every(e=>e.kind==='function'));
 const {exports:d}=await WebAssembly.instantiate(module);
 const MIN=-9223372036854775808n, MAX=9223372036854775807n;
 const trap=(fn,k)=>{assert.throws(fn,WebAssembly.RuntimeError);assert.equal(d.dur_last_trap(),k);};
 assert.equal(d.dur_fn_main(),42n);
 assert.equal(d.dur_fn_add(MAX-1n,1n),MAX);
 assert.equal(d.dur_fn_remi(-7n,3n),-1n);
 assert.equal(d.dur_fn_shl(-1n,63n),MIN);
 assert.equal(d.dur_fn_shr(-7n,1n),-4n);
 assert.equal(d.dur_fn_lazyand(0,0n),0);
 assert.equal(d.dur_fn_lazyor(1,0n),1);
 assert.equal(d.dur_fn_beq(1,0),0);
 trap(()=>d.dur_fn_add(MAX,1n),1);
 trap(()=>d.dur_fn_divi(MIN,-1n),1);
 trap(()=>d.dur_fn_remi(MIN,-1n),1);
 trap(()=>d.dur_fn_mul(MIN,-1n),1);
 trap(()=>d.dur_fn_mul(-1n,MIN),1);
 trap(()=>d.dur_fn_divi(1n,0n),2);
 trap(()=>d.dur_fn_shr(1n,-1n),3);
 trap(()=>d.dur_fn_eager(MAX,0n),1);
 trap(()=>d.dur_fn_beq(2,0),4);
 trap(()=>d.dur_fn_beq(-1,1),4);
 assert.equal(d.dur_fn_main(),42n);assert.equal(d.dur_last_trap(),0);
 console.log('ok:wat-checked-i64');
 "#,
    )
    .unwrap();
    let r = Command::new(&node)
        .arg(root.join("driver.mjs"))
        .arg(wasm)
        .output()
        .unwrap();
    assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
    assert_eq!(r.stdout, b"ok:wat-checked-i64\n");
    fs::remove_dir_all(root).unwrap();
}
