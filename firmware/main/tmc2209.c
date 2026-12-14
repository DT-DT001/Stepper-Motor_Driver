#include "tmc2209.h"

#include <string.h>
#include <stdio.h>
#include "driver/uart.h"
#include "esp_rom_sys.h"

// TMC2209 rev. 1.09, sections 4, 5, 8 and 9. Only this module owns UART1.
#define PORT UART_NUM_1
enum {
    TX_PIN = 11, RX_PIN = 12,
    GCONF = 0x00, GSTAT = 0x01, IFCNT = 0x02, OTP_READ = 0x05, IOIN = 0x06,
    IHOLD_IRUN = 0x10, TPOWERDOWN = 0x11, TSTEP = 0x12, TPWMTHRS = 0x13,
    TCOOLTHRS = 0x14, VACTUAL = 0x22, SGTHRS = 0x40, SG_RESULT = 0x41,
    COOLCONF = 0x42, MSCNT = 0x6a, CHOPCONF = 0x6c, DRV_STATUS = 0x6f,
    PWMCONF = 0x70,
};

static bool configured;
static int pin_swap = -1;
static uint8_t node, expected_ifcnt;
static uint16_t run_setpoint;
static uint8_t last_bus[12], last_reg;
static int last_size;

void tmc_diagnostics(char *buf, unsigned capacity)
{
    int n = snprintf(buf, capacity, "%02X,%d,", last_reg, last_size);
    for (int i = 0; i < last_size && n >= 0 && n + 2 < (int)capacity; i++)
        n += snprintf(buf + n, capacity - n, "%02X", last_bus[i]);
}

#define TRY(operation) do { \
    esp_err_t err_ = (operation); \
    if (err_ != ESP_OK) return err_; \
} while (0)

typedef struct {
    uint32_t irun, ihold, vsense;
    uint16_t ma;
} current_t;

// Choose the largest representable RMS setpoint <= the request, accounting
// for the internal 20 mOhm resistance. Never silently clamp an oversized load.
static esp_err_t select_current(const tmc_config_t *c, current_t *current)
{
    const double scale = 32.0 * 1.414213562373095 * (c->rsense_mohm + 20) / 1000.0;
    const double request = c->run_ma * scale;
    if (request > 32 * 325 || request < 180) return ESP_ERR_INVALID_ARG;
    unsigned n180 = (unsigned)(request / 180);
    unsigned n325 = (unsigned)(request / 325);
    unsigned minimum = c->semin ? (c->seimin ? 21u : 11u) : (c->spreadcycle ? 1u : 9u);
    if (n325 < minimum) n325 = 0;
    if (n180 > 32) n180 = 32;
    bool sensitive = n180 * 180 >= n325 * 325;
    unsigned n = sensitive ? n180 : n325;
    unsigned hold = n * c->hold_pct / 100;
    current->irun = n - 1;
    current->ihold = hold ? hold - 1 : 0;
    current->vsense = sensitive;
    current->ma = (uint16_t)(n * (sensitive ? 180 : 325) / scale + 0.5);
    if (!c->spreadcycle && current->irun < 8) return ESP_ERR_INVALID_ARG;
    if (c->semin && current->irun < (c->seimin ? 20u : 10u)) return ESP_ERR_INVALID_ARG;
    return ESP_OK;
}

static esp_err_t check_config(const tmc_config_t *c, current_t *current)
{
    if (!c) return ESP_ERR_INVALID_ARG;
#define CHECK(field, low, high) \
    if (c->field < (low) || c->field > (high)) return ESP_ERR_INVALID_ARG
    CHECK(address, 0, 3);
    CHECK(swap_uart, 0, 1);
    CHECK(rsense_mohm, 50, 500);
    CHECK(run_ma, 50, 2000);
    CHECK(hold_pct, 0, 100);
    CHECK(hold_delay, 0, 15);
    CHECK(powerdown, 2, 255);
    CHECK(microsteps, 1, 256);
    CHECK(interpolate, 0, 1);
    CHECK(spreadcycle, 0, 1);
    CHECK(pwm_thrs, 0, 0xfffff);
    CHECK(cool_thrs, 0, 0xfffff);
    CHECK(sg_thrs, 0, 255);
    CHECK(multistep_filt, 0, 1);
    CHECK(index_otpw, 0, 1);
    CHECK(toff, 1, 15);
    CHECK(tbl, 0, 3);
    CHECK(hstrt, 0, 7);
    CHECK(hend, 0, 15);
    CHECK(pwm_ofs, 1, 255);
    CHECK(pwm_grad, 0, 255);
    CHECK(pwm_freq, 0, 3);
    CHECK(pwm_autograd, 0, 1);
    CHECK(pwm_reg, 1, 15);
    CHECK(pwm_lim, 0, 15);
    CHECK(freewheel, 0, 3);
    CHECK(semin, 0, 15);
    CHECK(semax, 0, 15);
    CHECK(seup, 0, 3);
    CHECK(sedn, 0, 3);
    CHECK(seimin, 0, 1);
#undef CHECK
    if (c->microsteps & (c->microsteps - 1)) return ESP_ERR_INVALID_ARG;
    if (c->toff == 1 && c->tbl < 2) return ESP_ERR_INVALID_ARG;
    // HEND is encoded as offset + 3 and HSTRT as increment - 1.
    if (c->hend + c->hstrt > 18) return ESP_ERR_INVALID_ARG;
    if (c->freewheel && (c->hold_pct || c->spreadcycle)) return ESP_ERR_INVALID_ARG;
    if (c->semin && (c->spreadcycle || c->cool_thrs <= c->pwm_thrs)) return ESP_ERR_INVALID_ARG;
    return select_current(c, current);
}

