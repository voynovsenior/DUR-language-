#include <stdint.h>
#include <stdbool.h>
int64_t choose(bool a) {
    int64_t x=INT64_C(40);
    if(a){x+=INT64_C(2);}else{x=INT64_C(42);}
    x*=INT64_C(2);
    return x;
}
int64_t main(void){return choose(true);}
