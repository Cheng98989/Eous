#include "params.h"

#include <Preferences.h>
#include <math.h>
#include <string.h>

namespace params {

Param all[COUNT] = {
    {"sens", 20.0f},     // Pixel per grado di rotazione.
    {"deadzone", 0.5f},  // Gradi/s ignorati a riposo.
    {"acc_lo", 25.0f},   // Sotto questa velocita' (gradi/s) nessuna accelerazione.
    {"acc_hi", 200.0f},  // Da questa velocita' in su l'accelerazione e' massima.
    {"acc_max", 1.0f},   // Moltiplicatore massimo; 1 = accelerazione spenta.
    {"filt_hz", 3.0f},   // Filtro: frequenza di taglio a mano ferma, in Hz; 0 = filtro spento.
    {"filt_beta", 0.2f}, // Filtro: di quanti Hz sale il taglio per ogni grado/s di velocita'.
    {"scroll", 0.6f},    // Scorrimento: scatti di rotella per grado di movimento; negativo = verso invertito.
    {"click_ms", 120.0f},// Il cursore resta fermo per questo tempo dopo ogni pressione o rilascio di un pulsante.
    {"autobias", 1.0f},  // 1 = l'offset si corregge da solo quando il sensore resta fermo.
    {"hold_ms", 400.0f}, // Pad: chiuso piu' a lungo di cosi' diventa "tenuto".
    {"dbl_ms", 250.0f},  // Pad: pausa massima tra due tocchi di un doppio tocco.
    {"g_peak", 75.0f},   // Scatto: velocita' di picco minima, gradi/s.
    {"g_angle", 7.5f},   // Scatto: ampiezza minima, gradi.
    {"flip_deg", 120.0f},     // Rotazione: ampiezza minima, gradi.
    {"flip_peak", 300.0f},    // Rotazione: velocita' di picco minima, gradi/s.
    {"flip_ms", 1500.0f},     // Rotazione: durata massima, millisecondi (solo un limite largo).
    {"flip_ret_ms", 1000.0f}, // Rotazione opposta entro questo tempo = la mano che torna: ignorata.
    // Cursore X = x_gx*gx + x_gy*gy + x_gz*gz (positivo = destra);
    // cursore Y = y_gx*gx + y_gy*gy + y_gz*gz (positivo = giu').
    {"x_gx", 0.0f}, {"x_gy", 0.0f}, {"x_gz", -1.0f},
    {"y_gx", -1.0f}, {"y_gy", 0.0f}, {"y_gz", 0.0f},
    {"bias_x", 0.0f}, {"bias_y", 0.0f}, {"bias_z", 0.0f},  // Offset a riposo, gradi/s.
};

static Preferences prefs;
static float stored[3] = {NAN, NAN, NAN};  // Copia dell'offset nella memoria flash; NAN = mai salvata.

// Fino alla versione 1 il firmware leggeva il giroscopio a +-1000 gradi/s ma lo
// convertiva come se fosse a +-2000: ogni velocita' e ogni angolo valevano il
// doppio del vero. I valori salvati con quell'errore vengono convertiti una volta
// sola, cosi' il guanto si comporta come prima. Le chiavi tolte o cambiate di
// significato vengono cancellate.
constexpr int STORAGE_VERSION = 2;
static const struct {
  const char* name;
  float factor;  // 0 = cancella la chiave.
} MIGRATE_V2[] = {
    {"sens", 2.0f}, {"deadzone", 0.5f}, {"acc_lo", 0.5f}, {"acc_hi", 0.5f},
    {"filt_beta", 2.0f}, {"scroll", 2.0f}, {"g_peak", 0.5f}, {"g_angle", 0.5f},
    {"bias_x", 0.5f}, {"bias_y", 0.5f}, {"bias_z", 0.5f},
    {"flip_deg", 0}, {"flip_ms", 0}, {"shake_n", 0},
};

static void migrate() {
  if (prefs.getInt("version", 1) >= STORAGE_VERSION) return;
  for (const auto& m : MIGRATE_V2) {
    if (!prefs.isKey(m.name)) continue;
    if (m.factor == 0) {
      prefs.remove(m.name);
    } else {
      prefs.putFloat(m.name, prefs.getFloat(m.name, 0) * m.factor);
    }
  }
  prefs.putInt("version", STORAGE_VERSION);
}

Param* find(const char* name) {
  for (Param& p : all) {
    if (strcmp(p.name, name) == 0) return &p;
  }
  return nullptr;
}

void load() {
  prefs.begin("eous");
  migrate();
  for (Param& p : all) {
    p.value = prefs.isKey(p.name) ? prefs.getFloat(p.name, p.initial) : p.initial;
  }
  if (prefs.isKey(all[BIAS_X].name)) {
    for (int a = 0; a < 3; ++a) stored[a] = all[BIAS_X + a].value;
  }
}

void save() {
  for (int i = 0; i < SAVED; ++i) prefs.putFloat(all[i].name, all[i].value);
}

void reset() {
  prefs.clear();
  prefs.putInt("version", STORAGE_VERSION);
  for (int i = 0; i < SAVED; ++i) all[i].value = all[i].initial;
  for (float& s : stored) s = NAN;
}

void setBias(const float bias[3]) {
  for (int a = 0; a < 3; ++a) all[BIAS_X + a].value = bias[a];
}

void storeBias(const float bias[3]) {
  for (int a = 0; a < 3; ++a) {
    prefs.putFloat(all[BIAS_X + a].name, bias[a]);
    stored[a] = bias[a];
  }
}

float storedBias(int axis) { return stored[axis]; }

bool hasStoredBias() { return !isnan(stored[0]); }

}  // namespace params
