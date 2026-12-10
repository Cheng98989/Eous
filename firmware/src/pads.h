#pragma once

#include <stdint.h>

// Pad delle dita, con antirimbalzo. Nei messaggi verso il PC le dita si chiamano
// per nome, nello stesso ordine dei pad; nelle maschere il bit i e' il pad i.
namespace pads {

struct Button {
  uint8_t pin;
  bool raw = false;
  bool pressed = false;    // Stato dopo l'antirimbalzo.
  uint32_t changedAt = 0;  // Ultimo cambiamento della lettura grezza.

  void begin();
  void update(uint32_t now);
};

constexpr uint8_t COUNT = 4;
extern Button all[COUNT];
extern const char* const NAMES[COUNT];

// La funzione di ogni dito dipende solo da questi riferimenti: per scambiare due
// funzioni basta scambiare gli indici in pads.cpp, senza toccare collegamenti e nomi.
extern Button& left;   // Indice: clic sinistro.
extern Button& right;  // Medio: clic destro.
extern Button& wheel;  // Anulare: rotella.
extern Button& pause;  // Mignolo: pausa.

void begin();
void update(uint32_t now);
uint8_t mask();  // Pad chiusi in questo momento.

}  // namespace pads
