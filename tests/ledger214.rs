#![forbid(unsafe_code)]
use durc::ledger::{
    self, Batch, Error, ErrorCode, State, MAX_ACCOUNTS, MAX_BATCH_BYTES, MAX_STATE_BYTES,
    MAX_TRANSFERS,
};
use std::{
    env, fs,
    path::{Path, PathBuf},
    process::{Command, Output, Stdio},
    sync::atomic::{AtomicU64, Ordering},
};

static NEXT: AtomicU64 = AtomicU64::new(0);

fn wire<const WIDTH: usize>(magic: &[u8; 4], rows: &[[u64; WIDTH]]) -> Vec<u8> {
    let mut bytes = magic.to_vec();
    bytes.extend_from_slice(&(rows.len() as u32).to_le_bytes());
    for row in rows {
        for value in row {
            bytes.extend_from_slice(&value.to_le_bytes());
        }
    }
    bytes
}

const INITIAL: [[u64; 3]; 3] = [[1, 100, 4], [2, 0, 0], [3, 5, 0]];
const GOOD: [[u64; 4]; 3] = [[1, 2, 4, 20], [1, 3, 5, 10], [2, 3, 0, 14]];
const RESULT: [[u64; 3]; 3] = [[1, 70, 6], [2, 6, 1], [3, 29, 0]];
const BAD: [[u64; 4]; 2] = [[1, 2, 4, 20], [1, 3, 5, 81]];

#[test]
fn canonical_fixture_replay_matches_independent_unsigned_wire_words() {
    let start = wire(b"DLS1", &INITIAL);
    let transactions = wire(b"DLT1", &GOOD);
    let expected = wire(b"DLS1", &RESULT);

    assert_eq!(State::decode(&start).unwrap().encode(), start);
    assert_eq!(Batch::decode(&transactions).unwrap().encode(), transactions);
    assert_eq!(ledger::replay(&start, &transactions).unwrap(), expected);
    assert_eq!(ledger::replay(&start, &transactions).unwrap(), expected);
    assert_eq!(ledger::replay(&start, b"DLT1\0\0\0\0").unwrap(), start);
    assert_eq!(
        ledger::replay(b"DLS1\0\0\0\0", b"DLT1\0\0\0\0").unwrap(),
        b"DLS1\0\0\0\0"
    );

    let ordered = wire(b"DLS1", &[[0x0102_0304_0506_0708, u64::MAX, 1]]);
    assert_eq!(&ordered[8..16], &[8, 7, 6, 5, 4, 3, 2, 1]);
    assert_eq!(State::decode(&ordered).unwrap().encode(), ordered);
}

#[test]
fn failed_late_transfer_preserves_every_account_and_wire_byte() {
    let bytes = wire(b"DLS1", &INITIAL);
    let mut state = State::decode(&bytes).unwrap();
    let before = state.clone();
    let failed = Batch::decode(&wire(b"DLT1", &BAD)).unwrap();
    assert_eq!(
        state.apply_batch(&failed),
        Err(Error {
            code: ErrorCode::InsufficientFunds,
            tx_index: Some(1)
        })
    );
    assert_eq!(state, before);
    assert_eq!(state.encode(), bytes);
    state
        .apply_batch(&Batch::decode(&wire(b"DLT1", &GOOD)).unwrap())
        .unwrap();
    assert_eq!(state.encode(), wire(b"DLS1", &RESULT));
}

#[test]
fn malformed_noncanonical_and_bounded_inputs_are_distinct() {
    let state = wire(b"DLS1", &INITIAL);
    let batch = wire(b"DLT1", &GOOD);
    for end in 0..state.len() {
        assert_eq!(
            State::decode(&state[..end]).unwrap_err().code,
            ErrorCode::InvalidStateEncoding
        );
    }
    for end in 0..batch.len() {
        assert_eq!(
            Batch::decode(&batch[..end]).unwrap_err().code,
            ErrorCode::InvalidBatchEncoding
        );
    }
    let mut padded_state = state.clone();
    padded_state.push(0);
    assert_eq!(
        State::decode(&padded_state).unwrap_err().code,
        ErrorCode::InvalidStateEncoding
    );
    let mut padded_batch = batch.clone();
    padded_batch.push(0);
    assert_eq!(
        Batch::decode(&padded_batch).unwrap_err().code,
        ErrorCode::InvalidBatchEncoding
    );
    for bad in [
        [[0, 3, 0], [2, 2, 0]],
        [[2, 3, 0], [1, 2, 0]],
        [[1, 3, 0], [1, 2, 0]],
    ] {
        assert_eq!(
            State::decode(&wire(b"DLS1", &bad)).unwrap_err().code,
            ErrorCode::NonCanonicalState
        );
    }
    for bad in [
        [[1, 0, 0, 1], [2, 1, 0, 1]],
        [[0, 1, 0, 1], [2, 1, 0, 1]],
        [[1, 2, 1, 1], [1, 2, 0, 1]],
        [[1, 2, 0, 1], [1, 2, 0, 2]],
        [[2, 3, 0, 1], [1, 3, 1, 1]],
    ] {
        assert_eq!(
            Batch::decode(&wire(b"DLT1", &bad)).unwrap_err().code,
            ErrorCode::NonCanonicalBatch
        );
    }

    let rows = (1..=MAX_ACCOUNTS as u64)
        .map(|id| [id, 1, 0])
        .collect::<Vec<_>>();
    let mut states = wire(b"DLS1", &rows);
    assert_eq!(states.len(), MAX_STATE_BYTES);
    assert_eq!(
        State::decode(&states).unwrap().accounts().len(),
        MAX_ACCOUNTS
    );
    states[4..8].copy_from_slice(&((MAX_ACCOUNTS + 1) as u32).to_le_bytes());
    assert_eq!(
        State::decode(&states).unwrap_err().code,
        ErrorCode::InvalidStateEncoding
    );

    let rows = (0..MAX_TRANSFERS as u64)
        .map(|nonce| [1, 2, nonce, 1])
        .collect::<Vec<_>>();
    let mut transfers = wire(b"DLT1", &rows);
    assert_eq!(transfers.len(), MAX_BATCH_BYTES);
    assert_eq!(
        Batch::decode(&transfers).unwrap().transfers().len(),
        MAX_TRANSFERS
    );
    transfers[4..8].copy_from_slice(&((MAX_TRANSFERS + 1) as u32).to_le_bytes());
    assert_eq!(
        Batch::decode(&transfers).unwrap_err().code,
        ErrorCode::InvalidBatchEncoding
    );
}

