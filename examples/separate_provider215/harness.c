#include "module.h"
#include <inttypes.h>
#include <stdio.h>

int main(void) {
    dur_provider_v1_result answer = dur_provider_v1_math_m6c69622e6d617468_f616e73776572_ri_pib(41, 1);
    dur_provider_v1_result invalid = dur_provider_v1_math_m6c69622e6d617468_f616e73776572_ri_pib(41, 2);
    if (answer.status != DUR_PROVIDER_V1_OK ||
        invalid.status != DUR_PROVIDER_V1_INPUT ||
        invalid.value != 0) {
        return 1;
    }
    printf("%" PRId64 "\n", answer.value);
    return 0;
}
