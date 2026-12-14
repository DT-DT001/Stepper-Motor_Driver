#include "motion.h"

#include "driver/gpio.h"
#include "driver/gptimer.h"
#include "esp_rom_sys.h"
#include "freertos/FreeRTOS.h"

enum { STEP = 3, DIR = 8, ENN = 9, INDEX = 10, DIAG = 13, CLOCK_HZ = 4000000 };
static portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
static gptimer_handle_t timer;
static motion_view_t view;
static bool hold_after, watch_diag;
static uint32_t accel2, target_mhz, base_ticks, remainder, fraction;
static uint64_t armed_deadline;

static void disable_locked(void)
{
    gpio_set_level(ENN, 1);
    view.state = IDLE;
    view.rate_mhz = 0;
}

static void on_index(void *unused)
{
    portENTER_CRITICAL_ISR(&mux);
    view.index_edges++;
    portEXIT_CRITICAL_ISR(&mux);
}

static void on_diag(void *unused)
{
    portENTER_CRITICAL_ISR(&mux);
    if (watch_diag && view.state != IDLE) {
        disable_locked();
        view.diag_latched = true;
    }
    portEXIT_CRITICAL_ISR(&mux);
}

// Integer arithmetic only in the ISR. v^2 = 2*a*s, mirrored at the end of a finite move.
static uint32_t isqrt32(uint32_t x)
{
    uint32_t y = 0;
    for (uint32_t bit = 1U << 30; bit; bit >>= 2) {
        if (x >= y + bit) {
            x -= y + bit;
            y = (y >> 1) + bit;
        } else {
            y >>= 1;
        }
    }
    return y;
}

static uint32_t next_interval(void)
{
    uint64_t distance = view.emitted + 1;
    if (view.goal && distance > view.goal - view.emitted) {
        distance = view.goal - view.emitted;
    }
    if (accel2 && distance <= 900000000U / accel2) {
        uint32_t hz = isqrt32((uint32_t)distance * accel2);
        if (hz * 1000 < target_mhz) {
            view.rate_mhz = hz * 1000;
            return (CLOCK_HZ + hz / 2) / hz;
        }
    }
    view.rate_mhz = target_mhz;
    fraction += remainder;
    if (fraction >= target_mhz) {
        fraction -= target_mhz;
        return base_ticks + 1;
    }
    return base_ticks;
}

static bool on_alarm(gptimer_handle_t handle, const gptimer_alarm_event_data_t *event, void *arg)
{
    portENTER_CRITICAL_ISR(&mux);
    if (event->alarm_value != armed_deadline || event->count_value < armed_deadline) {
        portEXIT_CRITICAL_ISR(&mux);
        return false;
    }
    if (view.state == WARMUP) {
        view.state = RUNNING;
    } else if (view.state == RUNNING) {
        gpio_set_level(STEP, 1);
        esp_rom_delay_us(2);
        gpio_set_level(STEP, 0);
        if (++view.emitted == view.goal) {
            if (hold_after) {
                view.state = HOLDING;
                view.rate_mhz = 0;
            } else {
                disable_locked();
            }
        }
    }
    if (view.state == RUNNING) {
        uint64_t deadline = event->alarm_value + next_interval();
        uint64_t now;
        gptimer_get_raw_count(handle, &now);
        // Do not produce a burst of catch-up steps after a late interrupt.
        if (deadline < now + 64) deadline = now + 64;
        armed_deadline = deadline;
        gptimer_alarm_config_t alarm = { .alarm_count = deadline };
        if (gptimer_set_alarm_action(handle, &alarm) != ESP_OK) {
            disable_locked();
            view.timer_fault = true;
        }
    }
    portEXIT_CRITICAL_ISR(&mux);
    return false;
}

void motion_init(void)
{
    // Preload the output latch before enabling the pin driver.
    ESP_ERROR_CHECK(gpio_set_level(ENN, 1));
    ESP_ERROR_CHECK(gpio_set_level(STEP, 0));
    gpio_config_t outputs = {
        .pin_bit_mask = (1ULL << ENN) | (1ULL << STEP) | (1ULL << DIR),
        .mode = GPIO_MODE_OUTPUT
    };
    ESP_ERROR_CHECK(gpio_config(&outputs));
    gpio_config_t pins = {
        .pin_bit_mask = (1ULL << DIAG) | (1ULL << INDEX),
        .mode = GPIO_MODE_INPUT, .pull_down_en = GPIO_PULLDOWN_ENABLE,
        .intr_type = GPIO_INTR_POSEDGE
    };
    ESP_ERROR_CHECK(gpio_config(&pins));
    ESP_ERROR_CHECK(gpio_install_isr_service(0));
    ESP_ERROR_CHECK(gpio_isr_handler_add(INDEX, on_index, NULL));
    ESP_ERROR_CHECK(gpio_isr_handler_add(DIAG, on_diag, NULL));

    gptimer_config_t cfg = {
        .clk_src = GPTIMER_CLK_SRC_DEFAULT, .direction = GPTIMER_COUNT_UP,
        .resolution_hz = CLOCK_HZ, .intr_priority = 2
    };
    gptimer_event_callbacks_t callbacks = { .on_alarm = on_alarm };
    ESP_ERROR_CHECK(gptimer_new_timer(&cfg, &timer));
    ESP_ERROR_CHECK(gptimer_register_event_callbacks(timer, &callbacks, NULL));
    ESP_ERROR_CHECK(gptimer_enable(timer));
    ESP_ERROR_CHECK(gptimer_start(timer));
}

bool motion_start(uint32_t rate_mhz, uint32_t accel_hz_s, uint32_t pulses,
                  bool dir_high, bool hold, bool stop_on_diag)
{
    if (rate_mhz < 100 || rate_mhz > 30000000 || accel_hz_s > 30000000) return false;
    bool started = false;
    portENTER_CRITICAL(&mux);
    if ((view.state == IDLE || view.state == HOLDING) && !(stop_on_diag && gpio_get_level(DIAG))) {
        target_mhz = rate_mhz;
        base_ticks = (CLOCK_HZ * 1000U) / target_mhz;
        remainder = (CLOCK_HZ * 1000U) % target_mhz;
        fraction = 0;
        accel2 = 2 * accel_hz_s;
        hold_after = hold;
        watch_diag = stop_on_diag;
        view = (motion_view_t){ .state = WARMUP, .goal = pulses };
        gpio_set_level(DIR, dir_high);
        gpio_set_level(ENN, 0);
        uint64_t now;
        gptimer_get_raw_count(timer, &now);
        gptimer_alarm_config_t alarm = { .alarm_count = now + CLOCK_HZ / 5 };
        armed_deadline = alarm.alarm_count;
        started = gptimer_set_alarm_action(timer, &alarm) == ESP_OK;
        if (!started) disable_locked();
    }
    portEXIT_CRITICAL(&mux);
    return started;
}

void motion_stop(void)
{
    portENTER_CRITICAL(&mux);
    disable_locked();
    view.diag_latched = false;
    view.timer_fault = false;
    gptimer_set_alarm_action(timer, NULL);
    portEXIT_CRITICAL(&mux);
}

motion_view_t motion_view(void)
{
    portENTER_CRITICAL(&mux);
    motion_view_t copy = view;
    portEXIT_CRITICAL(&mux);
    copy.diag = gpio_get_level(DIAG);
    return copy;
}
