#include <stdint.h>
int64_t add(int64_t a, int64_t b) { return a + b; }
int64_t sub(int64_t a, int64_t b) { return a - b; }
int64_t mul(int64_t a, int64_t b) { return a * b; }
int64_t neg(int64_t a) { return -a; }
int64_t chained(int64_t a, int64_t b) {
    const int64_t v = add(a, b);
    return sub(v, b);
}
int64_t lazy(int64_t a, int64_t b) {
    if (a < b) { return mul(a, a); } else { return mul(b, b); }
}
int64_t condition(int64_t a, int64_t b) {
    if (add(a, b) < 0) { return 7; } else { return 42; }
}
int64_t main(void) { return mul(7, 6); }
