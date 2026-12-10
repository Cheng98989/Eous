#pragma once

#include <stdint.h>

// Collegamenti e ritmo del firmware: le costanti che si cambiano ricompilando.
// Le soglie interne di ogni funzione stanno nel rispettivo modulo; i parametri
// regolabili dal PC senza ricompilare stanno in params.cpp.

// Pad delle dita: ognuno chiude il contatto tra il proprio GPIO e il pollice, collegato a GND.
constexpr uint8_t INDEX_PIN = 15;   // Clic sinistro.
constexpr uint8_t MIDDLE_PIN = 16;  // Clic destro.
constexpr uint8_t RING_PIN = 17;    // Rotella: tocco = clic centrale, tenuto + movimento = scorrimento.
constexpr uint8_t PINKY_PIN = 18;   // Pausa: tocco = attiva/disattiva, tenuto = pausa finche' resta chiuso.
constexpr uint32_t DEBOUNCE_MS = 20;

// MPU6050: SDA -> GPIO8, SCL -> GPIO9, AD0 -> GND, massa comune.
constexpr int SDA_PIN = 8;
constexpr int SCL_PIN = 9;
constexpr uint8_t MPU_ADDR = 0x68;

constexpr uint32_t SAMPLE_MS = 5;           // Il sensore viene letto 200 volte al secondo...
constexpr uint32_t SAMPLES_PER_REPORT = 2;  // ...e ogni due letture parte un report mouse.
constexpr uint32_t SEND_MS = SAMPLE_MS * SAMPLES_PER_REPORT;
