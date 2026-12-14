// Execute the production state machine with a deterministic clock and GPIO.
// test_motion.py supplies empty SDK headers. A non-zero result is a source line.
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>

#if !__STDC_HOSTED__
void *memcpy(void *dest, const void *src, size_t n) {
    for (size_t i = 0; i < n; ++i) ((char *)dest)[i] = ((const char *)src)[i];
    return dest;
}
void *memset(void *dest, int val, size_t n) {
    for (size_t i = 0; i < n; ++i) ((char *)dest)[i] = (char)val;
    return dest;
}
#endif

typedef int portMUX_TYPE;
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL(p) (++*(p))
#define portEXIT_CRITICAL(p) (--*(p))
#define portENTER_CRITICAL_ISR portENTER_CRITICAL
#define portEXIT_CRITICAL_ISR portEXIT_CRITICAL
#define ESP_ERROR_CHECK(call) do { if ((call) != 0) bad_io = true; } while (0)
enum {
    ESP_OK = 0, GPIO_MODE_OUTPUT, GPIO_MODE_INPUT, GPIO_PULLDOWN_ENABLE,
    GPIO_INTR_POSEDGE, GPTIMER_CLK_SRC_DEFAULT, GPTIMER_COUNT_UP
};
typedef struct { uint64_t pin_bit_mask; int mode, pull_down_en, intr_type; } gpio_config_t;
typedef struct { int clk_src, direction, resolution_hz, intr_priority; } gptimer_config_t;
typedef struct { uint64_t count_value, alarm_value; } gptimer_alarm_event_data_t;
typedef struct { uint64_t alarm_count; } gptimer_alarm_config_t;
typedef int gptimer_handle_t;
typedef struct {
    bool (*on_alarm)(gptimer_handle_t, const gptimer_alarm_event_data_t *, void *);
} gptimer_event_callbacks_t;

static gptimer_event_callbacks_t callbacks;
static void (*edges[16])(void *);
static int pin[16];
static bool bad_io, fail_alarm;
static uint64_t ticks, alarm_at, rise_time;
static uint32_t rises;

static int gpio_set_level(int p, int value) {
    if (p == 3 && value) {
        if (pin[3] || pin[9]) bad_io = true;
        rise_time = ticks;
        rises++;
    } else if (p == 3 && pin[3] && ticks - rise_time != 8) {
        bad_io = true; // 2 us high at 4 MHz
    }
    pin[p] = value;
    return 0;
}
static int gpio_get_level(int p) { return pin[p]; }
static int gpio_config(const gpio_config_t *cfg) {
    if (cfg->mode == GPIO_MODE_OUTPUT)
        return !pin[9] || pin[3] || cfg->pin_bit_mask != ((1u << 9) | (1u << 3) | (1u << 8));
    return cfg->mode != GPIO_MODE_INPUT || cfg->intr_type != GPIO_INTR_POSEDGE ||
           cfg->pin_bit_mask != ((1u << 13) | (1u << 10));
}
static int gpio_install_isr_service(int flags) { return 0; }
static int gpio_isr_handler_add(int p, void (*handler)(void *), void *arg) {
    edges[p] = handler;
    return 0;
}
static int gptimer_new_timer(const gptimer_config_t *cfg, gptimer_handle_t *out) {
    *out = 1;
    return cfg->resolution_hz != 4000000;
}
static int gptimer_register_event_callbacks(int handle, const gptimer_event_callbacks_t *cb, void *arg) {
    callbacks = *cb;
    return 0;
}
static int gptimer_start(int handle) { return 0; }
static int gptimer_enable(int handle) { return 0; }
static int gptimer_get_raw_count(int handle, uint64_t *value) { *value = ticks; return 0; }
static int gptimer_set_alarm_action(int handle, const gptimer_alarm_config_t *alarm) {
    if (alarm && fail_alarm) return -1;
    alarm_at = alarm ? alarm->alarm_count : 0;
    return 0;
}
static void esp_rom_delay_us(unsigned us) { ticks += us * 4; }

#include "motion.c"

static void deliver(uint64_t alarm, uint64_t count) {
    gptimer_alarm_event_data_t event = {.alarm_value=alarm, .count_value=count};
    callbacks.on_alarm(1, &event, NULL);
}
static void fire(unsigned late) {
    if (!alarm_at || alarm_at <= ticks) bad_io = true;
    uint64_t due = alarm_at;
    ticks = due + late;
    alarm_at = 0; // A one-shot alarm disarms before its callback.
    deliver(due, ticks);
}

#define CHECK(expr) do { if (!(expr) || bad_io || mux != 0) return __LINE__; } while (0)

