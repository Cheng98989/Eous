# Protocollo di Eous, versione 1

Questo documento descrive come il guanto e il computer si scambiano dati e comandi.
Il firmware ([protocol.cpp](../firmware/src/protocol.cpp) e [commands.cpp](../firmware/src/commands.cpp)) e gli strumenti in [tools/](../tools)
lo implementano; una modifica al protocollo va riportata qui.

## Principi

- **Il guanto funziona da solo.** Clic, scorrimento e pausa sono decisi dal firmware
  e arrivano al computer come mouse Bluetooth standard (HID). Il protocollo serve a
  regolare il guanto e a ricevere ciò che riconosce, non a muovere il cursore.
- **Il guanto manda eventi, mai comandi.** Quale azione eseguire per un gesto lo decide
  il programma sul computer, con una configurazione che resta sul computer. Così le
  associazioni si cambiano senza ricaricare il firmware, e un dispositivo radio non può
  decidere cosa eseguire.
- **Testo, una riga per messaggio.** Si legge a occhio nel monitor seriale, e lo stesso
  formato viaggia su USB e su Bluetooth.

## Trasporto

| Canale | Stato | Dettagli |
| --- | --- | --- |
| USB seriale | Disponibile | 115200 baud, 8N1, tramite il convertitore USB-seriale della scheda |
| Bluetooth | Previsto | Un servizio di tipo seriale accanto al mouse HID, con le stesse righe |

Ogni riga termina con `\n` (il firmware accetta e ignora `\r`), contiene solo caratteri
ASCII e non supera 120 caratteri. I campi sono separati da virgole e non contengono
virgole né spazi.

## Regole di compatibilità

- Il primo campo di una riga ne indica il tipo. **Le righe di tipo sconosciuto vanno
  ignorate**: per esempio i messaggi diagnostici del firmware, che iniziano con `[`.
- **Nuovi campi si aggiungono solo in fondo** a una riga esistente, e chi riceve deve
  ignorare i campi in più. Queste aggiunte non cambiano la versione.
- Ogni modifica incompatibile (campi tolti, spostati o con un significato diverso)
  aumenta la versione, che il comando `get` riporta nel campo `protocol`.

## Le dita

I pad toccano il pollice, collegato a GND. Nei messaggi le dita si indicano per nome,
non per GPIO, così ricollegare un filo non cambia le associazioni.

| Dito | GPIO | Bit | Funzione nel guanto |
| --- | --- | --- | --- |
| `indice` | 15 | 0 | Clic sinistro, anche tenuto per trascinare |
| `medio` | 16 | 1 | Clic destro |
| `anulare` | 17 | 2 | Rotella: tocco = clic centrale, tenuto + movimento = scorrimento |
| `mignolo` | 18 | 3 | Pausa: tocco = attiva o disattiva, tenuto = pausa finché resta chiuso |

Un insieme di dita si scrive con i nomi uniti da `+` in quest'ordine (`indice+medio`);
nessun dito si scrive `-`. Nei dati grezzi le stesse dita sono bit di una maschera.

Nomi e bit seguono il collegamento fisico, non la funzione: se in futuro le funzioni
delle dita cambiano, i messaggi restano uguali e il protocollo non cambia versione.

## Dal guanto al computer

| Tipo | Quando | Formato |
| --- | --- | --- |
| `T` | A ogni cambiamento delle dita chiuse | `T,ms,dita` |
| `M` | A ogni cambio di modalità | `M,ms,modo` |
| `G` | A ogni gesto riconosciuto | `G,seq,ms,dita,tipo,dettaglio,durata,ampiezza,picco` |
| `D` | Ogni 10 ms, solo con `stream 1` | `D,us,ax,ay,az,gx,gy,gz,dx,dy,stato` |
| `B` | Quando il firmware corregge l'offset del giroscopio, solo con `stream 1` | `B,x,y,z` |
| `I`, `P`, `OK`, `ERR` | In risposta ai comandi | vedi [Comandi](#comandi) |

`ms` è il tempo dall'accensione del guanto in millisecondi (riparte da zero dopo circa
49 giorni); `us` lo stesso in microsecondi (riparte dopo circa 71 minuti).

### `T`: dita

Riporta sempre l'insieme completo delle dita chiuse, non il singolo cambiamento: se una
riga va persa, la successiva rimette le cose a posto.

```
T,10532,medio
T,10901,-
```

### `M`: modalità

`modo` è `attivo` oppure `pausa`. In pausa il guanto non muove il cursore, non fa clic
né scorrimento e non riconosce gesti di movimento; le dita continuano a essere
riportate. La modalità attuale si legge anche con `get` (campo `paused`).

