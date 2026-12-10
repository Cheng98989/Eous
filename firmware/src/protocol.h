#pragma once

#include <stdint.h>

// Messaggi dal guanto al PC, una riga di testo ciascuno: il formato e' descritto
// in docs/protocollo.md. I comandi dal PC al guanto stanno in commands.cpp.
namespace protocol {

constexpr uint8_t VERSION = 1;

// Con "stream 1" partono anche le righe D e B.
bool streaming();
void setStreaming(bool on);

// T,ms,dita: inviato solo se le dita chiuse sono cambiate dall'ultima volta.
void sendTouches(uint32_t now);

// M,ms,modo: modalita' attiva o in pausa.
void sendMode(uint32_t now, bool paused);

// G,seq,ms,dita,tipo,dettaglio,durata ms,ampiezza gradi,picco gradi/s.
void sendGesture(const char* type, const char* detail, uint32_t ms, float angle = 0, float peak = 0);

// Gesto dei pad: il dettaglio e' l'insieme di dita indicato da mask.
void sendPadGesture(const char* type, uint8_t mask, uint32_t ms);

// B,x,y,z: nuovo offset del giroscopio. Solo con stream attivo.
void sendBias(const float bias[3]);

// D,us,ax,ay,az,gx,gy,gz,dx,dy,stato: dati dell'intervallo tra due report.
// Il giroscopio arriva come somma di samples letture. Solo con stream attivo.
void sendData(uint32_t us, const int16_t accel[3], const int32_t gyroSum[3], uint8_t samples,
              int8_t dx, int8_t dy, uint8_t flags);

}  // namespace protocol
