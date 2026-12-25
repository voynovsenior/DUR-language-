#include "durproject.h"
int64_t dp_flow(int64_t a, bool b) {
    if (b) { return dp_bits(a, INT64_C(7)); } else { return dp_bits(a, INT64_C(9)); }
}
