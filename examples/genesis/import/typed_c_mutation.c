#include <stdint.h>
int64_t main(void) {
    int64_t x=INT64_C(20);
    const int64_t saved=x;
    x+=INT64_C(22);
    x-=saved;
    x*=INT64_C(2);
    return x;
}
