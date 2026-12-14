idf_component_register(SRCS "main.c" "motion.c" "wire.c" "mt6835.c" "tmc2209.c"
    INCLUDE_DIRS "."
    REQUIRES esp_driver_gpio esp_driver_spi esp_driver_uart esp_driver_gptimer
             esp_driver_usb_serial_jtag esp_timer)
