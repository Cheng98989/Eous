#pragma once

#include <stdint.h>

#include "hand_frame.h"

// Dal movimento della mano a pixel e scatti di rotella: zona morta, accelerazione,
// filtro e frazioni non ancora inviate. Il report parte ogni SAMPLES_PER_REPORT letture.
namespace pointer {

void move(const hand_frame::Velocity& v, float dt);    // Il cursore segue la mano.
void freeze();                                         // Cursore bloccato: scarta il ritardo del filtro.
void scroll(const hand_frame::Velocity& v, float dt);  // La mano scorre invece di muovere il cursore.
void stopScroll();
void clear();  // Sensore non disponibile: scarta tutto il movimento in sospeso.

// Gradi percorsi dalla mano durante lo scorrimento, da resetScrollTravel().
float scrollTravel();
void resetScrollTravel();

struct Report {
  int8_t dx, dy, wheel, pan;
};

// Parte intera del movimento accumulato, da inviare nel report mouse.
Report take();

}  // namespace pointer
