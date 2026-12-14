# 🎵 Modalità Timeline — guida d'uso

La modalità Timeline fa uscire le cue a **istanti prestabiliti** contati da uno start (T0), invece che dal riconoscimento delle battute. È pensata per concerti e produzioni a scaletta fissa: playback, tracce preregistrate, brani con click.

| | Modalità STT | Modalità Timeline |
|---|---|---|
| Cosa fa partire le cue | Le battute riconosciute dallo STT | Il tempo trascorso da T0 |
| Cue ammesse | `line` + `manual` | `time` + `manual` |
| Adatta a | Teatro, recitazione | Concerti, playback, scalette a tempo |

Uno show è **o STT o Timeline**: un copione che contiene sia battute che tempi viene rifiutato al caricamento. La modalità viene riconosciuta da sola dal contenuto del copione.

---

## 1. Scrivere il copione

Si usa lo stesso testo del convertitore (`tools/doc_to_script.py`, oppure "Incolla testo" in dashboard), con il blocco `[T tempo]` al posto della battuta:

```
Concerto — Parte 1
SCENA 1 - Brano 1

[T 1:26 - Inizio ritornello]
[CAM1: Zoom sul cantante]
[CAM2: Wide sul palco]

[T 1:39 - Assolo chitarra]
[CAM3: Stacco sul chitarrista]
[CAM1: Torna wide]

[MANUALE: Applauso finale]
[CAM2: Pubblico]
```

- **Tempo:** `[T mm:ss]` oppure `[T hh:mm:ss]`, decimali facoltativi (`[T 1:26.5]`). Il trattino prima della descrizione è facoltativo.
- **Descrizione** (`- Inizio ritornello`): è il riferimento per la regia, non va alle camere. Compare con l'orario in lista cue, pulsanti manuali, "Prossimo cue" e prompter, così se serve si scatta la cue a mano sapendo a cosa si riferisce.
- **Istruzioni:** le righe `[CAMx: ...]` subito sotto il loro `[T]`, senza righe di testo in mezzo.
- **Il tempo è l'istante in cui l'istruzione viene detta**, non quello dell'azione: l'anticipo rispetto al set lo decide chi scrive.
- **Cue ravvicinate sulla stessa camera:** le istruzioni di una camera escono una dopo l'altra. Se un'istruzione è lunga, la successiva aspetta. Per istruzioni molto rapide si usa la voce in intercom.
- **Cue manuali** (`[MANUALE: ...]`): ammesse anche in uno show a tempo.

**Errori del convertitore** (con il numero di riga): tempo scritto male, `[T]` senza istruzioni sotto, tempo minore del precedente, `[CAMx:]` fuori da un blocco `[T]`, copione che mescola battute e tempi.

**Show lunghi:** conviene dividerli in pezzi da 5–10 minuti, un copione per pezzo. Si carica il pezzo successivo tra un brano e l'altro, e un problema tecnico resta confinato a un pezzo.

---

## 2. Prima dello show

1. **Carica il copione** (libreria, upload JSON o "Incolla testo"). Nel riquadro copione deve comparire `TEMPO / MANUALI` con il numero delle cue.
2. **SETTINGS → TTS → ⟳ PRE-GENERA.** La riga "audio pronti" deve diventare verde (`N/N`). La pre-generazione è sempre manuale; allo START il server avvisa se la cache è incompleta. Per rifare tutte le voci di un copione dopo un cambio di voce o di parametri: **🗑 SVUOTA CACHE DEL COPIONE**, poi **⟳ PRE-GENERA**.
3. **Ingresso audio per lo start** (se si parte dal segnale): in Home → sezione STT → DISPOSITIVO DI INPUT, scegli il canale su cui arriva la traccia o la subtraccia click. Il pannello **START AUDIO** compare sotto, solo con un copione a tempo.
4. **Fps del timecode:** 25 o 50, accanto al timecode in alto. La scelta resta salvata nel browser.

---

## 3. Far partire lo show

### Start manuale
Pulsante **▶ START** nella barra in alto. Fissa T0 nell'istante del clic.

### Start dal segnale audio
Pannello **START AUDIO** (Home):

| Impostazione | A cosa serve | Valore di partenza |
|---|---|---|
| **Soglia** | Livello di picco (dBFS) che fa partire la timeline. La linea rossa sull'indicatore | -30 dB |
| **Durata minima** | Quanto il suono deve restare sopra soglia: ignora clic e colpi brevi | 150 ms |
| **Correzione** | Millisecondi di cui anticipare (+) o ritardare (−) T0, per compensare la latenza dell'ingresso | 0 ms |

1. Guarda l'indicatore mentre suona la traccia e regola la soglia sotto il livello del segnale.
2. Premi **◎ ARMA** appena prima dello start: la barra in alto mostra **ARMATO**, lampeggiante.
3. Quando il segnale supera la soglia per la durata minima, la timeline parte da sola e il rilevatore si disarma.

