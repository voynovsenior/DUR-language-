from durunitlogic import same
from durunitmath import answer, pick

def result(a: int, b: int) -> int:
    if same(a, b):
        return answer()
    else:
        return pick(False)

def main() -> int:
    return result(21, 21)