#[test]
fn all_transition_errors_are_deterministic_including_checked_u64_edges() {
    let zero = [[1, 10, 0], [2, 0, 0]];
    let full = [[1, 10, 0], [2, u64::MAX, 0]];
    let exhausted = [[1, 10, u64::MAX], [2, 0, 0]];
    for (state, transfer, code) in [
        (zero, [3, 2, 0, 1], ErrorCode::UnknownSender),
        (zero, [1, 3, 0, 1], ErrorCode::UnknownRecipient),
        (zero, [1, 2, 1, 1], ErrorCode::NonceMismatch),
        (zero, [1, 2, 0, 11], ErrorCode::InsufficientFunds),
        (full, [1, 2, 0, 1], ErrorCode::BalanceOverflow),
        (exhausted, [1, 2, u64::MAX, 1], ErrorCode::NonceOverflow),
        (zero, [1, 1, 0, 1], ErrorCode::InvalidTransfer),
        (zero, [1, 2, 0, 0], ErrorCode::InvalidTransfer),
    ] {
        let start = wire(b"DLS1", &state);
        let mut state = State::decode(&start).unwrap();
        let batch = Batch::decode(&wire(b"DLT1", &[transfer])).unwrap();
        assert_eq!(
            state.apply_batch(&batch),
            Err(Error {
                code,
                tx_index: Some(0)
            })
        );
        assert_eq!(state.encode(), start);
    }
}

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        loop {
            let path = env::temp_dir().join(format!(
                "dur-ledger-test-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            match fs::create_dir(&path) {
                Ok(()) => return Self(path),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => (),
                Err(e) => panic!("test directory: {e}"),
            }
        }
    }
    fn put(&self, file: &str, bytes: &[u8]) -> PathBuf {
        let path = self.0.join(file);
        fs::write(&path, bytes).unwrap();
        path
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn command(state: &Path, transactions: &Path, destination: &Path) -> Command {
    let mut command = Command::new(env!("CARGO_BIN_EXE_dur"));
    command
        .arg("ledger-replay")
        .arg(state)
        .arg(transactions)
        .arg(destination);
    command
}

fn replay(state: &Path, transactions: &Path, destination: &Path) -> Output {
    command(state, transactions, destination).output().unwrap()
}

#[test]
fn cli_replays_byte_exact_and_never_creates_output_after_rollback() {
    let temp = Temp::new();
    let start = wire(b"DLS1", &INITIAL);
    let state = temp.put("init.dls", &start);
    let good = temp.put("good.dlt", &wire(b"DLT1", &GOOD));
    let bad = temp.put("bad.dlt", &wire(b"DLT1", &BAD));
    let out = temp.0.join("next.dls");
    let denied = replay(&state, &bad, &out);
    assert_eq!(denied.status.code(), Some(1));
    assert!(denied.stdout.is_empty());
    assert_eq!(denied.stderr, b"DUR: ledger error 8 tx=1\n");
    assert!(!out.exists());
    assert_eq!(fs::read(&state).unwrap(), start);
    assert_eq!(fs::read(&bad).unwrap(), wire(b"DLT1", &BAD));

    for dest in [&out, &temp.0.join("second.dls")] {
        let accepted = replay(&state, &good, dest);
        assert!(accepted.status.success(), "{accepted:?}");
        assert_eq!(accepted.stdout, b"OK\n");
        assert_eq!(fs::read(dest).unwrap(), wire(b"DLS1", &RESULT));
    }
    let occupied = temp.put("existing.dls", b"KEEP");
    assert!(!replay(&state, &good, &occupied).status.success());
    assert_eq!(fs::read(occupied).unwrap(), b"KEEP");
}

#[test]
fn concurrent_cli_publish_has_one_complete_winner_and_no_replacement() {
    let temp = Temp::new();
    let state = temp.put("init.dls", &wire(b"DLS1", &INITIAL));
    let batch = temp.put("batch.dlt", &wire(b"DLT1", &GOOD));
    let out = temp.0.join("result.dls");
    let mut commands = (0..2).map(|_| {
        command(&state, &batch, &out)
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap()
    });
    let first = commands.next().unwrap();
    let second = commands.next().unwrap();
    let a = first.wait_with_output().unwrap();
    let b = second.wait_with_output().unwrap();
    assert_ne!(a.status.success(), b.status.success(), "{a:?} {b:?}");
    assert_eq!(fs::read(out).unwrap(), wire(b"DLS1", &RESULT));
    assert_eq!(fs::read_dir(temp.0.clone()).unwrap().count(), 3);
}
