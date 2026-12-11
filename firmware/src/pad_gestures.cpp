#include "pad_gestures.h"

#include "pads.h"
#include "params.h"
#include "protocol.h"

namespace pad_gestures {

constexpr uint32_t COMBO_SETTLE_MS = 50;  // Pad chiusi insieme: si aspetta che il gruppo smetta di crescere.

// Ogni pad e' una piccola macchina a stati che produce tocco, doppio tocco,
// tenuto e il rilascio del tenuto. Per distinguere un tocco da un doppio tocco
// bisogna aspettare dbl_ms: e' il ritardo inevitabile dei tocchi.
enum PadPhase : uint8_t {
  PAD_IDLE,    // Aperto, nessuna primitiva in corso.
  PAD_DOWN,    // Chiuso da meno di hold_ms.
  PAD_WAIT,    // Appena riaperto: si aspetta un eventuale secondo tocco.
  PAD_HELD,    // Chiuso da piu' di hold_ms: "tenuto" gia' inviato.
  PAD_IGNORE,  // Primitiva gia' decisa o annullata: si aspetta solo che il pad si apra.
};

struct PadState {
  PadPhase phase = PAD_IDLE;
  bool was = false;      // Stato al giro precedente, per riconoscere chiusura e apertura.
  uint32_t since = 0;    // Inizio della fase attuale.
  uint32_t pressMs = 0;  // Durata del tocco, riportata con "tocco".
};

static PadState padStates[pads::COUNT];

// Due o piu' pad chiusi insieme formano una combinazione, inviata quando il
// gruppo smette di crescere. I pad coinvolti non producono primitive proprie,
// tranne un "tenuto" gia' inviato, che ricevera' comunque il suo rilascio.
static void updateCombo(uint8_t mask, uint32_t now) {
  static bool active = false;
  static uint8_t group = 0, sent = 0;
  static uint32_t grewAt = 0;
  if (!active && __builtin_popcount(mask) < 2) return;
  if (!active) {
    active = true;
    group = sent = 0;
  }
  if (mask & ~group) {
    group |= mask;
    grewAt = now;
  }
  for (uint8_t i = 0; i < pads::COUNT; ++i) {
    if ((group & (1 << i)) && padStates[i].phase != PAD_HELD) padStates[i].phase = PAD_IGNORE;
  }
  if (group != sent && (now - grewAt >= COMBO_SETTLE_MS || mask == 0)) {
    protocol::sendPadGesture("combo", group, 0);
    sent = group;
  }
  if (mask == 0) active = false;
}

void update(uint32_t now) {
  const uint32_t holdMs = static_cast<uint32_t>(params::get(params::HOLD_MS));
  const uint32_t doubleMs = static_cast<uint32_t>(params::get(params::DBL_MS));
  for (uint8_t i = 0; i < pads::COUNT; ++i) {
    PadState& state = padStates[i];
    const bool down = pads::all[i].pressed;
    const bool closed = down && !state.was, opened = !down && state.was;
    state.was = down;
    switch (state.phase) {
      case PAD_IDLE:
        if (closed) {
          state.phase = PAD_DOWN;
          state.since = now;
        }
        break;
      case PAD_DOWN:
        if (opened) {
          state.phase = PAD_WAIT;
          state.pressMs = now - state.since;
          state.since = now;
        } else if (now - state.since >= holdMs) {
          state.phase = PAD_HELD;
          protocol::sendPadGesture("tenuto", 1 << i, now - state.since);
        }
        break;
      case PAD_WAIT:
        if (closed) {
          state.phase = PAD_IGNORE;
          protocol::sendPadGesture("doppio", 1 << i, now - state.since);
        } else if (now - state.since >= doubleMs) {
          state.phase = PAD_IDLE;
          protocol::sendPadGesture("tocco", 1 << i, state.pressMs);
        }
        break;
      case PAD_HELD:
        if (opened) {
          state.phase = PAD_IDLE;
          protocol::sendPadGesture("rilascio", 1 << i, now - state.since);
        }
        break;
      case PAD_IGNORE:
        if (!down) state.phase = PAD_IDLE;
        break;
    }
  }
  updateCombo(pads::mask(), now);
}

}  // namespace pad_gestures
