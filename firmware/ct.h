// AC RMS of one channel in ADC counts. x is interleaved (stride = number of channels).
// Mean is removed first, so the exact VBIAS value doesn't matter.
#pragma once
#include <math.h>
#include <stdint.h>

static inline float ct_rms_counts(const uint16_t *x, int n, int stride, float noise_counts) {
    int64_t s = 0, ss = 0;
    for (int i = 0; i < n; i++) {
        int32_t v = x[i * stride];
        s += v;
        ss += (int64_t)v * v;
    }
    double m = (double)s / n;
    double var = (double)ss / n - m * m - (double)noise_counts * noise_counts;   // noise removed in quadrature
    return var > 0 ? (float)sqrt(var) : 0.0f;
}
