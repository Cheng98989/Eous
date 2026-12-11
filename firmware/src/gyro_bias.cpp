#include "gyro_bias.h"

#include <Arduino.h>
#include <math.h>

#include "config.h"
#include "mpu6050.h"
#include "params.h"
#include "protocol.h"

namespace gyro_bias {

// Riconoscimento del sensore fermo, usato per misurare l'offset del giroscopio.
constexpr uint16_t STILL_SAMPLES = 200;      // Una finestra dura un secondo.
constexpr float STILL_SPREAD_DPS = 2.0f;     // Da fermo massimo e minimo distano meno di cosi' (solo rumore).
constexpr float STILL_AGREE_DPS = 0.3f;      // Due finestre ferme di fila devono dare la stessa media.
constexpr float MAX_BIAS_DPS = 20.0f;        // Offset massimo dichiarato dal costruttore del sensore.
constexpr float BIAS_STORE_DPS = 0.2f;       // Sotto questa variazione non si riscrive la memoria flash.

// Raccoglie campioni del giroscopio per capire se il sensore e' fermo: da fermo
// la distanza tra il valore piu' alto e il piu' basso di ogni asse e' solo rumore.
struct StillWindow {
  int32_t sum[3];
  int16_t low[3], high[3];
  uint16_t count;

  StillWindow() { clear(); }

  void clear() {
    count = 0;
    for (int a = 0; a < 3; ++a) {
      sum[a] = 0;
      low[a] = INT16_MAX;
      high[a] = INT16_MIN;
    }
  }

  void add(const int16_t gyro[3]) {
    for (int a = 0; a < 3; ++a) {
      sum[a] += gyro[a];
      if (gyro[a] < low[a]) low[a] = gyro[a];
      if (gyro[a] > high[a]) high[a] = gyro[a];
    }
    ++count;
  }

  float mean(int a) const { return sum[a] / (count * mpu6050::LSB_PER_DPS); }

  bool still() const {
    for (int a = 0; a < 3; ++a) {
      if (high[a] - low[a] > STILL_SPREAD_DPS * mpu6050::LSB_PER_DPS) return false;
      if (fabsf(mean(a)) > MAX_BIAS_DPS) return false;  // Rotazione costante, non offset.
    }
    return count > 0;
  }
};

// Adotta un nuovo offset, avvisa il PC e aggiorna la copia in memoria flash.
static void apply(const float bias[3]) {
  bool changed = false, store = false;
  for (int a = 0; a < 3; ++a) {
    if (fabsf(bias[a] - params::bias(a)) > 0.02f) changed = true;
    // Il confronto con NAN e' sempre falso: la prima volta si salva comunque.
    if (!(fabsf(bias[a] - params::storedBias(a)) <= BIAS_STORE_DPS)) store = true;
  }
  if (!changed && !store) return;
  params::setBias(bias);
  protocol::sendBias(bias);
  if (store) params::storeBias(bias);
}

bool calibrate() {
  StillWindow window;
  for (int attempt = 0; attempt < 3 && !window.still(); ++attempt) {
    Serial.println("[MPU] calibrazione: tieni FERMO il sensore...");
    window.clear();
    for (unsigned i = 0; i < STILL_SAMPLES; ++i) {
      int16_t raw[6];
      if (mpu6050::read(raw)) window.add(raw + 3);
      delay(SAMPLE_MS);
    }
    if (window.count < STILL_SAMPLES * 9 / 10) {
      Serial.println("[MPU] calibrazione fallita: funzionano solo i pulsanti. Controlla il sensore e riavvia.");
      return false;
    }
  }

  const float measured[3] = {window.mean(0), window.mean(1), window.mean(2)};
  if (window.still()) {
    apply(measured);
    Serial.print("[MPU] pronto, offset misurato");
  } else if (params::hasStoredBias()) {
    // I parametri contengono gia' la copia letta dalla memoria flash.
    Serial.print("[MPU] il sensore si muove: uso l'ultimo offset salvato");
  } else {
    params::setBias(measured);
    Serial.print("[MPU] il sensore si muove: offset provvisorio");
  }
  Serial.printf(" X=%.2f Y=%.2f Z=%.2f gradi/s\n", params::bias(0), params::bias(1), params::bias(2));
  return true;
}

// Offset automatico: se per due secondi consecutivi il sensore e' fermo e le due
// medie coincidono, quella media e' il nuovo offset. Con il dispositivo indossato
// succede quando la mano e' appoggiata, non mentre e' sospesa in aria.
void track(const int16_t gyro[3]) {
  static StillWindow window;
  static float previous[3] = {0, 0, 0};
  static bool previousStill = false;
  window.add(gyro);
  if (window.count < STILL_SAMPLES) return;

  const bool still = window.still();
  bool agree = still && previousStill;
  float bias[3];
  for (int a = 0; a < 3; ++a) {
    const float mean = window.mean(a);
    if (fabsf(mean - previous[a]) > STILL_AGREE_DPS) agree = false;
    bias[a] = (mean + previous[a]) / 2;
    previous[a] = mean;
  }
  previousStill = still;
  window.clear();
  if (agree) apply(bias);
}

}  // namespace gyro_bias
