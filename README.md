# Eous

**Scegli la lingua / Choose your language:** [Italiano](#italiano) | [English](#english)

<a id="italiano"></a>
## Italiano

Eous è un prototipo di mouse Bluetooth Low Energy (BLE HID) basato su ESP32-S3.
Il giroscopio di un MPU6050 controlla il cursore, mentre quattro contatti sulle dita,
chiusi toccando il pollice, danno clic, rotella e pausa. Il computer usa il proprio
supporto per mouse Bluetooth, senza un'applicazione dedicata.

### Indice

- [Funzionamento](#it-funzionamento)
- [Componenti e strumenti](#it-componenti)
- [Collegamenti ESP32-S3, scheda MPU6050 e terminali](#it-collegamenti)
- [Compilazione e caricamento](#it-installazione)
- [Avvio e associazione Bluetooth](#it-avvio)
- [Regolazioni](#it-regolazioni)
- [Calibrazione e regolazione dal PC](#it-calibrazione)
- [Gesti](#it-gesti)
- [Struttura del progetto](#it-struttura)
- [Risoluzione dei problemi](#it-problemi)
- [Licenza](#it-licenza)

<a id="it-funzionamento"></a>
### Funzionamento

- Il dispositivo si presenta al computer con il nome **Eous Mouse**.
- La rotazione attorno all'asse Z del sensore controlla il movimento orizzontale;
  la rotazione attorno all'asse X controlla quello verticale.
- Ogni dito chiude il proprio contatto toccando il pollice, collegato a GND:

  | Dito | GPIO | Funzione |
  | --- | --- | --- |
  | Indice | 15 | Clic sinistro; tenuto chiuso, trascina |
  | Medio | 16 | Clic destro |
  | Anulare | 17 | Rotella: un tocco è il clic centrale; tenuto chiuso, il cursore si ferma e muovere la mano fa scorrere in verticale e in orizzontale |
  | Mignolo | 18 | Pausa: un tocco la attiva o la disattiva; tenuto chiuso, la pausa dura finché resta chiuso |

- In pausa il guanto non muove il cursore, non fa clic né scorrimento e non
  riconosce gesti di movimento: si possono muovere le mani liberamente.
- Il firmware applica un antirimbalzo di 20 ms ai contatti, legge il sensore
  ogni 5 ms e invia lo stato del mouse ogni 10 ms quando il computer ha abilitato
  le notifiche HID.
- Un filtro smorza il tremolio a mano lenta senza ritardare i movimenti veloci,
  e il cursore resta fermo per un istante dopo ogni pressione o rilascio di un
  pulsante, perché il gesto del clic non lo sposti.
- L'offset del giroscopio viene misurato all'avvio e corretto ogni volta che il
  sensore resta fermo per due secondi. Se all'avvio il sensore si muove, viene
  usato l'ultimo offset salvato. Se il sensore non è disponibile, i pulsanti
  continuano a funzionare.
- Sensibilità, zona morta, accelerazione del cursore e orientamento del sensore
  si regolano dal computer attraverso la porta seriale, senza ricompilare.
- In parallelo, il firmware riconosce gesti delle dita e della mano e li comunica al
  computer con il [protocollo](docs/protocollo.md) descritto in `docs/`. Per ora
  non eseguono comandi.

Il livello batteria Bluetooth è impostato al 100% come segnaposto: non è una misura reale.

<a id="it-componenti"></a>
### Componenti e strumenti

- Scheda ESP32-S3: il progetto PlatformIO usa il profilo `esp32-s3-devkitc-1`,
  con flash da 16 MB e configurazione PSRAM `qio_opi`. Verifica che la tua scheda
  corrisponda a queste impostazioni.
- Modulo MPU6050 compatibile con alimentazione e segnali I²C a 3,3 V.
- Quattro contatti per le dita e uno per il pollice (per esempio nastro di rame),
  oppure quattro pulsanti normalmente aperti verso GND.
- Cavetti di collegamento ed eventualmente una breadboard.
- Cavo USB dati per alimentare la scheda e caricare il firmware.
- Computer con supporto per mouse BLE HID e PlatformIO installato
  (per esempio tramite l'estensione PlatformIO IDE per Visual Studio Code).

Le dipendenze dichiarate in [platformio.ini](firmware/platformio.ini) sono il
framework Arduino per ESP32 e **NimBLE-Arduino 2.5.2**.

<a id="it-collegamenti"></a>
### Collegamenti ESP32-S3, scheda MPU6050 e terminali

I collegamenti seguenti corrispondono al firmware attivo in
[config.h](firmware/src/config.h). I numeri indicano i **GPIO**, non la posizione
fisica dei piedini sul connettore della scheda.

#### Scheda sensore MPU6050

| ESP32-S3 | Terminale MPU6050 | Funzione |
| --- | --- | --- |
| 3V3 | VCC, su un modulo compatibile con 3,3 V | Alimentazione del modulo |
| GND | GND | Massa comune |
| GPIO8 | SDA | Dati I²C |
| GPIO9 | SCL | Clock I²C |
| GND | AD0 | Selezione dell'indirizzo I²C `0x68` |
| Nessun collegamento | INT, XDA e XCL, se presenti | Non utilizzati dal firmware |

Il bus I²C è configurato a 400 kHz. Verifica le specifiche di alimentazione del
tuo modulo prima di collegare VCC; SDA e SCL devono usare livelli logici a 3,3 V.

#### Contatti delle dita

| Contatto | Primo capo | Secondo capo | Funzione |
| --- | --- | --- | --- |
| Indice | GPIO15 | GND (pollice) | Clic sinistro |
| Medio | GPIO16 | GND (pollice) | Clic destro |
| Anulare | GPIO17 | GND (pollice) | Rotella: clic centrale e scorrimento |
| Mignolo | GPIO18 | GND (pollice) | Pausa |

I GPIO usano `INPUT_PULLUP`: a riposo il contatto è aperto e il livello è HIGH;
chiudendolo verso GND diventa LOW. La pull-up è interna, quindi non serve una
resistenza esterna. Tutti e quattro i contatti producono anche i gesti descritti
più avanti.

```text
ESP32-S3                         MPU6050
3V3 ---------------------------- VCC (modulo compatibile con 3,3 V)
GND ---------------------------- GND
GPIO8 -------------------------- SDA
GPIO9 -------------------------- SCL
GND ---------------------------- AD0

GPIO15 ---- [indice] ---+
GPIO16 ---- [medio] ----+
GPIO17 ---- [anulare] --+---- [pollice] ---- GND
GPIO18 ---- [mignolo] --+

Computer -- USB ---------------- ESP32-S3 (alimentazione / caricamento / log)
Computer <------ Bluetooth -----> ESP32-S3 (mouse BLE HID)
```

Tutti i collegamenti GND condividono la stessa massa. I contatti del firmware
principale devono chiudersi verso GND: collegare soltanto due GPIO tra loro
non equivale a premere un pulsante.

<a id="it-installazione"></a>
### Compilazione e caricamento

1. Apri la cartella `firmware` in PlatformIO IDE, oppure usa i comandi seguenti
   dalla cartella principale del repository.
2. Collega l'ESP32-S3 al computer con un cavo USB dati.
3. Compila e carica il firmware:

   ```bash
   pio run -d firmware -e esp32s3
   pio run -d firmware -e esp32s3 -t upload
   ```

4. Apri il monitor seriale a **115200 baud**:

   ```bash
   pio device monitor -d firmware -b 115200
   ```

Se PlatformIO non seleziona la porta corretta, elenca le porte con
`pio device list`, aggiungi `--upload-port PORTA` al comando di caricamento
e `--port PORTA` al comando del monitor, sostituendo `PORTA` con quella della scheda.

L'ambiente `esp32s3` è quello predefinito. L'ambiente `mpu_check` carica invece
un programma di diagnostica del sensore (scansione del bus I²C e valori grezzi):
`pio run -d firmware -e mpu_check -t upload`. Dopo l'uso ricarica il firmware normale.

<a id="it-avvio"></a>
### Avvio e associazione Bluetooth

1. All'accensione o al riavvio, tieni fermo il sensore durante la calibrazione
   (circa un secondo di campionamento, dopo il ritardo iniziale). Se si muove,
   il firmware riprova due volte e poi usa l'ultimo offset salvato.
2. Nel monitor seriale controlla il messaggio `[MPU] pronto`. Il firmware usa
   attualmente messaggi seriali in italiano.
3. Apri le impostazioni Bluetooth del computer e associa **Eous Mouse**.
4. Ruota il sensore per muovere il cursore e chiudi i contatti per provare i clic.

Se il guanto era già associato con una versione precedente del firmware, rimuovilo
dalle impostazioni Bluetooth e associalo di nuovo: il computer memorizza la
descrizione del mouse, che con la rotella è cambiata.

Dopo una disconnessione l'ESP32-S3 riprende l'annuncio Bluetooth. Per ricalibrare
il giroscopio basta appoggiare il sensore e lasciarlo fermo per due secondi.

<a id="it-regolazioni"></a>
### Regolazioni

Le costanti si trovano in [config.h](firmware/src/config.h).

| Costante | Valore attuale | Effetto |
| --- | --- | --- |
| `INDEX_PIN` / `MIDDLE_PIN` / `RING_PIN` / `PINKY_PIN` | `15` / `16` / `17` / `18` | GPIO dei contatti di indice, medio, anulare e mignolo |
| `SDA_PIN` / `SCL_PIN` | `8` / `9` | GPIO del bus I²C |
| `MPU_ADDR` | `0x68` | Indirizzo del sensore con AD0 a GND |
| `DEBOUNCE_MS` | `20` | Tempo di antirimbalzo dei contatti |
| `SAMPLE_MS` | `5` | Intervallo tra le letture del sensore, in millisecondi |
| `SAMPLES_PER_REPORT` | `2` | Letture del sensore per ogni report mouse (un report ogni 10 ms) |

Dopo ogni modifica ricompila e ricarica il firmware. Sensibilità, zona morta,
accelerazione e versi di movimento non sono costanti: si cambiano dal computer,
come descritto nella sezione seguente.

<a id="it-calibrazione"></a>
### Calibrazione e regolazione dal PC

[tools/eous_tune.py](tools/eous_tune.py) comunica con il firmware attraverso la
porta seriale USB. Richiede Python 3 e `pyserial`; il monitor seriale deve essere
chiuso, perché la porta va usata da un solo programma alla volta.

```bash
pip install pyserial
python tools/eous_tune.py
```

| Comando | Effetto |
| --- | --- |
| `mostra` | Elenca i parametri attuali |
| `set NOME VALORE` | Cambia un parametro, subito attivo |
| `salva` / `reset` | Conserva i parametri nella memoria del dispositivo / ripristina quelli iniziali |
| `curva` | Mostra la velocità del cursore per ogni velocità della mano |
| `bias` | Misura offset e rumore del giroscopio a sensore fermo |
| `assi` | Impara da due movimenti quale rotazione significa destra e quale su |
| `drift` | Registra un movimento con ritorno al punto di partenza e indica da dove nasce l'eventuale deriva |
| `live` / `registra FILE` | Mostra i dati del sensore in tempo reale / li salva in CSV |
| `gesti` | Mostra dita chiuse, modalità e gesti mandati dal guanto |

| Parametro | Valore iniziale | Effetto |
| --- | --- | --- |
| `sens` | `20` | Pixel per grado di rotazione |
| `deadzone` | `0.5` | Velocità in gradi/s sotto cui il cursore resta fermo |
| `acc_lo` / `acc_hi` | `25` / `200` | Velocità della mano, in gradi/s, tra cui l'accelerazione cresce |
| `acc_max` | `1` | Moltiplicatore massimo dell'accelerazione; `1` la disattiva |
| `filt_hz` | `3` | Filtro: frequenza di taglio a mano ferma, in Hz; più bassa smorza di più, `0` lo spegne |
| `filt_beta` | `0.2` | Filtro: di quanti Hz sale il taglio per ogni grado/s di velocità della mano |
| `click_ms` | `120` | Millisecondi di cursore fermo dopo ogni pressione o rilascio di un clic; `0` lo disattiva |
| `scroll` | `0.6` | Scatti di rotella per grado di movimento con l'anulare chiuso; un valore negativo inverte il verso |
| `autobias` | `1` | `1` corregge l'offset del giroscopio da solo a sensore fermo |
| `x_gx` … `y_gz` | X = −gz, Y = −gx | Contributo di ogni asse del giroscopio al movimento del cursore |

[tools/eous_gui.py](tools/eous_gui.py) offre le stesse regolazioni in una pagina
del browser, con un cursore virtuale che mostra il movimento inviato dal firmware:

```bash
python tools/eous_gui.py
```

La pagina è servita solo su `127.0.0.1` e non richiede connessione a Internet.
Console e interfaccia grafica non possono usare la porta seriale insieme.

Comandi e messaggi sono righe di testo descritte in [docs/protocollo.md](docs/protocollo.md):
si possono provare anche dal monitor seriale.

<a id="it-gesti"></a>
### Gesti

Il firmware riconosce i gesti sull'ESP32, in parallelo al movimento del cursore:
un gesto della mano sposta anche il cursore. In pausa e durante lo scorrimento i
gesti di movimento non vengono riconosciuti. Ogni gesto viene inviato come riga `G`
del [protocollo](docs/protocollo.md), visibile anche nel monitor seriale, insieme
alle dita chiuse in quel momento. L'interfaccia grafica li mostra nel riquadro
«Gesti riconosciuti dal firmware»; dalla console si usa il comando `gesti`.

| Tipo | Dettaglio | Quando |
| --- | --- | --- |
| `tocco` | Dito | Dito chiuso meno di `hold_ms` e non ripetuto entro `dbl_ms` |
| `doppio` | Dito | Secondo tocco entro `dbl_ms` dal primo |
| `tenuto` / `rilascio` | Dito | Dito chiuso oltre `hold_ms` / sua riapertura, con la durata totale |
| `combo` | Dita, per esempio `indice+medio` | Due o più dita chiuse insieme; annulla i gesti delle singole dita |
| `scatto` | `destra`, `su_destra`, `su`, … (8 direzioni) | Movimento rapido del polso: almeno `g_angle` gradi a `g_peak` gradi/s |
| `rotazione` | `oraria` / `antioraria`, guardando la mano dalla punta delle dita | Mezzo giro della mano su se stessa: almeno `flip_deg` gradi con un picco di almeno `flip_peak` gradi/s |
| `ritorno` | Direzione | Gesto opposto al precedente subito dopo (400 ms per gli scatti, `flip_ret_ms` per le rotazioni): la mano che torna, ignorato |
| `scartato` | Motivo | Movimento quasi riconosciuto: mostra le misure per regolare le soglie |

Il riconoscimento del movimento divide la velocità della mano in tratti, che
finiscono quando la mano rallenta o inverte la direzione. Ogni tratto si valuta da
solo appena finisce: tenuta in aria la mano non si ferma mai del tutto, quindi non
si può aspettare una pausa. Una rotazione si riconosce dal picco di velocità e non
dalla durata, che comprende anche l'inizio e la fine lenti del movimento. Il tratto
opposto al gesto precedente che arriva subito dopo è la mano che torna: per questo,
dopo aver messo la mano in posizione, conviene tenerla ferma per `flip_ret_ms`
prima di una rotazione. Per la mano destra, girare il palmo dall'alto verso il
basso risulta una rotazione oraria, dal basso verso l'alto antioraria.

| Parametro | Valore iniziale | Effetto |
| --- | --- | --- |
| `hold_ms` | `400` | Millisecondi dopo cui un dito chiuso diventa «tenuto»; separa anche il tocco dal tenuto di anulare e mignolo |
| `dbl_ms` | `250` | Pausa massima tra i due tocchi di un doppio tocco; è anche il ritardo con cui arriva un tocco semplice |
| `g_peak` | `75` | Velocità di picco minima di uno scatto, in gradi/s |
| `g_angle` | `7.5` | Ampiezza minima di uno scatto, in gradi |
| `flip_deg` / `flip_peak` | `120` / `300` | Ampiezza minima in gradi e velocità di picco minima in gradi/s di una rotazione |
| `flip_ms` | `1500` | Durata massima di una rotazione: solo un limite largo |
| `flip_ret_ms` | `1000` | Una rotazione opposta che inizia entro questi millisecondi dalla fine della precedente è il ritorno, ignorato |

<a id="it-struttura"></a>
### Struttura del progetto

| Percorso | Contenuto |
| --- | --- |
| [firmware/platformio.ini](firmware/platformio.ini) | Scheda, ambienti di compilazione e dipendenze |
| [firmware/src/](firmware/src) | Firmware, un modulo per responsabilità: [main.cpp](firmware/src/main.cpp) collega i moduli e fissa il ritmo; [config.h](firmware/src/config.h) collegamenti e tempi; `params` parametri regolabili; `commands` comandi dal PC; `protocol` messaggi verso il PC; `pads` contatti delle dita; `mpu6050` sensore; `gyro_bias` offset del giroscopio; `hand_frame` assi della mano; `pointer` cursore e rotella; `ble_mouse` mouse Bluetooth; `glove` pausa e clic centrale; `pad_gestures` e `motion_gestures` gesti |
| [firmware/diagnostics/mpu_check.cpp](firmware/diagnostics/mpu_check.cpp) | Diagnostica del sensore: scansione I²C e valori grezzi (ambiente `mpu_check`) |
| [docs/protocollo.md](docs/protocollo.md) | Protocollo tra guanto e computer |
| [tools/eous_tune.py](tools/eous_tune.py) | Calibrazione, regolazione e gesti dal PC attraverso la seriale USB |
| [tools/eous_gui.py](tools/eous_gui.py), [tools/eous_gui.html](tools/eous_gui.html) | Interfaccia grafica nel browser: cursore virtuale, regolazioni e gesti |

<a id="it-problemi"></a>
### Risoluzione dei problemi

| Problema | Controlli |
| --- | --- |
| Sensore non disponibile o calibrazione fallita | Controlla alimentazione, massa comune, SDA su GPIO8, SCL su GPIO9 e AD0 a GND, poi riavvia. I clic restano disponibili. |
| Cursore che si muove a riposo | Appoggia il sensore e lascialo fermo per due secondi: l'offset si corregge da solo. Se necessario aumenta `deadzone`. |
| Clic non rilevati | Verifica che ogni contatto chiuda il GPIO corretto verso GND, che il mouse sia connesso e che il guanto non sia in pausa (un tocco del mignolo la disattiva). |
| Rotella o clic centrale assenti | Rimuovi «Eous Mouse» dalle impostazioni Bluetooth e associalo di nuovo. |
| Mouse non visibile o associazione non riuscita | Controlla alimentazione e messaggi seriali; se esiste una vecchia associazione, rimuovila dal computer e ripeti l'associazione. |
| Nessun messaggio seriale | Controlla cavo USB dati, porta selezionata e velocità di 115200 baud; riavvia con il monitor aperto per leggere i messaggi iniziali. |

<a id="it-licenza"></a>
### Licenza

Il progetto è distribuito con [licenza MIT](LICENSE).

[Torna alla scelta della lingua](#eous) · [Vai alla versione inglese](#english)

---

<a id="english"></a>
## English

Eous is a Bluetooth Low Energy (BLE HID) mouse prototype based on the ESP32-S3.
An MPU6050 gyroscope controls the pointer, while four finger contacts, closed by
touching the thumb, provide clicks, scrolling and pause. The computer uses its
built-in Bluetooth mouse support, without a dedicated application.

### Table of contents

- [How it works](#en-operation)
- [Components and tools](#en-components)
- [ESP32-S3, MPU6050 board and terminal connections](#en-wiring)
- [Building and uploading](#en-installation)
- [Startup and Bluetooth pairing](#en-startup)
- [Adjustments](#en-adjustments)
- [Calibration and tuning from the PC](#en-calibration)
- [Gestures](#en-gestures)
- [Project structure](#en-structure)
- [Troubleshooting](#en-troubleshooting)
- [License](#en-license)

<a id="en-operation"></a>
### How it works

- The device appears on the computer as **Eous Mouse**.
- Rotation around the sensor's Z axis controls horizontal movement; rotation
  around its X axis controls vertical movement.
- Each finger closes its own contact by touching the thumb, which is wired to GND:

  | Finger | GPIO | Function |
  | --- | --- | --- |
  | Index | 15 | Left click; held, it drags |
  | Middle | 16 | Right click |
  | Ring | 17 | Wheel: a tap is a middle click; held, the pointer stops and moving the hand scrolls vertically and horizontally |
  | Little | 18 | Pause: a tap turns it on or off; held, the pause lasts while it stays closed |

- While paused the glove does not move the pointer, click, scroll or recognize
  movement gestures: you can move your hands freely.
- The firmware debounces contacts for 20 ms, reads the sensor every 5 ms and
  sends the mouse state every 10 ms when the computer has enabled HID
  notifications.
- A filter damps tremor when the hand moves slowly without delaying fast
  movements, and the pointer stays still for a moment after each button press
  or release, so the click gesture does not move it.
- The gyroscope offset is measured at startup and corrected whenever the sensor
  stays still for two seconds. If the sensor is moving at startup, the last
  stored offset is used. If the sensor is unavailable, the buttons keep working.
- Sensitivity, deadzone, pointer acceleration and sensor orientation are tuned
  from the computer over the serial port, without rebuilding.
- In parallel, the firmware recognizes finger and hand gestures and reports them to
  the computer using the [protocol](docs/protocollo.md) described in `docs/`
  (in Italian). They do not run any command yet.

The Bluetooth battery level is set to 100% as a placeholder; it is not a real measurement.

<a id="en-components"></a>
### Components and tools

- ESP32-S3 board: the PlatformIO project uses the `esp32-s3-devkitc-1` profile
  with 16 MB flash and the `qio_opi` PSRAM configuration. Check that your board
  matches these settings.
- MPU6050 module compatible with a 3.3 V supply and 3.3 V I²C signals.
- Four finger contacts and one thumb contact (for example copper tape), or four
  normally open buttons to GND.
- Jumper wires and, optionally, a breadboard.
- USB data cable to power the board and upload the firmware.
- Computer with BLE HID mouse support and PlatformIO installed (for example,
  through the PlatformIO IDE extension for Visual Studio Code).

The dependencies declared in [platformio.ini](firmware/platformio.ini) are the
Arduino framework for ESP32 and **NimBLE-Arduino 2.5.2**.

<a id="en-wiring"></a>
### ESP32-S3, MPU6050 board and terminal connections

These connections match the active firmware in [config.h](firmware/src/config.h).
The numbers refer to **GPIO numbers**, not physical header positions on the board.

#### MPU6050 sensor board

| ESP32-S3 | MPU6050 terminal | Purpose |
| --- | --- | --- |
| 3V3 | VCC, on a 3.3 V compatible module | Module power supply |
| GND | GND | Common ground |
| GPIO8 | SDA | I²C data |
| GPIO9 | SCL | I²C clock |
| GND | AD0 | Selects I²C address `0x68` |
| No connection | INT, XDA and XCL, if present | Not used by the firmware |

The I²C bus runs at 400 kHz. Check your module's power supply specifications
before connecting VCC; SDA and SCL must use 3.3 V logic levels.

#### Finger contacts

| Contact | First end | Second end | Function |
| --- | --- | --- | --- |
| Index | GPIO15 | GND (thumb) | Left click |
| Middle | GPIO16 | GND (thumb) | Right click |
| Ring | GPIO17 | GND (thumb) | Wheel: middle click and scrolling |
| Little | GPIO18 | GND (thumb) | Pause |

The GPIO pins use `INPUT_PULLUP`: an open contact reads HIGH, and closing it to GND
reads LOW. The pull-up is internal, so no external resistor is needed. All four
contacts also produce the gestures described below.

```text
ESP32-S3                         MPU6050
3V3 ---------------------------- VCC (3.3 V compatible module)
GND ---------------------------- GND
GPIO8 -------------------------- SDA
GPIO9 -------------------------- SCL
GND ---------------------------- AD0

GPIO15 ---- [index] ----+
GPIO16 ---- [middle] ---+
GPIO17 ---- [ring] -----+---- [thumb] ---- GND
GPIO18 ---- [little] ---+

Computer -- USB ---------------- ESP32-S3 (power / upload / logs)
Computer <------ Bluetooth -----> ESP32-S3 (BLE HID mouse)
```

All GND connections share the same ground. The main firmware requires contacts
that close to GND: connecting only two GPIO pins to each other does not act as
a button press.

<a id="en-installation"></a>
### Building and uploading

1. Open the `firmware` folder in PlatformIO IDE, or run the following commands
   from the repository root.
2. Connect the ESP32-S3 to your computer with a USB data cable.
3. Build and upload the firmware:

   ```bash
   pio run -d firmware -e esp32s3
   pio run -d firmware -e esp32s3 -t upload
   ```

4. Open the serial monitor at **115200 baud**:

   ```bash
   pio device monitor -d firmware -b 115200
   ```

If PlatformIO does not select the correct port, list ports with `pio device list`,
add `--upload-port PORT` to the upload command and `--port PORT` to the monitor
command, replacing `PORT` with your board's port.

The `esp32s3` environment is the default. The `mpu_check` environment instead
uploads a sensor diagnostic program (I²C bus scan and raw values):
`pio run -d firmware -e mpu_check -t upload`. Upload the normal firmware again afterwards.

<a id="en-startup"></a>
### Startup and Bluetooth pairing

1. At power-on or reset, keep the sensor still during calibration (about one
   second of sampling, after the initial delay). If it moves, the firmware
   retries twice and then uses the last stored offset.
2. Check the serial monitor for `[MPU] pronto` (sensor ready). The firmware's
   serial messages are currently in Italian.
3. Open your computer's Bluetooth settings and pair **Eous Mouse**.
4. Rotate the sensor to move the pointer and close the contacts to test clicks.

If the glove was paired with an earlier firmware version, remove it from the
Bluetooth settings and pair it again: the computer stores the mouse description,
which changed when the wheel was added.

After a disconnection, the ESP32-S3 resumes Bluetooth advertising. To recalibrate
the gyroscope, put the sensor down and leave it still for two seconds.

<a id="en-adjustments"></a>
### Adjustments

The constants are in [config.h](firmware/src/config.h).

| Constant | Current value | Effect |
| --- | --- | --- |
| `INDEX_PIN` / `MIDDLE_PIN` / `RING_PIN` / `PINKY_PIN` | `15` / `16` / `17` / `18` | GPIO pins for the index, middle, ring and little finger contacts |
| `SDA_PIN` / `SCL_PIN` | `8` / `9` | I²C bus GPIO pins |
| `MPU_ADDR` | `0x68` | Sensor address with AD0 connected to GND |
| `DEBOUNCE_MS` | `20` | Contact debounce time |
| `SAMPLE_MS` | `5` | Interval between sensor readings, in milliseconds |
| `SAMPLES_PER_REPORT` | `2` | Sensor readings per mouse report (one report every 10 ms) |

Rebuild and upload the firmware after each change. Sensitivity, deadzone,
acceleration and movement directions are not constants: they are changed from
the computer, as described in the next section.

<a id="en-calibration"></a>
### Calibration and tuning from the PC

[tools/eous_tune.py](tools/eous_tune.py) talks to the firmware over the USB
serial port. It requires Python 3 and `pyserial`; close the serial monitor first,
because only one program at a time should use the port. The tool's commands and
messages are currently in Italian.

```bash
pip install pyserial
python tools/eous_tune.py
```

| Command | Effect |
| --- | --- |
| `mostra` | Lists the current parameters |
| `set NAME VALUE` | Changes a parameter, effective immediately |
| `salva` / `reset` | Stores the parameters in the device's memory / restores the initial ones |
| `curva` | Shows the pointer speed for each hand speed |
| `bias` | Measures gyroscope offset and noise while the sensor is still |
| `assi` | Learns from two movements which rotation means right and which means up |
| `drift` | Records a movement that returns to its starting point and reports where any drift comes from |
| `live` / `registra FILE` | Shows the sensor data in real time / saves it as CSV |
| `gesti` | Shows closed fingers, mode and gestures sent by the glove |

| Parameter | Initial value | Effect |
| --- | --- | --- |
| `sens` | `20` | Pixels per degree of rotation |
| `deadzone` | `0.5` | Speed in degrees/s below which the pointer stays still |
| `acc_lo` / `acc_hi` | `25` / `200` | Hand speeds, in degrees/s, between which acceleration ramps up |
| `acc_max` | `1` | Maximum acceleration multiplier; `1` turns it off |
| `filt_hz` | `3` | Filter: cutoff frequency with the hand still, in Hz; lower damps more, `0` turns it off |
| `filt_beta` | `0.2` | Filter: how many Hz the cutoff rises per degree/s of hand speed |
| `click_ms` | `120` | Milliseconds the pointer stays still after each click press or release; `0` turns it off |
| `scroll` | `0.6` | Wheel notches per degree of movement with the ring finger closed; a negative value reverses the direction |
| `autobias` | `1` | `1` corrects the gyroscope offset automatically while the sensor is still |
| `x_gx` … `y_gz` | X = −gz, Y = −gx | Contribution of each gyroscope axis to pointer movement |

[tools/eous_gui.py](tools/eous_gui.py) offers the same adjustments in a browser
page, with a virtual pointer that shows the movement sent by the firmware:

```bash
python tools/eous_gui.py
```

The page is served on `127.0.0.1` only and needs no Internet connection. The
console and the graphical interface cannot use the serial port at the same time.

Commands and messages are text lines described in [docs/protocollo.md](docs/protocollo.md)
(in Italian): they can be tried from the serial monitor too.

<a id="en-gestures"></a>
### Gestures

The firmware recognizes gestures on the ESP32, alongside pointer movement: a hand
gesture also moves the pointer. Movement gestures are not recognized while paused
or scrolling. Each gesture is sent as a `G` line of the [protocol](docs/protocollo.md),
also visible in the serial monitor, together with the fingers closed at that moment.
The graphical interface shows them in the «Gesti riconosciuti dal firmware» panel;
in the console, use the `gesti` command. Gesture and finger names are in Italian
(`indice`, `medio`, `anulare`, `mignolo`).

| Type | Detail | When |
| --- | --- | --- |
| `tocco` (tap) | Finger | Finger closed for less than `hold_ms` and not repeated within `dbl_ms` |
| `doppio` (double tap) | Finger | Second tap within `dbl_ms` of the first |
| `tenuto` / `rilascio` (hold / release) | Finger | Finger closed longer than `hold_ms` / its release, with the total duration |
| `combo` | Fingers, for example `indice+medio` | Two or more fingers closed together; cancels the single-finger gestures |
| `scatto` (flick) | `destra`, `su_destra`, `su`, … (8 directions) | Quick wrist movement: at least `g_angle` degrees at `g_peak` degrees/s |
| `rotazione` (rotation) | `oraria` / `antioraria` (clockwise / counterclockwise, looking at the hand from the fingertips) | Half turn of the hand on itself: at least `flip_deg` degrees with a peak of at least `flip_peak` degrees/s |
| `ritorno` (return) | Direction | Gesture opposite to the previous one right after (400 ms for flicks, `flip_ret_ms` for rotations): the hand returning, ignored |
| `scartato` (discarded) | Reason | Almost-recognized movement: shows the measures to help tune thresholds |

Movement recognition splits the hand's speed into strokes, which end when the hand
slows down or reverses. Each stroke is evaluated on its own as soon as it ends: held
in the air the hand never stops completely, so waiting for a pause is not an option.
A rotation is recognized by its peak speed, not its duration, which also includes
the slow start and end of the movement. A stroke opposite to the previous gesture
right after it is the hand returning: so after positioning the hand, keep it still
for `flip_ret_ms` before a rotation. For the right hand, turning the palm from up to
down registers as clockwise, from down to up as counterclockwise.

| Parameter | Initial value | Effect |
| --- | --- | --- |
| `hold_ms` | `400` | Milliseconds after which a closed finger becomes a hold; also separates tap from hold for the ring and little fingers |
| `dbl_ms` | `250` | Maximum pause between the two taps of a double tap; also the delay before a single tap is reported |
| `g_peak` | `75` | Minimum flick peak speed, in degrees/s |
| `g_angle` | `7.5` | Minimum flick amplitude, in degrees |
| `flip_deg` / `flip_peak` | `120` / `300` | Minimum amplitude in degrees and minimum peak speed in degrees/s of a rotation |
| `flip_ms` | `1500` | Maximum rotation duration: only a loose limit |
| `flip_ret_ms` | `1000` | An opposite rotation starting within this many milliseconds of the previous one's end is the return, ignored |

<a id="en-structure"></a>
### Project structure

| Path | Contents |
| --- | --- |
| [firmware/platformio.ini](firmware/platformio.ini) | Board, build environments and dependencies |
| [firmware/src/](firmware/src) | Firmware, one module per responsibility: [main.cpp](firmware/src/main.cpp) wires the modules and sets the timing; [config.h](firmware/src/config.h) pins and timing; `params` tunable parameters; `commands` commands from the PC; `protocol` messages to the PC; `pads` finger contacts; `mpu6050` sensor; `gyro_bias` gyroscope offset; `hand_frame` hand axes; `pointer` cursor and wheel; `ble_mouse` Bluetooth mouse; `glove` pause and middle click; `pad_gestures` and `motion_gestures` gestures |
| [firmware/diagnostics/mpu_check.cpp](firmware/diagnostics/mpu_check.cpp) | Sensor diagnostics: I²C scan and raw values (`mpu_check` environment) |
| [docs/protocollo.md](docs/protocollo.md) | Protocol between glove and computer (in Italian) |
| [tools/eous_tune.py](tools/eous_tune.py) | Calibration, tuning and gestures from the PC over USB serial |
| [tools/eous_gui.py](tools/eous_gui.py), [tools/eous_gui.html](tools/eous_gui.html) | Graphical interface in the browser: virtual pointer, adjustments and gestures |

<a id="en-troubleshooting"></a>
### Troubleshooting

| Problem | Checks |
| --- | --- |
| Sensor unavailable or calibration failed | Check power, common ground, SDA on GPIO8, SCL on GPIO9 and AD0 to GND, then restart. Clicks remain available. |
| Pointer moves while the sensor is still | Put the sensor down and leave it still for two seconds: the offset corrects itself. Raise `deadzone` if needed. |
| Clicks are not detected | Check that each contact closes the correct GPIO to GND, that the mouse is connected and that the glove is not paused (a little finger tap resumes it). |
| No wheel or middle click | Remove «Eous Mouse» from the Bluetooth settings and pair it again. |
| Mouse is not visible or pairing fails | Check power and serial messages; if an old pairing exists, remove it from the computer and pair again. |
| No serial messages | Check the USB data cable, selected port and 115200 baud rate; restart with the monitor open to read startup messages. |

<a id="en-license"></a>
### License

The project is distributed under the [MIT license](LICENSE).

[Back to language selection](#eous) · [Go to the Italian version](#italiano)
