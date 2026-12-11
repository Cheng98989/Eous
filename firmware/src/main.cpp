#include <Arduino.h>

#include "ble_mouse.h"
#include "commands.h"
#include "config.h"
#include "glove.h"
#include "gyro_bias.h"
#include "hand_frame.h"
#include "motion_gestures.h"
#include "mpu6050.h"
#include "pad_gestures.h"
#include "pads.h"
#include "params.h"
#include "pointer.h"
#include "protocol.h"

// Eous: mouse BLE HID. Il computer usa il proprio supporto mouse Bluetooth.
// Questo file collega i moduli e fissa il ritmo: le letture del sensore, i report
// mouse e i messaggi verso il PC. Collegamenti e costanti: config.h.
// Protocollo verso il PC (USB seriale): docs/protocollo.md. Strumenti: tools/eous_tune.py e tools/eous_gui.py.

static bool mpuReady = false;

// Elabora una lettura del sensore: gesti di movimento, scorrimento e pixel da inviare.
static void processSample(const int16_t raw[6], float dt, bool frozen, bool scrolling, bool gestures) {
  if (params::get(params::AUTOBIAS) != 0) gyro_bias::track(raw + 3);
  const hand_frame::Velocity v = hand_frame::fromRaw(raw + 3);

  if (gestures) {
    motion_gestures::update(v, dt, millis());
  } else {
    motion_gestures::reset();
  }

  if (scrolling) {
    pointer::scroll(v, dt);
  } else {
    pointer::stopScroll();
  }

  if (frozen) {
    pointer::freeze();
  } else {
    pointer::move(v, dt);
  }
}

void setup() {
  Serial.begin(115200);
  pads::begin();
  delay(1000);
  Serial.println("\n=== Eous Mouse: indice clic sinistro, medio clic destro, anulare rotella, mignolo pausa ===");
  params::load();
  mpuReady = mpu6050::begin() && gyro_bias::calibrate();
  ble_mouse::begin();
}

void loop() {
  const uint32_t now = millis();
  pads::update(now);
  protocol::sendTouches(now);
  glove::update(now);
  pad_gestures::update(now);
  commands::poll();

  // Cadenza: un passo ogni SAMPLE_MS. Sommare il periodo invece di ripartire da
  // "adesso" tiene esatta la frequenza media anche se un passo arriva in ritardo.
  static uint32_t tickUs = micros();
  static uint32_t lastSampleUs = tickUs;
  const uint32_t nowUs = micros();
  if (nowUs - tickUs < SAMPLE_MS * 1000) {
    delay(1);
    return;
  }
  tickUs += SAMPLE_MS * 1000;
  if (nowUs - tickUs > 4 * SAMPLE_MS * 1000) tickUs = nowUs;  // Dopo una pausa lunga non rincorre.

  // Il cursore resta fermo in pausa, durante lo scorrimento e, per un attimo, dopo
  // ogni pressione o rilascio di un clic: premere un contatto muove la mano.
  const bool paused = glove::isPaused();
  const bool scrolling = pads::wheel.pressed && !paused;
  const float clickMs = params::get(params::CLICK_MS);
  const bool clicking = now - pads::left.changedAt < clickMs || now - pads::right.changedAt < clickMs;

  // Dati dell'intervallo tra due report, per il flusso verso il PC.
  static int32_t gyroSum[3] = {0, 0, 0};
  static int16_t accel[3] = {0, 0, 0};
  static uint8_t samples = 0, flags = 0, steps = 0;

  int16_t raw[6];
  if (mpuReady && mpu6050::read(raw)) {
    const float dt = min((nowUs - lastSampleUs) * 1e-6f, 0.05f);  // Tempo reale trascorso, in secondi.
    processSample(raw, dt, paused || scrolling || clicking, scrolling, !paused && !scrolling);
    for (int a = 0; a < 3; ++a) {
      accel[a] = raw[a];
      gyroSum[a] += raw[3 + a];
      if (raw[3 + a] == INT16_MAX || raw[3 + a] == INT16_MIN) flags |= 1;  // Giroscopio a fondo scala.
    }
    if (paused) flags |= 2;
    if (clicking) flags |= 4;
    if (scrolling) flags |= 8;
    ++samples;
  } else {
    pointer::clear();
  }
  lastSampleUs = nowUs;

  if (++steps < SAMPLES_PER_REPORT) return;
  steps = 0;
  const pointer::Report move = pointer::take();
  const bool middleClick = glove::takeMiddleClick();  // Premuto per un report, rilasciato nel successivo.
  uint8_t buttons = 0;
  if (!paused) {
    buttons = (pads::left.pressed ? ble_mouse::BUTTON_LEFT : 0) |
              (pads::right.pressed ? ble_mouse::BUTTON_RIGHT : 0) |
              (middleClick ? ble_mouse::BUTTON_MIDDLE : 0);
  }

  // Dati per il PC: tempo (microsecondi), accelerometro, giroscopio medio
  // dell'intervallo, movimento inviato, stato: bit 0 saturato, 1 pausa,
  // 2 blocco al clic, 3 scorrimento, 4-7 dita chiuse in questo momento.
  flags |= pads::mask() << 4;
  protocol::sendData(nowUs, accel, gyroSum, samples, move.dx, move.dy, flags);
  gyroSum[0] = gyroSum[1] = gyroSum[2] = 0;
  samples = flags = 0;

  // Invia anche da fermo: pressione, trascinamento e rilascio non dipendono dal sensore.
  // Ripetere lo stato permette inoltre di sincronizzarsi dopo una riconnessione.
  ble_mouse::send(buttons, move.dx, move.dy, move.wheel, move.pan);
}
