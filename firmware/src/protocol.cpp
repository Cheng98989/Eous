#include "protocol.h"

#include <Arduino.h>

#include "pads.h"

namespace protocol {

static bool streamingOn = false;

bool streaming() { return streamingOn; }

void setStreaming(bool on) { streamingOn = on; }

// Insieme di dita: nomi uniti da "+", oppure "-" se nessun dito e' chiuso.
static void formatFingers(uint8_t mask, char* out, size_t size) {
  size_t used = 0;
  out[0] = '\0';
  for (uint8_t i = 0; i < pads::COUNT; ++i) {
    if (mask & (1 << i)) used += snprintf(out + used, size - used, used ? "+%s" : "%s", pads::NAMES[i]);
  }
  if (used == 0) snprintf(out, size, "-");
}

// Riporta sempre l'insieme completo delle dita chiuse: se una riga va persa,
// la successiva rimette le cose a posto.
void sendTouches(uint32_t now) {
  static uint8_t reported = 0;
  const uint8_t mask = pads::mask();
  if (mask == reported) return;
  reported = mask;
  char fingers[32];
  formatFingers(mask, fingers, sizeof(fingers));
  Serial.printf("T,%lu,%s\n", static_cast<unsigned long>(now), fingers);
}

void sendMode(uint32_t now, bool paused) {
  Serial.printf("M,%lu,%s\n", static_cast<unsigned long>(now), paused ? "pausa" : "attivo");
}

// seq cresce di uno a ogni gesto: un salto dice al PC che ne ha perso qualcuno.
void sendGesture(const char* type, const char* detail, uint32_t ms, float angle, float peak) {
  static uint32_t seq = 0;
  char fingers[32];
  formatFingers(pads::mask(), fingers, sizeof(fingers));
  Serial.printf("G,%lu,%lu,%s,%s,%s,%lu,%.0f,%.0f\n", static_cast<unsigned long>(seq++),
                static_cast<unsigned long>(millis()), fingers, type, detail,
                static_cast<unsigned long>(ms), angle, peak);
}

void sendPadGesture(const char* type, uint8_t mask, uint32_t ms) {
  char detail[32];
  formatFingers(mask, detail, sizeof(detail));
  sendGesture(type, detail, ms);
}

void sendBias(const float bias[3]) {
  if (streamingOn) Serial.printf("B,%.3f,%.3f,%.3f\n", bias[0], bias[1], bias[2]);
}

void sendData(uint32_t us, const int16_t accel[3], const int32_t gyroSum[3], uint8_t samples,
              int8_t dx, int8_t dy, uint8_t flags) {
  if (!streamingOn || samples == 0) return;
  Serial.printf("D,%lu,%d,%d,%d,%ld,%ld,%ld,%d,%d,%u\n", static_cast<unsigned long>(us),
                accel[0], accel[1], accel[2],
                lroundf(gyroSum[0] / static_cast<float>(samples)),
                lroundf(gyroSum[1] / static_cast<float>(samples)),
                lroundf(gyroSum[2] / static_cast<float>(samples)), dx, dy, flags);
}

}  // namespace protocol
