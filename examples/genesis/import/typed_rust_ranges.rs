fn sample(seed: i64, flip: bool) -> i64 {
    let mut x: i64 = seed;
    let mut bias: i64 = 20i64;
    for k in -2i64..3i64 {
        x ^= k;
        bias += k;
    }
    if flip { x ^= bias; } else { x ^= 0i64; }
    for j in 1i64..3i64 { x ^= j; }
    x
}
fn main() -> i64 {
    let mut x: i64 = 0i64;
    for i in 1i64..7i64 { x += i; }
    x *= 2i64;
    x
}
fn empty() -> i64 {
    let mut x: i64 = 21i64;
    for i in 5i64..2i64 { x = i; }
    x *= 2i64;
    x
}
fn maxedge() -> i64 {
    let mut x: i64 = 0i64;
    for i in 9223372036854775806i64..9223372036854775807i64 { x = i; }
    x
}
fn minedge() -> i64 {
    let mut x: i64 = 0i64;
    for i in -9223372036854775808i64..-9223372036854775806i64 { x = i; }
    x
}
fn full() -> i64 {
    let mut x: i64 = 10i64;
    for i in 0i64..32i64 { x += 1i64 | (i & 0i64); }
    x
}
