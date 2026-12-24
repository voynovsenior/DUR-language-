#include <stdbool.h>
#include <stdint.h>
int64_t mask(int64_t value) { return value & ~INT64_C(1); }
int64_t main(void) { return mask(INT64_C(43)); }
