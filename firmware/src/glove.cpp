#include "glove.h"

#include "pads.h"
#include "params.h"
#include "pointer.h"
#include "protocol.h"

namespace glove {

constexpr float MIDDLE_CLICK_DEG = 1.5f;  // Un tocco dell'anulare e' un clic centrale se la mano si e' mossa meno di cosi'.

static bool pauseLatched = false;  // Pausa attivata con un tocco del mignolo.
static uint8_t middlePulse = 0;    // Report ancora da inviare con il clic centrale premuto.

bool isPaused() { return pauseLatched || pads::pause.pressed; }

// Mignolo: pausa. Il cursore si ferma appena il dito tocca il pollice. Al
// rilascio, un tocco breve inverte la pausa; dopo una pressione lunga si torna
// com'era prima. Il PC viene avvisato a ogni cambio.
static void updatePause(uint32_t now) {
  static bool was = false, latchedBefore = false, reported = false;
  static uint32_t since = 0;
  const bool down = pads::pause.pressed;
  if (down && !was) {
    since = now;
    latchedBefore = pauseLatched;
  }
  if (!down && was) pauseLatched = now - since < params::get(params::HOLD_MS) ? !latchedBefore : latchedBefore;
  was = down;
  if (isPaused() != reported) {
    reported = isPaused();
    protocol::sendMode(now, reported);
  }
}

// Anulare: rotella. Mentre e' chiuso la mano scorre invece di muovere il cursore;
// un tocco breve senza movimento diventa un clic centrale.
static void updateWheel(uint32_t now) {
  static bool was = false;
  static uint32_t since = 0;
  const bool down = pads::wheel.pressed;
  if (down && !was) {
    since = now;
    pointer::resetScrollTravel();
  }
  if (!down && was && !isPaused() && now - since < params::get(params::HOLD_MS) &&
      pointer::scrollTravel() < MIDDLE_CLICK_DEG) {
    middlePulse = 1;
  }
  was = down;
}

void update(uint32_t now) {
  updatePause(now);
  updateWheel(now);
}

bool takeMiddleClick() {
  if (middlePulse == 0) return false;
  --middlePulse;
  return true;
}

}  // namespace glove
