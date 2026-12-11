#include "motion_gestures.h"

#include <Arduino.h>
#include <math.h>

#include "params.h"
#include "protocol.h"
#include "vec3.h"

namespace motion_gestures {

constexpr float GESTURE_MOVE_DPS = 12.5f;  // Sopra questa velocita' la mano si sta muovendo.
constexpr uint32_t RETURN_MS = 400;        // Uno scatto opposto entro questo tempo e' la mano che torna indietro.
constexpr uint32_t AFTER_ROLL_MS = 150;    // Gli scatti subito dopo una rotazione sono un suo strascico.
constexpr float SNAP_RATIO = 1.3f;         // Il secondo mezzo giro e' il gesto se e' almeno cosi' piu' veloce.

// La velocita' angolare, nel riferimento della mano, viene divisa in tratti. Un
// tratto inizia quando la mano supera GESTURE_MOVE_DPS e finisce quando rallenta
// o inverte la direzione. Ogni tratto si valuta da solo appena finisce: tenuta in
// aria la mano oscilla sempre di qualche decina di gradi/s, quindi non si puo'
// aspettare che si fermi. Se nel tratto domina la rotazione della mano su se
// stessa e' una rotazione, altrimenti uno scatto.
//
// Scatti: lo scatto opposto al precedente che arriva subito dopo e' la mano che
// torna, e viene ignorato.
//
// Rotazioni: un mezzo giro e' quasi sempre accompagnato da quello opposto, prima
// (la preparazione) o dopo (il ritorno). Il gesto e' il piu' veloce dei due:
// chi fa uno scatto rapido prepara la mano con calma, chi fa il gesto con calma
// torna indietro senza fretta. Per questo un mezzo giro resta in attesa per
// flip_ret_ms: se nel frattempo arriva quello opposto si sceglie il piu' veloce,
// altrimenti si invia da solo.
struct Stroke {
  float angle[3] = {0, 0, 0};        // Gradi: cursore X (destra), cursore Y (giu'), rotazione (positiva = oraria vista dal polso).
  float peakMove = 0, peakRoll = 0;  // Velocita' massime, gradi/s.
  uint32_t startMs = 0, endMs = 0;
};

static bool inStroke = false;
static Stroke current;
static bool pendingRoll = false;  // Mezzo giro valido in attesa di quello opposto.
static Stroke pending;
static uint32_t lastRollEndMs = 0;

// Ultimo scatto inviato, per riconoscere la mano che torna alla posizione di partenza.
static struct {
  bool valid = false;
  float dir[2] = {0, 0};
  uint32_t endMs = 0;
} lastFlick;

static const char* const DIRECTIONS[8] = {"destra", "su_destra", "su", "su_sinistra",
                                          "sinistra", "giu_sinistra", "giu", "giu_destra"};

// Il nome segue il verso come lo vede chi indossa il guanto, guardando la mano
// dalla punta delle dita: e' l'opposto del segno di angle[2], misurato dal polso.
// Per la mano destra, palmo da su a giu' = oraria.
static const char* rollName(const Stroke& s) { return s.angle[2] < 0 ? "oraria" : "antioraria"; }

static void sendRoll(const char* type, const Stroke& s) {
  protocol::sendGesture(type, rollName(s), s.endMs - s.startMs, fabsf(s.angle[2]), s.peakRoll);
}

static void flushPending() {
  if (!pendingRoll) return;
  pendingRoll = false;
  sendRoll("rotazione", pending);
}

// Rotazione: conta il picco di velocita', non la durata. La durata misurata
// comprende anche l'inizio e la fine lenti del movimento.
static void classifyRoll(const Stroke& s) {
  lastRollEndMs = s.endMs;
  const float size = fabsf(s.angle[2]);
  if (size < 0.5f * params::get(params::FLIP_DEG)) return;  // Neanche un mezzo giro.
  const uint32_t ms = s.endMs - s.startMs;
  const char* reason = nullptr;
  if (size < params::get(params::FLIP_DEG)) reason = "rotazione_piccola";
  else if (s.peakRoll < params::get(params::FLIP_PEAK)) reason = "rotazione_lenta";
  else if (ms > params::get(params::FLIP_MS)) reason = "rotazione_lunga";

  // Mezzo giro opposto a quello in attesa: e' la sua preparazione o il suo ritorno.
  if (pendingRoll && s.angle[2] * pending.angle[2] < 0) {
    pendingRoll = false;
    if (!reason && s.peakRoll >= SNAP_RATIO * pending.peakRoll) {
      sendRoll("ritorno", pending);  // Era la preparazione dello scatto.
      sendRoll("rotazione", s);
    } else {
      sendRoll("rotazione", pending);
      sendRoll("ritorno", s);
    }
    return;
  }
  flushPending();  // Un mezzo giro nello stesso verso: quello in attesa era un gesto a se'.
  if (reason) {
    protocol::sendGesture("scartato", reason, ms, size, s.peakRoll);
    return;
  }
  pending = s;
  pendingRoll = true;
}

static void classifyFlick(const Stroke& s) {
  if (s.startMs - lastRollEndMs < AFTER_ROLL_MS) return;
  const float size = hypotf(s.angle[0], s.angle[1]);
  const float minSize = params::get(params::G_ANGLE), minPeak = params::get(params::G_PEAK);
  // Movimenti piccoli o lenti sono l'uso normale del cursore: si segnalano come
  // scartati solo quando mancano poco, per aiutare a regolare le soglie.
  if (size < 0.5f * minSize || s.peakMove < 0.6f * minPeak) return;
  const uint32_t ms = s.endMs - s.startMs;
  const char* reason = nullptr;
  if (size < minSize) reason = "piccolo";
  else if (s.peakMove < minPeak) reason = "lento";
  if (reason) {
    protocol::sendGesture("scartato", reason, ms, size, s.peakMove);
    return;
  }
  const float degrees = atan2f(-s.angle[1], s.angle[0]) * 180.0f / PI;  // 0 = destra, 90 = su.
  const char* detail = DIRECTIONS[(static_cast<int>(lroundf(degrees / 45.0f)) + 8) % 8];
  const float dir[2] = {s.angle[0], s.angle[1]};
  if (lastFlick.valid && s.startMs - lastFlick.endMs < RETURN_MS &&
      dir[0] * lastFlick.dir[0] + dir[1] * lastFlick.dir[1] < -0.7f * size * hypotf(lastFlick.dir[0], lastFlick.dir[1])) {
    protocol::sendGesture("ritorno", detail, ms, size, s.peakMove);
    lastFlick.valid = false;
    return;
  }
  protocol::sendGesture("scatto", detail, ms, size, s.peakMove);
  lastFlick = {true, {dir[0], dir[1]}, s.endMs};
}

static void closeStroke(uint32_t now) {
  inStroke = false;
  current.endMs = now;
  if (fabsf(current.angle[2]) >= hypotf(current.angle[0], current.angle[1])) {
    classifyRoll(current);
  } else {
    classifyFlick(current);
  }
}

void update(const hand_frame::Velocity& v, float dt, uint32_t now) {
  // Nessun mezzo giro opposto in tempo: quello in attesa era un gesto a se'.
  if (pendingRoll && !inStroke && now - pending.endMs >= params::get(params::FLIP_RET_MS)) flushPending();

  const float hand[3] = {v.x, v.y, v.roll};
  if (norm3(hand) <= GESTURE_MOVE_DPS) {
    if (inStroke) closeStroke(now);
    return;
  }
  if (inStroke && norm3(current.angle) > 1.0f && dot3(hand, current.angle) < 0) closeStroke(now);  // Inversione.
  if (!inStroke) {
    current = Stroke();
    current.startMs = now;
    inStroke = true;
  }
  for (int a = 0; a < 3; ++a) current.angle[a] += hand[a] * dt;
  current.peakMove = fmaxf(current.peakMove, hypotf(hand[0], hand[1]));
  current.peakRoll = fmaxf(current.peakRoll, fabsf(hand[2]));
}

void reset() {
  flushPending();  // Il mezzo giro e' avvenuto prima della pausa: vale comunque.
  inStroke = false;
}

}  // namespace motion_gestures
