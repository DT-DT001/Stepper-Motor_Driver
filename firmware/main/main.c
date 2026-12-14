#include <inttypes.h>
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_timer.h"
#include "motion.h"
#include "mt6835.h"
#include "tmc2209.h"
#include "wire.h"

enum { HEALTHY, UART_ERROR, DRIVER_FAULT, ENCODER_ERROR, DIAG_STOP, TIMEOUT, TIMER_ERROR };
enum { LEASE_US = 1200000 };
static link_t owner = PORTS;
static int64_t last_beat, next_frame, next_poll;
static int32_t last_seq;
static int fault;
static bool ready;
static int report_hz = 50, full_steps, subdivision;
static bool diag_stop, need_sensor, reverse_dir;
static tmc_status_t driver;
static mt6835_sample_t latest;
static portMUX_TYPE sample_lock = portMUX_INITIALIZER_UNLOCKED;
static TaskHandle_t sensor_task;

static void encoder_task(void *unused)
{
    ESP_ERROR_CHECK(mt6835_init());
    TickType_t tick = xTaskGetTickCount();
    for (;;) {
        if (ulTaskNotifyTake(pdTRUE, 0)) mt6835_zero();
        mt6835_sample_t s;
        mt6835_sample(&s);
        portENTER_CRITICAL(&sample_lock);
        latest = s;
        portEXIT_CRITICAL(&sample_lock);
        if (xTaskDelayUntil(&tick, 1) == pdFALSE) tick = xTaskGetTickCount();
    }
}

static mt6835_sample_t sample_now(void)
{
    portENTER_CRITICAL(&sample_lock);
    mt6835_sample_t s = latest;
    portEXIT_CRITICAL(&sample_lock);
    if (esp_timer_get_time() - s.time_us >= 10000) s.valid = s.tracking = false;
    return s;
}

static void trip(int reason)
{
    motion_stop();
    fault = reason;
    ready = false;
}

static bool poll_driver(void)
{
    next_poll = esp_timer_get_time() + 150000;
    if (tmc_poll(&driver) != ESP_OK) {
        trip(UART_ERROR);
        return false;
    }
    if (driver.fault) {
        trip(DRIVER_FAULT);
        return false;
    }
    return true;
}

static bool bit(int32_t x) { return x == 0 || x == 1; }

static const char *configure(const command_t *cmd)
{
    if (motion_view().state != IDLE) return "BUSY";
    ready = false;
    const int32_t *a = cmd->args;
    if (cmd->n != 36 || a[31] < 1 || a[31] > 1000 || !bit(a[32]) ||
        !bit(a[33]) || !bit(a[34]) || a[35] < 5 || a[35] > 100) return "RANGE";
    tmc_config_t cfg = {
        .address=a[0], .swap_uart=a[1], .rsense_mohm=a[2], .run_ma=a[3],
        .hold_pct=a[4], .hold_delay=a[5], .powerdown=a[6], .microsteps=a[7],
        .interpolate=a[8], .spreadcycle=a[9], .pwm_thrs=a[10], .cool_thrs=a[11],
        .sg_thrs=a[12], .multistep_filt=a[13], .index_otpw=a[14],
        .toff=a[15], .tbl=a[16], .hstrt=a[17], .hend=a[18], .pwm_ofs=a[19],
        .pwm_grad=a[20], .pwm_freq=a[21], .pwm_autograd=a[22], .pwm_reg=a[23],
        .pwm_lim=a[24], .freewheel=a[25], .semin=a[26], .semax=a[27],
        .seup=a[28], .sedn=a[29], .seimin=a[30]
    };
    if (tmc_validate(&cfg) != ESP_OK) return "TMC_RANGE";
    memset(&driver, 0, sizeof(driver));
    esp_err_t err = tmc_apply(&cfg);
    if (err != ESP_OK) {
        trip(err == ESP_ERR_INVALID_STATE ? DRIVER_FAULT : UART_ERROR);
        return fault == DRIVER_FAULT ? "DRIVER" : "UART";
    }
    if (!poll_driver()) return fault == DRIVER_FAULT ? "DRIVER" : "UART";
    subdivision = cfg.microsteps;
    full_steps = a[31];
    reverse_dir = a[32];
    need_sensor = a[33];
    diag_stop = a[34];
    report_hz = a[35];
    fault = HEALTHY;
    ready = true;
    return NULL;
}

static const char *start(const command_t *cmd)
{
    const int32_t *a = cmd->args;
    if (!ready) return "NOT_READY";
    motion_view_t m = motion_view();
    if (m.state == RUNNING || m.state == WARMUP || m.diag_latched || m.timer_fault) return "BUSY";
    if (cmd->n != 5 || a[0] < 1 || a[0] > 300000 || (a[1] != 1 && a[1] != -1) ||
        a[2] < 0 || a[3] < 0 || a[3] > 6000 || !bit(a[4])) return "RANGE";
    int64_t spr = full_steps * subdivision;
    int64_t mhz = (spr * a[0] + 3) / 6;
    uint32_t accel = (spr * a[3] + 59) / 60;
    if (mhz < 100 || mhz > 30000000) return "RATE";
    if (!poll_driver()) return fault == DRIVER_FAULT ? "DRIVER" : "UART";
    mt6835_sample_t s = sample_now();
    if (need_sensor && !(s.valid && s.tracking)) return "ENCODER";
    if (!motion_start(mhz, accel, a[2], (a[1] > 0) != reverse_dir, a[4], diag_stop)) {
        trip(DIAG_STOP);
        return "DIAG";
    }
    return NULL;
}

