#include "pads.h"

#include <Arduino.h>

#include "config.h"

namespace pads {

void Button::begin() { pinMode(pin, INPUT_PULLUP); }

void Button::update(uint32_t now) {
  const bool reading = digitalRead(pin) == LOW;
  if (reading != raw) {
    raw = reading;
    changedAt = now;
  }
  if (now - changedAt >= DEBOUNCE_MS) pressed = raw;
}

Button all[COUNT] = {{INDEX_PIN}, {MIDDLE_PIN}, {RING_PIN}, {PINKY_PIN}};
const char* const NAMES[COUNT] = {"indice", "medio", "anulare", "mignolo"};

Button& left = all[0];
Button& right = all[1];
Button& wheel = all[2];
Button& pause = all[3];

void begin() {
  for (Button& pad : all) pad.begin();
}

void update(uint32_t now) {
  for (Button& pad : all) pad.update(now);
}

uint8_t mask() {
  uint8_t mask = 0;
  for (uint8_t i = 0; i < COUNT; ++i) {
    if (all[i].pressed) mask |= 1 << i;
  }
  return mask;
}

}  // namespace pads
