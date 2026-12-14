#pragma once

#include <stdbool.h>
#include <stdint.h>

typedef enum { IDLE, WARMUP, RUNNING, HOLDING } motion_state_t;

typedef struct {
    motion_state_t state;
    uint64_t emitted;
    uint32_t goal;        // 0 = continuous
    uint32_t rate_mhz;    // instantaneous commanded STEP frequency in millihertz
    uint32_t index_edges;
    bool diag, diag_latched, timer_fault;
} motion_view_t;

void motion_init(void);
bool motion_start(uint32_t rate_mhz, uint32_t accel_hz_s, uint32_t pulses,
                  bool dir_high, bool hold, bool stop_on_diag);
void motion_stop(void);
motion_view_t motion_view(void);
