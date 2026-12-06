set(srcs
    im_crypto_mbedtls.c platform_storage.c im_tls.c est_client.c
    mqtt_transport.c ota_ab.c telemetry.c hardening.c)
# esp-cryptoauthlib is required unconditionally: ESP-IDF expands component requirements before
# the Kconfig values are reliably available, so a REQUIRES added under CONFIG_IRONMESH_SE_ATECC608
# never put its include directories on identity_atecc.c's path (main/idf_component.yml always
# downloads it; only the ATECC profiles link its symbols).
set(requires im_core mbedtls nvs_flash nvs_sec_provider esp_partition app_update
    esp_http_client esp_https_ota mqtt esp_timer esp_wifi esp_netif lwip driver esp_hw_support
    bootloader_support efuse espressif__libsodium espressif__esp_secure_cert_mgr
    espressif__esp-cryptoauthlib)
# exactly one key store implements im_esp_keystore_* (slots 0 / 2 / 3, im_keyslot.h)
if(CONFIG_IRONMESH_SE_ATECC608)
    list(APPEND srcs identity_atecc.c)
else()
    list(APPEND srcs identity_nvs.c)
endif()
if(CONFIG_IRONMESH_DUT_CONTROL)
    list(APPEND srcs dut_control.c)
    list(APPEND requires esp_driver_usb_serial_jtag)
endif()
idf_component_register(SRCS ${srcs}
                       INCLUDE_DIRS include
                       REQUIRES ${requires})
target_compile_options(${COMPONENT_LIB} PRIVATE -Wall -Wextra -Werror -fstack-protector-strong)