esp_err_t tmc_validate(const tmc_config_t *c)
{
    current_t current;
    return check_config(c, &current);
}

static esp_err_t setup_uart(int swap)
{
    if (!uart_is_driver_installed(PORT)) {
        TRY(uart_driver_install(PORT, 256, 0, 0, NULL, 0));
        pin_swap = -1;
    }
    if (pin_swap == swap) return ESP_OK;
    pin_swap = -1;
    const uart_config_t cfg = {
        .baud_rate = 57600,
        .data_bits = UART_DATA_8_BITS,
        .parity = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1,
        .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
        .source_clk = UART_SCLK_DEFAULT,
    };
    TRY(uart_param_config(PORT, &cfg));
    TRY(uart_set_pin(PORT, swap ? RX_PIN : TX_PIN, swap ? TX_PIN : RX_PIN,
                     UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE));
    TRY(uart_set_rx_timeout(PORT, 2));
    TRY(uart_set_rx_full_threshold(PORT, 12));
    esp_rom_delay_us(1000); // Idle interval for UART resynchronization.
    pin_swap = swap;
    return ESP_OK;
}

// CRC-8/ATM: shift CRC left, consume each UART byte least significant bit first.
static uint8_t crc8(const uint8_t *data, unsigned size)
{
    uint8_t crc = 0;
    for (unsigned i = 0; i < size; ++i) {
        for (unsigned bit = 0; bit < 8; ++bit) {
            bool feedback = ((crc >> 7) ^ (data[i] >> bit)) & 1;
            crc = (crc << 1) ^ (feedback ? 0x07 : 0);
        }
    }
    return crc;
}

static esp_err_t send_frame(uint8_t *frame, int len)
{
    frame[len - 1] = crc8(frame, len - 1);
    TRY(uart_flush_input(PORT));
    if (uart_write_bytes(PORT, frame, len) != len) return ESP_FAIL;
    return uart_wait_tx_done(PORT, 2 + pdMS_TO_TICKS(4));
}

static esp_err_t write_reg(uint8_t reg, uint32_t value)
{
    uint8_t frame[8] = {0x05, node, reg | 0x80, value >> 24, value >> 16,
                        value >> 8, value, 0};
    return send_frame(frame, sizeof frame);
}

static esp_err_t read_reg(uint8_t reg, uint32_t *value)
{
    uint8_t query[4] = {0x05, node, reg, 0};
    uint8_t bus[12]; // RX sees both the local echo and the node's response.
    TRY(send_frame(query, sizeof query));
    int count = uart_read_bytes(PORT, bus, sizeof bus, 2 + pdMS_TO_TICKS(4));
    last_size = count;
    last_reg = reg;
    if (count > 0) memcpy(last_bus, bus, count);
    if (count != sizeof bus) return ESP_ERR_TIMEOUT;
    esp_rom_delay_us(90); // Node releases PDN_UART four bit periods after reply.
    const uint8_t *rx = bus + sizeof query;
    if (memcmp(bus, query, sizeof query) || rx[0] != 0x05 || rx[1] != 0xff || rx[2] != reg)
        return ESP_ERR_INVALID_RESPONSE;
    if (crc8(rx, 7) != rx[7]) return ESP_ERR_INVALID_CRC;
    *value = ((uint32_t)rx[3] << 24) | (rx[4] << 16) | (rx[5] << 8) | rx[6];
    return ESP_OK;
}

