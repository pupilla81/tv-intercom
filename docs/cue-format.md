# Formato Copione e Cue — Specifiche

---

## Struttura del file copione

Il server accetta due formati JSON, riconosciuti in automatico da `script_parser.load_script`.

**Formato piatto** — prodotto dal convertitore (`tools/doc_to_script.py`, `/api/script/convert`) ed è quello usato sul campo:

```
script.json
├── metadata         — titolo, data, luogo, elenco scene
├── script_lines[]   — blocchi per il prompter (scene, battute, riferimenti alle cue)
└── cues[]           — lista piatta di cue, ognuna con il proprio scene_id
```

**Formato annidato** — usato da `sample_script.json`:

```
script.json
├── metadata         — informazioni sull'evento
├── acts[]           — atti dello spettacolo
│   └── scenes[]     — scene
│       └── cues[]   — singoli cue con battuta-trigger e istruzioni
```

Le cue hanno la stessa struttura in entrambi i formati. Più sotto c'è lo schema completo del formato annidato; il formato piatto è descritto in [Formato piatto](#formato-piatto).

---

## Modalità dello show

Uno show è **STT** oppure **Timeline**, mai entrambi:

| Modalità | Cue ammesse | Motore |
|---|---|---|
| STT (teatro, copione recitato) | `line` + `manual` | `CueEngine` — riconoscimento delle battute |
| Timeline (concerti, scalette a tempo) | `time` + `manual` | `TimelineEngine` — tempo da T0 |

Un copione con cue `line` e cue `time` insieme viene rifiutato al caricamento con un errore che indica la prima cue di ciascun tipo.

---

## Schema completo

```json
{
  "metadata": {
    "title": "Titolo dello spettacolo",
    "date": "2025-06-15",
    "location": "Teatro XY, Milano",
    "cameras": [1, 2, 3, 4, 5],
    "version": "1.0"
  },

  "acts": [
    {
      "act_id": "ACT1",
      "title": "Atto Primo",
      "scenes": [
        {
          "scene_id": "ACT1_SC1",
          "title": "Scena 1 — L'arrivo",
          "cues": [

            {
              "cue_id": "ACT1_SC1_CUE01",
              "trigger": {
                "type": "line",
                "text": "Non ho paura del buio, ho paura di ciò che nasconde",
                "character": "MARCO",
                "match_threshold": 0.80,
                "advance_seconds": 2.0
              },
              "instructions": [
                {
                  "camera": 1,
                  "text": "Zoom in sul volto di Marco, f/2.8",
                  "audio_file": "audio/ACT1_SC1_CUE01_cam1.wav",
                  "priority": "normal"
                },
                {
                  "camera": 3,
                  "text": "Allarga sul palco completo, mantieni profondità di campo",
                  "audio_file": "audio/ACT1_SC1_CUE01_cam3.wav",
                  "priority": "normal"
                }
              ]
            },

            {
              "cue_id": "ACT1_SC1_CUE02",
              "trigger": {
                "type": "line",
                "text": "Luci! Qualcuno spenga quelle luci!",
                "character": "SARA",
                "match_threshold": 0.75,
                "advance_seconds": 0.5
              },
              "instructions": [
                {
                  "camera": 2,
                  "text": "Stai pronto, segui Sara verso il fondo",
                  "audio_file": "audio/ACT1_SC1_CUE02_cam2.wav",
                  "priority": "urgent"
                },
                {
                  "camera": 4,
                  "text": "Wide sul palco, cattura la reazione del pubblico",
                  "audio_file": "audio/ACT1_SC1_CUE02_cam4.wav",
                  "priority": "normal"
                },
                {
                  "camera": 5,
                  "text": "Standby, sei il prossimo",
                  "audio_file": "audio/ACT1_SC1_CUE02_cam5.wav",
                  "priority": "normal"
                }
              ]
            }

          ]
        }
      ]
    }
  ]
}
```

---

## Campi spiegati

### `trigger`

| Campo | Tipo | Descrizione |
|---|---|---|
| `type` | `"line"` \| `"manual"` \| `"time"` | `line` = rilevamento automatico, `manual` = solo da pannello regia, `time` = a tempo da T0 |
| `text` | string | Battuta che fa scattare il cue (per `manual` e `time`: descrizione di riferimento per la regia, facoltativa per `time`) |
| `at_seconds` | float ≥ 0 | Solo per `time`: secondi da T0 in cui la cue viene detta |
| `character` | string | Personaggio che pronuncia la battuta (opzionale, migliora il matching) |
| `match_threshold` | float 0–1 | Soglia di similarità per il riconoscimento (0.80 = 80%) |
| `advance_seconds` | float | Anticipo in secondi rispetto alla battuta (0 = in contemporanea) |

### `instructions[]`