```
M,12004,pausa
```

### `G`: gesti

| Campo | Significato |
| --- | --- |
| `seq` | Numero progressivo, da 0 all'accensione: un salto significa eventi persi |
| `ms` | Momento in cui il gesto è stato riconosciuto |
| `dita` | Dita chiuse in quel momento: «scatto a destra con il medio chiuso» è un solo evento |
| `tipo`, `dettaglio` | Vedi la tabella seguente |
| `durata` | Millisecondi; per i pad dipende dal tipo |
| `ampiezza` | Gradi, solo per i gesti di movimento (0 per i pad) |
| `picco` | Velocità massima in gradi/s, solo per i gesti di movimento (0 per i pad) |

| Tipo | Dettaglio | Significato |
| --- | --- | --- |
| `tocco` | Dito | Chiuso meno di `hold_ms` e non ripetuto entro `dbl_ms`; `durata` = durata del tocco |
| `doppio` | Dito | Secondo tocco entro `dbl_ms`; `durata` = pausa tra i due tocchi |
| `tenuto` | Dito | Chiuso da `hold_ms`; `durata` = tempo trascorso |
| `rilascio` | Dito | Riapertura dopo un `tenuto`; `durata` = tempo totale |
| `combo` | Dita, per esempio `indice+medio` | Due o più dita chiuse insieme; annulla i gesti delle singole dita |
| `scatto` | `destra`, `su_destra`, `su`, `su_sinistra`, `sinistra`, `giu_sinistra`, `giu`, `giu_destra` | Movimento rapido del polso |
| `rotazione` | `oraria`, `antioraria` (vista dal polso) | Rotazione rapida della mano su se stessa |
| `scossa` | Numero di tratti | Movimenti rapidi alternati avanti e indietro |
| `ritorno` | Direzione | Gesto opposto al precedente subito dopo: la mano che torna, da ignorare |
| `scartato` | Motivo | Movimento quasi riconosciuto, utile per regolare le soglie |

I gesti di movimento non vengono riconosciuti in pausa né durante lo scorrimento. Le
dita che hanno una funzione nel guanto producono comunque i propri gesti: chi associa
le azioni sul computer dovrebbe preferire combinazioni e gesti che non si confondono
con l'uso normale.

```
G,41,10890,medio,scatto,destra,185,30,236
G,42,11402,-,combo,indice+anulare,0,0,0
```

### `D`: dati grezzi

Servono a calibrazione e diagnostica e partono solo dopo `stream 1`: via Bluetooth
cento righe al secondo pesano sulla batteria.

| Campo | Significato |
| --- | --- |
| `us` | Tempo in microsecondi |
| `ax`, `ay`, `az` | Accelerometro grezzo; `lsb_per_g` unità valgono 1 g |
| `gx`, `gy`, `gz` | Giroscopio grezzo, media dell'intervallo, offset compreso; `lsb_per_dps` unità valgono 1 grado/s |
| `dx`, `dy` | Movimento del cursore inviato nello stesso intervallo, in pixel |
| `stato` | Maschera di bit: 0 sensore saturo, 1 pausa, 2 blocco al clic, 3 scorrimento, 4-7 dita chiuse (bit 4 = indice) |

### `B`: offset del giroscopio

Nuovo offset in gradi/s sui tre assi, misurato dal firmware a sensore fermo.

## Comandi

Il computer manda un comando per riga. La risposta termina sempre con una riga `OK`
oppure `ERR motivo`. Durante l'attesa possono arrivare righe di altri tipi (`T`, `G`,
`D`…), da gestire normalmente.

| Comando | Effetto | Righe prima di `OK` |
| --- | --- | --- |
| `get` | Legge informazioni e parametri | `I,nome,valore` e `P,nome,valore` |
| `set nome valore` | Cambia un parametro, subito attivo | nessuna |
| `stream 0` / `stream 1` | Spegne o accende `D` e `B` | nessuna |
| `save` | Salva i parametri nella memoria del guanto | nessuna |
| `reset` | Riporta i parametri ai valori iniziali | nessuna |

Righe `I` attuali: `protocol` (versione), `lsb_per_dps`, `lsb_per_g`, `send_ms`
(intervallo tra i report mouse), `paused` (1 = in pausa). Le righe `P` elencano i
parametri: il loro significato è nel [README](../README.md).

```
> get
< I,protocol,1
< I,lsb_per_dps,16.4
< ...
< P,sens,10.00000
< ...
< OK
> set scroll 0.5
< OK
> set inesistente 3
< ERR parametro o valore non valido
```
