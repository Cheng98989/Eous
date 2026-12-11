#include "hand_frame.h"

#include <math.h>

#include "mpu6050.h"
#include "params.h"
#include "vec3.h"

namespace hand_frame {

Velocity fromRaw(const int16_t gyro[3]) {
  float g[3];  // Velocita' angolare in gradi/s, senza offset.
  for (int a = 0; a < 3; ++a) g[a] = gyro[a] / mpu6050::LSB_PER_DPS - params::bias(a);
  const float xRow[3] = {params::get(params::X_GX), params::get(params::X_GY), params::get(params::X_GZ)};
  const float yRow[3] = {params::get(params::Y_GX), params::get(params::Y_GY), params::get(params::Y_GZ)};

  Velocity v;
  v.x = dot3(xRow, g);
  v.y = dot3(yRow, g);
  v.speed = sqrtf(v.x * v.x + v.y * v.y);

  // Per i gesti serve anche la rotazione della mano su se stessa: e' quella
  // attorno all'asse perpendicolare ai due del cursore (prodotto vettoriale),
  // che punta verso le dita. Positiva = oraria vista dal polso.
  const float axis[3] = {xRow[1] * yRow[2] - xRow[2] * yRow[1],
                         xRow[2] * yRow[0] - xRow[0] * yRow[2],
                         xRow[0] * yRow[1] - xRow[1] * yRow[0]};
  const float axisLength = norm3(axis);
  v.roll = axisLength > 0 ? dot3(axis, g) / axisLength : 0.0f;
  return v;
}

}  // namespace hand_frame
