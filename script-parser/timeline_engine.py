"""
timeline_engine.py
------------------
Motore della modalità Timeline: le cue scattano a istanti prestabiliti
(trigger "time", campo at_seconds) contati da uno start unico (T0).

Affiancato al CueEngine, senza modificarlo: usa la stessa callback
on_cue_fired(FiredCue), quindi dispatcher, code per camera e TTS restano
invariati.

Principi:
- Un solo start per show. Dopo uno stop serve reset() prima di ripartire.
- Pausa / ripresa: in pausa il timecode si ferma e nessuna cue a tempo parte;
  alla ripresa T0 si sposta in avanti della durata della pausa, così la
  timeline riprende esattamente da dove si era fermata.
- L'orologio è sul server (time.monotonic): riferimento unico per tutti i client.
- Le Cue sono gli stessi oggetti di state.all_cues: una cue scattata o saltata
  a mano (cue.fired = True) viene saltata anche dal timeline.
- Cue con lo stesso tempo escono insieme, nell'ordine del copione.
- Gira come task asyncio nel loop del server (non in un thread): la callback
  on_cue_fired usa asyncio.create_task.
"""

import asyncio
import logging
import time
from typing import Callable, Optional

from cue_engine import FiredCue
from script_parser import Cue, format_seconds

log = logging.getLogger("intercom.timeline")

# Passo massimo di attesa: il loop si risveglia almeno così spesso per
# accorgersi di cue scattate a mano o di uno stop.
MAX_SLEEP = 0.25


