// DUR preview builtins. Handles never escape their owning thread.
use super::{make_bytes, read_bytes, trap, Bytes};
use std::cell::RefCell;
use std::marker::PhantomData;
use std::rc::Rc;

const MAX_LEN: usize = 4096;
const MAX_VERSIONS: usize = 4096;
const MAX_BYTES: usize = 1 << 20;

// The log stores one fixed-size change per nonempty version. Reading a value
// follows an iterative, bounded chain; updating never copies ancestor vectors.
#[derive(Clone, Copy, Debug)]
pub struct IntVec(usize, PhantomData<Rc<()>>);

struct Change {
    parent: IntVec,
    len: usize,
    index: usize,
    value: i64,
}

thread_local! {
    static VERSIONS: RefCell<Vec<Change>> = const { RefCell::new(Vec::new()) };
}

fn change(versions: &[Change], v: IntVec) -> Option<&Change> {
    v.0.checked_sub(1).map(|id| {
        versions
            .get(id)
            .unwrap_or_else(|| trap("invalid int vector handle"))
    })
}

fn length(versions: &[Change], v: IntVec) -> usize {
    change(versions, v).map_or(0, |item| item.len)
}

fn valid_index(index: i64, len: usize) -> Option<usize> {
    usize::try_from(index).ok().filter(|&n| n < len)
}

fn index_or_trap(index: i64, len: usize) -> usize {
    valid_index(index, len).unwrap_or_else(|| trap("int vector index out of bounds"))
}

fn save(versions: &mut Vec<Change>, item: Change) -> IntVec {
    // Limit both count and payload, independent of target pointer width.
    if versions.len() >= MAX_VERSIONS.min(MAX_BYTES / std::mem::size_of::<Change>()) {
        trap("int vector version limit");
    }
    versions.push(item);
    IntVec(versions.len(), PhantomData)
}

pub fn vec_new() -> IntVec {
    IntVec(0, PhantomData)
}

pub fn vec_len(v: IntVec) -> i64 {
    VERSIONS.with(|arena| length(&arena.borrow(), v) as i64)
}

pub fn vec_get(v: IntVec, at: i64) -> i64 {
    VERSIONS.with(|arena| {
        let versions = arena.borrow();
        let wanted = index_or_trap(at, length(&versions, v));
        let mut next = v;
        while let Some(item) = change(&versions, next) {
            if item.index == wanted {
                return item.value;
            }
            next = item.parent;
        }
        trap("invalid int vector history")
    })
}

pub fn vec_push(v: IntVec, value: i64) -> IntVec {
    VERSIONS.with(|arena| {
        let mut versions = arena.borrow_mut();
        let len = length(&versions, v);
        if len >= MAX_LEN {
            trap("int vector length limit");
        }
        save(
            &mut versions,
            Change {
                parent: v,
                len: len + 1,
                index: len,
                value,
            },
        )
    })
}

pub fn vec_set(v: IntVec, at: i64, value: i64) -> IntVec {
    VERSIONS.with(|arena| {
        let mut versions = arena.borrow_mut();
        let len = length(&versions, v);
        let index = index_or_trap(at, len);
        save(
            &mut versions,
            Change {
                parent: v,
                len,
                index,
                value,
            },
        )
    })
}

pub fn i64_to_be(value: i64) -> Bytes {
    make_bytes(value.to_be_bytes().to_vec())
}

fn decode_be(input: &[u8]) -> Option<i64> {
    Some(i64::from_be_bytes(input.try_into().ok()?))
}

pub fn i64_from_be(bytes: Bytes) -> i64 {
    decode_be(&read_bytes(bytes)).unwrap_or_else(|| trap("i64_from_be requires exactly 8 bytes"))
}

pub fn int_to_float(value: i64) -> f64 {
    value as f64
}

fn checked_int(value: f64) -> Option<i64> {
    // i64::MAX rounds to 2^63 as f64; that upper bound must be excluded.
    const TWO63: f64 = 9_223_372_036_854_775_808.0;
    let n = value.trunc();
    if (-TWO63..TWO63).contains(&n) {
        Some(n as i64)
    } else {
        None
    }
}

