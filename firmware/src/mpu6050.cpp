#include "mpu6050.h"

#include <Arduino.h>
#include <Wire.h>

#include "config.h"

namespace mpu6050 {

static bool writeReg(uint8_t reg, uint8_t value) {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(reg);
  Wire.write(value);
  return Wire.endTransmission() == 0;
}

static int16_t read16() {
  const uint8_t hi = Wire.read();
  const uint8_t lo = Wire.read();
  return static_cast<int16_t>((hi << 8) | lo);
}

bool begin() {
  Wire.begin(SDA_PIN, SCL_PIN);
  Wire.setClock(400000);
  Wire.setTimeOut(10);
  // Sveglia il sensore; scala +-2000 gradi/s (deve corrispondere a LSB_PER_DPS);
  // filtro interno a 44 Hz; 1000 misure al secondo.
  if (!writeReg(0x6B, 0x01) || !writeReg(0x1B, 0x18) ||
      !writeReg(0x1A, 0x03) || !writeReg(0x19, 0x00)) {
    Serial.println("[MPU] non disponibile: funzionano solo i pulsanti. Controlla i collegamenti e riavvia.");
    return false;
  }
  delay(100);
  return true;
}

bool read(int16_t raw[6]) {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x3B); // ACCEL_XOUT_H: accelerometro (6 byte), temperatura (2), giroscopio (6)
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(MPU_ADDR, static_cast<uint8_t>(14)) != 14) return false;
  for (int i = 0; i < 3; ++i) raw[i] = read16();
  read16(); // Temperatura, non usata.
  for (int i = 3; i < 6; ++i) raw[i] = read16();
  return true;
}

}  // namespace mpu6050
