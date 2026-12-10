#include "params.h"

#include <Preferences.h>
#include <math.h>
#include <string.h>

namespace params {

Param all[COUNT] = {
    {"sens", 10.0f},     // Pixel per grado di rotazione.
    {"deadzone", 1.0f},  // Gradi/s ignorati a riposo.
    {"acc_lo", 50.0f},   // Sotto questa velocita' (gradi/s) nessuna accelerazione.
    {"acc_hi", 400.0f},  // Da questa velocita' in su l'accelerazione e' massima.
    {"acc_max", 1.0f},   // Moltiplicatore massimo; 1 = accelerazione spenta.
    {"filt_hz", 3.0f},   // Filtro: frequenza di taglio a mano ferma, in Hz; 0 = filtro spento.
    {"filt_beta", 0.1f}, // Filtro: di quanti Hz sale il taglio per ogni grado/s di velocita'.
    {"scroll", 0.3f},    // Scorrimento: scatti di rotella per grado di movimento; negativo = verso invertito.
    {"click_ms", 120.0f},// Il cursore resta fermo per questo tempo dopo ogni pressione o rilascio di un pulsante.
    {"autobias", 1.0f},  // 1 = l'offset si corregge da solo quando il sensore resta fermo.
    {"hold_ms", 400.0f}, // Pad: chiuso piu' a lungo di cosi' diventa "tenuto".
    {"dbl_ms", 250.0f},  // Pad: pausa massima tra due tocchi di un doppio tocco.
    {"g_peak", 150.0f},  // Gesti: velocita' di picco minima di un tratto, gradi/s.
    {"g_angle", 15.0f},  // Scatto: ampiezza minima, gradi.
    {"flip_deg", 90.0f}, // Rotazione rapida: ampiezza minima, gradi.
    {"flip_ms", 400.0f}, // Rotazione rapida: durata massima, millisecondi.
    {"shake_n", 3.0f},   // Scossa: tratti veloci minimi in direzioni alternate.
    // Cursore X = x_gx*gx + x_gy*gy + x_gz*gz (positivo = destra);
    // cursore Y = y_gx*gx + y_gy*gy + y_gz*gz (positivo = giu').
    {"x_gx", 0.0f}, {"x_gy", 0.0f}, {"x_gz", -1.0f},
    {"y_gx", -1.0f}, {"y_gy", 0.0f}, {"y_gz", 0.0f},
    {"bias_x", 0.0f}, {"bias_y", 0.0f}, {"bias_z", 0.0f},  // Offset a riposo, gradi/s.
};

static Preferences prefs;
static float stored[3] = {NAN, NAN, NAN};  // Copia dell'offset nella memoria flash; NAN = mai salvata.

Param* find(const char* name) {
  for (Param& p : all) {
    if (strcmp(p.name, name) == 0) return &p;
  }
  return nullptr;
}

void load() {
  prefs.begin("eous");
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
