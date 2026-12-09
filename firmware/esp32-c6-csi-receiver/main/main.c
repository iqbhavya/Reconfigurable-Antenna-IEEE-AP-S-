#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "esp_event.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "lwip/ip_addr.h"
#include "nvs_flash.h"
#include "ping/ping_sock.h"
#include "sdkconfig.h"

#define CSI_MAX_BYTES 640
#define CSI_QUEUE_ITEM_COUNT CONFIG_CSI_QUEUE_LENGTH

static const char *TAG = "csi_receiver";

typedef struct {
    uint32_t local_seq;
    int64_t esp_time_us;
    uint32_t rx_timestamp_us;
    int rssi_dbm;
    int noise_floor_dbm;
    unsigned int channel;
    unsigned int secondary_channel;
    unsigned int rate;
    unsigned int bb_format;
    unsigned int sig_len;
    unsigned int dump_len;
    unsigned int rx_state;
    uint8_t source_mac[6];
    uint8_t destination_mac[6];
    bool first_word_invalid;
    uint16_t rx_seq;
    uint16_t csi_len;
    bool csi_truncated;
    int8_t csi[CSI_MAX_BYTES];
} csi_packet_t;

static QueueHandle_t s_csi_queue;
static volatile uint32_t s_local_seq;
static volatile uint32_t s_dropped_packets;
static esp_ping_handle_t s_ping_handle;
static bool s_connected;

static void print_json_escaped(const char *text)
{
    for (const unsigned char *p = (const unsigned char *)text; *p != '\0'; ++p) {
        switch (*p) {
        case '"':
            fputs("\\\"", stdout);
            break;
        case '\\':
            fputs("\\\\", stdout);
            break;
        case '\b':
            fputs("\\b", stdout);
            break;
        case '\f':
            fputs("\\f", stdout);
            break;
        case '\n':
            fputs("\\n", stdout);
            break;
        case '\r':
            fputs("\\r", stdout);
            break;
        case '\t':
            fputs("\\t", stdout);
            break;
        default:
            if (*p < 0x20) {
                printf("\\u%04x", *p);
            } else {
                putchar(*p);
            }
            break;
        }
    }
}

