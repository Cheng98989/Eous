#pragma once

#include <stdint.h>

// Driver minimo dell'MPU6050 sul bus I2C.
namespace mpu6050 {

// Scala +-2000 gradi/s, impostata in begin() nel registro 0x1B: una rotazione
// rapida del polso arriva a 900 gradi/s. Cambiando l'una va cambiato l'altro.
constexpr float LSB_PER_DPS = 16.4f;
constexpr float LSB_PER_G = 16384.0f;  // Scala +-2 g dell'accelerometro.

bool begin();  // Avvia il bus e configura il sensore; false se non risponde.

// Legge i valori grezzi: raw[0..2] = accelerometro X Y Z, raw[3..5] = giroscopio X Y Z.
bool read(int16_t raw[6]);

}  // namespace mpu6050
