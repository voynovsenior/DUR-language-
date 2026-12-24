#include <stdint.h>
int64_t main(void) {
    const int64_t a = INT64_C(20) + INT64_C(1);
    const int64_t b = INT64_C(1);
    return a << b;
}
