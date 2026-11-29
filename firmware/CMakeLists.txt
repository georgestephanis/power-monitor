cmake_minimum_required(VERSION 3.13)
# Needs the Pico SDK: export PICO_SDK_PATH=/path/to/pico-sdk  (PICO_BOARD=pico_w for a Pico W)
include($ENV{PICO_SDK_PATH}/external/pico_sdk_import.cmake)
project(ct_monitor C CXX ASM)
pico_sdk_init()

add_executable(ct_monitor main.c)
target_link_libraries(ct_monitor pico_stdlib hardware_adc hardware_uart)
pico_enable_stdio_usb(ct_monitor 1)
pico_enable_stdio_uart(ct_monitor 0)   # UART0 pins are unused; the ESP32 link is UART1, driven directly
pico_add_extra_outputs(ct_monitor)     # ct_monitor.uf2
