#pragma once

#include <stdint.h>
#include <stdbool.h>
#include "sdkconfig.h"

typedef enum {
    BRIDGE,
#if CONFIG_USJ_ENABLE_USB_SERIAL_JTAG
    NATIVE,
#endif
    PORTS
} link_t;
typedef struct {
    int32_t seq;
    char *verb;
    int n;
    int32_t args[48];
} command_t;

typedef void (*receiver_t)(link_t port, const command_t *cmd);
void wire_init(void);
void wire_read(receiver_t receiver);
void wire_send(link_t port, const char *fmt, ...) __attribute__((format(printf, 2, 3)));
