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

// Real power in counts^2: mean of (i - mean i) x (v - mean v). Scale by the I and V counts->units factors.
// i and v are interleaved with the same stride.
static inline float ct_power_counts(const uint16_t *i, const uint16_t *v, int n, int stride) {
    int64_t si = 0, sv = 0, siv = 0;
    for (int k = 0; k < n; k++) {
        int32_t a = i[k * stride], b = v[k * stride];
        si += a; sv += b; siv += (int64_t)a * b;
    }
    return (float)((double)siv / n - ((double)si / n) * ((double)sv / n));
}