esp_err_t tmc_apply(const tmc_config_t *c)
{
    configured = false;
    current_t current;
    TRY(check_config(c, &current));
    TRY(setup_uart(c->swap_uart));
    node = c->address;
    uint32_t pins, otp, before, value;
    TRY(read_reg(IOIN, &pins));
    if (pins >> 24 != 0x21) return ESP_ERR_INVALID_VERSION;
    if (!(pins & 1)) return ESP_ERR_INVALID_STATE; // ENN must be physically high.
    TRY(read_reg(OTP_READ, &otp));
    if (otp & (1u << 6)) return ESP_ERR_NOT_SUPPORTED; // Internal Rsense module.
    TRY(read_reg(IFCNT, &before));

    unsigned mres = 0;
    for (int steps = 256; steps > c->microsteps; steps >>= 1) ++mres;
    // SPREAD input inverts the enable flag. Disable analog VREF scaling,
    // select external Rsense, PDN via UART, and microstep resolution via MRES.
    unsigned spread = c->spreadcycle ^ ((pins >> 8) & 1);
    uint32_t gconf = 0xc0u | (spread << 2) | (c->index_otpw << 4) | (c->multistep_filt << 8);
    uint32_t chop = c->toff | (c->hstrt << 4) | (c->hend << 7) | (c->tbl << 15) |
                    (current.vsense << 17) | (mres << 24) | (c->interpolate << 28);
    uint32_t pwm = c->pwm_ofs | (c->pwm_grad << 8) | (c->pwm_freq << 16) |
                   (1u << 18) | (c->pwm_autograd << 19) | (c->freewheel << 20) |
                   (c->pwm_reg << 24) | ((uint32_t)c->pwm_lim << 28);
    uint32_t cool = c->semin | (c->seup << 5) | (c->semax << 8) |
                    (c->sedn << 13) | (c->seimin << 15);
    uint32_t ihold_irun = current.ihold | (current.irun << 8) | (c->hold_delay << 16);

    const struct { uint8_t reg; uint32_t data; } writes[] = {
        {GSTAT, 3}, {VACTUAL, 0}, {GCONF, gconf}, {IHOLD_IRUN, ihold_irun},
        {TPOWERDOWN, c->powerdown}, {TPWMTHRS, c->pwm_thrs},
        {TCOOLTHRS, c->cool_thrs}, {SGTHRS, c->sg_thrs}, {COOLCONF, cool},
        {PWMCONF, pwm}, {CHOPCONF, chop},
    };
    const unsigned count = sizeof writes / sizeof writes[0];
    for (unsigned i = 0; i < count; ++i) {
        TRY(write_reg(writes[i].reg, writes[i].data));
    }
    // IFCNT includes the write-only registers and wraps modulo 256.
    TRY(read_reg(IFCNT, &value));
    expected_ifcnt = (uint8_t)(before + count);
    if ((uint8_t)value != expected_ifcnt) return ESP_ERR_INVALID_RESPONSE;
    TRY(read_reg(GCONF, &value));
    if ((value & 0x3ffu) != gconf) return ESP_ERR_INVALID_RESPONSE;
    TRY(read_reg(CHOPCONF, &value));
    if ((value & 0xff0387ffu) != chop) return ESP_ERR_INVALID_RESPONSE;
    TRY(read_reg(PWMCONF, &value));
    if ((value & 0xff3fffffu) != pwm) return ESP_ERR_INVALID_RESPONSE;
    TRY(read_reg(DRV_STATUS, &value));
    if (value & 0x3fu) return ESP_ERR_INVALID_STATE;
    TRY(read_reg(GSTAT, &value));
    if (value & 7u) return ESP_ERR_INVALID_STATE;
    run_setpoint = current.ma;
    configured = true;
    return ESP_OK;
}

esp_err_t tmc_poll(tmc_status_t *s)
{
    if (!s) return ESP_ERR_INVALID_ARG;
    *s = (tmc_status_t){ .fault = true };
    if (!configured) return ESP_ERR_INVALID_STATE;
    s->actual_ma = run_setpoint;
    uint32_t value;
    TRY(read_reg(GSTAT, &s->gstat));
    TRY(read_reg(DRV_STATUS, &s->drv_status));
    // Reset, shutdown, undervoltage, thermal warning and shorts stop motion.
    // Open-load bits are informational because standstill may trigger them.
    if ((s->gstat & 7u) || (s->drv_status & 0x3fu)) return ESP_OK;
    TRY(read_reg(IFCNT, &value));
    s->ifcnt = (uint8_t)value;
    if (s->ifcnt != expected_ifcnt) return ESP_OK;
    TRY(read_reg(SG_RESULT, &value));
    s->sg_result = value & 0x3ffu;
    TRY(read_reg(MSCNT, &value));
    s->mscnt = value & 0x3ffu;
    TRY(read_reg(TSTEP, &value));
    s->tstep = value & 0xfffffu;
    s->fault = false;
    return ESP_OK;
}
