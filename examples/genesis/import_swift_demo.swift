func bits(_ a: Int64, _ b: Int64) -> Int64 { return (a & b) ^ (a | b); }
func precedence(_ a: Int64, _ b: Int64) -> Int64 { return a | b & Int64(7) ^ Int64(3); }
func compare(_ a: Int64, _ b: Int64) -> Bool { return (a ^ b) > Int64(0) || a == b; }
func choose(_ flag: Bool, _ a: Int64, _ b: Int64) -> Int64 { if (flag) { return a ^ b; } else { return a & b; } }
func mutable(_ flag: Bool, _ x: Int64) -> Int64 {
    var y: Int64 = x; y ^= Int64(17);
    if (flag) { y ^= Int64(9); } else { y &= Int64(63); }; return y ^ Int64(5);
}
func invert(_ a: Int64) -> Int64 { return ~a; }
func flags(_ a: Bool, _ b: Bool) -> Bool { return !a || b; }
func exact() -> Int64 {
    let a: Int64 = -Int64(9223372036854775807) - Int64(1);
    let b: Int64 = -Int64(7) / Int64(3);
    let c: Int64 = -Int64(7) % Int64(3);
    let precedenceWitness: Int64 = Int64(4) + Int64(1) & Int64(2);
    var x: Int64 = Int64(20); x += Int64(22);
    return ((a ^ a) + (b - b) + (c - c)) + x + (precedenceWitness - Int64(4));
}
func main() -> Int64 { return exact(); }
