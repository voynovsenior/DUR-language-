def main() -> int:
    pair: tuple[tuple[int, bool], int] = ((40, True), 2)
    if pair[0][1]:
        return pair[0][0] + pair[1]
    else:
        return 0
