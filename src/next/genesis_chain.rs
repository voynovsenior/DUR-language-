//! Local experimental typed data-state transition bridge. Not monetary,
//! distributed consensus, signatures/authorization, or OS isolation.
#![forbid(unsafe_code)]
use super::{
    genesis_typed::{self, Module, ScalarType},
    genesis_typed_aux,
    genesis_typed_vm::{self, Outcome, Value},
};
use sha2::{Digest, Sha256};
use std::{
    fs::{self, File, Metadata, OpenOptions},
    io::{ErrorKind, Read, Write},
    path::{Component, Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering},
};

pub const STATE_BYTES: usize = 84;
pub const MAX_INPUTS: usize = 64;
pub const MAX_GAS: u64 = 65_536;
const BATCH_HEADER: usize = 48;
const MAX_BATCH_BYTES: usize = BATCH_HEADER + MAX_INPUTS * 8;
const MAX_IR_BYTES: usize = 262_144;
static STAGE: AtomicU64 = AtomicU64::new(0);
type R<T> = Result<T, String>;
type Hash = [u8; 32];

fn sha(bytes: &[u8]) -> Hash {
    Sha256::digest(bytes).into()
}
fn tagged(tag: &[u8], parts: &[&[u8]]) -> Hash {
    let mut h = Sha256::new();
    h.update(tag);
    for p in parts {
        h.update(p);
    }
    h.finalize().into()
}
fn hex(bytes: &Hash) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}
fn pin(text: &str) -> R<Hash> {
    if text.len() != 64
        || !text
            .bytes()
            .all(|b| b.is_ascii_digit() || matches!(b, b'a'..=b'f'))
    {
        return Err("chain: expected 64 lowercase hex characters".into());
    }
    let mut h = [0; 32];
    for (i, b) in h.iter_mut().enumerate() {
        *b =
            u8::from_str_radix(&text[i * 2..i * 2 + 2], 16).map_err(|_| "chain: invalid digest")?;
    }
    Ok(h)
}
fn u64_at(bytes: &[u8], start: usize) -> R<u64> {
    let raw: [u8; 8] = bytes
        .get(start..start + 8)
        .ok_or("chain: truncated integer")?
        .try_into()
        .map_err(|_| "chain: integer width")?;
    Ok(u64::from_le_bytes(raw))
}
fn hash_at(bytes: &[u8], start: usize) -> R<Hash> {
    bytes
        .get(start..start + 32)
        .ok_or("chain: truncated hash")?
        .try_into()
        .map_err(|_| "chain: hash width".into())
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct State {
    contract: Hash,
    sequence: u64,
    value: i64,
    head: Hash,
}
impl State {
    pub fn new(contract: &Contract, value: i64) -> Self {
        let hash = contract.digest;
        let head = tagged(
            b"DURCHAIN-GENESIS-STATE-v1\0",
            &[&hash, &value.to_le_bytes()],
        );
        Self {
            contract: hash,
            sequence: 0,
            value,
            head,
        }
    }
    pub fn sequence(&self) -> u64 {
        self.sequence
    }
    pub fn value(&self) -> i64 {
        self.value
    }
    pub fn hash(&self) -> Hash {
        sha(&self.encode())
    }
    pub fn encode(&self) -> Vec<u8> {
        let mut out = b"DCS1".to_vec();
        out.extend(self.contract);
        out.extend(self.sequence.to_le_bytes());
        out.extend(self.value.to_le_bytes());
        out.extend(self.head);
        out
    }
    pub fn decode(bytes: &[u8]) -> R<Self> {
        if bytes.len() != STATE_BYTES || !bytes.starts_with(b"DCS1") {
            return Err("chain: malformed state".into());
        }
        let state = Self {
            contract: hash_at(bytes, 4)?,
            sequence: u64_at(bytes, 36)?,
            value: u64_at(bytes, 44)? as i64,
            head: hash_at(bytes, 52)?,
        };
        if state.sequence == 0
            && state.head
                != tagged(
                    b"DURCHAIN-GENESIS-STATE-v1\0",
                    &[&state.contract, &state.value.to_le_bytes()],
                )
        {
            return Err("chain: invalid initial head".into());
        }
        // Non-initial heads require predecessor replay or an independent pin.
        Ok(state)
    }
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Batch {
    previous: Hash,
    gas: u64,
    inputs: Vec<i64>,
}
impl Batch {
    pub fn new(previous: Hash, gas: u64, inputs: Vec<i64>) -> R<Self> {
        if !(1..=MAX_GAS).contains(&gas) || inputs.is_empty() || inputs.len() > MAX_INPUTS {
            return Err("chain: batch must have 1..64 inputs and gas 1..65536".into());
        }
        Ok(Self {
            previous,
            gas,
            inputs,
        })
    }
    pub fn hash(&self) -> Hash {
        sha(&self.encode())
    }
    pub fn encode(&self) -> Vec<u8> {
        let mut out = b"DCT1".to_vec();
        out.extend(self.previous);
        out.extend(self.gas.to_le_bytes());
        out.extend((self.inputs.len() as u32).to_le_bytes());
        for v in &self.inputs {
            out.extend(v.to_le_bytes());
        }
        out
    }
    pub fn decode(bytes: &[u8]) -> R<Self> {
        if bytes.len() < BATCH_HEADER
            || bytes.len() > MAX_BATCH_BYTES
            || !bytes.starts_with(b"DCT1")
        {
            return Err("chain: malformed batch".into());
        }
        let n = u32::from_le_bytes(
            bytes[44..48]
                .try_into()
                .map_err(|_| "chain: input count width")?,
        ) as usize;
        if !(1..=MAX_INPUTS).contains(&n) || bytes.len() != BATCH_HEADER + n * 8 {
            return Err("chain: malformed batch count or trailing bytes".into());
        }
        let inputs = (0..n)
            .map(|i| u64_at(bytes, BATCH_HEADER + i * 8).map(|n| n as i64))
            .collect::<R<Vec<_>>>()?;
        Self::new(hash_at(bytes, 4)?, u64_at(bytes, 36)?, inputs)
    }
}
pub struct Contract {
    digest: Hash,
    module: Module,
    static_gas: u64,
}
impl Contract {
    pub fn from_ir(bytes: &[u8], expected: Hash) -> R<Self> {
        if bytes.len() > MAX_IR_BYTES || sha(bytes) != expected {
            return Err(
                "chain: independently pinned contract SHA256 mismatch or size limit".into(),
            );
        }
        let text = std::str::from_utf8(bytes).map_err(|_| "chain: contract must be UTF-8 IR8")?;
        let module = genesis_typed::decode(text)?;
        let f = module
            .functions
            .iter()
            .find(|f| f.name == "transition")
            .ok_or("chain: missing transition function")?;
        if f.ret != ScalarType::Int
            || f.params.len() != 2
            || f.params.iter().any(|(_, t)| *t != ScalarType::Int)
        {
            return Err(
                "chain: transition signature must be int transition(int current,int operand)"
                    .into(),
            );
        }
        let static_gas = genesis_typed_aux::plan(&module, "transition")?.max_fuel;
        if static_gas == 0 || static_gas > MAX_GAS {
            return Err("chain: transition exceeds static gas cap".into());
        }
        Ok(Self {
            digest: expected,
            module,
            static_gas,
        })
    }
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Replay {
    pub next: State,
    pub gas_used: u64,
    pub static_gas: u64,
    pub batch_sha: Hash,
    pub previous_sha: Hash,
}

/// Returns a new immutable snapshot only after all inputs succeed. No input
/// state mutation; even a trap after prior successful input rejects the batch.
pub fn replay(
    contract: &Contract,
    state: &State,
    batch: &Batch,
    expected_state: Hash,
    expected_batch: Hash,
) -> R<Replay> {
    if state.hash() != expected_state || batch.hash() != expected_batch {
        return Err("chain: independently pinned state or batch SHA256 mismatch".into());
    }
    if state.contract != contract.digest || batch.previous != expected_state {
        return Err("chain: contract or predecessor mismatch (stale batch/replay)".into());
    }
    let next_seq = state
        .sequence
        .checked_add(batch.inputs.len() as u64)
        .ok_or("chain: sequence overflow")?;
    let static_gas = contract
        .static_gas
        .checked_mul(batch.inputs.len() as u64)
        .ok_or("chain: gas bound overflow")?;
    if static_gas > batch.gas {
        return Err("chain: static batch gas bound exceeds budget".into());
    }
    let mut value = state.value;
    let mut used = 0u64;
    for (index, input) in batch.inputs.iter().enumerate() {
        let remaining = batch.gas.checked_sub(used).ok_or("chain: gas invariant")?;
        let report = genesis_typed_vm::execute(
            &contract.module,
            "transition",
            &[Value::Int(value), Value::Int(*input)],
            remaining,
            0,
        )?;
        if report.fuel_used > contract.static_gas || report.fuel_used > remaining {
            return Err("chain: VM violated gas envelope".into());
        }
        used = used
            .checked_add(report.fuel_used)
            .ok_or("chain: gas accounting overflow")?;
        value = match report.outcome {
            Outcome::Value(Value::Int(v)) => v,
            Outcome::Value(Value::Bool(_)) => {
                return Err("chain: invalid transition result type".into())
            }
            Outcome::Trap(t) => {
                return Err(format!(
                    "chain: batch rolled back, input {index} trapped {:?} (fuel {used})",
                    t.kind
                ))
            }
        };
    }
    let head = tagged(
        b"DURCHAIN-TRANSITION-HEAD-v1\0",
        &[
            &expected_state,
            &expected_batch,
            &next_seq.to_le_bytes(),
            &value.to_le_bytes(),
            &used.to_le_bytes(),
        ],
    );
    Ok(Replay {
        next: State {
            contract: contract.digest,
            sequence: next_seq,
            value,
            head,
        },
        gas_used: used,
        static_gas,
        batch_sha: expected_batch,
        previous_sha: expected_state,
    })
}
fn report(action: &str, state: &State, replay: Option<&Replay>) -> String {
    let mut s = format!(
        r#"{{"profile":"genesis-local-chain-v1","action":"{action}","contract_sha256":"{}","state_sha256":"{}","sequence":"{}","value":"{}","head_sha256":"{}""#,
        hex(&state.contract),
        hex(&state.hash()),
        state.sequence,
        state.value,
        hex(&state.head)
    );
    if let Some(r) = replay {
        s.push_str(&format!(
            r#","previous_state_sha256":"{}","batch_sha256":"{}","static_gas":{},"gas_used":{}"#,
            hex(&r.previous_sha),
            hex(&r.batch_sha),
            r.static_gas,
            r.gas_used
        ));
    }
    s.push_str("}\n");
    s
}
fn ordinary(meta: &Metadata) -> bool {
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        meta.file_attributes() & 0x400 == 0
    }
    #[cfg(not(windows))]
    {
        !meta.file_type().is_symlink()
    }
}
fn path(raw: &str) -> R<PathBuf> {
    let p = Path::new(raw);
    if raw.is_empty() || p.components().any(|c| matches!(c, Component::ParentDir)) {
        return Err("chain: missing or parent-traversing path".into());
    }
    #[cfg(windows)]
    if let Some(Component::Prefix(prefix)) = p.components().next() {
        use std::path::Prefix;
        if !p.is_absolute() || !matches!(prefix.kind(), Prefix::Disk(_)) {
            return Err("chain: expected ordinary local path".into());
        }
    }
    let p: PathBuf = p.components().collect();
    if p.as_os_str().is_empty() {
        return Err("chain: empty normalized path".into());
    }
    Ok(p)
}
fn read(raw: &str, ext: &str, max: usize) -> R<Vec<u8>> {
    let p = path(raw)?;
    if p.extension().and_then(|s| s.to_str()) != Some(ext) {
        return Err(format!("chain: expected .{ext} input"));
    }
    let m = fs::symlink_metadata(&p).map_err(|e| e.to_string())?;
    if !ordinary(&m) || !m.is_file() || m.len() > max as u64 {
        return Err("chain: expected bounded regular file".into());
    }
    let f = File::open(&p).map_err(|e| e.to_string())?;
    let opened = f.metadata().map_err(|e| e.to_string())?;
    if !ordinary(&opened) || !opened.is_file() || opened.len() != m.len() {
        return Err("chain: input changed".into());
    }
    let mut bytes = Vec::new();
    f.take((max + 1) as u64)
        .read_to_end(&mut bytes)
        .map_err(|e| e.to_string())?;
    if bytes.len() > max || bytes.len() as u64 != opened.len() {
        return Err("chain: oversized or changing input".into());
    }
    Ok(bytes)
}
struct Pending(PathBuf);
impl Drop for Pending {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}
fn publish(raw: &str, name: &str, bytes: &[u8]) -> R<()> {
    let dir = path(raw)?;
    let m = fs::symlink_metadata(&dir).map_err(|e| e.to_string())?;
    if !ordinary(&m) || !m.is_dir() {
        return Err("chain: expected ordinary existing output directory".into());
    }
    let (pending, mut f) = (0..32)
        .find_map(|_| {
            let p = dir.join(format!(
                ".dur-chain-pending-{}-{}",
                std::process::id(),
                STAGE.fetch_add(1, Ordering::Relaxed)
            ));
            match OpenOptions::new().create_new(true).write(true).open(&p) {
                Ok(f) => Some(Ok((Pending(p), f))),
                Err(e) if e.kind() == ErrorKind::AlreadyExists => None,
                Err(e) => Some(Err(e.to_string())),
            }
        })
        .ok_or("chain: staging unavailable")??;
    f.write_all(bytes)
        .and_then(|_| f.sync_all())
        .map_err(|e| e.to_string())?;
    drop(f);
    fs::hard_link(&pending.0, dir.join(name))
        .map_err(|e| format!("chain: publish without overwrite: {e}"))
}
fn int(text: &str) -> R<i64> {
    let v = text
        .parse::<i64>()
        .map_err(|_| "chain: expected signed i64")?;
    if v.to_string() != text {
        return Err("chain: noncanonical signed i64".into());
    }
    Ok(v)
}
fn gas(text: &str) -> R<u64> {
    let v = text.parse::<u64>().map_err(|_| "chain: expected gas")?;
    if v.to_string() != text || !(1..=MAX_GAS).contains(&v) {
        return Err("chain: canonical gas must be 1..65536".into());
    }
    Ok(v)
}
fn load_contract(file: &str, expected: &str) -> R<Contract> {
    Contract::from_ir(&read(file, "durir", MAX_IR_BYTES)?, pin(expected)?)
}
fn load_state(file: &str) -> R<State> {
    State::decode(&read(file, "dcs", STATE_BYTES)?)
}
fn load_batch(file: &str) -> R<Batch> {
    Batch::decode(&read(file, "dct", MAX_BATCH_BYTES)?)
}
pub const USAGE:&str="chain init IR --contract-sha256 HEX --value I64 --into DIR | chain batch STATE --state-sha256 HEX --gas N [--input I64 ...] --into DIR | chain replay IR STATE BATCH --contract-sha256 HEX --state-sha256 HEX --batch-sha256 HEX --into DIR | chain verify IR STATE BATCH NEXT --contract-sha256 HEX --state-sha256 HEX --batch-sha256 HEX";
pub fn command(args: &[&str]) -> R<String> {
    match args {
        ["--help" | "-h"] => Ok(format!("{USAGE}\n")),
        ["init", ir, "--contract-sha256", c, "--value", v, "--into", dir] => {
            let state = State::new(&load_contract(ir, c)?, int(v)?);
            publish(dir, "state.dcs", &state.encode())?;
            Ok(report("initialized", &state, None))
        }
        ["batch", state, "--state-sha256", previous, "--gas", g, rest @ .., "--into", dir] => {
            let s = load_state(state)?;
            let prev = pin(previous)?;
            if s.hash() != prev {
                return Err("chain: independently pinned state SHA256 mismatch".into());
            }
            let (pairs, remainder) = rest.as_chunks::<2>();
            if !remainder.is_empty() || pairs.is_empty() || pairs.len() > MAX_INPUTS {
                return Err(USAGE.into());
            }
            let inputs = pairs
                .iter()
                .map(|pair| match pair {
                    ["--input", v] => int(v),
                    _ => Err(USAGE.into()),
                })
                .collect::<R<Vec<_>>>()?;
            let batch = Batch::new(prev, gas(g)?, inputs)?;
            publish(dir, "batch.dct", &batch.encode())?;
            Ok(format!(
                r#"{{"profile":"genesis-local-chain-v1","action":"batch-created","previous_state_sha256":"{}","batch_sha256":"{}","gas_budget":{},"input_count":{}}}"#,
                hex(&prev),
                hex(&batch.hash()),
                batch.gas,
                batch.inputs.len()
            ) + "\n")
        }
        ["replay", ir, state, batch, "--contract-sha256", c, "--state-sha256", s, "--batch-sha256", b, "--into", dir] =>
        {
            let result = replay(
                &load_contract(ir, c)?,
                &load_state(state)?,
                &load_batch(batch)?,
                pin(s)?,
                pin(b)?,
            )?;
            publish(dir, "state.dcs", &result.next.encode())?;
            Ok(report("replayed", &result.next, Some(&result)))
        }
        ["verify", ir, state, batch, next, "--contract-sha256", c, "--state-sha256", s, "--batch-sha256", b] =>
        {
            let result = replay(
                &load_contract(ir, c)?,
                &load_state(state)?,
                &load_batch(batch)?,
                pin(s)?,
                pin(b)?,
            )?;
            if load_state(next)? != result.next {
                return Err("chain: replayed snapshot differs from supplied next state".into());
            }
            Ok(report("verified", &result.next, Some(&result)))
        }
        _ => Err(USAGE.into()),
    }
}
