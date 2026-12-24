package main
func mask(value int64) int64 { return value &^ 1 }
func main() int64 { return mask(43) }
