// Host check of the RMS and power math: cc -O2 -o /tmp/test_ct test_ct.c -lm && /tmp/test_ct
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
    // power: 1000-pk current against 800-pk voltage -> 1000*800/2 = 400000 in phase, x cos(60deg) at 60 deg
    uint16_t y[3 * N];
    for (int i = 0; i < N; i++) {
        double t = 2 * M_PI * i / 200.0;
        y[3 * i]     = (uint16_t)lround(2048 + 1000 * sin(t));
        y[3 * i + 1] = (uint16_t)lround(2048 + 1000 * sin(t - M_PI / 3));
        y[3 * i + 2] = (uint16_t)lround(2048 + 800 * sin(t));
    }
    float p0 = ct_power_counts(y, y + 2, N, 3), p60 = ct_power_counts(y + 1, y + 2, N, 3);
    assert(fabsf(p0 - 400000) < 400);
    assert(fabsf(p60 - 200000) < 400);
    printf("ok: %.2f %.2f %.0f %.0f\n", a, b, p0, p60);
    return 0;
}
