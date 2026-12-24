package main
func choose(a bool) int64 {
    var x int64=40
    if a { x += 2 } else { x = 42 }
    x *= 2
    return x
}
func main() int64 { return choose(true) }
