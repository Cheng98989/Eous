#pragma once

#include <stdint.h>

#include "hand_frame.h"

// Gesti di movimento della mano, inviati al PC: scatto, rotazione, scossa,
// ritorno e scartato. Il riconoscimento non tocca il cursore.
namespace motion_gestures {

void update(const hand_frame::Velocity& v, float dt, uint32_t now);

// Dimentica il movimento in corso: in pausa e durante lo scorrimento la mano si
// muove liberamente.
void reset();

}  // namespace motion_gestures
