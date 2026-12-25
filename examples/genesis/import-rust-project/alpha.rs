pub fn bits(a: i64, b: i64) -> i64 { return a ^ b; }
pub fn same(a: i64, b: i64) -> bool { return a == b; }
pub fn forward(a: i64, b: bool) -> i64 { return flow(a,b); }
pub fn sum() -> i64 {
    let mut x: i64 = 0i64;
    for i in 1i64..7i64 { x += i; }
    x *= 2i64;
    return x;
}