pub fn float_to_int(value: f64) -> i64 {
    checked_int(value).unwrap_or_else(|| trap("float_to_int requires a finite value in i64 range"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn empty_push_set_and_branch_do_not_mutate_sources() {
        let empty = vec_new();
        let a = vec_push(empty, 8);
        let b = vec_push(a, -2);
        let c = vec_set(b, 0, 5);
        let d = vec_push(a, 44);
        assert_eq!(
            (vec_len(empty), vec_len(a), vec_len(b), vec_len(c)),
            (0, 1, 2, 2)
        );
        assert_eq!(
            (vec_get(c, 0), vec_get(c, 1), vec_get(b, 0), vec_get(d, 1)),
            (5, -2, 8, 44)
        );
        assert_eq!(vec_get(a, 0), 8);
        assert_eq!(valid_index(-1, 3), None);
        assert_eq!(valid_index(3, 3), None);
        assert_eq!(valid_index(i64::MAX, 0), None);
    }

    #[test]
    fn max_length_is_reachable_without_quadratic_allocation() {
        // Fresh arena (each test is assigned a new thread by the test harness).
        let mut v = vec_new();
        for n in 0..MAX_LEN {
            v = vec_push(v, n as i64);
        }
        assert_eq!(vec_len(v), 4096);
        assert_eq!(vec_get(v, 0), 0);
        assert_eq!(vec_get(v, 2048), 2048);
        assert_eq!(vec_get(v, 4095), 4095);
    }

    #[test]
    fn big_endian_golden_bytes_and_exact_length() {
        for (n, golden) in [
            (-1, [255; 8]),
            (0, [0; 8]),
            (i64::MIN, [128, 0, 0, 0, 0, 0, 0, 0]),
            (i64::MAX, [127, 255, 255, 255, 255, 255, 255, 255]),
            (0x0102_0304_0506_0708, [1, 2, 3, 4, 5, 6, 7, 8]),
        ] {
            assert_eq!(read_bytes(i64_to_be(n)), golden);
            assert_eq!(i64_from_be(make_bytes(golden.to_vec())), n);
        }
        for width in [0, 1, 7, 9, 16] {
            assert_eq!(decode_be(&vec![0; width]), None);
        }
    }

    #[test]
    fn signed_float_boundaries_truncation_and_rounding() {
        let upper = 2.0_f64.powi(63);
        assert_eq!(float_to_int(-upper), i64::MIN);
        assert_eq!(
            float_to_int(f64::from_bits(upper.to_bits() - 1)),
            i64::MAX - 1023
        );
        assert_eq!(float_to_int(-12.875), -12);
        assert_eq!(float_to_int(1.999), 1);
        assert_eq!(float_to_int(-0.0), 0);
        assert_eq!(float_to_int(-f64::MIN_POSITIVE), 0);
        for n in [
            upper,
            f64::from_bits((-upper).to_bits() + 1),
            f64::NAN,
            f64::INFINITY,
            f64::NEG_INFINITY,
        ] {
            assert_eq!(checked_int(n), None);
        }
        assert_eq!(int_to_float(i64::MAX), upper);
        assert_eq!(int_to_float(9_007_199_254_740_993), 9_007_199_254_740_992.0);
    }
}

// A typed view of the existing bounded immutable word-vector arena. The
// underlying handle is private: a word written using one element ABI cannot
// be obtained through a handle of another ABI.
#[derive(Clone, Copy, Debug)]
pub struct ScalarVec<T: VectorWord>(IntVec, PhantomData<T>);

mod sealed {
    pub trait Sealed {}
    impl Sealed for i64 {}
    impl Sealed for u64 {}
    impl Sealed for f64 {}
    impl Sealed for bool {}
    impl Sealed for char {}
}

pub trait VectorWord: Copy + sealed::Sealed {
    fn pack(self) -> i64;
    fn unpack(value: i64) -> Self;
}

impl VectorWord for i64 {
    fn pack(self) -> i64 {
        self
    }
    fn unpack(value: i64) -> Self {
        value
    }
}
impl VectorWord for u64 {
    fn pack(self) -> i64 {
        i64::from_ne_bytes(self.to_ne_bytes())
    }
    fn unpack(value: i64) -> Self {
        Self::from_ne_bytes(value.to_ne_bytes())
    }
}
impl VectorWord for f64 {
    fn pack(self) -> i64 {
        if !self.is_finite() {
            trap("non-finite vector element");
        }
        self.to_bits().pack()
    }
    fn unpack(value: i64) -> Self {
        Self::from_bits(u64::unpack(value))
    }
}
impl VectorWord for bool {
    fn pack(self) -> i64 {
        i64::from(self)
    }
    fn unpack(value: i64) -> Self {
        value != 0
    }
}
impl VectorWord for char {
    fn pack(self) -> i64 {
        i64::from(u32::from(self))
    }
    fn unpack(value: i64) -> Self {
        u32::try_from(value)
            .ok()
            .and_then(char::from_u32)
            .unwrap_or_else(|| trap("invalid character vector element"))
    }
}

// Bound total history walks, not only the cost of one lookup. This is
// independent of host timing, pointer width and source statement fuel.
const MAX_TYPED_WALK_STEPS: usize = 1 << 20;
thread_local! {
    static TYPED_WALK_LEFT: std::cell::Cell<usize> = const {
        std::cell::Cell::new(MAX_TYPED_WALK_STEPS)
    };
}

pub fn vector_new<T: VectorWord>() -> ScalarVec<T> {
    ScalarVec(vec_new(), PhantomData)
}

pub fn vector_len<T: VectorWord>(v: ScalarVec<T>) -> i64 {
    vec_len(v.0)
}

pub fn vector_push<T: VectorWord>(v: ScalarVec<T>, item: T) -> ScalarVec<T> {
    ScalarVec(vec_push(v.0, item.pack()), PhantomData)
}

pub fn vector_get<T: VectorWord>(v: ScalarVec<T>, at: i64) -> Option<T> {
    VERSIONS.with(|arena| {
        let versions = arena.borrow();
        let wanted = valid_index(at, length(&versions, v.0))?;
        TYPED_WALK_LEFT.with(|left| {
            let mut remaining = left.get();
            let mut next = v.0;
            while let Some(item) = change(&versions, next) {
                remaining = remaining
                    .checked_sub(1)
                    .unwrap_or_else(|| trap("vector history walk limit"));
                if item.index == wanted {
                    left.set(remaining);
                    return Some(T::unpack(item.value));
                }
                next = item.parent;
            }
            trap("invalid typed vector history")
        })
    })
}

pub fn vector_set<T: VectorWord>(v: ScalarVec<T>, at: i64, item: T) -> Option<ScalarVec<T>> {
    valid_index(at, usize::try_from(vec_len(v.0)).ok()?)?;
    Some(ScalarVec(vec_set(v.0, at, item.pack()), PhantomData))
}

#[cfg(test)]
mod typed_vectors {
    use super::*;

    #[test]
    fn typed_reads_preserve_words_and_persistent_branches() {
        let first = vector_push(vector_new::<u64>(), u64::MAX);
        let next = vector_push(first, 9);
        let patched = vector_set(next, 0, 42).unwrap();
        assert_eq!(vector_len(first), 1);
        assert_eq!(vector_len(patched), 2);
        assert_eq!(vector_get(first, 0), Some(u64::MAX));
        assert_eq!(vector_get(patched, 0), Some(42));
        assert_eq!(vector_get(patched, 1), Some(9));
        assert_eq!(vector_get(first, -1), None);
        assert_eq!(vector_get(first, i64::MAX), None);
        assert!(vector_set(first, 1, 0).is_none());
        let signed_zero = vector_push(vector_new::<f64>(), -0.0);
        assert!(vector_get(signed_zero, 0).unwrap().is_sign_negative());
        let scalars = vector_push(vector_new::<char>(), '\u{10ffff}');
        assert_eq!(vector_get(scalars, 0), Some('\u{10ffff}'));
        let flags = vector_push(vector_new::<bool>(), false);
        assert_eq!(vector_get(flags, 0), Some(false));
        // Misses used no history work: exactly six valid gets, of which
        // the non-last patched value traverses two versions.
        TYPED_WALK_LEFT.with(|left| assert_eq!(left.get(), MAX_TYPED_WALK_STEPS - 7));
    }
}
