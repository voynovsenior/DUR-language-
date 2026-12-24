def choose(a: bool) -> int:
    x: int = 40
    if a:
        x += 2
    else:
        x = 42
    x *= 2
    return x
def main() -> int:
    return choose(True)
