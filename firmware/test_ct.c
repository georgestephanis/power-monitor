// Host check of the RMS math: cc -O2 -o /tmp/test_ct test_ct.c -lm && /tmp/test_ct
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include "ct.h"

int main(void) {
    enum { N = 400 };   // 2 cycles x 200 samples, interleaved with a second channel
    uint16_t x[2 * N];
    for (int i = 0; i < N; i++) {
        double t = 2 * M_PI * i / 200.0;
        x[2 * i]     = (uint16_t)lround(2048 + 1000 * sin(t));   // 1000-count peak -> 707.1 rms
        x[2 * i + 1] = 1900;                                     // DC only -> 0
    }
    float a = ct_rms_counts(x, N, 2, 0), b = ct_rms_counts(x + 1, N, 2, 0);
    assert(fabsf(a - 707.1f) < 0.5f);
    assert(b == 0.0f);
    assert(fabsf(ct_rms_counts(x, N, 2, 100) - sqrtf(707.1f * 707.1f - 100 * 100)) < 0.5f);
    printf("ok: %.2f %.2f\n", a, b);
    return 0;
}
