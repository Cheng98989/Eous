#include "ble_mouse.h"

#include <Arduino.h>
#include <NimBLEDevice.h>
#include <NimBLEHIDDevice.h>
#include <atomic>

namespace ble_mouse {

// Report ID 1: [pulsanti] [spostamento X] [spostamento Y] [rotella] [rotella orizzontale].
// Bit dei pulsanti: 0 sinistro, 1 destro, 2 centrale. Cambiare questa descrizione
// obbliga a rimuovere e ripetere l'associazione Bluetooth: il computer la memorizza.
static uint8_t REPORT_MAP[] = {
    0x05, 0x01,       // Usage Page: Generic Desktop
    0x09, 0x02,       // Usage: Mouse
    0xA1, 0x01,       // Collection: Application
    0x85, 0x01,       // Report ID: 1
    0x09, 0x01,       // Usage: Pointer
    0xA1, 0x00,       // Collection: Physical
    0x05, 0x09,       // Usage Page: Button
    0x19, 0x01, 0x29, 0x03,
    0x15, 0x00, 0x25, 0x01,
    0x95, 0x03, 0x75, 0x01, 0x81, 0x02,
    0x95, 0x01, 0x75, 0x05, 0x81, 0x03, // Padding
    0x05, 0x01, 0x09, 0x30, 0x09, 0x31, // X, Y
    0x09, 0x38,                         // Wheel: rotella verticale
    0x15, 0x81, 0x25, 0x7F,             // -127 ... +127
    0x75, 0x08, 0x95, 0x03, 0x81, 0x06, // Tre valori relativi da 8 bit
    0x05, 0x0C, 0x0A, 0x38, 0x02,       // Usage Page: Consumer, Usage: AC Pan (rotella orizzontale)
    0x15, 0x81, 0x25, 0x7F,
    0x75, 0x08, 0x95, 0x01, 0x81, 0x06,
    0xC0, 0xC0
};

static NimBLECharacteristic* mouseReport = nullptr;
static std::atomic<bool> reportSubscribed{false};

class ReportCallbacks : public NimBLECharacteristicCallbacks {
  void onSubscribe(NimBLECharacteristic*, NimBLEConnInfo&, uint16_t value) override {
    reportSubscribed.store((value & 1) != 0);
  }
};
static ReportCallbacks reportCallbacks;

class ServerCallbacks : public NimBLEServerCallbacks {
  void onConnect(NimBLEServer* server, NimBLEConnInfo& info) override {
    Serial.printf("[BLE] computer connesso, intervallo %.2f ms\n", info.getConnInterval() * 1.25f);
    // Chiede al computer di scambiare dati ogni 7,5-15 ms (unita' di 1,25 ms), cosi'
    // un report ogni 10 ms non resta in attesa. Il computer puo' rifiutare.
    server->updateConnParams(info.getConnHandle(), 6, 12, 0, 200);
  }

  void onConnParamsUpdate(NimBLEConnInfo& info) override {
    Serial.printf("[BLE] nuovo intervallo di connessione: %.2f ms\n", info.getConnInterval() * 1.25f);
  }

  void onDisconnect(NimBLEServer*, NimBLEConnInfo&, int) override {
    reportSubscribed.store(false);
    Serial.println("[BLE] disconnesso, riprendo l'annuncio");
    NimBLEDevice::startAdvertising();
  }
};
static ServerCallbacks serverCallbacks;

void begin() {
  NimBLEDevice::init("Eous Mouse");
  NimBLEDevice::setSecurityAuth(true, false, true);
  NimBLEDevice::setSecurityIOCap(BLE_HS_IO_NO_INPUT_OUTPUT);
  NimBLEServer* server = NimBLEDevice::createServer();
  server->setCallbacks(&serverCallbacks);

  // La libreria crea i servizi HID, informazioni dispositivo e batteria.
  static NimBLEHIDDevice hid(server);
  hid.setManufacturer("Eous");
  // Identificativi non assegnati per questo prototipo; versione firmware 1.0.
  hid.setPnp(0x02, 0x0000, 0x0000, 0x0100);
  hid.setHidInfo(0x00, 0x02);
  hid.setReportMap(REPORT_MAP, sizeof(REPORT_MAP));
  // Segnaposto: questo progetto non misura ancora una batteria reale.
  hid.setBatteryLevel(100);
  mouseReport = hid.getInputReport(1);
  mouseReport->setCallbacks(&reportCallbacks);
  const uint8_t released[] = {0, 0, 0, 0, 0};
  mouseReport->setValue(released, sizeof(released));
  server->start();

  NimBLEAdvertising* advertising = NimBLEDevice::getAdvertising();
  advertising->setName("Eous Mouse");
  advertising->setAppearance(HID_MOUSE);
  advertising->setPreferredParams(6, 12);  // Intervallo di connessione preferito: 7,5-15 ms.
  advertising->addServiceUUID(hid.getHidService()->getUUID());
  advertising->enableScanResponse(true);
  advertising->start();
  Serial.println("[BLE] associa Eous Mouse dalle impostazioni Bluetooth del computer");
}

void send(uint8_t buttons, int8_t dx, int8_t dy, int8_t wheel, int8_t pan) {
  if (!reportSubscribed.load()) return;
  const uint8_t report[] = {buttons, static_cast<uint8_t>(dx), static_cast<uint8_t>(dy),
                            static_cast<uint8_t>(wheel), static_cast<uint8_t>(pan)};
  mouseReport->setValue(report, sizeof(report));
  mouseReport->notify();
}

}  // namespace ble_mouse
