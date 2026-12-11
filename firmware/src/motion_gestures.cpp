#include "motion_gestures.h"

#include <Arduino.h>
#include <math.h>

#include "params.h"
#include "protocol.h"
#include "vec3.h"

namespace motion_gestures {

constexpr float GESTURE_MOVE_DPS = 25.0f;  // Sopra questa velocita' la mano si sta muovendo.
constexpr uint32_t QUIET_MS = 120;         // Ferma per questo tempo = movimento finito.
constexpr uint32_t DECIDE_MS = 300;        // Dopo il primo tratto veloce si decide entro questo tempo.
constexpr uint32_t RETURN_MS = 400;        // Un gesto opposto entro questo tempo e' la mano che torna indietro.

// La velocita' angolare, nel riferimento della mano, viene divisa in tratti. Un
// tratto inizia quando la mano supera GESTURE_MOVE_DPS e finisce quando rallenta
// o inverte la direzione. I tratti di un movimento, fino alla pausa successiva,
// sono il piccolo buffer su cui si decide: il primo tratto veloce dice direzione
// e tipo, piu' tratti veloci avanti e indietro sono una scossa.
struct Stroke {
  float angle[3] = {0, 0, 0};        // Gradi: cursore X (destra), cursore Y (giu'), rotazione (oraria vista dal polso).
  float peakMove = 0, peakRoll = 0;  // Velocita' massime, gradi/s.
  uint32_t startMs = 0, endMs = 0;
};

struct MotionState {
  bool moving = false, inStroke = false, haveFirst = false, haveLast = false;
  bool decided = false, shook = false;
  Stroke current, first, last, strongest;  // In corso, primo veloce, ultimo veloce, il piu' veloce in assoluto.
  uint8_t run = 0;                         // Tratti veloci consecutivi in direzioni opposte.
  float peak = 0;                          // Velocita' massima dell'intero movimento.
  uint32_t startMs = 0, activeMs = 0;
};

static MotionState motion;

// Ultimo gesto inviato, per riconoscere la mano che torna alla posizione di partenza.
static struct {
  bool valid = false, roll = false;
  float dir[2] = {0, 0};
  uint32_t endMs = 0;
} lastGesture;

static const char* const DIRECTIONS[8] = {"destra", "su_destra", "su", "su_sinistra",
                                          "sinistra", "giu_sinistra", "giu", "giu_destra"};

static float strokePeak(const Stroke& s) { return fmaxf(s.peakMove, s.peakRoll); }

static void classify(const Stroke& s) {
  const float move = hypotf(s.angle[0], s.angle[1]), roll = s.angle[2];
  const uint32_t ms = s.endMs - s.startMs;
  const bool isRoll = fabsf(roll) >= move;
  const float size = isRoll ? fabsf(roll) : move;
  const float peak = isRoll ? s.peakRoll : s.peakMove;
  const char* reason = nullptr;
  if (isRoll && size < params::get(params::FLIP_DEG)) reason = "rotazione_piccola";
  else if (isRoll && ms > params::get(params::FLIP_MS)) reason = "rotazione_lenta";
  else if (!isRoll && size < params::get(params::G_ANGLE)) reason = "piccolo";
  else if (!isRoll && peak < params::get(params::G_PEAK)) reason = "lento";
  if (reason) {
    protocol::sendGesture("scartato", reason, ms, size, peak);
    return;
  }

  const char* detail;
  if (isRoll) {
    detail = roll > 0 ? "oraria" : "antioraria";
  } else {
    const float degrees = atan2f(-s.angle[1], s.angle[0]) * 180.0f / PI;  // 0 = destra, 90 = su.
    detail = DIRECTIONS[(static_cast<int>(lroundf(degrees / 45.0f)) + 8) % 8];
  }
  const float dir[2] = {isRoll ? roll : s.angle[0], isRoll ? 0.0f : s.angle[1]};
  if (lastGesture.valid && lastGesture.roll == isRoll && s.startMs - lastGesture.endMs < RETURN_MS) {
    const float along = dir[0] * lastGesture.dir[0] + dir[1] * lastGesture.dir[1];
    if (along < -0.7f * hypotf(dir[0], dir[1]) * hypotf(lastGesture.dir[0], lastGesture.dir[1])) {
      protocol::sendGesture("ritorno", detail, ms, size, peak);
      lastGesture.valid = false;
      return;
    }
  }
  protocol::sendGesture(isRoll ? "rotazione" : "scatto", detail, ms, size, peak);
  lastGesture.valid = true;
  lastGesture.roll = isRoll;
  lastGesture.dir[0] = dir[0];
  lastGesture.dir[1] = dir[1];
  lastGesture.endMs = s.endMs;
}

static void closeStroke(uint32_t now) {
  Stroke& s = motion.current;
  motion.inStroke = false;
  s.endMs = now;
  if (strokePeak(s) > strokePeak(motion.strongest)) motion.strongest = s;
  if (strokePeak(s) < params::get(params::G_PEAK)) return;  // Tratto lento: non e' un gesto.
  motion.run = motion.haveLast && dot3(motion.last.angle, s.angle) < 0 ? motion.run + 1 : 1;
  motion.last = s;
  motion.haveLast = true;
  if (!motion.haveFirst) {
    motion.first = s;
    motion.haveFirst = true;
  }
  if (!motion.shook && motion.run >= params::get(params::SHAKE_N)) {
    motion.shook = motion.decided = true;
    char count[4];
    snprintf(count, sizeof(count), "%u", motion.run);
    protocol::sendGesture("scossa", count, now - motion.startMs, 0, motion.peak);
    lastGesture.valid = false;
  }
}

void update(const hand_frame::Velocity& v, float dt, uint32_t now) {
  const float hand[3] = {v.x, v.y, v.roll};
  const float speed = norm3(hand);
  if (speed > GESTURE_MOVE_DPS) {
    if (!motion.moving) {
      motion = MotionState();
      motion.moving = true;
      motion.startMs = now;
    }
    motion.activeMs = now;
    motion.peak = fmaxf(motion.peak, speed);
    Stroke& s = motion.current;
    if (motion.inStroke && norm3(s.angle) > 2.0f && dot3(hand, s.angle) < 0) closeStroke(now);  // Inversione.
    if (!motion.inStroke) {
      s = Stroke();
      s.startMs = now;
      motion.inStroke = true;
    }
    for (int a = 0; a < 3; ++a) s.angle[a] += hand[a] * dt;
    s.peakMove = fmaxf(s.peakMove, hypotf(hand[0], hand[1]));
    s.peakRoll = fmaxf(s.peakRoll, fabsf(hand[2]));
  } else if (motion.inStroke) {
    closeStroke(now);
  }
  if (!motion.moving) return;

  const bool ended = now - motion.activeMs >= QUIET_MS;
  if (motion.haveFirst && !motion.decided && (ended || now - motion.first.endMs >= DECIDE_MS)) {
    motion.decided = true;
    classify(motion.first);
  }
  if (!ended) return;
  motion.moving = false;
  // Nessun tratto abbastanza veloce, ma poco ci manca: lo si segnala per aiutare a regolare g_peak.
  if (!motion.haveFirst && motion.peak >= 0.6f * params::get(params::G_PEAK)) {
    const Stroke& s = motion.strongest;
    protocol::sendGesture("scartato", "lento", s.endMs - s.startMs,
                          fmaxf(hypotf(s.angle[0], s.angle[1]), fabsf(s.angle[2])), motion.peak);
  }
}

void reset() { motion = MotionState(); }

}  // namespace motion_gestures
