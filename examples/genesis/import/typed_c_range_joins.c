#include <stdint.h>
#include <stdbool.h>
int64_t sample(int64_t seed, bool flip) {
    int64_t x=seed;
    int64_t bias=INT64_C(20);
    for (int64_t i=-INT64_C(2); i<INT64_C(3); i++) {
        x ^= i;
        bias += i;
    }
    if(flip) { x ^= bias; } else { x ^= INT64_C(0); }
    for (int64_t i=INT64_C(1); i<INT64_C(3); i++) { x ^= i; }
    return x;
}
int64_t main(void) {
    int64_t x=INT64_C(0);
    for (int64_t i=INT64_C(1); i<INT64_C(3); i++) { x += i; }
    if(true) {x += INT64_C(2);} else { x += INT64_C(2); }
    for (int64_t j=INT64_C(2); j<INT64_C(6); j++) { x += j; }
    x *= INT64_C(2);
    x += INT64_C(4);
    return x;
}
int64_t empty(void) {
    int64_t x=INT64_C(21);
    for (int64_t i=INT64_C(0);i<INT64_C(0);i++){x=i;}
    for (int64_t i=INT64_C(5);i<INT64_C(2);i++){x=i;}
    x*=INT64_C(2);
    return x;
}
int64_t edge(void) {
    int64_t x=INT64_C(0);
    for (int64_t i=INT64_C(9223372036854775806);i<INT64_MAX;i++){x=i;}
    return x;
}
