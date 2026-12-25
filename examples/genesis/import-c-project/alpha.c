#include "durproject.h"
int64_t dp_bits(int64_t a, int64_t b) { return a ^ b; }
bool dp_same(int64_t a, int64_t b) { return a == b; }
int64_t dp_sum(void) {
    int64_t x=INT64_C(0);
    for (int64_t i=INT64_C(1); i<INT64_C(7); i++) { x += i; }
    x*=INT64_C(2);
    return x;
}
