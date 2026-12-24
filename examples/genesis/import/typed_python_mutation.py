def main() -> int:
    x: int = 20
    saved: int = x
    x += 22
    x -= saved
    x *= 2
    x //= 2
    return x
