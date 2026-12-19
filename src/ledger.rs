//! Bounded deterministic reference ledger: canonical bytes and atomic transfers.
//! Input transactions are assumed to have been authorized by the caller.
use std::fmt;

pub const MAX_ACCOUNTS: usize = 4096;
pub const MAX_TRANSFERS: usize = 4096;
const HEADER: usize = 8;
const ACCOUNT_WIDTH: usize = 24;
const TRANSFER_WIDTH: usize = 32;
const STATE_MAGIC: &[u8; 4] = b"DLS1";
const BATCH_MAGIC: &[u8; 4] = b"DLT1";
pub const MAX_STATE_BYTES: usize = HEADER + MAX_ACCOUNTS * ACCOUNT_WIDTH;
pub const MAX_BATCH_BYTES: usize = HEADER + MAX_TRANSFERS * TRANSFER_WIDTH;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[repr(u8)]
pub enum ErrorCode {
    InvalidStateEncoding = 1,
    InvalidBatchEncoding = 2,
    NonCanonicalState = 3,
    NonCanonicalBatch = 4,
    UnknownSender = 5,
    UnknownRecipient = 6,
    NonceMismatch = 7,
    InsufficientFunds = 8,
    BalanceOverflow = 9,
    NonceOverflow = 10,
    InvalidTransfer = 11,
}

impl ErrorCode {
    pub const fn id(self) -> u8 {
        self as u8
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Error {
    pub code: ErrorCode,
    /// Zero-based wire position on a transition error. No index if parsing failed.
    pub tx_index: Option<u32>,
}

impl Error {
    fn encoding(code: ErrorCode) -> Self {
        Self {
            code,
            tx_index: None,
        }
    }

    fn transition(code: ErrorCode, index: usize) -> Self {
        Self {
            code,
            // A validated Batch has at most MAX_TRANSFERS elements.
            tx_index: Some(index as u32),
        }
    }
}

impl fmt::Display for Error {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(out, "ledger error {}", self.code.id())?;
        if let Some(index) = self.tx_index {
            write!(out, " tx={index}")?;
        }
        Ok(())
    }
}

impl std::error::Error for Error {}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Account {
    pub id: u64,
    pub balance: u64,
    pub next_nonce: u64,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Transfer {
    pub from: u64,
    pub to: u64,
    pub nonce: u64,
    pub amount: u64,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct State {
    accounts: Vec<Account>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Batch {
    transfers: Vec<Transfer>,
}

fn records<'a, const WIDTH: usize>(
    bytes: &'a [u8],
    magic: &[u8; 4],
    max: usize,
    code: ErrorCode,
) -> Result<&'a [[u8; WIDTH]], Error> {
    let bad = || Error::encoding(code);
    let count = if bytes.starts_with(magic) {
        let wire: [u8; 4] = bytes
            .get(4..HEADER)
            .ok_or_else(bad)?
            .try_into()
            .map_err(|_| bad())?;
        usize::try_from(u32::from_le_bytes(wire)).map_err(|_| bad())?
    } else {
        return Err(bad());
    };
    if count > max || bytes.len() != HEADER + count * WIDTH {
        return Err(bad());
    }
    Ok(bytes[HEADER..].as_chunks::<WIDTH>().0)
}

fn wire_start(magic: &[u8; 4], count: usize, width: usize) -> Vec<u8> {
    let mut bytes = Vec::with_capacity(HEADER + count * width);
    bytes.extend_from_slice(magic);
    // Both constructors capped the count before a State or Batch was created.
    bytes.extend_from_slice(&(count as u32).to_le_bytes());
    bytes
}

impl State {
    /// Build a state from already canonical records; never silently sorts input.
    pub fn new(accounts: Vec<Account>) -> Result<Self, Error> {
        if accounts.len() > MAX_ACCOUNTS {
            return Err(Error::encoding(ErrorCode::InvalidStateEncoding));
        }
        if accounts.first().is_some_and(|account| account.id == 0)
            || accounts.windows(2).any(|pair| pair[0].id >= pair[1].id)
        {
            return Err(Error::encoding(ErrorCode::NonCanonicalState));
        }
        Ok(Self { accounts })
    }

    pub fn accounts(&self) -> &[Account] {
        &self.accounts
    }

    pub fn decode(bytes: &[u8]) -> Result<Self, Error> {
        let records = records::<ACCOUNT_WIDTH>(
            bytes,
            STATE_MAGIC,
            MAX_ACCOUNTS,
            ErrorCode::InvalidStateEncoding,
        )?;
        let accounts = records
            .iter()
            .map(|wire| {
                let words = wire.as_chunks::<8>().0;
                Account {
                    id: u64::from_le_bytes(words[0]),
                    balance: u64::from_le_bytes(words[1]),
                    next_nonce: u64::from_le_bytes(words[2]),
                }
            })
            .collect();
        Self::new(accounts)
    }

