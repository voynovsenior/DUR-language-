#include <cstdint>
namespace dur_source {
std::int64_t bits(std::int64_t a, std::int64_t b) { return (a & b) ^ (a | b); }
std::int64_t precedence(std::int64_t a, std::int64_t b) { return a | b & std::int64_t{7} ^ std::int64_t{3}; }
bool compare(std::int64_t a, std::int64_t b) { return (a ^ b) > std::int64_t{0} || a == b; }
std::int64_t choose(bool flag, std::int64_t a, std::int64_t b) { if (flag) { return a ^ b; } else { return a & b; } }
std::int64_t mutableValue(bool flag, std::int64_t x) {
    std::int64_t y = x; y ^= std::int64_t{17};
    if (flag) { y ^= std::int64_t{9}; } else { y &= std::int64_t{63}; } return y ^ std::int64_t{5};
}
std::int64_t invert(std::int64_t a) { return ~a; }
bool flags(bool a, bool b) { return !a || b; }
std::int64_t exact() {
    const std::int64_t a = -std::int64_t{9223372036854775807} - std::int64_t{1};
    const std::int64_t b = -std::int64_t{7} / std::int64_t{3};
    const std::int64_t c = -std::int64_t{7} % std::int64_t{3};
    const std::int64_t precedenceWitness = std::int64_t{4} + std::int64_t{1} & std::int64_t{2};
    std::int64_t x = std::int64_t{20}; x += std::int64_t{22};
    return ((a ^ a) + (b - b) + (c - c)) + x + precedenceWitness;
}
std::int64_t main() { return exact(); }
}
