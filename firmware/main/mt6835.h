#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "esp_err.h"

#define MT6835_COUNTS_PER_REV 2097152

typedef struct {
    int64_t time_us;       // Sampling attempt, from esp_timer_get_time()
    int64_t counts;        // Signed displacement from software zero, in encoder counts
    uint32_t raw;          // Last good single-turn angle, 0..2097151
    uint32_t spi_frame;    // Last four received bytes, including CRC, for diagnosis
    uint32_t crc_errors;   // CRC failures, included in errors
    uint32_t errors;       // All rejected samples since boot
    uint8_t status;        // Bit 0 overspeed, bit 1 weak field, bit 2 undervoltage
    float rpm;             // Signed, positive for increasing raw angle
    bool valid;            // Current sample passed SPI, CRC and status checks
    bool tracking;         // Multiturn position has a continuous reference
} mt6835_sample_t;

// Single owner task. Initialize SPI2 once, then sample at ~1 kHz.
esp_err_t mt6835_init(void);
// Fills out even on a failed read. Use valid && tracking for relative position.
esp_err_t mt6835_sample(mt6835_sample_t *out);
// Use the next good frame as the origin. Does not modify the sensor.
void mt6835_zero(void);
