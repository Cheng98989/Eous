#include "commands.h"

#include <Arduino.h>
#include <math.h>
#include <string.h>

#include "config.h"
#include "glove.h"
#include "mpu6050.h"
#include "params.h"
#include "protocol.h"

namespace commands {

static void handle(const char* line) {
  char name[16];
  float value = 0;
  int on;
  if (strcmp(line, "get") == 0) {
    Serial.printf("I,protocol,%u\nI,lsb_per_dps,%.1f\nI,lsb_per_g,%.0f\nI,send_ms,%u\nI,paused,%d\n",
                  protocol::VERSION, mpu6050::LSB_PER_DPS, mpu6050::LSB_PER_G,
                  static_cast<unsigned>(SEND_MS), glove::isPaused());
    for (const params::Param& p : params::all) Serial.printf("P,%s,%.5f\n", p.name, p.value);
  } else if (sscanf(line, "set %15s %f", name, &value) == 2) {
    params::Param* found = params::find(name);
    if (!found || !isfinite(value)) {
      Serial.println("ERR parametro o valore non valido");
      return;
    }
    found->value = value;
  } else if (sscanf(line, "stream %d", &on) == 1) {
    protocol::setStreaming(on != 0);
  } else if (strcmp(line, "save") == 0) {
    params::save();
  } else if (strcmp(line, "reset") == 0) {
    params::reset();
  } else {
    Serial.println("ERR comando sconosciuto");
    return;
  }
  Serial.println("OK");
}

void poll() {
  static char line[48];
  static size_t length = 0;
  while (Serial.available()) {
    const char c = static_cast<char>(Serial.read());
    if (c == '\r') continue;
    if (c != '\n') {
      if (length < sizeof(line) - 1) line[length++] = c;
      continue;
    }
    line[length] = '\0';
    length = 0;
    if (line[0] != '\0') handle(line);
  }
}

}  // namespace commands
