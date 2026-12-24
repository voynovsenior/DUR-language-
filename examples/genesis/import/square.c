#include <stdint.h>

/* A source fragment for Morph, not the hosted C executable's main. */
int64_t square(int64_t x) {
    return x * x;
}

int64_t main(void) {
    return square(7);
}
