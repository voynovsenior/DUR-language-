// A source fragment for Morph, not the hosted Rust executable's main.
fn square(x: i64) -> i64 {
    x.checked_mul(x).unwrap()
}

fn main() -> i64 {
    square(7i64)
}
