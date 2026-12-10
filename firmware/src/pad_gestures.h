#pragma once

#include <stdint.h>

// Gesti dei pad, inviati al PC: tocco, doppio tocco, tenuto, rilascio e combinazioni.
namespace pad_gestures {

void update(uint32_t now);

}  // namespace pad_gestures
