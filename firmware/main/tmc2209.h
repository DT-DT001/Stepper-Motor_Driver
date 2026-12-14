#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "esp_err.h"

// All fields are decimal integers. Chopper and PWM settings use register codes.
typedef struct {
    int address, swap_uart;
    int rsense_mohm, run_ma, hold_pct, hold_delay, powerdown;
    int microsteps, interpolate, spreadcycle;
    int pwm_thrs, cool_thrs, sg_thrs, multistep_filt, index_otpw;
    int toff, tbl, hstrt, hend;
    int pwm_ofs, pwm_grad, pwm_freq, pwm_autograd, pwm_reg, pwm_lim, freewheel;
    int semin, semax, seup, sedn, seimin;
} tmc_config_t;

typedef struct {
    uint32_t drv_status, gstat, tstep;
    uint16_t sg_result, mscnt;
    uint16_t actual_ma; // Quantized IRUN setpoint, not a current measurement.
    uint8_t ifcnt;
    bool fault;
} tmc_status_t;

esp_err_t tmc_validate(const tmc_config_t *cfg);

// One UART1 owner. Keep ENN high during configuration and on any error.
esp_err_t tmc_apply(const tmc_config_t *cfg);

// A valid reply can report a fault. Check BOTH the return value and status.fault.
esp_err_t tmc_poll(tmc_status_t *status);
void tmc_diagnostics(char *buf, unsigned capacity);
