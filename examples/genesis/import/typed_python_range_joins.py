def sample(seed: int, flip: bool) -> int:
    x: int = seed
    bias: int = 20
    for i in range(-2, 3):
        x ^= i
        bias += i
    if flip:
        x ^= bias
    else:
        x ^= 0
    for i in range(1, 3):
        x ^= i
    return x

def main() -> int:
    x: int = 0
    for i in range(1, 3):
        x += i
    if True:
        x += 1
    else:
        x += 1
    for j in range(2, 6):
        x += j
    x *= 2
    x += 6
    return x

def empty() -> int:
    x: int = 21
    for i in range(0):
        x = i
    for i in range(5, 2):
        x = i
    x *= 2
    return x

def edge() -> int:
    x: int = 0
    for i in range(9223372036854775806, 9223372036854775807):
        x = i
    return x