| Campo | Tipo | Descrizione |
|---|---|---|
| `camera` | int | Numero camera destinataria (1–5) |
| `text` | string | Testo dell'istruzione (usato per TTS o display) |
| `audio_file` | string | Path del file WAV pre-registrato (opzionale) |
| `priority` | `"normal"` \| `"urgent"` | `urgent` interrompe un messaggio in corso |

---

## Tipi di trigger

### `type: "line"` — automatico
Il sistema rileva la battuta tramite STT e scatta automaticamente.

### `type: "manual"` — solo regia
Il cue non viene mai scattato automaticamente. Appare sul pannello regia come pulsante da premere a mano. Utile per cue dipendenti da fattori non verbali (musica, luci, movimenti).

### `type: "time"` — a tempo (modalità Timeline)
Il cue scatta `at_seconds` secondi dopo lo start dello show (T0). Lo start è unico per show; dopo uno stop serve un reset per ripartire. Una cue a tempo scattata o saltata a mano dalla regia non viene ripetuta dal timeline. Cue con lo stesso tempo escono insieme, nell'ordine del copione.

Il tempo è l'istante in cui l'istruzione viene **detta**, non quello dell'azione: l'anticipo lo calcola chi scrive la timeline.

```json
{
  "cue_id": "S1-T01",
  "scene_id": 1,
  "trigger": { "type": "time", "at_seconds": 86.0, "text": "Inizio ritornello" },
  "instructions": [
    { "camera": 1, "text": "Zoom sul cantante" },
    { "camera": 2, "text": "Wide sul palco" }
  ]
}
```

Il `text` del trigger è il riferimento per la regia (come la descrizione delle cue manuali): non viene inviato alle camere, serve a sapere a cosa si riferisce la cue se va scattata a mano.

---

## Formato piatto

Output del convertitore. Ogni cue porta il proprio `scene_id` (intero) e `scene_name`; gli id seguono lo schema `S<scena>-<tipo><n>` con `A` = battuta (`line`), `M` = manuale, `T` = a tempo.

```json
{
  "metadata": {
    "title": "Concerto",
    "date": "",
    "location": "",
    "scenes": [ { "scene_id": 1, "scene_name": "Brano 1" } ]
  },
  "script_lines": [
    { "type": "scene_header", "scene_id": 1, "scene_name": "Brano 1" },
    { "type": "time_desc", "at_seconds": 86.0, "text": "Inizio ritornello" },
    { "type": "cue_ref", "cue_id": "S1-T01" }
  ],
  "cues": [
    {
      "cue_id": "S1-T01",
      "scene_id": 1,
      "scene_name": "Brano 1",
      "trigger": { "type": "time", "at_seconds": 86.0, "text": "Inizio ritornello", "match_threshold": null },
      "instructions": [ { "camera": 1, "text": "Zoom sul cantante" } ],
      "fired": false
    }
  ]
}
```

`script_lines` contiene anche blocchi `character`, `dialogue` e `manual_desc` per i copioni STT.

---

## Testo sorgente per il convertitore

```
TITOLO                       ← prima riga non vuota = titolo
SCENA 1 - Titolo scena
PERSONAGGIO                  ← riga in maiuscolo
Testo della battuta          ← trigger STT
[CAM1: istruzione]           ← cue line legata alla battuta sopra
[MANUALE: nota regia]        ← cue manuale
[CAM2: istruzione]
[T 1:26 - Inizio ritornello] ← cue a tempo (solo in uno show Timeline) + riferimento regia
[CAM1: istruzione]
```

Tempo: `[T mm:ss]` oppure `[T hh:mm:ss]`, decimali facoltativi (`[T 1:26.5]`). Il testo dopo il tempo è facoltativo; il trattino è opzionale (`[T 1:26 Ritornello]` va bene uguale). Il convertitore dà errore, con il numero di riga, se un tempo è scritto male, se un `[T]` non ha istruzioni sotto, se un tempo è prima del precedente, se un `[CAMx:]` resta fuori da un blocco `[T]` in uno show a tempo, o se il copione mescola battute e tempi.

---

## File audio

I file audio delle istruzioni vivono in `script-parser/audio/` con naming convention:

```
{cue_id}_cam{N}.wav
```

Esempio: `ACT1_SC1_CUE01_cam1.wav`

Se `audio_file` non è specificato, il sistema genera il TTS al runtime dalla stringa `text`.

La pre-generazione TTS è manuale (`POST /api/tts/pregenerate`). In modalità Timeline il server controlla la cache senza generare nulla e avvisa, al caricamento e allo start, se mancano audio.

**Raccomandazione:** pre-registrare tutti i file prima dell'evento per eliminare latenza TTS e garantire la voce della regia reale.

---

## Script di esempio completo

Vedi [`sample_script.json`](sample_script.json) per uno script di esempio con 2 atti, 4 scene e 8 cue.
