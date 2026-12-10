#pragma once

#include <math.h>

// Operazioni su vettori di tre componenti, usate da hand_frame e motion_gestures.
inline float dot3(const float a[3], const float b[3]) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }
inline float norm3(const float a[3]) { return sqrtf(dot3(a, a)); }
