#pragma once

// Comandi dal PC, uno per riga: get | set <nome> <valore> | stream <0|1> | save | reset.
// La risposta termina sempre con una riga "OK" oppure "ERR ...". Vedi docs/protocollo.md.
namespace commands {

void poll();  // Legge i caratteri arrivati sulla seriale ed esegue le righe complete.

}  // namespace commands