**Con una subtraccia click:** un clic dura pochi millisecondi e tra un clic e l'altro c'è silenzio, quindi la **durata minima va portata sotto la lunghezza del clic** (il cursore parte da 5 ms). T0 sarà il **primo clic**, anche quello del count-in: i tempi della timeline vanno contati da lì.

**Precisione:** T0 coincide con l'inizio reale del suono, non con l'arrivo dell'avviso al server. Il browser misura il tempo passato dall'inizio del suono, aggiunge metà del tempo di rete e la correzione, e il server anticipa T0 di tanto. Il ritardo residuo verso l'operatore (rete, audio, telefono) si compensa con **Correzione**, misurandolo una volta a orecchio: una traccia con un bip a 0:00 e uno a 1:00, una cue `[T 1:00]`, e si ascolta in cuffia di quanto la cue arriva dopo il secondo bip.

Il rilevatore usa un proprio ascolto dell'ingresso, senza le elaborazioni del browser (niente controllo automatico del volume), e lavora in un `AudioWorklet`: funziona anche con la scheda della regia in secondo piano.

---

## 4. Durante lo show

La barra in alto della dashboard, visibile in Home, Prompter e Settings, mostra il timecode `hh:mm:ss:ff` e lo stato:

| Etichetta | Significato |
|---|---|
| **ON AIR** grigio | Timecode fermo: copione STT, nessun copione o timeline pronta |
| **ARMATO** arancione lampeggiante | Rilevatore audio pronto a far partire la timeline |
| **ON AIR** rosso | Il timecode corre (anche dopo l'ultima cue: lo show continua) |
| **IN PAUSA** arancione, timecode lampeggiante | Timecode e cue a tempo fermi |
| **FERMO** arancione | Timeline fermata definitivamente |

| Comando | Effetto |
|---|---|
| **❚❚ PAUSA / ▶ RIPRENDI** | In pausa nessuna cue a tempo parte. Alla ripresa T0 avanza della durata della pausa: timecode e cue riprendono dal punto esatto |
| **■ STOP** (con conferma) | Definitivo: per ripartire serve **RESET** |
| **RESET** | Azzera timecode e cue: si può ripartire (e riarmare il rilevatore) |
| **FIRE / SKIP** su ogni cue | Scatta a mano o salta una cue; il timeline non la ripete |

- Tutte le dashboard aperte (PC, tablet, telefono) mostrano lo stesso timecode, calcolato sull'orologio del server.
- Una cue persa da un operatore scollegato non viene recuperata: arriva direttamente la successiva.

---

## 5. Se qualcosa va storto

| Situazione | Cosa succede |
|---|---|
| Rete della regia che cade | La timeline gira sul server: le cue continuano a uscire. La dashboard si ricollega da sola |
| Dashboard ricaricata o riaperta | Il timecode riprende dal punto giusto, anche in pausa |
| **Riavvio del server** a metà show | Il server ricarica il copione e riprende la timeline: in corso conta anche il tempo a server spento, in pausa e fermata restano tali. Le cue scadute mentre era spento sono segnate come uscite **senza inviarle**; la dashboard mostra l'avviso con l'elenco |
| La timeline non parte dal segnale | Controlla dispositivo, livello sull'indicatore, soglia e durata minima (click!). START manuale resta sempre disponibile |

Lo stato per la ripresa dopo un riavvio è in `server/timeline_state.json` (escluso da git): viene tolto da solo quando si carica un copione STT o si cancella il copione.

---

## 6. Riferimento API

| Endpoint | Uso |
|---|---|
| `POST /api/timeline/start` | Start. Corpo facoltativo `{"source": "manual" \| "audio", "lead_ms": 0}` (`lead_ms` = anticipo di T0, 0–10000) |
| `POST /api/timeline/pause` · `/resume` | Pausa e ripresa |
| `POST /api/timeline/stop` | Stop definitivo |
| `GET /api/timeline/status` | Stato: `started`, `clock_running`, `paused`, `stopped`, `finished`, `started_at`, `server_time`, `elapsed`, prossima cue, stato cache audio |
| `POST /api/engine/reset` | Azzera anche la timeline |
| `GET /api/tts/cache` · `POST /api/tts/cache/clear-script` | Stato e svuotamento della cache audio del copione caricato |

Gli stessi comandi viaggiano anche su `/ws/director`: `timeline_start`, `timeline_pause`, `timeline_resume`, `timeline_stop`. Eventi verso la regia: `timeline_started`, `timeline_paused`, `timeline_resumed`, `timeline_stopped`, `timeline_finished`, `tts_cache_cleared`; `cue_fired` porta `trigger_type` e `at_seconds`.

Formato JSON delle cue a tempo: [`cue-format.md`](cue-format.md).
