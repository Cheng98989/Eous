#include "pointer.h"

#include <Arduino.h>
#include <math.h>

#include "params.h"

namespace pointer {

static float remainderX = 0, remainderY = 0;  // Frazioni di pixel non ancora inviate.
static float scrollX = 0, scrollY = 0;        // Frazioni di scatti di rotella non ancora inviate.
static float travel = 0;                      // Gradi percorsi dalla mano da quando l'anulare e' chiuso.

// Accelerazione del cursore: il guadagno resta 1 fino ad acc_lo, sale in linea
// retta fino ad acc_max tra acc_lo e acc_hi, poi resta costante.
static float accelGain(float speed) {
  const float lo = params::get(params::ACC_LO);
  const float hi = params::get(params::ACC_HI);
  if (hi <= lo) return speed < lo ? 1.0f : params::get(params::ACC_MAX);
  const float t = constrain((speed - lo) / (hi - lo), 0.0f, 1.0f);
  return 1.0f + (params::get(params::ACC_MAX) - 1.0f) * t;
}

// Filtro "One Euro": un passa-basso la cui frequenza di taglio sale con la
// velocita' della mano. Mano lenta = molto smorzamento (via il tremolio), mano
// veloce = quasi nessun ritardo. Lavora sulla posizione e non sulla velocita':
// "lag" sono i pixel che il cursore deve ancora recuperare, e a ogni passo ne
// esce una frazione. Cosi' il movimento arriva in ritardo ma arriva tutto.
static float lagX = 0, lagY = 0;

static void smooth(float& stepX, float& stepY, float speed, float dt) {
  lagX += stepX;
  lagY += stepY;
  float alpha = 1.0f;  // Filtro spento: esce tutto subito.
  if (params::get(params::FILT_HZ) > 0) {
    const float cutoff = params::get(params::FILT_HZ) + fabsf(params::get(params::FILT_BETA)) * speed;
    // Passa-basso del primo ordine: alpha = dt / (dt + costante di tempo).
    alpha = dt / (dt + 1.0f / (2.0f * PI * cutoff));
  }
  stepX = alpha * lagX;
  stepY = alpha * lagY;
  lagX -= stepX;
  lagY -= stepY;
}

void move(const hand_frame::Velocity& v, float dt) {
  float stepX = 0, stepY = 0;
  // La zona morta guarda la velocita' complessiva e non i singoli assi: cosi'
  // un movimento obliquo lento non perde una delle due componenti.
  if (v.speed >= params::get(params::DEADZONE)) {
    // gradi/s * secondi = gradi; gradi * (pixel per grado) = pixel.
    const float pixelsPerDps = dt * params::get(params::SENS) * accelGain(v.speed);
    stepX = v.x * pixelsPerDps;
    stepY = v.y * pixelsPerDps;
  }
  smooth(stepX, stepY, v.speed, dt);
  remainderX += stepX;
  remainderY += stepY;
}

void freeze() { lagX = lagY = 0; }

void scroll(const hand_frame::Velocity& v, float dt) {
  // Ogni grado di movimento vale "scroll" scatti: mano in su = scorre verso l'alto.
  travel += v.speed * dt;
  if (v.speed >= params::get(params::DEADZONE)) {
    scrollX += v.x * dt * params::get(params::SCROLL);
    scrollY -= v.y * dt * params::get(params::SCROLL);
  }
}

void stopScroll() { scrollX = scrollY = 0; }

void clear() { remainderX = remainderY = lagX = lagY = scrollX = scrollY = 0; }

float scrollTravel() { return travel; }

void resetScrollTravel() { travel = 0; }

// Restituisce la parte intera da inviare e lascia in acc la frazione, cosi' un
// movimento lento non si perde per l'arrotondamento. Oltre il limite del report
// (+-127) l'eccesso viene scartato: altrimenti il cursore continuerebbe a
// muoversi dopo che la mano si e' fermata.
static int8_t takeWhole(float& acc) {
  const float capped = constrain(acc, -127.0f, 127.0f);
  const int8_t whole = static_cast<int8_t>(capped);
  acc = capped == acc ? acc - whole : 0.0f;
  return whole;
}

Report take() {
  Report r;
  r.dx = takeWhole(remainderX);
  r.dy = takeWhole(remainderY);
  r.wheel = takeWhole(scrollY);
  r.pan = takeWhole(scrollX);
  return r;
}

}  // namespace pointer
