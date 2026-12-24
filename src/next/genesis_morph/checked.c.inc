/* DUR Genesis Morph: editable C11, checked signed 64-bit arithmetic. */
#include <stdbool.h>
#include <stdint.h>
#include <inttypes.h>
#include <stdio.h>
typedef struct { bool ok; int64_t value; } dur_result;
static inline dur_result dur_ok(int64_t v) { return (dur_result){true, v}; }
static inline dur_result dur_overflow(void) { return (dur_result){false, 0}; }
static inline dur_result dur_add(int64_t a, int64_t b) {
    if ((b > 0 && a > INT64_MAX - b) || (b < 0 && a < INT64_MIN - b)) return dur_overflow();
    return dur_ok(a + b);
}
static inline dur_result dur_sub(int64_t a, int64_t b) {
    if ((b > 0 && a < INT64_MIN + b) || (b < 0 && a > INT64_MAX + b)) return dur_overflow();
    return dur_ok(a - b);
}
static inline dur_result dur_mul(int64_t a, int64_t b) {
    /* Guard first: no unrepresentable signed division (including MIN / -1). */
    if ((a > 0 && b > 0 && a > INT64_MAX / b) ||
        (a > 0 && b < 0 && b < INT64_MIN / a) ||
        (a < 0 && b > 0 && a < INT64_MIN / b) ||
        (a < 0 && b < 0 && a < INT64_MAX / b)) return dur_overflow();
    return dur_ok(a * b);
}
static inline dur_result dur_neg(int64_t a) {
    if (a == INT64_MIN) return dur_overflow();
    return dur_ok(-a);
}