class TimelineEngine:
    def __init__(
        self,
        cues: list[Cue],
        on_cue_fired: Optional[Callable[[FiredCue], None]] = None,
        on_finished: Optional[Callable[[], None]] = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        # Ordinamento stabile: a parità di tempo vale l'ordine del copione
        self.cues = sorted(
            (c for c in cues if c.trigger.type == "time"),
            key=lambda c: c.trigger.at_seconds,
        )
        self.on_cue_fired = on_cue_fired
        self.on_finished = on_finished
        self._clock = clock
        self._t0: Optional[float] = None          # clock() allo start
        self._stopped_at: Optional[float] = None  # clock() allo stop: il timecode si ferma qui
        self._paused_at: Optional[float] = None   # clock() all'inizio della pausa in corso
        self._started_at: Optional[float] = None  # time.time() allo start (per i client)
        self._task: Optional[asyncio.Task] = None
        self._history: list[FiredCue] = []
        self.finished: bool = False

    # ------------------------------------------------------------------
    # Stato
    # ------------------------------------------------------------------
    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    @property
    def started(self) -> bool:
        return self._t0 is not None

    @property
    def stopped(self) -> bool:
        return self._stopped_at is not None

    @property
    def paused(self) -> bool:
        return self._paused_at is not None and not self.stopped

    @property
    def clock_running(self) -> bool:
        """L'orologio dello show corre: partito, non in pausa, non fermato. Resta
        vero anche dopo l'ultima cue (lo show continua), a differenza di `running`."""
        return self._t0 is not None and not self.stopped and self._paused_at is None

    @property
    def elapsed(self) -> float:
        """Secondi trascorsi da T0 (0 se non partito, congelato in pausa e dopo lo stop)."""
        if self._t0 is None:
            return 0.0
        if self._stopped_at is not None:
            end = self._stopped_at
        elif self._paused_at is not None:
            end = self._paused_at
        else:
            end = self._clock()
        return max(0.0, end - self._t0)

    @property
    def next_cue(self) -> Optional[Cue]:
        return next((c for c in self.cues if not c.fired), None)

    def status(self) -> dict:
        nxt = self.next_cue
        return {
            "running": self.running,            # il loop delle cue è attivo
            "clock_running": self.clock_running,  # il timecode avanza
            "started": self.started,
            "paused": self.paused,
            "stopped": self.stopped,
            "finished": self.finished,
            "started_at": self._started_at,     # epoch secondi (time.time) di T0
            "server_time": time.time(),
            "elapsed": round(self.elapsed, 3),
            "cues_total": len(self.cues),
            "cues_fired": sum(1 for c in self.cues if c.fired),
            "next_cue_id": nxt.cue_id if nxt else None,
            "next_at_seconds": nxt.trigger.at_seconds if nxt else None,
        }

    # ------------------------------------------------------------------
    # Comandi
    # ------------------------------------------------------------------
    def start(self, lead: float = 0.0) -> None:
        """Fissa T0 e avvia l'orologio. Richiede un loop asyncio attivo.
        `lead` = secondi trascorsi tra l'evento reale di start e questa chiamata
        (es. rilevamento audio + rete): T0 viene anticipato di tanto."""
        if self.running:
            raise RuntimeError("Timeline già in corso")
        if self.started:
            raise RuntimeError("Timeline già avviata: fai reset prima di ripartire")
        if not self.cues:
            raise RuntimeError("Nessuna cue a tempo nel copione")
        lead = max(0.0, float(lead))
        self._t0 = self._clock() - lead
        self._stopped_at = None
        self._paused_at = None
        self._started_at = time.time() - lead
        self.finished = False
        self._task = asyncio.get_running_loop().create_task(self._run())
        log.info(f"⏱ Timeline START | anticipo {lead * 1000:.0f}ms | {len(self.cues)} cue | "
                 f"ultima a {format_seconds(self.cues[-1].trigger.at_seconds)}")

    def pause(self) -> None:
        """Ferma il timecode e le cue a tempo, in modo reversibile con resume()."""
        if not self.started or self.stopped:
            raise RuntimeError("La timeline non è in corso")
        if self.paused:
            raise RuntimeError("Timeline già in pausa")
        self._paused_at = self._clock()
        if self._task is not None:
            self._task.cancel()
        self._task = None
        log.info(f"⏱ Timeline PAUSA a {format_seconds(self.elapsed)}")

    def resume(self) -> float:
        """Riprende dopo una pausa: T0 avanza della durata della pausa, così il
        timecode e le cue riprendono da dove erano. Ritorna i secondi di pausa."""
        if not self.paused:
            raise RuntimeError("La timeline non è in pausa")
        pause_len = self._clock() - self._paused_at
        self._t0 += pause_len
        self._started_at += pause_len     # i client calcolano il timecode da qui
        self._paused_at = None
        if self.next_cue is not None:     # dopo l'ultima cue il loop non serve più
            self._task = asyncio.get_running_loop().create_task(self._run())
        log.info(f"⏱ Timeline RIPRESA a {format_seconds(self.elapsed)} "
                 f"(pausa di {pause_len:.1f}s)")
        return pause_len

    def stop(self) -> bool:
        """Ferma l'orologio (il timecode si congela) e le cue. Le cue già scattate
        restano tali. Ritorna True se l'orologio, una pausa o il loop erano in corso."""
        was_running = self.running or self.clock_running or self.paused
        if self._task is not None:
            self._task.cancel()
        self._task = None
        if self.started and not self.stopped:
            # In pausa il timecode resta quello della pausa
            self._stopped_at = self._paused_at if self._paused_at is not None else self._clock()
        if was_running:
            log.info(f"⏱ Timeline STOP a {format_seconds(self.elapsed)}")
        return was_running

    def reset(self) -> None:
        """Ferma, azzera T0 e riarma tutte le cue a tempo."""
        self.stop()
        self._t0 = None
        self._stopped_at = None
        self._paused_at = None
        self._started_at = None
        self.finished = False
        for c in self.cues:
            c.fired = False
        self._history.clear()

    # ------------------------------------------------------------------
    # Persistenza (riavvio del server a metà show)
    # ------------------------------------------------------------------
    def snapshot(self) -> dict:
        """Stato da salvare su disco. Il riferimento è l'orologio di sistema
        (started_at, epoch): il monotonic non sopravvive a un riavvio."""
        return {
            "started": self.started,
            "started_at": self._started_at,
            "elapsed": self.elapsed,
            "paused": self.paused,
            "stopped": self.stopped,
            "finished": self.finished,
            "fired": [c.cue_id for c in self.cues if c.fired],
        }

    def restore(self, snap: dict) -> list[str]:
        """Riprende da uno snapshot dopo un riavvio. Se la timeline correva,
        il tempo trascorso a server spento viene contato. Le cue scadute nel
        frattempo sono segnate come uscite senza inviarle (una cue persa non ha
        più validità). Ritorna i loro id."""
        fired = set(snap.get("fired") or [])
        for c in self.cues:
            if c.cue_id in fired:
                c.fired = True
        if not snap.get("started"):
            return []
        now = self._clock()
        if snap.get("stopped") or snap.get("paused") or not snap.get("started_at"):
            elapsed = max(0.0, float(snap.get("elapsed") or 0.0))
        else:
            elapsed = max(0.0, time.time() - float(snap["started_at"]))
        self._t0 = now - elapsed
        self._started_at = time.time() - elapsed
        self._stopped_at = now if snap.get("stopped") else None
        self._paused_at = now if (snap.get("paused") and not snap.get("stopped")) else None
        self.finished = bool(snap.get("finished"))
        missed = []
        for c in self.cues:
            if not c.fired and c.trigger.at_seconds <= elapsed:
                c.fired = True
                missed.append(c.cue_id)
        if self.clock_running:
            if self.next_cue is not None:
                self._task = asyncio.get_running_loop().create_task(self._run())
            else:
                self.finished = True
        stato = "FERMA" if self.stopped else "IN PAUSA" if self.paused else "IN CORSO"
        log.info(f"⏱ Timeline RIPRISTINATA {stato} a {format_seconds(elapsed)} | "
                 f"cue saltate durante il riavvio: {len(missed)}")
        return missed

    # ------------------------------------------------------------------
    # Loop
    # ------------------------------------------------------------------
    async def _run(self) -> None:
        try:
            while True:
                nxt = self.next_cue
                if nxt is None:
                    self.finished = True
                    log.info(f"⏱ Timeline FINITA a {format_seconds(self.elapsed)}")
                    if self.on_finished:
                        self.on_finished()
                    return
                wait = nxt.trigger.at_seconds - self.elapsed
                if wait > 0:
                    await asyncio.sleep(min(wait, MAX_SLEEP))
                    continue
                # Scatta tutte le cue già scadute (stesso tempo o ritardo del loop)
                self._fire_due()
        except asyncio.CancelledError:
            pass
        except Exception as e:
            log.error(f"⏱ Timeline errore nel loop: {e}", exc_info=True)

    def _fire_due(self) -> None:
        now = self.elapsed
        for cue in self.cues:
            if cue.fired:
                continue
            if cue.trigger.at_seconds > now:
                break
            cue.fired = True
            late_ms = (now - cue.trigger.at_seconds) * 1000
            fc = FiredCue(
                cue=cue,
                matched_text=f"[T {format_seconds(cue.trigger.at_seconds)}]",
                confidence=1.0,
            )
            self._history.append(fc)
            log.info(f"⏱ {cue.cue_id} a {format_seconds(now)} "
                     f"(previsto {format_seconds(cue.trigger.at_seconds)}, "
                     f"ritardo {late_ms:.0f}ms)")
            if self.on_cue_fired:
                self.on_cue_fired(fc)
