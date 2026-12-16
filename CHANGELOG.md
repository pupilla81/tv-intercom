## [0.16.1] - 2026-12-16 — Istruzioni a schermo bloccato su iPhone

Branch `fix/ios-instructions-audio`.

### Corretto
- **iPhone (Safari e Chrome), istruzioni a schermo bloccato**: la voce della regia passava, le istruzioni no; allo sblocco si sentivano tutte insieme (es. 3 cue mandate a schermo bloccato, ascoltate in fila appena sbloccato). Ogni istruzione creava un motore audio (`AudioContext`) nuovo, che iOS a schermo bloccato fa nascere in pausa e avvia solo allo sblocco. Ora le istruzioni suonano sul motore audio del sottofondo, creato col tocco su ENTRA IN SERVIZIO e sempre acceso
- **Mai più cue accumulate**: se un'istruzione non può partire subito (audio sospeso dal sistema, o ritardo oltre 4 s) non viene suonata più tardi, e il LOG lo scrive con l'invito a premere RIASCOLTA. Coerente con la regola delle cue: una cue in ritardo non vale più. RIASCOLTA, che parte da un tocco dell'operatore, riaccende l'audio se serve

## [0.16.0] - 2026-12-15 — Controlli di regia: CHIUDI TUTTI, chiamata, microfono chiuso dalla regia, SETTINGS

Branch `feature/intercom-controls` (punti 10.2c e 10.3 "Tasto CALL" / "Sblocca tutti" di `claude/features-evaluation.md`), unito in `main` il 15/12/2026. Provati sul campo CHIUDI TUTTI, chiamata, microfono chiuso dalla regia e SETTINGS. La vibrazione nell'app Android resta da provare: richiede di ricompilare l'app, rimandato alla Fase 4 (app nativa); fino ad allora l'app si comporta come prima.

### Aggiunto
- **CHIUDI TUTTI** (intercom-board, modalità LATCH): sotto TUTTI, chiude con un tocco i canali aperti, senza aprire gli altri. Prima, per chiudere CAM1 e CAM3 aperte singolarmente, si premeva TUTTI due volte e per un attimo si parlava a tutte le camere. Si evidenzia in arancione quando c'è almeno un canale aperto; in PTT non compare
- **CHIAMA REGIA** (app operatore): nuovo pulsante accanto a RIASCOLTA. L'operatore chiama la regia senza parlare:
  - intercom-board: la camera lampeggia in giallo con 📣 CHIAMA, riga nel log e bip breve (attivabile nelle SETTINGS); la dashboard scrive la chiamata nel log
  - la chiamata si chiude quando la regia apre il canale di quella camera, oppure da sola dopo 30 s
  - sull'app il pulsante mostra CHIAMATA INVIATA fino alla risposta o ai 30 s; se le istruzioni sono scollegate avvisa che la chiamata non è partita