int entry(void) {
    ticks = UINT32_MAX - 10; // Cross the 32-bit boundary during warm-up.
    motion_init();
    CHECK(pin[9] && !pin[3] && motion_view().state == IDLE);
    CHECK(edges[10] && edges[13] && callbacks.on_alarm);
    CHECK(!motion_start(99, 0, 1, false, false, false));
    CHECK(!motion_start(30000001, 0, 1, false, false, false));
    CHECK(!motion_start(1000, 30000001, 1, false, false, false));
    fail_alarm = true;
    CHECK(!motion_start(1000, 0, 1, false, false, false));
    fail_alarm = false;
    CHECK(pin[9] && !alarm_at && motion_view().state == IDLE);

    // One pulse at minimum frequency, with hold, followed by a reversal.
    CHECK(motion_start(100, 0, 1, true, true, true));
    CHECK(!pin[9] && pin[8] && alarm_at == ticks + 800000 && motion_view().state == WARMUP);
    CHECK(!motion_start(1000, 0, 0, false, false, false));
    fire(0);
    CHECK(!rises && alarm_at == ticks + 40000000 && motion_view().rate_mhz == 100);
    fire(0);
    CHECK(rises == 1 && !pin[3] && !pin[9] && !alarm_at);
    CHECK(motion_view().state == HOLDING && !motion_view().rate_mhz && motion_view().emitted == 1);
    CHECK(motion_start(30000000, 0, 120, false, false, true));
    CHECK(!pin[8] && motion_view().emitted == 0 && motion_view().goal == 120);
    fire(0);
    uint64_t start = ticks;
    for (int i = 1; i <= 120; ++i) {
        CHECK(motion_view().state == RUNNING && motion_view().rate_mhz == 30000000);
        fire(0);
        CHECK(rises == (uint32_t)i + 1 && motion_view().emitted == (uint32_t)i);
    }
    CHECK(rise_time - start == 16000); // 133 1/3 ticks per STEP, no cumulative rounding
    CHECK(pin[9] && !pin[3] && !alarm_at && motion_view().state == IDLE);

    // Symmetric acceleration and braking, including a speed-limited plateau.
    static const unsigned hz[] = {100, 141, 173, 200, 220, 220, 220, 200, 173, 141, 100};
    CHECK(motion_start(220000, 5000, 11, false, false, false));
    fire(0);
    for (int i = 0; i < 11; ++i) {
        CHECK(motion_view().rate_mhz == hz[i] * 1000);
        fire(0);
    }
    CHECK(motion_view().emitted == 11 && motion_view().state == IDLE && !alarm_at);
    CHECK(motion_start(30000000, 30000000, UINT32_MAX, true, false, false));
    fire(0);
    CHECK(motion_view().rate_mhz == 7745000 && motion_view().goal == UINT32_MAX);
    view.emitted = UINT32_MAX - 1; // Jump to the last pulse of a very long move.
    fire(0);
    CHECK(motion_view().emitted == UINT32_MAX && pin[9] && !alarm_at);

    // Continuous mode, DIAG ignored by request, INDEX and a very late alarm.
    CHECK(motion_start(1500000, 0, 0, false, false, false));
    fire(0);
    edges[10](NULL);
    edges[10](NULL);
    edges[13](NULL);
    CHECK(motion_view().index_edges == 2 && !motion_view().diag_latched);
    CHECK(!motion_start(1000, 0, 1, true, true, true));
    fire(100000);
    CHECK(motion_view().emitted == 1 && alarm_at >= ticks + 64);
    view.emitted = UINT32_MAX;
    fire(0);
    CHECK(motion_view().emitted == (1ULL << 32) && motion_view().state == RUNNING);
    uint64_t old_alarm = alarm_at;
    uint32_t before = rises;
    motion_stop();
    deliver(old_alarm, old_alarm);
    CHECK(motion_view().state == IDLE && pin[9] && !alarm_at && rises == before);

    // Restart before a stale callback arrives. The SDK can supply a new
    // alarm_value with an older captured count, or the entire old event.
    CHECK(motion_start(1000000, 0, 0, false, false, true));
    uint64_t warmup = alarm_at;
    deliver(old_alarm, warmup);
    deliver(warmup, warmup - 1);
    CHECK(motion_view().state == WARMUP && alarm_at == warmup && rises == before);
    fire(0);
    deliver(warmup, ticks);
    CHECK(motion_view().state == RUNNING && rises == before && alarm_at == ticks + 4000);
    fire(0);
    CHECK(motion_view().emitted == 1 && rises == before + 1);

    // DIAG stops and latches. A pending alarm must not resurrect the move.
    pin[13] = 1;
    old_alarm = alarm_at;
    edges[13](NULL);
    CHECK(motion_view().diag && motion_view().diag_latched && pin[9]);
    deliver(old_alarm, old_alarm);
    CHECK(motion_view().state == IDLE && rises == before + 1);
    CHECK(!motion_start(1000, 0, 1, false, false, true));
    motion_stop();
    CHECK(!motion_view().diag_latched && !alarm_at);
    pin[13] = 0;
    CHECK(motion_start(1000, 0, 1, false, false, true));
    old_alarm = alarm_at;
    motion_stop();
    deliver(old_alarm, old_alarm);
    CHECK(pin[9] && !alarm_at && rises == before + 1 && motion_view().state == IDLE);

    // Failing to schedule a follow-up alarm must de-energize the motor.
    CHECK(motion_start(1000000, 0, 0, false, false, true));
    fire(0);
    fail_alarm = true;
    fire(0);
    CHECK(rises == before + 2 && !alarm_at && pin[9] && motion_view().timer_fault);
    CHECK(!motion_view().rate_mhz && motion_view().state == IDLE);
    motion_stop();
    CHECK(!motion_view().timer_fault);
    return 0;
}

#if __STDC_HOSTED__
#include <stdio.h>
int main(void) {
    int line = entry();
    if (line) fprintf(stderr, "motion_cases.c failed at line %d\n", line);
    return line != 0;
}
#endif
