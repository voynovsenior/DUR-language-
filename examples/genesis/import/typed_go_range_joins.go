package main
func sample(seed int64, flip bool) int64 {
    var x int64=seed
    var bias int64=20
    for i:=int64(-2); i<int64(3);i++ {
        x ^= i
        bias += i
    }
    if flip {x^=bias} else {x^=0}
    for i:=int64(1);i<int64(3);i++ {x^=i}
    return x
}
func main() int64 {
    var x int64=0
    for i:=int64(1);i<int64(3);i++ {x+=i}
    if true {x+=2} else {x+=2}
    for j:=int64(2);j<int64(6);j++ {x+=j}
    x*=2
    x+=4
    return x
}
func empty() int64 {
    var x int64=21
    for i:=int64(0);i<int64(0);i++ {x=i}
    for i:=int64(5);i<int64(2);i++ {x=i}
    x*=2
    return x
}
func edge() int64 {
    var x int64=0
    for i:=int64(9223372036854775806);i<int64(9223372036854775807);i++ {x=i}
    return x
}
