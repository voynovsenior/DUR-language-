#![forbid(unsafe_code)]
use durc::next::{
    genesis_chain::{replay, Batch, Contract, State},
    genesis_typed,
};
use sha2::{Digest, Sha256};
use std::{
    fs,
    path::PathBuf,
    process::Command,
    sync::atomic::{AtomicU64, Ordering},
};
fn hash(b: &[u8]) -> [u8; 32] {
    Sha256::digest(b).into()
}
fn hx(b: &[u8; 32]) -> String {
    b.iter().map(|b| format!("{b:02x}")).collect()
}
fn ir(expr: &str) -> Vec<u8> {
    genesis_typed::lower(&format!(
        "int main(){{return 0;}} int transition(int current,int operand){{{expr}}}"
    ))
    .unwrap()
    .encode()
    .into_bytes()
}
fn contract(expr: &str) -> Contract {
    let b = ir(expr);
    Contract::from_ir(&b, hash(&b)).unwrap()
}
#[test]
fn deterministic_replay_and_second_batch() {
    let c = contract("return current+operand;");
    let initial = State::new(&c, 10);
    let initial_bytes = initial.encode();
    let b = Batch::new(initial.hash(), 100, vec![2, -5, 35]).unwrap();
    let old = initial.hash();
    let bp = b.hash();
    let r = replay(&c, &initial, &b, old, bp).unwrap();
    assert_eq!(r.next.value(), 42);
    assert_eq!(r.next.sequence(), 3);
    assert_eq!(r.gas_used, 12);
    assert_eq!(r.static_gas, 12);
    assert_eq!(
        r,
        replay(
            &c,
            &State::decode(&initial_bytes).unwrap(),
            &Batch::decode(&b.encode()).unwrap(),
            old,
            bp
        )
        .unwrap()
    );
    assert_eq!(initial.encode(), initial_bytes);
    assert!(replay(&c, &r.next, &b, r.next.hash(), bp)
        .unwrap_err()
        .contains("predecessor mismatch"));
    let b2 = Batch::new(r.next.hash(), 100, vec![1]).unwrap();
    let second = replay(&c, &r.next, &b2, r.next.hash(), b2.hash()).unwrap();
    assert_eq!(second.next.value(), 43);
    assert_eq!(second.next.sequence(), 4);
    assert_ne!(second.next.hash(), r.next.hash());
}
#[test]
fn trap_after_prior_success_rolls_back_and_budget_rejected() {
    let c = contract("return current/operand;");
    let initial = State::new(&c, 100);
    let before = initial.encode();
    let batch = Batch::new(initial.hash(), 100, vec![2, 0]).unwrap();
    let err = replay(&c, &initial, &batch, initial.hash(), batch.hash()).unwrap_err();
    assert!(err.contains("input 1 trapped DivisionByZero"), "{err}");
    assert_eq!(initial.encode(), before);
    let small = Batch::new(initial.hash(), 1, vec![2]).unwrap();
    assert!(replay(&c, &initial, &small, initial.hash(), small.hash())
        .unwrap_err()
        .contains("static batch gas"));
    let c = contract("return current+operand;");
    let s = State::new(&c, i64::MAX - 1);
    let batch = Batch::new(s.hash(), 100, vec![1, 1]).unwrap();
    assert!(replay(&c, &s, &batch, s.hash(), batch.hash())
        .unwrap_err()
        .contains("input 1 trapped Overflow"));
    assert_eq!(s.value(), i64::MAX - 1);
}
#[test]
fn pin_tamper_and_wire_rejections() {
    let c = contract("return current+operand;");
    let s = State::new(&c, 10);
    let b = Batch::new(s.hash(), 100, vec![1, 2]).unwrap();
    let mut bad = b.encode();
    bad[48] ^= 1;
    let altered = Batch::decode(&bad).unwrap();
    assert!(replay(&c, &s, &altered, s.hash(), b.hash())
        .unwrap_err()
        .contains("pinned state or batch"));
    assert!(replay(&c, &s, &b, [0; 32], b.hash()).is_err());
    let other = contract("return current-operand;");
    assert!(replay(&other, &s, &b, s.hash(), b.hash()).is_err());
    let bytes = ir("return current+operand;");
    assert!(Contract::from_ir(&bytes, [0; 32]).is_err());
    let invalid = genesis_typed::lower(
        "int main(){return 0;} bool transition(int current,int operand){return true;}",
    )
    .unwrap()
    .encode();
    assert!(Contract::from_ir(invalid.as_bytes(), hash(invalid.as_bytes())).is_err());
    let mut bad = s.encode();
    bad[52] ^= 1;
    assert!(State::decode(&bad).is_err());
    for bytes in [&b.encode()[..47], &b.encode()[..51]] {
        assert!(Batch::decode(bytes).is_err());
    }
    let mut extra = b.encode();
    extra.push(0);
    assert!(Batch::decode(&extra).is_err());
    let mut giant = b.encode();
    giant[44..48].copy_from_slice(&u32::MAX.to_le_bytes());
    assert!(Batch::decode(&giant).is_err());
    assert!(Batch::new(s.hash(), 0, vec![1]).is_err());
    assert!(Batch::new(s.hash(), 65_537, vec![1]).is_err());
    assert!(Batch::new(s.hash(), 100, vec![1; 65]).is_err());
    assert!(Batch::new(s.hash(), 100, vec![]).is_err());
    let mut maxseq = s.encode();
    maxseq[36..44].copy_from_slice(&u64::MAX.to_le_bytes());
    let s = State::decode(&maxseq).unwrap();
    let b = Batch::new(s.hash(), 100, vec![1]).unwrap();
    assert!(replay(&c, &s, &b, s.hash(), b.hash())
        .unwrap_err()
        .contains("sequence overflow"));
}
static N: AtomicU64 = AtomicU64::new(0);
struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let p = std::env::temp_dir().join(format!(
            "genesis-chain-{}-{}",
            std::process::id(),
            N.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&p).unwrap();
        Self(p)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
#[test]
fn actual_cli_replay_verify_no_clobber_and_tamper() {
    let t = Temp::new();
    let root = t.0.to_str().unwrap();
    let p = t.0.join("contract.durir");
    let bytes = ir("return current/operand;");
    fs::write(&p, &bytes).unwrap();
    let ir = p.to_str().unwrap();
    let cp = hx(&hash(&bytes));
    let state = t.0.join("state.dcs");
    let batch = t.0.join("batch.dct");
    let s = state.to_str().unwrap();
    let b = batch.to_str().unwrap();
    let run = |args: &[&str]| {
        Command::new(env!("CARGO_BIN_EXE_dur-genesis"))
            .arg("chain")
            .args(args)
            .output()
            .unwrap()
    };
    let ok = |args: &[&str]| {
        let o = run(args);
        assert!(o.status.success(), "{:?}", o);
        String::from_utf8(o.stdout).unwrap()
    };
    ok(&[
        "init",
        ir,
        "--contract-sha256",
        &cp,
        "--value",
        "100",
        "--into",
        root,
    ]);
    assert!(!run(&[
        "init",
        ir,
        "--contract-sha256",
        &cp,
        "--value",
        "1",
        "--into",
        root
    ])
    .status
    .success());
    let sp = hx(&hash(&fs::read(&state).unwrap()));
    ok(&[
        "batch",
        s,
        "--state-sha256",
        &sp,
        "--gas",
        "100",
        "--input",
        "2",
        "--input",
        "5",
        "--into",
        root,
    ]);
    let bp = hx(&hash(&fs::read(&batch).unwrap()));
    let n = t.0.join("next");
    fs::create_dir(&n).unwrap();
    let dest = n.to_str().unwrap();
    let result = ok(&[
        "replay",
        ir,
        s,
        b,
        "--contract-sha256",
        &cp,
        "--state-sha256",
        &sp,
        "--batch-sha256",
        &bp,
        "--into",
        dest,
    ]);
    assert!(result.contains("\"value\":\"10\""));
    let next = n.join("state.dcs");
    let nexts = next.to_str().unwrap();
    let before = fs::read(&next).unwrap();
    let verify = ok(&[
        "verify",
        ir,
        s,
        b,
        nexts,
        "--contract-sha256",
        &cp,
        "--state-sha256",
        &sp,
        "--batch-sha256",
        &bp,
    ]);
    assert!(verify.contains("\"action\":\"verified\""));
    assert!(!run(&[
        "replay",
        ir,
        s,
        b,
        "--contract-sha256",
        &cp,
        "--state-sha256",
        &sp,
        "--batch-sha256",
        &bp,
        "--into",
        dest
    ])
    .status
    .success());
    assert_eq!(fs::read(&next).unwrap(), before);
    let mut tampered = before.clone();
    tampered[44] ^= 1;
    fs::write(&next, &tampered).unwrap();
    assert!(!run(&[
        "verify",
        ir,
        s,
        b,
        nexts,
        "--contract-sha256",
        &cp,
        "--state-sha256",
        &sp,
        "--batch-sha256",
        &bp
    ])
    .status
    .success());
    let fail = t.0.join("fail");
    fs::create_dir(&fail).unwrap();
    let dst = fail.to_str().unwrap();
    let bad = Batch::new(hash(&fs::read(&state).unwrap()), 100, vec![2, 0]).unwrap();
    let bb = hx(&bad.hash());
    fs::write(&batch, bad.encode()).unwrap();
    assert!(!run(&[
        "replay",
        ir,
        s,
        b,
        "--contract-sha256",
        &cp,
        "--state-sha256",
        &sp,
        "--batch-sha256",
        &bb,
        "--into",
        dst
    ])
    .status
    .success());
    assert_eq!(fs::read_dir(&fail).unwrap().count(), 0);
    assert_eq!(hx(&hash(&fs::read(&state).unwrap())), sp);
}
