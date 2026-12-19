/* This verification shim needs no libc and uses no C runtime startup. */
#include "dur_freestanding_v1_probe.h"

int64_t check_dur(void) {
    dur_freestanding_v1_result sum = dur_freestanding_v1_probe_sum(39, 3);
    if (sum.value != 42 || sum.status != DUR_FREESTANDING_V1_OK) return 1;
    dur_freestanding_v1_result overflow = dur_freestanding_v1_probe_sum(INT64_MAX, 1);
    if (overflow.value != 0 || overflow.status != DUR_FREESTANDING_V1_ARITHMETIC) return 2;
    dur_freestanding_v1_result division = dur_freestanding_v1_probe_divide(42, 0);
    if (division.value != 0 || division.status != DUR_FREESTANDING_V1_ARITHMETIC) return 3;
    dur_freestanding_v1_result good_bool = dur_freestanding_v1_probe_invert(0);
    if (good_bool.value != 1 || good_bool.status != DUR_FREESTANDING_V1_OK) return 4;
    dur_freestanding_v1_result bad_bool = dur_freestanding_v1_probe_invert(2);
    if (bad_bool.value != 0 || bad_bool.status != DUR_FREESTANDING_V1_INPUT) return 5;
    dur_freestanding_v1_result fuel = dur_freestanding_v1_probe_never_finishes();
    if (fuel.value != 0 || fuel.status != DUR_FREESTANDING_V1_FUEL) return 6;
    return 0;
}
