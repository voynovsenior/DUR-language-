fn choose(a:bool)->i64 {
    let mut x:i64=40i64;
    if a { x += 2i64; } else { x = 42i64; }
    x *= 2i64;
    x
}
fn main()->i64 { choose(true) }
