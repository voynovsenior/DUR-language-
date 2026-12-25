#include <stdint.h>
#include <stdbool.h>
int64_t sample(int64_t seed, bool flip) {
    int64_t x=seed;
    int64_t bias=INT64_C(22);
    for (int64_t k=-INT64_C(2); k<INT64_C(3); k++) {
        x ^= k;
        bias += k;
    }
    if (flip) { return x ^ bias; } else { return x; }
}
int64_t main(void) {
    int64_t x=INT64_C(0);
    for (int64_t i=INT64_C(1); i<INT64_C(7); i++) { x += i; }
    x*=INT64_C(2);
    return x;
}
