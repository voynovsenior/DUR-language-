pub fn bits(a: i64, b: i64) i64 { return (a & b) ^ (a | b); }
pub fn precedence(a: i64, b: i64) i64 { return a | b & @as(i64,7) ^ @as(i64,3); }
pub fn compare(a: i64, b: i64) bool { return (a ^ b) > @as(i64,0) or a == b; }
pub fn choose(flag: bool, a: i64, b: i64) i64 { if (flag) { return a ^ b; } else { return a & b; } }
pub fn mutable(flag: bool, x: i64) i64 {
    var y: i64 = x; y ^= @as(i64,17);
    if (flag) { y ^= @as(i64,9); } else { y &= @as(i64,63); } return y ^ @as(i64,5);
}
pub fn invert(a: i64) i64 { return ~a; }
pub fn flags(a: bool, b: bool) bool { return !a or b; }
pub fn exact() i64 {
    const a: i64 = -@as(i64,9223372036854775807) - @as(i64,1);
    const b: i64 = @divTrunc(-@as(i64,7), @as(i64,3));
    const c: i64 = @rem(-@as(i64,7), @as(i64,3));
    const precedenceWitness: i64 = @as(i64,4) + @as(i64,1) & @as(i64,2);
    var x: i64 = @as(i64,20); x += @as(i64,22);
    return ((a ^ a) + (b - b) + (c - c)) + x + precedenceWitness;
}
pub fn main() i64 { return exact(); }
