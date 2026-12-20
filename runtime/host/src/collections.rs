// DUR preview builtins. Handles never escape their owning thread.
use super::{make_bytes, read_bytes_exact_8, trap, Bytes};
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

pub fn try_vec_get(v: IntVec, at: i64) -> Option<i64> {
    VERSIONS.with(|arena| {
        let versions = arena.borrow();
        let wanted = valid_index(at, length(&versions, v))?;
        let mut next = v;
        while let Some(item) = change(&versions, next) {
            if item.index == wanted {
                return Some(item.value);
            }
            next = item.parent;
        }
        trap("invalid int vector history")
    })
}

pub fn vec_get(v: IntVec, at: i64) -> i64 {
    try_vec_get(v, at).unwrap_or_else(|| trap("int vector index out of bounds"))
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


pub fn i64_from_be(bytes: Bytes) -> i64 {
    read_bytes_exact_8(bytes)
        .map(i64::from_be_bytes)
        .unwrap_or_else(|| trap("i64_from_be requires exactly 8 bytes"))
}

pub fn i64_from_le(bytes: Bytes) -> i64 {
    read_bytes_exact_8(bytes)
        .map(i64::from_le_bytes)
        .unwrap_or_else(|| trap("i64_from_le requires exactly 8 bytes"))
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
    use crate::read_bytes;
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
    fn checked_legacy_lookup_preserves_snapshots_and_creates_no_history_entries() {
        let empty = vec_new();
        let old = vec_push(vec_push(empty, 21), 22);
        let replaced = vec_set(old, 0, 42);
        let branched = vec_push(replaced, i64::MIN);
        let before = VERSIONS.with(|arena| arena.borrow().len());
        assert_eq!(try_vec_get(empty, 0), None);
        for at in [i64::MIN, -4097, -1, 3, 4096, i64::MAX] {
            assert_eq!(try_vec_get(branched, at), None);
        }
        for at in -4096..=4096 {
            let expected = match at {
                0 => Some(42), 1 => Some(22), 2 => Some(i64::MIN), _ => None,
            };
            assert_eq!(try_vec_get(branched, at), expected);
        }
        assert_eq!(try_vec_get(old, 0), Some(21));
        assert_eq!(try_vec_get(replaced, 0), Some(42));
        assert_eq!(try_vec_get(replaced, 2), None);
        assert_eq!(VERSIONS.with(|arena| arena.borrow().len()), before);
        for at in 0..3 {
            assert_eq!(Some(vec_get(branched, at)), try_vec_get(branched, at));
        }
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
            assert_eq!(read_bytes_exact_8(make_bytes(vec![0; width])), None);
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
    impl Sealed for i8 {}
    impl Sealed for u8 {}
    impl Sealed for i16 {}
    impl Sealed for u16 {}
    impl Sealed for i32 {}
    impl Sealed for u32 {}
    impl Sealed for f32 {}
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
macro_rules! vector_integer_word {
    ($($kind:ty),+ $(,)?) => {
        $(impl VectorWord for $kind {
            fn pack(self) -> i64 { i64::from(self) }
            fn unpack(value: i64) -> Self {
                Self::try_from(value).unwrap_or_else(|_| trap("invalid integer vector element"))
            }
        })+
    };
}
vector_integer_word!(i8, u8, i16, u16, i32, u32);

impl VectorWord for f32 {
    fn pack(self) -> i64 {
        if !self.is_finite() {
            trap("non-finite vector element");
        }
        i64::from(self.to_bits())
    }
    fn unpack(value: i64) -> Self {
        Self::from_bits(u32::try_from(value)
            .unwrap_or_else(|_| trap("invalid binary32 vector element")))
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

pub fn vector_truncate<T: VectorWord>(v: ScalarVec<T>, new_len: i64) -> Option<ScalarVec<T>> {
    let len = usize::try_from(new_len).ok()?;
    VERSIONS.with(|arena| {
        let mut versions = arena.borrow_mut();
        let current = length(&versions, v.0);
        if len > current {
            return None;
        }
        if len == current {
            return Some(v);
        }
        if len == 0 {
            return Some(vector_new());
        }
        // No real element can be at MAX_LEN. Truncating only retains the
        // earlier prefix; every later append overwrites its new final index.
        let prefix = save(&mut versions, Change {
            parent: v.0,
            len,
            index: MAX_LEN,
            value: 0,
        });
        Some(ScalarVec(prefix, PhantomData))
    })
}

#[cfg(test)]
mod typed_vectors {
    use super::*;

    #[test]
    fn typed_prefixes_match_native_vec_across_divergent_versions() {
        let start = vector_push(vector_push(vector_push(vector_new(), 9u64), 8), 7);
        let before = VERSIONS.with(|arena| arena.borrow().len());
        assert_eq!(vector_len(vector_truncate(start, 3).unwrap()), 3);
        assert_eq!(vector_len(vector_truncate(start, 0).unwrap()), 0);
        assert!(vector_truncate(start, -1).is_none());
        assert!(vector_truncate(start, 4).is_none());
        assert_eq!(VERSIONS.with(|arena| arena.borrow().len()), before);

        let prefix = vector_truncate(start, 1).unwrap();
        assert_eq!(VERSIONS.with(|arena| arena.borrow().len()), before + 1);
        let previous = TYPED_WALK_LEFT.with(std::cell::Cell::get);
        assert_eq!(vector_get(prefix, 0), Some(9));
        // The extra prefix marker is charged along with every ancestor edit.
        assert_eq!(TYPED_WALK_LEFT.with(std::cell::Cell::get), previous - 4);
        let mut handles = vec![start, prefix];
        let mut reference = vec![vec![9u64, 8, 7], vec![9u64]];

        for n in 0..300usize {
            let from = (n * 97 + n / 7) % reference.len();
            let old = &reference[from];
            let mut model = old.clone();
            let value = u64::MAX - n as u64;
            let changed = match n % 3 {
                0 => {
                    let end = (n / 3) % (old.len() + 1);
                    model.truncate(end);
                    vector_truncate(handles[from], end as i64).unwrap()
                }
                1 => {
                    model.push(value);
                    vector_push(handles[from], value)
                }
                _ if !old.is_empty() => {
                    let index = n % old.len();
                    model[index] = value;
                    vector_set(handles[from], index as i64, value).unwrap()
                }
                _ => handles[from],
            };
            assert_eq!(vector_len(changed), model.len() as i64);
            for (index, expected) in model.iter().copied().enumerate() {
                assert_eq!(vector_get(changed, index as i64), Some(expected));
            }
            assert_eq!(vector_get(changed, model.len() as i64), None);
            assert_eq!(vector_len(handles[from]), old.len() as i64);
            assert_eq!(vector_get(handles[from], 0), old.first().copied());
            reference.push(model);
            handles.push(changed);
        }
    }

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

// An immutable fixed-height bit trie. Each update only copies the root-to-key
// path and reuses off-path nodes of older snapshots.
const INT_MAP_DEPTH: usize = i64::BITS as usize;
const MAX_INT_MAP_ENTRIES: usize = 1024;
const MAX_INT_MAP_NODES: usize = 131_072;
const MAX_INT_MAP_BYTES: usize = 4 << 20;
type Link = Option<std::num::NonZeroU32>;
type Path = [(usize, Link); INT_MAP_DEPTH];

#[derive(Clone, Copy, Debug)]
pub struct IntMap {
    root: Link,
    len: usize,
    local_only: PhantomData<Rc<()>>,
}

#[derive(Clone, Copy)]
enum IntMapNode {
    Branch([Link; 2]),
    Leaf(i64),
}

thread_local! {
    static INT_MAP_ARENA: RefCell<Vec<IntMapNode>> = const { RefCell::new(Vec::new()) };
}

fn map_node(nodes: &[IntMapNode], link: std::num::NonZeroU32) -> IntMapNode {
    *nodes
        .get((link.get() - 1) as usize)
        .unwrap_or_else(|| trap("invalid int map handle"))
}

fn map_add(nodes: &mut Vec<IntMapNode>, node: IntMapNode) -> std::num::NonZeroU32 {
    nodes.push(node);
    u32::try_from(nodes.len())
        .ok()
        .and_then(std::num::NonZeroU32::new)
        .unwrap_or_else(|| trap("invalid int map node count"))
}

fn map_walk(
    nodes: &[IntMapNode],
    mut next: Link,
    key: i64,
    mut on_edge: impl FnMut(usize, usize, Link),
) -> Option<i64> {
    for level in 0..INT_MAP_DEPTH {
        let sides = match next.map(|link| map_node(nodes, link)) {
            Some(IntMapNode::Branch(sides)) => sides,
            None => [None, None],
            _ => trap("invalid int map path"),
        };
        let side = (((key as u64) >> (INT_MAP_DEPTH - 1 - level)) & 1) as usize;
        on_edge(level, side, sides[side ^ 1]);
        next = sides[side];
    }
    match next.map(|link| map_node(nodes, link)) {
        Some(IntMapNode::Leaf(value)) => Some(value),
        None => None,
        _ => trap("invalid int map leaf"),
    }
}

pub fn int_map_new() -> IntMap {
    IntMap {
        root: None,
        len: 0,
        local_only: PhantomData,
    }
}

pub fn int_map_len(value: IntMap) -> i64 {
    value.len as i64
}

pub fn int_map_get(value: IntMap, key: i64) -> Option<i64> {
    INT_MAP_ARENA.with(|arena| map_walk(&arena.borrow(), value.root, key, |_, _, _| {}))
}

fn int_map_update(value: IntMap, key: i64, item: Option<i64>) -> IntMap {
    INT_MAP_ARENA.with(|arena| {
        let mut nodes = arena.borrow_mut();
        let mut path: Path = [(0, None); INT_MAP_DEPTH];
        let before = map_walk(&nodes, value.root, key, |level, side, sibling| {
            path[level] = (side, sibling);
        });
        if before == item {
            return value;
        }
        let len = value.len + usize::from(item.is_some()) - usize::from(before.is_some());
        if len > MAX_INT_MAP_ENTRIES {
            trap("int map entry limit");
        }

        let mut nonempty = item.is_some();
        let mut needed = usize::from(nonempty);
        for &(_, sibling) in path.iter().rev() {
            nonempty |= sibling.is_some();
            needed += usize::from(nonempty);
        }
        let cap = MAX_INT_MAP_NODES.min(MAX_INT_MAP_BYTES / std::mem::size_of::<IntMapNode>());
        if needed > cap.saturating_sub(nodes.len()) {
            trap("int map history limit");
        }

        let mut root = item.map(|number| map_add(&mut nodes, IntMapNode::Leaf(number)));
        for &(side, sibling) in path.iter().rev() {
            if root.is_none() && sibling.is_none() {
                continue;
            }
            let mut sides = [None, None];
            sides[side] = root;
            sides[side ^ 1] = sibling;
            root = Some(map_add(&mut nodes, IntMapNode::Branch(sides)));
        }
        IntMap { root, len, ..value }
    })
}

pub fn int_map_set(value: IntMap, key: i64, item: i64) -> IntMap {
    int_map_update(value, key, Some(item))
}

pub fn int_map_remove(value: IntMap, key: i64) -> IntMap {
    int_map_update(value, key, None)
}

#[cfg(test)]
mod int_map_tests {
    use super::*;
    use std::collections::BTreeMap;

    #[test]
    fn persistent_map_matches_ordered_reference_on_divergent_snapshots() {
        let mut state = 0x215_798a_2ca5_f182u64;
        let mut rng = || {
            state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
            state
        };
        let mut snapshots = vec![(int_map_new(), BTreeMap::new())];
        for index in 0..1024 {
            let parent = (rng() as usize) % snapshots.len();
            let (handle, reference) = &snapshots[parent];
            let mut reference = reference.clone();
            let key = match rng() % 35 {
                33 => i64::MIN,
                34 => i64::MAX,
                n => (n as i64) - 16,
            };
            let next = if index % 4 == 0 {
                reference.remove(&key);
                int_map_remove(*handle, key)
            } else {
                let value = i64::from_ne_bytes(rng().to_ne_bytes());
                reference.insert(key, value);
                int_map_set(*handle, key, value)
            };
            let (old_handle, old_reference) = &snapshots[parent];
            for key in (-17..=17).chain([i64::MIN, i64::MAX]) {
                assert_eq!(int_map_get(next, key), reference.get(&key).copied());
                assert_eq!(int_map_get(*old_handle, key), old_reference.get(&key).copied());
            }
            assert_eq!(int_map_len(next), reference.len() as i64);
            snapshots.push((next, reference));
        }
    }

    #[test]
    fn noops_do_not_allocate_and_distinct_version_handles_stay_valid() {
        let empty = int_map_new();
        let fresh = int_map_set(empty, -1, 42);
        let before = INT_MAP_ARENA.with(|arena| arena.borrow().len());
        for _ in 0..4096 {
            assert_eq!(int_map_get(int_map_set(fresh, -1, 42), -1), Some(42));
            assert_eq!(int_map_len(int_map_remove(fresh, 0)), 1);
        }
        assert_eq!(before, INT_MAP_ARENA.with(|arena| arena.borrow().len()));
        let gone = int_map_remove(fresh, -1);
        assert!(gone.root.is_none());
        assert_eq!(int_map_len(gone), 0);
        assert_eq!(int_map_get(fresh, -1), Some(42));
    }
}

#[cfg(test)]
mod numeric_vector_tests {
    use super::*;

    #[test]
    fn smaller_integer_words_are_exact_and_binary32_keeps_signed_zero() {
        let v = vector_push(vector_new(), i8::MIN);
        let b = vector_push(vector_new(), u8::MAX);
        let w = vector_push(vector_new(), i16::MIN);
        let c = vector_push(vector_new(), u16::MAX);
        let n = vector_push(vector_new(), i32::MIN);
        let d = vector_push(vector_new(), u32::MAX);
        assert_eq!(vector_get(v, 0), Some(i8::MIN));
        assert_eq!(vector_get(b, 0), Some(u8::MAX));
        assert_eq!(vector_get(w, 0), Some(i16::MIN));
        assert_eq!(vector_get(c, 0), Some(u16::MAX));
        assert_eq!(vector_get(n, 0), Some(i32::MIN));
        assert_eq!(vector_get(d, 0), Some(u32::MAX));
        let f = vector_push(vector_new(), -0.0f32);
        let revised = vector_set(f, 0, f32::from_bits(1)).unwrap();
        assert_eq!(vector_get(f, 0).unwrap().to_bits(), (-0.0f32).to_bits());
        assert_eq!(vector_get(revised, 0).unwrap().to_bits(), 1);
    }
}
