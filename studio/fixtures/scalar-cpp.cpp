#include <cstdint>
namespace dur_source {
 std::int64_t bits(std::int64_t a) { return a ^ std::int64_t{1}; }
 std::int64_t main() { return bits(std::int64_t{43}); }
}
