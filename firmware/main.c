// 32-channel CT monitor firmware (RP2040 / Pico). See ../DESIGN.md for the hardware.
//
// Each of the 16 mux steps samples U1 (ADC0, CH 1-16), U2 (ADC1, CH 17-32) and the AC voltage
// reference (ADC2, J34) together with the ADC round-robin, over a whole number of mains cycles.
// After all 16 steps it prints, to UART1 (GP20 TX / GP21 RX, J33 -> ESP32) and to USB serial:
//   I,<ch1 A>,...,<ch32 A>
// and, when an AC adapter is plugged into J34 (reads above V_MIN):
//   V,<mains V rms>
//   P,<ch1 W>,...,<ch32 W>      real power, signed: negative = power flowing back (solar) or CT reversed
//   F,<ch1 PF>,...,<ch32 PF>    power factor, 0..1
#include <stdio.h>
#include "pico/stdlib.h"
#include "hardware/adc.h"
#include "hardware/uart.h"
#include "ct.h"

// ---- settings ---------------------------------------------------------------------------------
#define MAINS_HZ     60        // 50 in Europe etc.
#define CYCLES       2         // mains cycles per channel; more = steadier readings, slower scan
#define RATE_PER_CH  12000     // samples/s per ADC input: 200 per cycle at 60 Hz, 240 at 50 Hz
#define CT_TURNS     1800.0f   // SCT-013-030: 30 A : 1 V = 1800 turns into a ~60 ohm internal burden (SCT-013-000: 2000)
#define ADC_VREF     3.3f
#define NOISE_COUNTS 0.0f      // ADC noise to subtract. Read it with no CT plugged in, put the value here.
#define BAUD         115200

#define VCAL         173.3f    // mains volts per volt at GP28. Default = 13 (divider) x 120/9 (9 V adapter).
                               // Calibrate: VCAL x (meter reading / reported V).
#define V_MIN        30.0f     // below this, J34 is treated as unplugged and V/P/F aren't sent

// Burden each CT sees (ohms), CH1 first. SCT-013-030: 60 (internal; RB1..RB32 not fitted), so A = 30 x V.
// A current-output CT (SCT-013-000): the RBn value fitted on the board, with CT_TURNS 2000.
static const float RB[32] = {
    60, 60, 60, 60, 60, 60, 60, 60, 60, 60, 60, 60, 60, 60, 60, 60,
    60, 60, 60, 60, 60, 60, 60, 60, 60, 60, 60, 60, 60, 60, 60, 60,
};
// Voltage per channel, as a multiple of the J34 voltage. 1 = same leg as the adapter's outlet,
// -1 = the other leg (US split phase) or a CT clipped on backwards, 2 / -2 = a 240 V double-pole circuit.
static const float VMUL[32] = {
    1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1,
    1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1,
};
// ------------------------------------------------------------------------------------------------

#define N (RATE_PER_CH * CYCLES / MAINS_HZ)   // samples per channel per step
#define SEL0 2                                 // GP2..GP5 = mux S0..S3
#define SMPS_MODE 23                           // high = PWM mode, quieter 3V3 for the ADC
#define UART_TX 20
#define UART_RX 21

static uint16_t buf[3 * N];   // interleaved: ADC0, ADC1, ADC2, ADC0, ...

static void capture(void) {
    adc_select_input(0);      // round-robin starts at ADC0: samples go U1, U2, voltage, U1, ...
    adc_fifo_drain();
    adc_run(true);
    for (int i = 0; i < 3 * N; i++) buf[i] = adc_fifo_get_blocking();
    adc_run(false);
    while (!(adc_hw->cs & ADC_CS_READY_BITS)) tight_loop_contents();   // let the last conversion land
    adc_fifo_drain();
}

// "<tag>,<v1>,<v2>,...\n" to UART1 and USB. One value for V, 32 for the rest.
static void print_list(const char *tag, const float *v, const char *fmt) {
    static char line[32 * 12 + 8];   // room for ",-12345.67" per value
    int cnt = tag[0] == 'V' ? 1 : 32;
    int n = snprintf(line, sizeof line, "%s", tag);
    for (int i = 0; i < cnt; i++) {
        line[n++] = ',';
        n += snprintf(line + n, sizeof line - n, fmt, v[i]);
    }
    snprintf(line + n, sizeof line - n, "\n");
    uart_puts(uart1, line);
    fputs(line, stdout);
}

int main(void) {
    stdio_init_all();
    uart_init(uart1, BAUD);
    gpio_set_function(UART_TX, GPIO_FUNC_UART);
    gpio_set_function(UART_RX, GPIO_FUNC_UART);

    gpio_init(SMPS_MODE); gpio_set_dir(SMPS_MODE, GPIO_OUT); gpio_put(SMPS_MODE, 1);
    gpio_init_mask(0xFu << SEL0); gpio_set_dir_out_masked(0xFu << SEL0);

    adc_init();
    adc_gpio_init(26); adc_gpio_init(27); adc_gpio_init(28);
    adc_set_round_robin(0b111);
    adc_fifo_setup(true, false, 1, false, false);
    adc_set_clkdiv(48000000.0f / (3 * RATE_PER_CH) - 1);   // 48 MHz ADC clock; three inputs share it

    static float amps[32], watts[32], pf[32];
    const float iscale = ADC_VREF / 4096.0f * CT_TURNS;   // counts -> A, before / RB
    const float vscale = ADC_VREF / 4096.0f * VCAL;       // counts -> mains V
    // ponytail: V and I samples are 1-2 ADC slots apart (~1 degree at 60 Hz) and the adapter adds its own
    // phase shift; neither is corrected. Add a per-sample interpolation (PHASECAL) if PF must be exact.
    for (;;) {
        float vsum = 0;
        for (int step = 0; step < 16; step++) {
            gpio_put_masked(0xFu << SEL0, (uint32_t)step << SEL0);
            sleep_us(100);   // mux settle
            capture();
            float v = ct_rms_counts(buf + 2, N, 3, 0) * vscale;
            vsum += v;
            for (int k = 0; k < 2; k++) {   // k = 0: U1 (CH step+1), k = 1: U2 (CH step+17)
                int ch = step + 16 * k;
                amps[ch]  = ct_rms_counts(buf + k, N, 3, NOISE_COUNTS) * iscale / RB[ch];
                watts[ch] = ct_power_counts(buf + k, buf + 2, N, 3) * iscale / RB[ch] * vscale * VMUL[ch];
                float va = fabsf(VMUL[ch]) * v * amps[ch];
                pf[ch] = va > 1.0f ? fminf(fabsf(watts[ch]) / va, 1.0f) : 0.0f;
            }
        }
        float volts = vsum / 16;
        print_list("I", amps, "%.2f");
        if (volts > V_MIN) {
            print_list("V", &volts, "%.1f");   // a one-value list
            print_list("P", watts, "%.1f");
            print_list("F", pf, "%.2f");
        }
    }
}
