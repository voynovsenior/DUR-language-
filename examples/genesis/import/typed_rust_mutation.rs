// Checked arithmetic uses exact local witnesses; the imported main returns 42.
fn main() -> i64 {
    let mut total: i64 = 10i64;
    total *= 4i64;
    total += 2i64;
    total
}
