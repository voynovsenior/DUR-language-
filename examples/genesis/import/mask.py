# Explicit int annotations document the importer contract: signed i64 inputs.
def mask(a: int, b: int) -> int:
    return ~(a ^ b) & (a | b)


def main() -> int:
    return mask(12, 10)