static void print_mac(const uint8_t mac[6])
{
    printf("%02x:%02x:%02x:%02x:%02x:%02x",
           mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
}

static void csi_rx_callback(void *ctx, wifi_csi_info_t *info)
{
    (void)ctx;

    if (info == NULL || info->buf == NULL || info->len == 0 || s_csi_queue == NULL) {
        return;
    }

    csi_packet_t packet = {0};
    packet.local_seq = ++s_local_seq;
    packet.esp_time_us = esp_timer_get_time();
    packet.rx_timestamp_us = info->rx_ctrl.timestamp;
    packet.rssi_dbm = info->rx_ctrl.rssi;
    packet.noise_floor_dbm = (int)info->rx_ctrl.noise_floor;
    packet.channel = info->rx_ctrl.channel;
    packet.secondary_channel = info->rx_ctrl.second;
    packet.rate = info->rx_ctrl.rate;
    packet.bb_format = info->rx_ctrl.cur_bb_format;
    packet.sig_len = info->rx_ctrl.sig_len;
    packet.dump_len = info->rx_ctrl.dump_len;
    packet.rx_state = info->rx_ctrl.rx_state;
    memcpy(packet.source_mac, info->mac, sizeof(packet.source_mac));
    memcpy(packet.destination_mac, info->dmac, sizeof(packet.destination_mac));
    packet.first_word_invalid = info->first_word_invalid;
    packet.rx_seq = info->rx_seq;

    uint16_t copy_len = info->len;
    if (copy_len > CSI_MAX_BYTES) {
        copy_len = CSI_MAX_BYTES;
        packet.csi_truncated = true;
    }
    packet.csi_len = copy_len;
    memcpy(packet.csi, info->buf, copy_len);

    if (xQueueSend(s_csi_queue, &packet, 0) != pdTRUE) {
        ++s_dropped_packets;
    }
}

static void csi_writer_task(void *arg)
{
    (void)arg;
    csi_packet_t packet;

    while (true) {
        if (xQueueReceive(s_csi_queue, &packet, portMAX_DELAY) != pdTRUE) {
            continue;
        }

        fputs("CSI_JSON:{", stdout);
        printf("\"type\":\"csi\",\"local_seq\":%lu,\"esp_time_us\":%lld,"
               "\"rx_timestamp_us\":%lu,\"rssi_dbm\":%d,\"noise_floor_dbm\":%d,"
               "\"channel\":%u,\"secondary_channel\":%u,\"rate\":%u,"
               "\"bb_format\":%u,\"sig_len\":%u,\"dump_len\":%u,\"rx_state\":%u,",
               (unsigned long)packet.local_seq,
               (long long)packet.esp_time_us,
               (unsigned long)packet.rx_timestamp_us,
               packet.rssi_dbm,
               packet.noise_floor_dbm,
               packet.channel,
               packet.secondary_channel,
               packet.rate,
               packet.bb_format,
               packet.sig_len,
               packet.dump_len,
               packet.rx_state);

        fputs("\"source_mac\":\"", stdout);
        print_mac(packet.source_mac);
        fputs("\",\"destination_mac\":\"", stdout);
        print_mac(packet.destination_mac);
        printf("\",\"first_word_invalid\":%s,\"rx_seq\":%u,\"csi_len\":%u,"
               "\"csi_truncated\":%s,\"dropped_packets\":%lu,\"csi\":[",
               packet.first_word_invalid ? "true" : "false",
               packet.rx_seq,
               packet.csi_len,
               packet.csi_truncated ? "true" : "false",
               (unsigned long)s_dropped_packets);

        for (uint16_t i = 0; i < packet.csi_len; ++i) {
            if (i > 0) {
                putchar(',');
            }
            printf("%d", packet.csi[i]);
        }
        fputs("]}\n", stdout);
        fflush(stdout);
    }
}

static void print_status_connected(const ip_event_got_ip_t *event)
{
    wifi_ap_record_t ap = {0};
    esp_err_t ap_err = esp_wifi_sta_get_ap_info(&ap);

    fputs("STATUS_JSON:{", stdout);
    fputs("\"type\":\"status\",\"state\":\"connected\",\"ssid\":\"", stdout);
    print_json_escaped(CONFIG_CSI_WIFI_SSID);
    fputs("\",\"bssid\":\"", stdout);
    if (ap_err == ESP_OK) {
        print_mac(ap.bssid);
    }
    printf("\",\"channel\":%u,\"rssi_dbm\":%d,\"ip\":\"" IPSTR
           "\",\"gateway\":\"" IPSTR "\",\"ping_interval_ms\":%d}\n",
           ap_err == ESP_OK ? ap.primary : 0,
           ap_err == ESP_OK ? ap.rssi : 0,
           IP2STR(&event->ip_info.ip),
           IP2STR(&event->ip_info.gw),
           CONFIG_CSI_PING_INTERVAL_MS);
    fflush(stdout);
}

static void stop_ping(void)
{
    if (s_ping_handle != NULL) {
        esp_ping_stop(s_ping_handle);
        esp_ping_delete_session(s_ping_handle);
        s_ping_handle = NULL;
    }
}

static void start_ping(const ip_event_got_ip_t *event)
{
    stop_ping();

    esp_ping_config_t ping_config = ESP_PING_DEFAULT_CONFIG();
    ping_config.count = 0;  // Continue until stopped.
    ping_config.interval_ms = CONFIG_CSI_PING_INTERVAL_MS;
    ping_config.timeout_ms = 1000;
    ping_config.data_size = 32;
    ping_config.target_addr.type = IPADDR_TYPE_V4;
    ping_config.target_addr.u_addr.ip4.addr = event->ip_info.gw.addr;

    esp_ping_callbacks_t callbacks = {0};
    esp_err_t err = esp_ping_new_session(&ping_config, &callbacks, &s_ping_handle);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Failed to create ping session: %s", esp_err_to_name(err));
        return;
    }

    err = esp_ping_start(s_ping_handle);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Failed to start ping session: %s", esp_err_to_name(err));
        stop_ping();
    }
}

