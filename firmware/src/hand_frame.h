#pragma once

#include <stdint.h>

// Passa dal riferimento del sensore a quello della mano, usando la mappa degli
// assi nei parametri x_g* e y_g* e togliendo l'offset del giroscopio.
namespace hand_frame {

// Velocita' angolare della mano, in gradi/s.
struct Velocity {
  float x;      // Cursore X, positivo = destra.
  float y;      // Cursore Y, positivo = giu'.
  float roll;   // Rotazione della mano su se stessa, positiva = oraria vista dal polso.
  float speed;  // Velocita' nel piano del cursore, da x e y.
};

Velocity fromRaw(const int16_t gyro[3]);

}  // namespace hand_frame
