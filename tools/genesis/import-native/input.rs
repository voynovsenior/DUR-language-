pub fn add(a: i64, b: i64) -> i64 { a.checked_add(b).unwrap() }
pub fn sub(a: i64, b: i64) -> i64 { a.checked_sub(b).unwrap() }
pub fn mul(a: i64, b: i64) -> i64 { a.checked_mul(b).unwrap() }
pub fn neg(a: i64) -> i64 { a.checked_neg().unwrap() }
pub fn chained(a: i64, b: i64) -> i64 {
    let v: i64 = add(a, b);
    sub(v, b)
}
pub fn lazy(a: i64, b: i64) -> i64 {
    if a < b { mul(a, a) } else { mul(b, b) }
}
pub fn condition(a: i64, b: i64) -> i64 {
    if add(a, b) < 0i64 { 7i64 } else { 42i64 }
}
pub fn main() -> i64 { mul(7i64, 6i64) }