static void wifi_event_handler(void *arg, esp_event_base_t event_base,
                               int32_t event_id, void *event_data)
{
    (void)arg;

    if (event_base == WIFI_EVENT && event_id == WIFI_EVENT_STA_START) {
        if (strlen(CONFIG_CSI_WIFI_SSID) == 0) {
            fputs("STATUS_JSON:{\"type\":\"status\",\"state\":\"error\","
                  "\"message\":\"Wi-Fi SSID is not configured. Run idf.py menuconfig.\"}\n",
                  stdout);
            fflush(stdout);
            return;
        }
        esp_wifi_connect();
    } else if (event_base == WIFI_EVENT && event_id == WIFI_EVENT_STA_DISCONNECTED) {
        s_connected = false;
        stop_ping();
        fputs("STATUS_JSON:{\"type\":\"status\",\"state\":\"disconnected\"}\n", stdout);
        fflush(stdout);
        esp_wifi_connect();
    } else if (event_base == IP_EVENT && event_id == IP_EVENT_STA_GOT_IP) {
        const ip_event_got_ip_t *event = (const ip_event_got_ip_t *)event_data;
        s_connected = true;
        print_status_connected(event);
        start_ping(event);
    }
}

static void configure_csi(void)
{
    wifi_csi_config_t csi_config = {
        .enable = 1,
        .acquire_csi_legacy = 1,
        .acquire_csi_ht20 = 1,
        .acquire_csi_ht40 = 0,
        .acquire_csi_su = 0,
        .acquire_csi_mu = 0,
        .acquire_csi_dcm = 0,
        .acquire_csi_beamformed = 0,
        .acquire_csi_he_stbc = 0,
        .val_scale_cfg = 0,
        .dump_ack_en = 0,
    };

    ESP_ERROR_CHECK(esp_wifi_set_csi_config(&csi_config));
    ESP_ERROR_CHECK(esp_wifi_set_csi_rx_cb(csi_rx_callback, NULL));
    ESP_ERROR_CHECK(esp_wifi_set_csi(true));
}

void app_main(void)
{
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }
    ESP_ERROR_CHECK(err);

    s_csi_queue = xQueueCreate(CSI_QUEUE_ITEM_COUNT, sizeof(csi_packet_t));
    if (s_csi_queue == NULL) {
        ESP_LOGE(TAG, "Failed to create CSI queue");
        return;
    }
    xTaskCreate(csi_writer_task, "csi_writer", 6144, NULL, 5, NULL);

    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_sta();

    wifi_init_config_t wifi_init_config = WIFI_INIT_CONFIG_DEFAULT();
    wifi_init_config.csi_enable = 1;
    ESP_ERROR_CHECK(esp_wifi_init(&wifi_init_config));

    ESP_ERROR_CHECK(esp_event_handler_instance_register(
        WIFI_EVENT, ESP_EVENT_ANY_ID, wifi_event_handler, NULL, NULL));
    ESP_ERROR_CHECK(esp_event_handler_instance_register(
        IP_EVENT, IP_EVENT_STA_GOT_IP, wifi_event_handler, NULL, NULL));

    wifi_config_t wifi_config = {0};
    strlcpy((char *)wifi_config.sta.ssid, CONFIG_CSI_WIFI_SSID,
            sizeof(wifi_config.sta.ssid));
    strlcpy((char *)wifi_config.sta.password, CONFIG_CSI_WIFI_PASSWORD,
            sizeof(wifi_config.sta.password));
    wifi_config.sta.threshold.authmode =
        strlen(CONFIG_CSI_WIFI_PASSWORD) == 0 ? WIFI_AUTH_OPEN : WIFI_AUTH_WPA2_PSK;
    wifi_config.sta.pmf_cfg.capable = true;
    wifi_config.sta.pmf_cfg.required = false;

    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &wifi_config));
    ESP_ERROR_CHECK(esp_wifi_set_protocol(
        WIFI_IF_STA, WIFI_PROTOCOL_11B | WIFI_PROTOCOL_11G | WIFI_PROTOCOL_11N));
    ESP_ERROR_CHECK(esp_wifi_set_bandwidth(WIFI_IF_STA, WIFI_BW_HT20));
    ESP_ERROR_CHECK(esp_wifi_set_ps(WIFI_PS_NONE));
    ESP_ERROR_CHECK(esp_wifi_start());

    configure_csi();

    fputs("STATUS_JSON:{\"type\":\"status\",\"state\":\"starting\","
          "\"receiver\":\"ESP32-C6\",\"antenna\":\"inbuilt_pcb\","
          "\"bandwidth_mhz\":20,\"csi_modes\":[\"legacy\",\"ht20\"]}\n",
          stdout);
    fflush(stdout);

    while (true) {
        vTaskDelay(pdMS_TO_TICKS(1000));
        (void)s_connected;
    }
}