- **Vibrazione quando la regia apre il canale** (app operatore): breve vibrazione ogni volta che la regia apre il canale della camera, così l'operatore se ne accorge anche col telefono in tasca. Chiude anche una chiamata in corso
- **Vibrazione nell'app Android**: il telefono non vibrava mai dentro l'app, nemmeno quando la camera va in onda (tally rosso): al manifest dell'app (`tv-intercom-android`) mancava il permesso `VIBRATE`, quindi il WebView ignorava `navigator.vibrate`. Ora l'app ha il permesso e un comando nativo `Android.vibrate("on,off,…")`; la pagina operatore usa un'unica funzione `buzz()`, che sceglie il comando nativo dentro l'app e `navigator.vibrate` nel browser. Serve ricompilare e reinstallare l'app: le modifiche native stanno solo nella cartella locale `tv-intercom-android` (non è un repository git), da riprendere nella Fase 4
- **Microfono chiuso dalla regia** (10.2c): nuovo pulsante 🎙 nella riga di ogni camera dell'intercom-board. È diverso da 🔊, che abbassa solo l'ascolto in regia: questo chiude davvero il microfono sul telefono, utile soprattutto in conference, dove un microfono aperto lo sentono tutte le camere
  - sul telefono il pulsante diventa rosso con MIC CHIUSO DALLA REGIA e non si può aprire, nemmeno col tasto PTT dell'app Android; vibra quando la regia lo chiude
  - due stati separati: quello dell'operatore e quello della regia. Al rilascio, secondo le SETTINGS dell'intercom-board: **resta chiuso** (predefinito, l'operatore lo riapre se serve) oppure **torna com'era** (si riapre solo se l'operatore l'aveva lasciato aperto)
  - nella matrice la camera mostra MIC CHIUSO e il pulsante 🚫 rosso. Lo stato sta sul server, vale per tutti i pannelli regia aperti e viene rimandato al telefono a ogni connessione (dopo un riavvio del server il telefono si sblocca)
- **SETTINGS dell'intercom-board** (⚙ nell'intestazione), salvate nel browser e valide solo per quel pannello:
  - **microfono della regia**, cambiabile a caldo senza ricaricare (prima si sceglieva solo all'ingresso e non veniva ricordato)
  - **uscita audio (cuffia)** per voci delle camere, conference e bip, dove il browser lo permette (Chrome, Edge)
  - comportamento del microfono dell'operatore quando la regia lo rilascia
  - bip delle chiamate sì/no, con pulsante di prova

### Server
- Nuovi messaggi: `call` da `/ws/camera` (inoltrato alla regia come `camera_call`), `regia_mute` da `/ws/director` (inoltrato all'operatore e notificato a tutte le regie come `regia_mute_state`), `regia_mutes` nel messaggio `init` della regia, stato `regia_mute` mandato all'operatore a ogni connessione

## [0.15.0] - 2026-12-15 — Recupero della connessione

Branch `feature/hardening` (punti 10.2a e 10.2b di `claude/features-evaluation.md`), unito in `main` il 15/12/2026. Provato sul campo: modalità aereo, connessione bloccata, riavvio del server e di LiveKit, Wi-Fi della regia spento, stessa camera su due telefoni, schermo bloccato (Honor 400 per 40 min con cuffia Bluetooth, Huawei P20 Pro).

### Aggiunto
- **Intercom-board, riconnessione automatica delle room LiveKit**: prima, su `Disconnected`, la regia scriveva solo nel log e la camera restava muta fino al ricaricamento della pagina. Ora ogni room (cam1…camN e general) si ricollega da sola:
  - le cadute brevi le recupera LiveKit stesso (`Reconnecting`/`Reconnected`, stessa room e stesso microfono)
  - se LiveKit rinuncia, la room viene chiusa del tutto (listener, audio, microfono) e si rientra con un **token nuovo** (i token durano 4 h), con attese crescenti 1-2-4-8-15 s (±20%, così le room non ripartono tutte insieme); dopo 60 s di tentativi falliti la camera passa a rosso ma si continua a riprovare ogni 15 s
  - una room che fallisce già al primo collegamento ora viene ritentata (prima restava persa)
  - **stato nella matrice**, che vale più di OFFLINE/STANDBY: COLLEGO…, RICONNESSIONE (arancio tratteggiato), SCOLLEGATA (rosso), ALTRA REGIA (la stessa room aperta da un altro pannello regia: nessun tentativo automatico, per non buttarsi fuori a vicenda). Toccare una camera scollegata la ricollega subito invece di trasmettere
  - intestazione con il conteggio delle room e pulsante **↻ RICOLLEGA TUTTO** quando qualcosa è scollegato; nuovo tentativo immediato quando torna la rete (`online`) o la pagina torna in primo piano
  - **canale chiuso dopo una caduta** (decisione 15/12/2026): un canale in TX (PTT o latch) si chiude quando la sua room cade e resta chiuso al rientro; si riapre dalla matrice
  - conference: se la room cade, la regia rientra da sola con lo stesso token finché la conference resta aperta
- **App operatore (`operator-livekit.html`), connessione controllata e banner a tre stati**:
  - **controllo del pong**: ping ogni 5 s; se la risposta non arriva entro 8 s la connessione istruzioni è considerata bloccata (tipico su rete mobile: il telefono la crede aperta ma non passa niente) e se ne apre subito un'altra. Se il telefono ha rallentato i timer (pagina in secondo piano) non scatta il falso allarme: si riparte con un ping nuovo. Al ritorno in primo piano la linea viene verificata subito
  - attese crescenti 1-2-4-8-15 s per istruzioni e voce, al posto dei tentativi fissi ogni 3–5 s; una sola connessione alla volta (prima il ritorno in primo piano o il tasto ↻ potevano aprirne due)
  - voce: usa le riconnessioni brevi di LiveKit; se LiveKit rinuncia chiude tutto (room, microfono, VU meter, audio) e rientra con un token nuovo. Prima ogni tentativo lasciava aperti room e microfoni vecchi
  - **banner in alto**: verde COLLEGATO ✓ per 3 s quando torna tutto a posto, giallo RICONNESSIONE IN CORSO… (dice se mancano istruzioni, voce o entrambe), rosso NON RIESCO A COLLEGARMI dopo 60 s con il pulsante **↻ RIENTRA** (azzera le attese e ricollega subito tutto); i tasti ↻ sui badge fanno lo stesso
  - **camera aperta su un altro dispositivo**: banner rosso dedicato e nessun tentativo automatico, sia per la voce (`DUPLICATE_IDENTITY` di LiveKit) sia per le istruzioni (il server chiude la connessione vecchia con il codice 4000); RIENTRA la riprende su questo telefono. Prima i due telefoni avrebbero continuato a buttarsi fuori a vicenda
  - **microfono chiuso dopo una caduta della voce** (decisione 15/12/2026): riparte sempre chiuso con TOCCA PER PARLARE, anche se prima era aperto. Durante una riconnessione breve di LiveKit resta com'era
  - conference: se la room cade, l'operatore rientra da solo con lo stesso token finché la regia non la chiude

- **Dashboard e tally dell'intercom-board, linea controllata**: il WebSocket `/ws/director` non mandava ping, quindi con il Wi-Fi della regia spento la dashboard non se ne accorgeva (Windows tiene la connessione "aperta") e continuava a mostrare le camere con l'ultimo stato noto fino al ritorno della rete. Ora il server risponde al ping anche su `/ws/director`, e dashboard e striscia tally dell'intercom-board fanno lo stesso controllo della PWA (ping ogni 5 s, risposta entro 8 s, attese crescenti 1-2-4-8-15 s, una connessione alla volta, nuovo tentativo immediato su `online` e al ritorno in primo piano). Finché la linea è giù:
  - dashboard: riquadri delle camere, barra camere e tally del prompter **sbiaditi**, scritta **NON AGGIORNATO** al posto di ONLINE/OFFLINE e nel contatore, LED CTRL ambra (spento dopo 60 s); il polling HTTP non rimette lo stato finché il WebSocket non torna. Nel log una riga alla caduta e una al rientro ("riconnesso dopo N s") invece di una ogni 3 s
  - intercom-board: striscia tally sbiadita con sorgente "non aggiornato"

- **Sottofondo che tiene sveglia l'app a schermo bloccato**: la pagina operatore cercava `/operator/silent.mp3`, che nella repo non esiste, quindi il sottofondo "modalità Spotify" non partiva mai, e il circuito del microfono manda in uscita solo zeri. Per alcuni telefoni l'app risultava muta: l'Honor 400 (MagicOS) la congela circa 1 minuto dopo il blocco dello schermo, mentre la voce della regia (audio vero) la teneva sveglia. Anche Chrome e Firefox sullo stesso telefono si congelano, quindi è una regola di MagicOS. Ora la pagina operatore suona un **tono a 19 kHz (inaudibile) con Web Audio**, la stessa strada dell'audio WebRTC della voce. Una prima versione con un elemento `<audio>` in loop teneva viva l'app ma toglieva la voce della regia (in cuffia e dallo speaker) finché l'operatore non apriva il microfono: un lettore multimediale prende il "fuoco audio" di Android, mentre Web Audio no. L'elemento `<audio>` resta nella pagina, senza file. Il pulsante **SOTTOFONDO** nella barra del LOG sceglie il livello (SPENTO / -60 / -50 / -40 dB, ricordato sul telefono); il LOG segnala se il sistema sospende il sottofondo. **Predefinito -40 dB**: provato sull'Honor 400 con cuffia Bluetooth, 40 minuti a schermo bloccato con voce e istruzioni regolari e pausa massima dei timer di 1 s. La PWA istruzioni (`index.html`, senza voce) usa invece il nuovo `client-operator/keepalive.wav` (stesso tono, 1 s in loop) al posto dell'audio incorporato, che era troncato
- **Intercom-board, stato APP FERMA**: se l'operatore risulta ancora nella room voce ma il server ha chiuso le sue istruzioni (nessun ping da 15 s), la camera passa a **APP FERMA** in rosso, con una riga nel log, invece di STANDBY. È il caso di un telefono che congela l'app a schermo bloccato (Honor 400, MagicOS): LiveKit tiene in vita la sessione voce, ma l'operatore non sente né regia né istruzioni. Margine di 4 s per non segnalare un'app che si sta solo collegando; niente segnalazione mentre la linea della regia è giù. Quando l'app riparte la camera torna normale e il log scrive "app di nuovo attiva". Lo stato delle istruzioni arriva dal server sulla stessa linea del tally (`init`, `camera_connected`, `camera_disconnected`)
- Log del server più chiaro: alla chiusura di una connessione camera non più registrata dice "sostituita da una nuova o già tolta dal controllo dei ping" (prima diceva sempre "già sostituita", anche quando l'aveva chiusa il controllo dei 15 s)
- **Diagnostica dello schermo bloccato** (per capire il caso Honor 400): nell'app operatore, mentre è in secondo piano, il LOG segna i messaggi ricevuti, i cambi di stato dell'audio di sistema e della voce, l'audio silenzioso fermato dal sistema e ogni istruzione che non si riesce a riprodurre; al ritorno in primo piano scrive un riepilogo (ping inviati e risposte, pausa massima dei timer, ultimo messaggio dal server, stato di istruzioni e voce). Il LOG tiene 60 righe invece di 30. Il server segna nel suo log quando una camera manda un ping dopo più di 10 s di silenzio (normalmente ogni 5 s)

### Corretto
- **Rosso dopo 60 s puntuale**: nella PWA e nell'intercom-board lo stato NON RIESCO / SCOLLEGATA compariva solo al tentativo successivo ai 60 s (fino a circa 75 s); ora compare a 60 s e resta rosso anche durante i tentativi seguenti
- **Server, camera senza istruzioni dopo una riconnessione**: quando la PWA si ricollegava, la chiusura (anche molto più tardi) della connessione vecchia toglieva dalla lista la camera **nuova** e ne fermava la coda delle cue: il telefono restava verde ma le istruzioni non arrivavano più. Ora si toglie solo la connessione ancora registrata, e la vecchia viene chiusa subito dal server (codice 4000, in background). Stessa correzione per un invio fallito a una camera già riconnessa
- **Schermo sempre acceso** (`operator-livekit.html`): la ripresa al ritorno in primo piano c'era già, ma due volte, e uno dei due gestori ignorava il pulsante SCHERMO: con SCHERMO NORMALE, dopo un cambio app lo schermo tornava sempre acceso. Ora un solo gestore, che rispetta il pulsante e parte solo dopo ENTRA IN SERVIZIO
- Audio delle room: gli elementi `<audio>` vengono tolti quando un track sparisce o la room si chiude (prima restavano nella pagina a ogni riconnessione)

### Modificato
- `livekit-client` caricato dal CDN alla versione fissa **2.26.3** (prima senza versione, cioè sempre l'ultima) in `operator-livekit.html` e `intercom-board.html`: le riconnessioni dipendono da come la libreria gestisce questi eventi, e una versione nuova non deve arrivare senza essere provata

## [0.14.1] - 2026-12-14 — Chiavi fuori dal codice

### Sicurezza
- **Chiave e secret LiveKit tolti dal codice**: in `server/livekit_manager.py` erano scritti come valori predefiniti e la repo è pubblica. Ora arrivano solo da `LIVEKIT_KEY` e `LIVEKIT_SECRET`; se una delle due manca il server **non parte** e lo dice nel log. Le chiavi vecchie restano leggibili nella storia di git: vanno considerate compromesse e sostituite (rotazione sul server LiveKit)
- **La API key Deepgram non arriva più al browser**: `GET /api/stt/token` restituiva la key vera a chiunque chiamasse l'indirizzo. Ora il server chiede a Deepgram un token temporaneo (`POST /v1/auth/grant`, 30 s) e manda alla dashboard solo quello (`access_token`); il WebSocket di Deepgram si apre con `['bearer', token]` e resta aperto anche dopo la scadenza. La key deve avere ruolo **Member** o superiore
- Dashboard: il token viene chiesto dopo il permesso del microfono, così non scade mentre il browser aspetta la conferma; se il server non lo concede, il log STT mostra il motivo
- Controllate anche le chiavi ElevenLabs e Deepgram: nel codice e nella storia della repo non ci sono, arrivano solo da `ELEVENLABS_API_KEY` e `DEEPGRAM_API_KEY` (facoltative: senza, TTS e STT restano disattivati)

## [0.14.0] - 2026-12-14 — Etichette camere e tally ATEM provato sul mixer

Unita in `main` dal branch `feature/camera-labels`. Il tally ATEM, entrato con la 0.13.0, è stato provato per la prima volta con un ATEM Mini Pro vero: tagli, transizioni AUTO, driver spento e riavvio dell'ATEM (il tally torna da solo appena il mixer è pronto) verificati sui telefoni. Guida al driver: [`docs/tally-atem.md`](docs/tally-atem.md).

### Aggiunto
- **Nomi delle camere** (es. "STEADICAM", "PALCO SX") impostabili da SETTINGS → CAMERE — NOMI. Sono solo visualizzazione: il numero resta l'identificativo ovunque (room LiveKit, mappatura tally, `[CAMx:]` nei copioni, link `?cam=N`), quindi un copione resta valido anche se i nomi cambiano da uno show all'altro
  - server: `server/camera_labels.json` (escluso da git), `GET` / `POST /api/cameras/labels`; nomi in maiuscolo, al massimo 12 caratteri, vuoto = solo numero
  - al salvataggio la regia riceve `camera_labels` su `/ws/director` (anche nel messaggio `init`) e ogni operatore il proprio `camera_label`: i nomi cambiano senza ricaricare le pagine
  - formato: "2 · STEADICAM" nei testi in linea, "CAM 2" quando la camera non ha nome
- **Dashboard**: nome sotto "CAM N" nelle schede camere della Home; nomi nella barra camere, nelle cue (lista, "Prossimo cue", prompter), nella mappatura tally, nei link operatori e nel log connessioni; nome nel tooltip delle caselle tally del prompter
- **Intercom-board**: nome sotto "CAM N" nei tasti della matrice (colonna allargata a 96 px), sotto "C N" nei tasti conference (ora su più righe, per leggere i nomi), nello stato "TX →", nello stato della conference, nei log e nei tooltip
- **App operatore** (`operator-livekit.html` e PWA istruzioni `index.html`): nome sotto il numero grande ("CAMERA" resta sopra), nella schermata ENTRA IN SERVIZIO ("2 · STEADICAM") e nel titolo del lettore sulla schermata di blocco ("TV Intercom — 2 · STEADICAM"); l'ultimo nome ricevuto è ricordato dal telefono

### Corretto
- **App Android ferma alla versione vecchia della pagina operatore**: la WebView dell'app riusava dalla sua cache `operator-livekit.html` e non vedeva gli aggiornamenti del server. Ora le pagine e gli script di `/operator/` hanno `Cache-Control: no-cache`: a ogni apertura il telefono chiede al server se sono cambiate (se no, risposta 304 senza scaricarle di nuovo)
- **Driver tally ATEM (`stt-tracker/tally_atem.py`), primo collegamento al mixer vero**:
  - la connessione falliva sempre ("non raggiungibile"): PyATEMMax aspetta di default 1 s, troppo poco per l'handshake completo dell'ATEM. Ora 5 s per tentativo, regolabile con `--timeout`
  - `--scan` dava falsi positivi (dopo l'ATEM vero risultavano "trovati" anche gli IP successivi): PyATEMMax riusa lo stesso socket UDP e i pacchetti in ritardo dell'ATEM venivano letti come risposte degli IP dopo. Ora un oggetto nuovo per ogni IP
  - tutti gli input risultavano OFF: PyATEMMax dà PROGRAM e PREVIEW come costanti (`input1`), non come numeri, e il confronto con il numero dell'input falliva sempre. Ora vengono convertiti
  - se l'ATEM non risponde o lo stato iniziale non arriva completo il driver riprova da solo con una connessione nuova (`--timeout` per tentativo, default 5 s; `--retries`, default all'infinito); buffer di ricezione UDP più grande
  - **connessione a caso (al primo tentativo o al quindicesimo): bug di PyATEMMax 1.0b9.** Il gestore del comando `InCm` (fine dello stato iniziale) si chiama `_handle_InCm` ma la libreria cerca `_handleInCm`, quindi non viene mai eseguito: la connessione si completava solo se l'ATEM mandava per caso un pacchetto vuoto subito dopo, raro mentre trasmette il timecode. Il driver aggiunge il gestore mancante all'avvio
  - se la connessione fallisce il driver dice dove si è fermata e rimanda al capitolo Firewall della guida: Windows Firewall può bloccare le risposte dell'ATEM a `python.exe` (successo anche con il vecchio atem-tally), anche quando la rete è classificata come Pubblica
  - nuova guida [`docs/tally-atem.md`](docs/tally-atem.md): avvio del driver, opzioni, mappatura, regole firewall per Windows, macOS e Linux, problemi comuni
  - log: `-v` passi principali, `-vv` ogni pacchetto dell'ATEM; nascoste le centinaia di righe sui comandi del firmware che PyATEMMax non conosce e quelle per ogni frame

Invariati: nome dell'app sul telefono (manifest, "CAM N") e notifica push del service worker (non usata dal server).

## [0.13.0] - 2026-12-14 — Modalità Timeline

Unita in `main` insieme al lavoro del branch `feature/tally` (tally ATEM), da cui `feature/timeline` era partito. Guida d'uso: [`docs/timeline.md`](docs/timeline.md).

### Aggiunto
- **Modalità Timeline** (cue a tempo da uno start unico T0), alternativa alla modalità STT:
  - `script-parser/timeline_engine.py` — `TimelineEngine` affiancato al `CueEngine`, stessa callback `on_cue_fired`
  - trigger `time` con `at_seconds` nel parser; modalità dello show decisa al caricamento (`stt` | `timeline`)
  - `POST /api/timeline/start` (start manuale, `source` pronto per il rilevatore audio), `POST /api/timeline/stop`, `GET /api/timeline/status`
  - comandi `timeline_start` / `timeline_stop` via `/ws/director`
  - eventi regia `timeline_started`, `timeline_stopped`, `timeline_finished`; `cue_fired` con `trigger_type` e `at_seconds`
- **Convertitore**: sintassi `[T mm:ss]` / `[T hh:mm:ss]` con decimali facoltativi, id `S<n>-T<nn>`
- **Descrizione delle cue a tempo** (`[T 1:26 - Inizio ritornello]`): riferimento per la regia come per le manuali, per poterle scattare a mano sapendo a cosa si riferiscono
- **Dashboard**: cue a tempo con badge TEMPO e orario + descrizione nella lista cue, nei pulsanti manuali, in "Prossimo cue" e nel prompter (blocco `time_desc`); conteggio TEMPO / MANUALI nel riquadro copione
- **Errori chiari sul copione** (con numero di riga): tempo scritto male, `[T]` senza istruzioni, tempi fuori ordine, `[CAMx:]` fuori da un blocco `[T]`, copione misto battute + tempi
- `cues_time` nei conteggi (`/api/status`, upload, convert); `at_seconds` in `/api/cues` e nel prompter
- **Avviso cache TTS** in modalità Timeline (al caricamento e allo start), senza generare: la pre-generazione resta manuale

- **Timecode e START/STOP nell'intestazione della dashboard**, visibili in tutte le schede (Home, Prompter, Settings):
  - timecode `hh:mm:ss:ff` a 25 o 50 fps, commutabile (scelta ricordata dal browser); calcolato sull'orologio del server, sincronizzato a ogni polling di stato
  - stati PRONTO / IN CORSO / CUE FINITE / FERMO; START solo da PRONTO, STOP con conferma
  - dopo l'ultima cue il timecode continua (lo show prosegue); allo STOP si congela, anche dopo un ricaricamento della pagina
  - `TimelineEngine`: campo `clock_running` e tempo congelato allo stop; `/api/timeline/stop` ferma anche l'orologio dopo l'ultima cue
- **PAUSA / RIPRENDI** della timeline, accanto a START e STOP:
  - in pausa il timecode si ferma (lampeggia) e nessuna cue a tempo parte; le cue manuali restano scattabili
  - alla ripresa T0 avanza della durata della pausa: timecode e cue riprendono dal punto esatto
  - `POST /api/timeline/pause` e `/api/timeline/resume`, comandi `timeline_pause` / `timeline_resume` via `/ws/director`, eventi `timeline_paused` / `timeline_resumed`
  - STOP resta definitivo e funziona anche durante una pausa
- **Start da segnale audio (rilevatore a soglia)**, pannello START AUDIO in Home, visibile solo con un copione a tempo:
  - ascolta il dispositivo scelto in DISPOSITIVO DI INPUT, con un proprio `AudioContext` e senza le elaborazioni del browser (niente controllo automatico del guadagno)
  - soglia in dBFS e durata minima sopra soglia (ignora clic e colpi brevi; buchi sotto i 30 ms non azzerano il conteggio); la logica gira in un `AudioWorklet`, sul thread audio
  - ARMA / DISARMA: armabile solo con la timeline PRONTA; dopo lo start si disarma da solo, dopo un RESET va riarmato a mano; lo stato ARMATO compare anche nella barra in alto
  - T0 coincide con l'inizio reale del suono: il browser manda `lead_ms` (tempo dall'inizio del suono + metà del tempo di rete + correzione manuale) e il server anticipa T0 di tanto
  - impostazioni ricordate dal browser
- **Ripresa dopo un riavvio del server (T0 persistito)**: copione attivo e stato della timeline sono salvati in `server/timeline_state.json` a ogni cambio (caricamento, start, pausa, ripresa, stop, reset, cue uscita o saltata)
  - all'avvio il server ricarica il copione e riprende la timeline: in corso conta anche il tempo a server spento, in pausa e fermata restano tali
  - le cue scadute mentre il server era spento sono segnate come uscite senza inviarle (una cue persa non ha più validità) e vengono elencate nel log
  - la dashboard, ricollegandosi, mostra l'avviso del riavvio con le cue saltate
  - il file viene tolto quando si carica un copione STT o si cancella il copione; è escluso da git
- Durata minima del rilevatore a partire da 5 ms (prima 20), per le subtracce click
- `docs/timeline.md`: guida d'uso della modalità Timeline
- `POST /api/timeline/start` accetta `lead_ms` (0–10000); l'evento `timeline_started` lo riporta
- **Svuota cache audio del copione** in SETTINGS → TTS: cancella (memoria e disco) gli audio generati per il copione caricato, con conferma; gli altri copioni non vengono toccati. Serve a rifare le voci dopo un cambio di voce o di parametri. Riga di stato "N/M audio pronti" del copione caricato. Endpoint `GET /api/tts/cache` e `POST /api/tts/cache/clear-script`, evento regia `tts_cache_cleared`
- Il pulsante **⟳ RIGENERA** diventa **⟳ PRE-GENERA**: genera solo gli audio mancanti (era già così, ma il nome faceva pensare a una rigenerazione completa)
- Etichetta accanto al timecode: **ON AIR** grigio a timecode fermo, rosso pieno quando il timecode corre (anche dopo l'ultima cue); IN PAUSA e FERMO in arancione; ARMATO arancione lampeggiante. Sostituisce STT / PRONTO / IN CORSO / CUE FINITE
- Intestazione della dashboard: niente più testi a capo su schermi stretti (sotto i 1600 px si nasconde "// CONTROL ROOM")

### Modificato
- Il copione viene validato **prima** di resettare lo show caricato e, per l'upload, prima di scriverlo su disco
- `/ws/director`: un comando rifiutato risponde con `{"type": "error"}` invece di chiudere la connessione regia
- `docs/cue-format.md` riallineato: formato piatto, trigger `time`, modalità dello show

### Fix
- Timecode in ritardo di 1–5 s in una scheda duplicata di Chrome, causa vera: duplicando una scheda (come tornando indietro nella cronologia) Chrome riusa le risposte in memoria anche se vecchie, e la dashboard prendeva per buona una `/api/status` di qualche secondo prima. Ora il server manda `Cache-Control: no-store` su `/api/*` e sulle pagine della regia, la dashboard chiede lo stato con `cache: 'no-store'` e scarta le risposte più vecchie dell'ultima ora del server già vista. Effetto collaterale utile: dopo un aggiornamento la dashboard non richiede più `Ctrl+F5`
- Prima correzione parziale dello stesso sintomo: la prima stima dell'orologio del server, presa dal messaggio di benvenuto del WebSocket, veniva trattata come esatta e i riallineamenti successivi venivano scartati per 30 s. Ora è provvisoria e il primo polling la sostituisce; la scheda si riallinea anche appena torna in primo piano
- `goto-scene` non spostava mai il puntatore (confronto `scene_id` stringa/intero)
- `goto-scene` e fire manuale usavano l'indice in `all_cues` invece che nella lista del `CueEngine`

---

## [0.12.0] - 2026-03-28 — Dashboard SETTINGS, STT live nel Prompter, fix conference e latch

### Aggiunto
- **Tab SETTINGS** nella dashboard con layout a due colonne:
  - Link PWA operatore CAM 1-5 (voce+PTT) con pulsanti copia e apertura diretta
  - Link PWA istruzioni (sola ricezione) per ogni camera
  - TTS configurazione spostata qui dalla HOME (voce, modello, stability, similarity, style, test, rigenera)
  - STT parametri: engine selector + slider soglia fuzzy match (50-95%)
  - Link utili: Pannello Intercom, API Docs, uptime server
- **STT live box nel tab Prompter** — sopra la cue queue:
  - LED verde quando STT attivo, grigio quando inattivo
  - Testo trascrizione in tempo reale da STT CLI e STT browser
  - Aggiornato da WS `stt_transcript` (CLI) e direttamente dal browser STT
- **SKIP cue** su tutte le card nel prompter e nella cue queue destra:
  - `POST /api/cues/skip` — marca cue come fired senza inviare audio alle camere
  - Avanza il puntatore engine, notifica regia con `cue_skipped`
- **Overlay "Entra in regia"** nell'intercom-board:
  - Slider volume cuffie con valore iniziale 80%
  - Pulsante test audio TTS
  - VU meter microfono in tempo reale
  - Nota Firefox per Android
- **Master volume + Master mute** nella mode-bar dell'intercom-board:
  - Slider master volume — scala proporzionalmente il volume di tutte le camere
  - Pulsante MASTER mute — muta/smuta tutto l'audio in arrivo
  - Volume camere proporzionale al master: `masterVolume * camVolumes[i]`
- **MediaSession ⏮/⏭** nella PWA operatore per PTT ON/OFF con schermo bloccato

### Modificato
- **HOME col3** semplificata — rimangono solo i cue manuali (TTS config spostata in SETTINGS)
- **cue_engine.py**: normalizzazione accenti con `unicodedata` (stdlib):
  - `mostrerà` = `mostrera` per il fuzzy match — robusto alle trascrizioni STT senza accenti
  - lookahead aumentato da 2 a 4 (finestra di ricerca da 3 a 5 cue)
  - window_max aumentato da 5 a 6
  - pointer avanza correttamente anche per match fuori posizione 0
- **api_stt_chunk**: notifica `stt_transcript` ai director ad ogni chunk ricevuto
- **api_stt_stop**: aggiorna sempre `stt_active=False` indipendentemente da `source`
- **Conference token identity**: `cam{N}-conf` invece di `cam{N}` — elimina conflitti con room individuale
- **intercom-board startMicMeter**: usa `getUserMedia` indipendente da LiveKit — VU meter funziona su tutte le camere, non solo CAM1

### Fix
- **Conference + latch PWA operatore**: `pttTap` in latch ora gestisce correttamente `setConfMic()` — il mic conference si apre/chiude con il latch
- **Conference mic aperto su join**: sostituito `publishTrack+mute` con `setMicrophoneEnabled(true/false)` — mic parte sempre muto
- **Conference URL**: `lkUrl` salvato come variabile globale al momento della connessione, usato in `joinConference` invece di `lkRoom.url` (non esiste)
- **Latch timing bug**: `pttTap` non aveva più logica timing (causa: `isDouble` sempre true su tap normali). Doppio tap per uscire dal latch ora gestito in `touchstart` con variabile separata `lastLatchTap`
- **LED STT header**: `api_stt_stop` aggiornava `stt_active` solo per source!=browser — il poll restituiva sempre `true`. Fix: aggiornamento sempre eseguito
- **LED STT prompter**: non si spegneva allo stop. Fix in `sttStopAuto` e `updateUI`
- **VU meter intercom-board**: funzionava solo su CAM1 perché `startMicMeter(track)` dipendeva dal track LiveKit. Fix: `getUserMedia` indipendente, guard `if (vuInterval) return`
- **Conference camere 3-5 non comunicavano**: identity `cam{N}` in conflitto con room individuale — fix con `cam{N}-conf`
- **Scroll alla prima riga su fire cue**: `markFired` aggiorna solo elementi DOM specifici senza full re-render
- **Auto-scroll prompter**: `setTimeout(50ms)` dopo reflow prima di `scrollIntoView`

### Leggibilità dashboard
- `--muted` da `#3d5060` a `#6a8a9a` — molto più leggibile su sfondo scuro
- Font base `13px`, dialogo prompter `16px`, line-height `2.0`
- Bottoni più grandi con `min-height: 28px` touch-friendly
- Tooltip `title` su tutti i pulsanti principali
