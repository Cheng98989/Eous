#pragma once

// Parametri regolabili via seriale senza ricompilare. Il comando "save" scrive
// nella memoria flash quelli fino a SAVED; l'offset del giroscopio cambia con la
// temperatura, quindi il firmware lo rimisura da solo (gyro_bias) e ne salva una
// copia da usare quando all'avvio il sensore non e' fermo.
namespace params {

enum Id {
  SENS, DEADZONE, ACC_LO, ACC_HI, ACC_MAX,
  FILT_HZ, FILT_BETA, SCROLL, CLICK_MS, AUTOBIAS,
  HOLD_MS, DBL_MS, G_PEAK, G_ANGLE, FLIP_DEG, FLIP_PEAK, FLIP_MS, FLIP_RET_MS,
  X_GX, X_GY, X_GZ, Y_GX, Y_GY, Y_GZ,
  SAVED,
  BIAS_X = SAVED, BIAS_Y, BIAS_Z,
  COUNT
};

struct Param {
  const char* name;
  float initial;
  float value = 0;
};

extern Param all[COUNT];

inline float get(Id id) { return all[id].value; }
inline float bias(int axis) { return all[BIAS_X + axis].value; }

Param* find(const char* name);  // nullptr se il nome non esiste.
void load();                    // Valori salvati in memoria flash, o quelli iniziali.
void save();                    // Salva i parametri fino a SAVED.
void reset();                   // Cancella la memoria flash e torna ai valori iniziali.

// Offset del giroscopio, in gradi/s.
void setBias(const float bias[3]);    // Solo in uso, senza salvarlo.
void storeBias(const float bias[3]);  // Copia nella memoria flash.
float storedBias(int axis);           // NAN = mai salvato.
bool hasStoredBias();

}  // namespace params