    pub fn encode(&self) -> Vec<u8> {
        let mut bytes = wire_start(STATE_MAGIC, self.accounts.len(), ACCOUNT_WIDTH);
        for account in &self.accounts {
            bytes.extend_from_slice(&account.id.to_le_bytes());
            bytes.extend_from_slice(&account.balance.to_le_bytes());
            bytes.extend_from_slice(&account.next_nonce.to_le_bytes());
        }
        bytes
    }

    /// Commit only after every transfer succeeds. On any error, every
    /// balance, nonce and canonical byte of the original state is unchanged.
    pub fn apply_batch(&mut self, batch: &Batch) -> Result<(), Error> {
        let mut snapshot = self.accounts.clone();
        for (index, transfer) in batch.transfers.iter().enumerate() {
            apply(&mut snapshot, transfer).map_err(|code| Error::transition(code, index))?;
        }
        self.accounts = snapshot;
        Ok(())
    }
}

impl Batch {
    /// Require positive account IDs and strictly ascending (sender, nonce).
    /// The records are not reordered, even if they would make a valid batch.
    pub fn new(transfers: Vec<Transfer>) -> Result<Self, Error> {
        if transfers.len() > MAX_TRANSFERS {
            return Err(Error::encoding(ErrorCode::InvalidBatchEncoding));
        }
        if transfers
            .iter()
            .any(|transfer| transfer.from == 0 || transfer.to == 0)
            || transfers
                .windows(2)
                .any(|pair| (pair[0].from, pair[0].nonce) >= (pair[1].from, pair[1].nonce))
        {
            return Err(Error::encoding(ErrorCode::NonCanonicalBatch));
        }
        Ok(Self { transfers })
    }

    pub fn transfers(&self) -> &[Transfer] {
        &self.transfers
    }

    pub fn decode(bytes: &[u8]) -> Result<Self, Error> {
        let records = records::<TRANSFER_WIDTH>(
            bytes,
            BATCH_MAGIC,
            MAX_TRANSFERS,
            ErrorCode::InvalidBatchEncoding,
        )?;
        let transfers = records
            .iter()
            .map(|wire| {
                let words = wire.as_chunks::<8>().0;
                Transfer {
                    from: u64::from_le_bytes(words[0]),
                    to: u64::from_le_bytes(words[1]),
                    nonce: u64::from_le_bytes(words[2]),
                    amount: u64::from_le_bytes(words[3]),
                }
            })
            .collect();
        Self::new(transfers)
    }

    pub fn encode(&self) -> Vec<u8> {
        let mut bytes = wire_start(BATCH_MAGIC, self.transfers.len(), TRANSFER_WIDTH);
        for transfer in &self.transfers {
            bytes.extend_from_slice(&transfer.from.to_le_bytes());
            bytes.extend_from_slice(&transfer.to.to_le_bytes());
            bytes.extend_from_slice(&transfer.nonce.to_le_bytes());
            bytes.extend_from_slice(&transfer.amount.to_le_bytes());
        }
        bytes
    }
}

/// Apply a validated canonical batch to canonical state bytes and serialize the
/// complete resulting state. No clocks, environment, filesystem or host calls.
pub fn replay(state_bytes: &[u8], batch_bytes: &[u8]) -> Result<Vec<u8>, Error> {
    let mut state = State::decode(state_bytes)?;
    state.apply_batch(&Batch::decode(batch_bytes)?)?;
    Ok(state.encode())
}

fn apply(accounts: &mut [Account], transfer: &Transfer) -> Result<(), ErrorCode> {
    use ErrorCode::*;
    if transfer.from == transfer.to || transfer.amount == 0 {
        return Err(InvalidTransfer);
    }
    let from = accounts
        .binary_search_by_key(&transfer.from, |account| account.id)
        .map_err(|_| UnknownSender)?;
    let to = accounts
        .binary_search_by_key(&transfer.to, |account| account.id)
        .map_err(|_| UnknownRecipient)?;
    if accounts[from].next_nonce != transfer.nonce {
        return Err(NonceMismatch);
    }
    let from_balance = accounts[from]
        .balance
        .checked_sub(transfer.amount)
        .ok_or(InsufficientFunds)?;
    let to_balance = accounts[to]
        .balance
        .checked_add(transfer.amount)
        .ok_or(BalanceOverflow)?;
    let next_nonce = transfer.nonce.checked_add(1).ok_or(NonceOverflow)?;
    accounts[from].balance = from_balance;
    accounts[from].next_nonce = next_nonce;
    accounts[to].balance = to_balance;
    Ok(())
}
