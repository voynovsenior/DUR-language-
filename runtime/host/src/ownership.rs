// Restricted ownership for an immutable Bytes handle. This wrapper controls
// replacing its own handle, not the lifetime or allocation of arena bytes.
use super::Bytes;

/// An owning wrapper with move semantics (intentionally neither Copy nor Clone).
pub struct OwnBytes(Bytes);

impl OwnBytes {
    // Method receiver dereferencing lowers the same checked DUR form for
    // both a wrapper and a reference. The result is tied to the receiver.
    pub fn dur_reborrow_shared(&self) -> &Self {
        self
    }

    pub fn dur_reborrow_mut(&mut self) -> &mut Self {
        self
    }
}

pub fn own_bytes(value: Bytes) -> OwnBytes {
    OwnBytes(value)
}

/// Returns an immutable snapshot. The Bytes value survives wrapper mutation
/// or movement because its immutable allocation is held by the host arena.
pub fn borrow_bytes(value: &OwnBytes) -> Bytes {
    value.0
}

/// Replaces the wrapper's handle through exclusive access. Existing snapshots
/// are neither mutated nor invalidated.
pub fn replace_bytes(target: &mut OwnBytes, replacement: Bytes) -> i64 {
    target.0 = replacement;
    0
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{make_bytes, read_bytes};

    #[test]
    fn replacement_preserves_existing_snapshot() {
        let original = make_bytes(vec![0, 255, 7]);
        let mut owner = own_bytes(original);
        let snapshot = borrow_bytes(&owner);
        let replacement = make_bytes(vec![1, 0, 2]);
        assert_eq!(replace_bytes(&mut owner, replacement), 0);
        assert_eq!(read_bytes(borrow_bytes(&owner)), [1, 0, 2]);
        assert_eq!(read_bytes(snapshot), [0, 255, 7]);
        assert_eq!(read_bytes(original), [0, 255, 7]);
    }

    #[test]
    fn move_and_distinct_wrappers_do_not_modify_the_underlying_bytes() {
        let bytes = make_bytes(Vec::new());
        let first = own_bytes(bytes);
        let mut moved = first;
        let independent = own_bytes(bytes);
        let replacement = make_bytes(vec![11]);
        assert_eq!(replace_bytes(&mut moved, replacement), 0);
        assert!(read_bytes(borrow_bytes(&independent)).is_empty());
        assert_eq!(read_bytes(borrow_bytes(&moved)), [11]);
    }
}
