#include <stdint.h>
#include <stdio.h>
#include "dur_word_abi_v1_demo.h"

int main(void) {
    dur_word_abi_v1_result sum = dur_word_abi_v1_demo_add_words(UINT64_MAX - 1, 1);
    dur_word_abi_v1_result overflow = dur_word_abi_v1_demo_add_words(UINT64_MAX, 1);
    dur_word_abi_v1_result signed_value = dur_word_abi_v1_demo_signed_identity(INT64_MIN);
    if (sum.status != DUR_WORD_ABI_V1_OK || sum.value != UINT64_MAX ||
        overflow.status != DUR_WORD_ABI_V1_ARITHMETIC || overflow.value != 0 ||
        signed_value.status != DUR_WORD_ABI_V1_OK ||
        dur_word_abi_v1_signed_value(signed_value.value) != INT64_MIN) {
        return 1;
    }
    puts("DUR word ABI: 42");
    return 0;
}