static const char *dispatch(link_t port, const command_t *cmd)
{
    const char *op = cmd->verb;
    if (!strcmp(op, "STOP") && !cmd->n) {
        motion_view_t m = motion_view();
        if (m.diag_latched) trip(DIAG_STOP);
        else if (m.timer_fault) trip(TIMER_ERROR);
        else motion_stop();
        if (owner == port && cmd->seq > last_seq) last_seq = cmd->seq;
        return NULL;
    }
    if (!strcmp(op, "HELLO")) {
        if (cmd->n != 1 || cmd->args[0] != 1) return "VERSION";
        if ((owner != PORTS && owner != port) || motion_view().state != IDLE) return "BUSY";
        owner = port;
        ready = false; // every new client must explicitly configure the board
        last_seq = cmd->seq;
        last_beat = esp_timer_get_time();
        next_frame = 0;
        return NULL;
    }
    if (port != owner) return "SESSION";
    if (cmd->seq <= last_seq) return "DUPLICATE";
    last_seq = cmd->seq;
    if (!strcmp(op, "PING") && !cmd->n) {
        last_beat = esp_timer_get_time();
        return NULL;
    }
    if (!strcmp(op, "BYE") && !cmd->n) {
        motion_stop();
        ready = false;
        owner = PORTS;
        return NULL;
    }
    if (!strcmp(op, "SET")) return configure(cmd);
    if (!strcmp(op, "RUN")) return start(cmd);
    if (!strcmp(op, "DIAG") && !cmd->n) {
        char buf[48];
        tmc_diagnostics(buf, sizeof(buf));
        wire_send(port, "D,%08" PRIX32 ",%s", sample_now().spi_frame, buf);
        return NULL;
    }
    if (!strcmp(op, "ZERO") && !cmd->n) {
        if (motion_view().state != IDLE) return "BUSY";
        if (!sample_now().valid) return "ENCODER";
        xTaskNotifyGive(sensor_task);
        return NULL;
    }
    return "COMMAND";
}

static void receive(link_t port, const command_t *cmd)
{
    const char *err = dispatch(port, cmd);
    if (err || strcmp(cmd->verb, "PING"))
        wire_send(port, "A,%" PRId32 ",%s,%s", cmd->seq, err ? "ERR" : "OK", err ? err : cmd->verb);
}

static void publish(void)
{
    mt6835_sample_t s = sample_now();
    motion_view_t m = motion_view();
    wire_send(owner, "T,%" PRId64 ",%d,%d,%d,%" PRIu64 ",%" PRIu32 ",%" PRIu32
         ",%d,%" PRIu32 ",%" PRIu32 ",%" PRId64 ",%" PRId32 ",%d,%d,%u,%" PRIu32
         ",%" PRIu32 ",%" PRIu32 ",%" PRIu32 ",%" PRIu32 ",%u,%u,%u,%u",
         s.time_us, m.state, fault, ready, m.emitted, m.goal, m.rate_mhz, m.diag, m.index_edges,
         s.raw, s.counts, (int32_t)(s.rpm * 1000), s.valid, s.tracking, s.status, s.crc_errors,
         s.errors, driver.drv_status, driver.gstat, driver.tstep, driver.sg_result, driver.mscnt,
         driver.actual_ma, driver.ifcnt);
}

void app_main(void)
{
    motion_init();
    wire_init();
    BaseType_t ok = xTaskCreatePinnedToCore(encoder_task, "angle", 4096, NULL, 10, &sensor_task, 1);
    ESP_ERROR_CHECK(ok == pdPASS ? ESP_OK : ESP_ERR_NO_MEM);
    vTaskPrioritySet(NULL, 6);
    while (true) {
        int64_t now = esp_timer_get_time();
        if (owner != PORTS && now - last_beat >= LEASE_US) {
            trip(TIMEOUT);
            owner = PORTS;
        }
        motion_view_t m = motion_view();
        if (m.diag_latched) trip(DIAG_STOP);
        if (m.timer_fault) trip(TIMER_ERROR);
        if (ready && need_sensor && m.state != IDLE && !sample_now().tracking)
            trip(ENCODER_ERROR);
        wire_read(receive);
        now = esp_timer_get_time();
        if (owner != PORTS && now >= next_frame) {
            publish();
            next_frame = now + 1000000 / report_hz;
        }
        if (ready && now >= next_poll) poll_driver();
        vTaskDelay(1);
    }
}
