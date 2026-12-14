#include "mt6835.h"

#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "esp_rom_sys.h"
#include "esp_timer.h"

#define PIN_CSN  GPIO_NUM_18
#define PIN_SCK  GPIO_NUM_17
#define PIN_MOSI GPIO_NUM_16
#define PIN_MISO GPIO_NUM_15

// A single-turn sensor cannot resolve a half-turn or more between samples.
// The pump's assumed 3000 rpm maximum gives a 10 ms half-turn time.
#define MAX_GAP_US 10000
#define RPM_WINDOW_US 20000

static spi_device_handle_t sensor;
static mt6835_sample_t reading;
static bool anchored;
static int64_t last_good_us;
static int64_t window_start_us;
static int32_t window_counts;

esp_err_t mt6835_init(void)
{
    gpio_set_level(PIN_CSN, 1);
    gpio_config_t cs = { .pin_bit_mask = 1ULL << PIN_CSN, .mode = GPIO_MODE_OUTPUT };
    esp_err_t err = gpio_config(&cs);
    if (err != ESP_OK) return err;
    const spi_bus_config_t bus = {
        .sclk_io_num = PIN_SCK, .mosi_io_num = PIN_MOSI, .miso_io_num = PIN_MISO,
        .quadwp_io_num = -1, .quadhd_io_num = -1,
        .data4_io_num = -1, .data5_io_num = -1, .data6_io_num = -1, .data7_io_num = -1,
    };
    const spi_device_interface_config_t device = {
        .clock_speed_hz = 500000,
        .mode = 3,
        .spics_io_num = -1,
        .queue_size = 1,
    };
    err = spi_bus_initialize(SPI2_HOST, &bus, SPI_DMA_DISABLED);
    if (err != ESP_OK) {
        return err;
    }
    err = gpio_set_pull_mode(PIN_MISO, GPIO_PULLUP_ONLY);
    if (err == ESP_OK) {
        err = spi_bus_add_device(SPI2_HOST, &device, &sensor);
    }
    if (err != ESP_OK) {
        spi_bus_free(SPI2_HOST);
    } else {
        // Prime CPOL=1 with CS inactive. The first transaction programs the clock pad.
        spi_transaction_t prime = { .length = 8, .flags = SPI_TRANS_USE_TXDATA };
        err = spi_device_polling_transmit(sensor, &prime);
    }
    return err;
}

static uint8_t frame_crc(const uint8_t *bytes)
{
    uint8_t crc = 0;
    for (int i = 0; i < 3; ++i) {
        crc ^= bytes[i];
        for (int bit = 0; bit < 8; ++bit) {
            crc = (uint8_t)((crc << 1) ^ ((crc & 0x80) ? 0x07 : 0));
        }
    }
    return crc;
}

static esp_err_t read_angle(uint32_t *angle)
{
    if (!sensor) {
        return ESP_ERR_INVALID_STATE;
    }
    // MISO is high impedance with CSN high. A short to ground would otherwise
    // appear to be a perfect zero-degree frame (including a valid zero CRC).
    const bool idle_high = gpio_get_level(PIN_MISO);
    const uint8_t tx[6] = {0xa0, 0x03}; // Burst 0x003..0x006, MSB first
    uint8_t rx[6] = {0};
    spi_transaction_t trans = { .length = 48, .tx_buffer = tx, .rx_buffer = rx };
    gpio_set_level(PIN_CSN, 0);
    esp_rom_delay_us(4);
    esp_err_t err = spi_device_polling_transmit(sensor, &trans);
    esp_rom_delay_us(2);
    gpio_set_level(PIN_CSN, 1);
    if (err != ESP_OK) {
        return err;
    }
    const uint8_t *data = rx + 2;
    reading.spi_frame = ((uint32_t)data[0] << 24) | (data[1] << 16) | (data[2] << 8) | data[3];
    if (frame_crc(data) != data[3]) {
        ++reading.crc_errors;
        return ESP_ERR_INVALID_CRC;
    }
    reading.status = data[2] & 7;
    *angle = ((uint32_t)data[0] << 13) | ((uint32_t)data[1] << 5) | (data[2] >> 3);
    if (reading.status || (!idle_high && *angle == 0)) {
        return ESP_ERR_INVALID_RESPONSE;
    }
    return ESP_OK;
}

void mt6835_zero(void)
{
    anchored = false;
    reading.tracking = false;
}

static void update_position(uint32_t angle)
{
    const int32_t half = MT6835_COUNTS_PER_REV / 2;
    int32_t delta = (int32_t)angle - (int32_t)reading.raw;
    if (delta > half) {
        delta -= MT6835_COUNTS_PER_REV;
    } else if (delta < -half) {
        delta += MT6835_COUNTS_PER_REV;
    }
    const bool discontinuity = reading.time_us - last_good_us >= MAX_GAP_US ||
                               delta == half || delta == -half;
    if (!anchored || discontinuity) {
        // On a gap freeze counts until an explicit zero, but let single-turn
        // readings and velocity recover independently.
        reading.tracking = !anchored;
        if (!anchored) {
            reading.counts = 0;
            anchored = true;
        }
        reading.rpm = 0;
        window_counts = 0;
        window_start_us = reading.time_us;
    } else {
        if (reading.tracking) {
            reading.counts += delta;
        }
        window_counts += delta;
        int64_t elapsed = reading.time_us - window_start_us;
        if (elapsed >= RPM_WINDOW_US) {
            reading.rpm = window_counts * (60000000.0f / MT6835_COUNTS_PER_REV) / (float)elapsed;
            window_counts = 0;
            window_start_us = reading.time_us;
        }
    }
    reading.raw = angle;
    last_good_us = reading.time_us;
}

esp_err_t mt6835_sample(mt6835_sample_t *out)
{
    if (!out) {
        return ESP_ERR_INVALID_ARG;
    }
    reading.time_us = esp_timer_get_time();
    reading.status = 0;
    uint32_t angle;
    esp_err_t err = read_angle(&angle);
    reading.valid = err == ESP_OK;
    if (reading.valid) {
        update_position(angle);
    } else {
        ++reading.errors;
        if (reading.time_us - last_good_us >= MAX_GAP_US) {
            reading.tracking = false;
            reading.rpm = 0;
        }
    }
    *out = reading;
    return err;
}
