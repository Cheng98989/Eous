#pragma once

#include <stdint.h>

// Mouse Bluetooth LE (HID): il computer usa il proprio supporto mouse, senza driver.
namespace ble_mouse {

// Bit dei pulsanti nel report.
constexpr uint8_t BUTTON_LEFT = 0x01;
constexpr uint8_t BUTTON_RIGHT = 0x02;
constexpr uint8_t BUTTON_MIDDLE = 0x04;

void begin();  // Crea il servizio HID e avvia l'annuncio.

// Invia un report, se il computer e' connesso e lo ha richiesto.
void send(uint8_t buttons, int8_t dx, int8_t dy, int8_t wheel, int8_t pan);

}  // namespace ble_mouse
