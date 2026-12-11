#pragma once

#include <stdint.h>

// Funzioni fisse del guanto che non sono semplici pulsanti: la pausa del mignolo
// e il clic centrale dell'anulare. Indice e medio sono i clic, letti in main.cpp.
namespace glove {

void update(uint32_t now);
bool isPaused();

// true una sola volta dopo un tocco dell'anulare: il clic centrale resta premuto
// per un report e viene rilasciato nel successivo.
bool takeMiddleClick();

}  // namespace glove
