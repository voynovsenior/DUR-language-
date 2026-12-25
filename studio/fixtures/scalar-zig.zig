pub fn bits(a: i64) i64 { return a ^ @as(i64,1); }
pub fn main() i64 { return bits(@as(i64,43)); }
