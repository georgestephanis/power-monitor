// 32-channel CT monitor firmware (RP2040 / Pico). See ../DESIGN.md for the hardware.
//
// Each of the 16 mux steps samples U1 (ADC0, CH 1-16) and U2 (ADC1, CH 17-32) together with the
// ADC round-robin, over a whole number of mains cycles. After all 16 steps it prints one line
//   I,<ch1 A>,<ch2 A>,...,<ch32 A>
// to UART1 (GP20 TX / GP21 RX, J33 -> ESP32) and to USB serial.
#include <stdio.h>
#include "pico/stdlib.h"
#include "hardware/adc.h"
#include "hardware/uart.h"
#include "ct.h"

// ---- settings ---------------------------------------------------------------------------------
#define MAINS_HZ     60        // 50 in Europe etc.
#define CYCLES       2         // mains cycles per channel; more = steadier readings, slower scan
#define RATE_PER_CH  12000     // samples/s per ADC input: 200 per cycle at 60 Hz, 240 at 50 Hz
#define CT_TURNS     2000.0f   // SCT-013-000: 100 A : 50 mA
#define ADC_VREF     3.3f
#define NOISE_COUNTS 0.0f      // ADC noise to subtract. Read it with no CT plugged in, put the value here.
#define BAUD         115200

// Burden resistor fitted on each channel (ohms), CH1 first. Must match the board (RB1..RB32).
static const float RB[32] = {
    20, 20, 20, 20, 20, 20, 20, 20, 20, 20, 20, 20, 20, 20, 20, 20,
    20, 20, 20, 20, 20, 20, 20, 20, 20, 20, 20, 20, 20, 20, 20, 20,
};
// ------------------------------------------------------------------------------------------------

#define N (RATE_PER_CH * CYCLES / MAINS_HZ)   // samples per channel per step
#define SEL0 2                                 // GP2..GP5 = mux S0..S3
#define SMPS_MODE 23                           // high = PWM mode, quieter 3V3 for the ADC
#define UART_TX 20
#define UART_RX 21

static uint16_t buf[2 * N];   // interleaved: ADC0, ADC1, ADC0, ...

static void capture(void) {
    adc_select_input(0);      // round-robin starts at ADC0, so even samples are U1, odd are U2
    adc_fifo_drain();
    adc_run(true);
    for (int i = 0; i < 2 * N; i++) buf[i] = adc_fifo_get_blocking();
    adc_run(false);
    while (!(adc_hw->cs & ADC_CS_READY_BITS)) tight_loop_contents();   // let the last conversion land
    adc_fifo_drain();
}

int main(void) {
    stdio_init_all();
    uart_init(uart1, BAUD);
    gpio_set_function(UART_TX, GPIO_FUNC_UART);
    gpio_set_function(UART_RX, GPIO_FUNC_UART);

    gpio_init(SMPS_MODE); gpio_set_dir(SMPS_MODE, GPIO_OUT); gpio_put(SMPS_MODE, 1);
    gpio_init_mask(0xFu << SEL0); gpio_set_dir_out_masked(0xFu << SEL0);

    adc_init();
    adc_gpio_init(26); adc_gpio_init(27);
    adc_set_round_robin(0b11);
    adc_fifo_setup(true, false, 1, false, false);
    adc_set_clkdiv(48000000.0f / (2 * RATE_PER_CH) - 1);   // 48 MHz ADC clock; two inputs share it

    static float amps[32];
    static char line[32 * 12 + 8];   // room for ",-12345.67" per channel
    const float scale = ADC_VREF / 4096.0f * CT_TURNS;
    for (;;) {
        for (int step = 0; step < 16; step++) {
            gpio_put_masked(0xFu << SEL0, (uint32_t)step << SEL0);
            sleep_us(100);   // mux settle
            capture();
            amps[step]      = ct_rms_counts(buf,     N, 2, NOISE_COUNTS) * scale / RB[step];
            amps[step + 16] = ct_rms_counts(buf + 1, N, 2, NOISE_COUNTS) * scale / RB[step + 16];
        }
        int n = snprintf(line, sizeof line, "I");
        for (int ch = 0; ch < 32; ch++) n += snprintf(line + n, sizeof line - n, ",%.2f", amps[ch]);
        snprintf(line + n, sizeof line - n, "\n");
        uart_puts(uart1, line);
        fputs(line, stdout);
    }
}
