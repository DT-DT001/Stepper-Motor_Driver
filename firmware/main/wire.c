#include "wire.h"

#include <errno.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "driver/uart.h"
#include "driver/gpio.h"
#if CONFIG_USJ_ENABLE_USB_SERIAL_JTAG
#include "driver/usb_serial_jtag.h"
#endif

#define FRAME_SIZE 512
static struct {
    char line[FRAME_SIZE];
    unsigned len;
    bool collecting;
} inputs[PORTS];

static uint16_t crc16(const char *s)
{
    uint16_t crc = 0xffff;
    while (*s) {
        crc ^= (uint8_t)*s++ << 8;
        for (int i = 0; i < 8; i++)
            crc = (crc & 0x8000) ? (crc << 1) ^ 0x1021 : crc << 1;
    }
    return crc;
}

static bool parse_int(char *s, int32_t *dest)
{
    if (!s || !*s || (*s != '-' && (*s < '0' || *s > '9'))) return false;
    char *end;
    errno = 0;
    long v = strtol(s, &end, 10);
    if (errno || *end || v < INT32_MIN || v > INT32_MAX) return false;
    *dest = (int32_t)v;
    return true;
}

static bool parse(char *line, command_t *cmd)
{
    char *tail = strchr(line, '*');
    if (!tail || strlen(tail + 1) != 4) return false;
    *tail++ = 0;
    if (strspn(tail, "0123456789abcdefABCDEF") != 4 ||
        crc16(line) != strtoul(tail, NULL, 16)) return false;
    if (strcmp(strsep(&line, ","), "C") || !parse_int(strsep(&line, ","), &cmd->seq)
        || cmd->seq < 1 || !(cmd->verb = strsep(&line, ",")) || !*cmd->verb) return false;
    cmd->n = 0;
    while (line) {
        if (cmd->n >= 48 || !parse_int(strsep(&line, ","), &cmd->args[cmd->n])) return false;
        cmd->n++;
    }
    return true;
}

void wire_init(void)
{
    uart_config_t cfg = {
        .baud_rate = 460800, .data_bits = UART_DATA_8_BITS,
        .parity = UART_PARITY_DISABLE, .stop_bits = UART_STOP_BITS_1,
        .flow_ctrl = UART_HW_FLOWCTRL_DISABLE, .source_clk = UART_SCLK_DEFAULT
    };
    ESP_ERROR_CHECK(uart_driver_install(UART_NUM_0, 2048, 4096, 0, NULL, 0));
    ESP_ERROR_CHECK(uart_param_config(UART_NUM_0, &cfg));
    ESP_ERROR_CHECK(uart_set_pin(UART_NUM_0, 43, 44, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE));
#if CONFIG_USJ_ENABLE_USB_SERIAL_JTAG
    usb_serial_jtag_driver_config_t usb = { .tx_buffer_size = 4096, .rx_buffer_size = 2048 };
    ESP_ERROR_CHECK(usb_serial_jtag_driver_install(&usb));
#else
    // Release the native USB pads while the application uses only the UART bridge.
    ESP_ERROR_CHECK(gpio_reset_pin(GPIO_NUM_19));
    ESP_ERROR_CHECK(gpio_reset_pin(GPIO_NUM_20));
    ESP_ERROR_CHECK(gpio_set_pull_mode(GPIO_NUM_19, GPIO_FLOATING));
    ESP_ERROR_CHECK(gpio_set_pull_mode(GPIO_NUM_20, GPIO_FLOATING));
#endif
}

void wire_read(receiver_t receiver)
{
    uint8_t bytes[256];
    for (link_t port = BRIDGE; port < PORTS; port++) {
        int n;
#if CONFIG_USJ_ENABLE_USB_SERIAL_JTAG
        if (port == NATIVE) n = usb_serial_jtag_read_bytes(bytes, sizeof(bytes), 0);
        else
#endif
            n = uart_read_bytes(UART_NUM_0, bytes, sizeof(bytes), 0);
        for (int i = 0; i < n; ++i) {
            uint8_t c = bytes[i];
            if (c == '@') {
                inputs[port].collecting = true;
                inputs[port].len = 0;
            } else if (inputs[port].collecting) {
                if (c == '\n') {
                    inputs[port].collecting = false;
                    inputs[port].line[inputs[port].len] = 0;
                    command_t cmd;
                    if (parse(inputs[port].line, &cmd)) receiver(port, &cmd);
                } else if (c != '\r') {
                    if (c < 32 || c > 126 || inputs[port].len >= FRAME_SIZE - 1)
                        inputs[port].collecting = false;
                    else
                        inputs[port].line[inputs[port].len++] = c;
                }
            }
        }
    }
}

void wire_send(link_t port, const char *fmt, ...)
{
    char buf[FRAME_SIZE] = "@";
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(buf + 1, sizeof(buf) - 7, fmt, ap);
    va_end(ap);
    if (n < 0 || n >= (int)sizeof(buf) - 7) return;
    snprintf(buf + 1 + n, 7, "*%04X\n", crc16(buf + 1));
    if (port == BRIDGE)
        uart_write_bytes(UART_NUM_0, buf, n + 7);
#if CONFIG_USJ_ENABLE_USB_SERIAL_JTAG
    else
        usb_serial_jtag_write_bytes(buf, n + 7, 0);
#endif
}
