#pragma once

#include <stdint.h>

// Offset del giroscopio: il valore che misura da fermo, da sottrarre a ogni lettura.
// Il risultato sta nei parametri bias_x, bias_y e bias_z.
namespace gyro_bias {

// All'avvio: misura l'offset tenendo il sensore fermo. Se il sensore si muove usa
// l'ultimo offset salvato. false se il sensore non risponde.
bool calibrate();

// A ogni lettura: se il sensore resta fermo abbastanza a lungo, aggiorna l'offset.
void track(const int16_t gyro[3]);

}  // namespace gyro_bias
