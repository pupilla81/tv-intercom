#!/usr/bin/env python3
# coding: utf-8
"""
tally_atem.py — Driver tally diretto per Blackmagic ATEM → TV Intercom

Si collega a un mixer ATEM (es. Mini Pro) via IP, legge lo stato PROGRAM/PREVIEW
di ogni INGRESSO FISICO, e lo spinge GREZZO (per input) al server via WebSocket.
Il mapping input→camera vive lato SERVER ed è editabile dalla dashboard: qui il
driver resta generico e non sa nulla delle camere TV Intercom.

Gira in LOCALE, sulla stessa LAN dell'ATEM (stesso pattern di deploy dello STT).

Dipendenze:
    pip install PyATEMMax websockets

Esempi:
    # Solo lettura, stampa a console (nessun server) — per verificare l'ATEM
    python tally_atem.py --atem 192.168.1.240 --dry-run

    # Produzione: legge l'ATEM e spinge al VPS
    python tally_atem.py --atem 192.168.1.240 --server wss://tvintercom.duckdns.org

    # Scansione della sottorete per trovare l'ATEM
    python tally_atem.py --scan 192.168.1 --dry-run

    # Introspezione stato (per rifinire stream/transizione sul TUO modello)
    python tally_atem.py --atem 192.168.1.240 --dump

Contratto emesso verso il server (/ws/tally):
    { "type": "tally_state",
      "inputs": { "1": "program", "2": "preview", "3": "off", "4": "off" },
      "stream": true, "atem_connected": true, "ts": 1720000000.123 }
Solo gli input realmente presenti sul mixer compaiono in "inputs".
"""

import argparse
import asyncio
import json
import logging
import signal
import socket
import sys
import time

log = logging.getLogger("tally")

DEFAULT_POLL      = 0.10   # 10 Hz — lettura stato ATEM
DEFAULT_HEARTBEAT = 2.0    # ogni 2s rinviamo lo stato completo (liveness)
DEFAULT_INPUTS    = 8      # input fisici da controllare (Mini Pro=4, futuro=8)


# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------
class _QuietAtemLib(logging.Filter):
    """PyATEMMax non conosce molti comandi dei firmware recenti e li segnala
    a centinaia a ogni connessione: rumore, il tally non ne ha bisogno."""
    NOISE = ("Received UNKNOWN command", "Received: UNKNOWN command", "Wrong value for",
             "UNKNOWN ATEM", "Received: [Time]")
    def filter(self, record):
        return not record.getMessage().startswith(self.NOISE)


def setup_logging(verbose: bool):
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s  %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
    )
    for h in logging.getLogger().handlers:
        h.addFilter(_QuietAtemLib())


# ---------------------------------------------------------------------------
# ATEM
# ---------------------------------------------------------------------------
def scan_subnet(subnet: str):
    """Scansiona subnet.1-254 per trovare switcher ATEM. Ritorna lista di IP.

    Un oggetto nuovo per ogni IP: PyATEMMax riusa lo stesso socket UDP tra una
    connessione e l'altra, e i pacchetti in ritardo dell'ATEM appena trovato
    facevano risultare "trovati" anche gli IP successivi (falsi positivi).
    """
    import PyATEMMax
    found = []
    for i in range(1, 255):
        ip = f"{subnet}.{i}"
        print(f"  scan {ip} ...", end="\r", flush=True)
        probe = PyATEMMax.ATEMMax()
        probe.connect(ip)
        if probe.waitForConnection(infinite=False, waitForFullHandshake=False, timeout=0.2):
            print(f"  trovato: ATEM @ {ip}          ")
            found.append(ip)
        probe.disconnect()
    print(" " * 40, end="\r")
    return found


def _patch_pyatemmax():
    """Correzione di un bug di PyATEMMax 1.0b9.

    Il gestore del comando InCm ("inizializzazione completa") si chiama
    `_handle_InCm`, ma la libreria cerca `_handleInCm`: non viene mai eseguito.
    Così la fine dello stato iniziale veniva riconosciuta solo se l'ATEM mandava
    per caso un pacchetto vuoto subito dopo, cosa rara quando trasmette di
    continuo il timecode: la connessione riusciva al primo tentativo o al
    quindicesimo, a caso.
    """
    from PyATEMMax.ATEMCommandHandlers import ATEMCommandHandlers as H
    if not hasattr(H, "_handleInCm") and hasattr(H, "_handle_InCm"):
        H._handleInCm = H._handle_InCm


def open_switcher(ip: str, verbose: bool):
    """Crea l'oggetto PyATEMMax con i suoi log visibili e avvia la connessione.
    I log della libreria sono spenti di default: senza, un avviso come
    "switcher fully booked" (posti di connessione esauriti) non si vede."""
    import PyATEMMax
    _patch_pyatemmax()
    sw = PyATEMMax.ATEMMax()
    # Buffer di ricezione più grande: all'avvio l'ATEM manda tutto il suo stato
    # in una raffica di pacchetti; se Windows ne scarta uno la libreria resta
    # ad aspettarlo (vedi connection_failure_reason)
    try:
        sw._udp._socket.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
    except Exception:
        pass
    # -v: passi principali della libreria; -vv: ogni pacchetto (senza le righe per frame)
    sw.setLogLevel(logging.DEBUG if verbose >= 2 else logging.INFO if verbose else logging.WARNING)
    sw.connect(ip)
    return sw


def connection_failure_reason(sw, ip: str, timeout: float) -> str:
    """Dice a che punto si è fermata la connessione, per capire la causa."""
    if not getattr(sw, "switcherAlive", False):
        return (f"ATEM {ip}: nessuna risposta in {timeout:.0f} s. "
                "Controlla IP e rete del PC. Se si ripete, controlla il firewall del PC: vedi docs/tally-atem.md, capitolo Firewall.")
    if not getattr(sw, "handshakeStarted", False):
        return (f"ATEM {ip}: risponde ma la connessione non parte. Se si ripete, controlla il firewall del PC: vedi docs/tally-atem.md, capitolo Firewall.")
    detail = ""
    try:
        if not sw._initPayloadSent:
            detail = " (non è arrivata la fine dello stato iniziale)"
        else:
            bits = sw._missedInitializationPackets
            missing = [i for i in range(1, sw._initPayloadSentAtPacketId)
                       if bits[i >> 3] & (1 << (i & 7))]
            if missing:
                detail = f" (pacchetti persi all'avvio: {len(missing)})"
    except Exception:
        pass
    return (f"ATEM {ip}: connessione iniziata ma lo stato del mixer non è arrivato "
            f"completo in {timeout:.0f} s{detail}. Se si ripete, controlla il firewall del PC: vedi docs/tally-atem.md, capitolo Firewall.")


def available_inputs(switcher, candidate_inputs) -> set:
    """Ritorna l'insieme degli input ATEM realmente presenti sul mixer."""
    avail = set()
    for src in candidate_inputs:
        try:
            name = switcher.inputProperties[src].shortName
            if name:  # shortName non vuoto = input esistente su questo modello
                avail.add(src)
        except Exception:
            pass
    return avail


def read_in_transition(switcher, me: int) -> bool:
    """Best-effort: True se il mix effect è in transizione (PVW diventa PGM/rosso).
    Se l'attributo non è disponibile sul modello, ritorna False senza rompere."""
    try:
        return bool(switcher.transition[me].inTransition)
    except Exception:
        pass
    try:
        return bool(switcher.transition[me].position.inTransition)
    except Exception:
        return False


def read_stream_state(switcher):
    """Best-effort: True se l'ATEM sta streammando, False se idle, None se ignoto.
    Il path esatto varia per modello/versione protocollo — vedi --dump."""
    for getter in (
        lambda: switcher.streaming.status.state,
        lambda: switcher.streaming.state,
    ):
        try:
            st = getter()
            # Convenzione ATEM: Idle=1, Connecting=2, Streaming=4, Stopping=32
            return int(st) != 1
        except Exception:
            continue
    return None


def source_number(src) -> int:
    """PyATEMMax restituisce le sorgenti come costanti (es. input1), non come
    numeri, e input1 == 1 è falso: senza conversione ogni input risultava OFF."""
    return int(getattr(src, "value", src))


def compute_input_states(switcher, me: int, avail: set) -> dict:
    """Stato tally per ogni input PRESENTE. Chiavi = input ATEM (int).

    Regole standard tally:
      - il sorgente PROGRAM è sempre 'program' (rosso)
      - il sorgente PREVIEW è 'preview' (verde), MA durante una transizione
        diventa anch'esso 'program' (va in onda)
      - il PROGRAM vince sempre sul PREVIEW
    """
    try:
        pgm = source_number(switcher.programInput[me].videoSource)
        pvw = source_number(switcher.previewInput[me].videoSource)
    except Exception as e:
        log.debug(f"lettura PGM/PVW fallita: {e}")
        return {}

    in_transition = read_in_transition(switcher, me)
    states = {}
    for src in sorted(avail):
        if src == pgm:
            states[src] = "program"
        elif src == pvw:
            states[src] = "program" if in_transition else "preview"
        else:
            states[src] = "off"
    return states


def dump_state(switcher):
    """Introspezione: stampa gli attributi utili per rifinire stream/transizione."""
    print("\n=== DUMP STATO ATEM ===")
    print(f"Modello: {switcher.atemModel}")
    print(f"Protocol: {switcher.protocolVersion.major}.{switcher.protocolVersion.minor}")
    print("\n-- inputProperties (1..8) --")
    for src in range(1, 9):
        try:
            p = switcher.inputProperties[src]
            print(f"  input {src}: short='{p.shortName}' long='{p.longName}'")
        except Exception as e:
            print(f"  input {src}: n/d ({e})")
    print("\n-- PGM/PVW (ME0) --")
    try:
        print(f"  PGM source: {switcher.programInput[0].videoSource}")
        print(f"  PVW source: {switcher.previewInput[0].videoSource}")
    except Exception as e:
        print(f"  n/d ({e})")
    print("\n-- transition (best-effort) --")
    try:
        print(f"  transition[0] attrs: {[a for a in dir(switcher.transition[0]) if not a.startswith('_')]}")
    except Exception as e:
        print(f"  n/d ({e})")
    print("\n-- streaming (best-effort) --")
    try:
        print(f"  switcher.streaming attrs: {[a for a in dir(switcher.streaming) if not a.startswith('_')]}")
    except Exception as e:
        print(f"  streaming n/d ({e})")
    print("=======================\n")


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------
class TallyDriver:
    def __init__(self, args):
        self.args = args
        self.me = args.me
        self.switcher = None
        self.avail = set()
        self.running = True
        self._last_sent = None  # ultimo payload inviato (per invio solo su cambio)

    async def connect_atem(self):
        """Si collega all'ATEM riprovando: se un pacchetto dello stato iniziale
        va perso, PyATEMMax a volte non lo recupera più e resta in attesa.
        Una connessione nuova di solito va a buon fine al primo colpo."""
        ip = self.args.atem
        if self.args.bind:
            log.warning(f"--bind {self.args.bind}: PyATEMMax instrada per subnet; "
                        "il binding NIC esplicito va aggiunto solo se il routing non basta.")
        attempt = 0
        while True:
            attempt += 1
            log.info(f"Connessione ATEM {ip} (tentativo {attempt}) ...")
            sw = open_switcher(ip, self.args.verbose)
            # Il default di PyATEMMax (1 s) è troppo poco per l'handshake completo
            ok = await asyncio.to_thread(sw.waitForConnection,
                                         infinite=False, timeout=self.args.timeout)
            if ok:
                self.switcher = sw
                break
            reason = connection_failure_reason(sw, ip, self.args.timeout)
            await asyncio.to_thread(sw.disconnect)
            if not self.running or (self.args.retries and attempt >= self.args.retries):
                raise ConnectionError(reason)
            log.warning(f"{reason} Riprovo tra 2 s.")
            await asyncio.sleep(2)
        log.info(f"ATEM connesso: {self.switcher.atemModel}")
        self.avail = available_inputs(self.switcher, range(1, self.args.inputs + 1))
        log.info(f"Input presenti sul mixer: {sorted(self.avail)}")

    def build_message(self) -> dict:
        inputs = compute_input_states(self.switcher, self.me, self.avail)
        return {
            "type": "tally_state",
            "inputs": {str(k): v for k, v in inputs.items()},
            "stream": read_stream_state(self.switcher),
            "atem_connected": bool(self.switcher and self.switcher.connected),
            "ts": round(time.time(), 3),
        }

    # --- modalità dry-run: stampa a console -------------------------------
    async def run_dry(self):
        await self.connect_atem()
        log.info("DRY-RUN — stato tally a console (Ctrl+C per uscire)\n")
        last = None
        while self.running:
            msg = self.build_message()
            key = json.dumps(msg["inputs"], sort_keys=True) + str(msg["stream"])
            if key != last:
                ins = " ".join(f"IN{k}:{v.upper()}" for k, v in sorted(msg["inputs"].items(), key=lambda x: int(x[0])))
                stream = {True: "ON AIR", False: "idle", None: "?"}[msg["stream"]]
                log.info(f"{ins}   [stream:{stream}]")
                last = key
            await asyncio.sleep(self.args.poll)

    # --- modalità produzione: WS verso il server --------------------------
    async def run_live(self):
        import websockets
        await self.connect_atem()
        url = self.args.server.rstrip("/") + "/ws/tally"
        log.info(f"Server tally: {url}")

        while self.running:
            try:
                async with websockets.connect(url, ping_interval=20) as sock:
                    log.info("Connesso al server — invio tally")
                    self._last_sent = None
                    last_hb = 0.0
                    while self.running:
                        msg = self.build_message()
                        payload = json.dumps(msg["inputs"], sort_keys=True) + str(msg["stream"])
                        now = time.time()
                        changed = payload != self._last_sent
                        heartbeat_due = (now - last_hb) >= self.args.heartbeat
                        if changed or heartbeat_due:
                            await sock.send(json.dumps(msg))
                            self._last_sent = payload
                            last_hb = now
                            if changed:
                                log.debug(f"→ {msg['inputs']} stream={msg['stream']}")
                        await asyncio.sleep(self.args.poll)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.warning(f"WS server caduto: {e} — retry 3s")
                await asyncio.sleep(3)

    async def run(self):
        try:
            if self.args.dry_run:
                await self.run_dry()
            else:
                await self.run_live()
        finally:
            if self.switcher:
                try:
                    self.switcher.disconnect()
                except Exception:
                    pass
            log.info("Driver terminato")


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="Driver tally ATEM → TV Intercom")
    ap.add_argument("--atem", help="IP del mixer ATEM")
    ap.add_argument("--scan", help="Scansiona subnet (es. 192.168.1) e termina")
    ap.add_argument("--server", default="wss://tvintercom.duckdns.org",
                    help="Base URL WebSocket del server (default: VPS)")
    ap.add_argument("--inputs", type=int, default=DEFAULT_INPUTS,
                    help="Numero input fisici da controllare (default 8)")
    ap.add_argument("--me", type=int, default=0, help="Mix effect (default 0)")
    ap.add_argument("--timeout", type=float, default=5.0,
                    help="Secondi di attesa per ogni tentativo di connessione all'ATEM (default 5)")
    ap.add_argument("--retries", type=int, default=0,
                    help="Tentativi di connessione all'ATEM prima di arrendersi (default 0 = all'infinito)")
    ap.add_argument("--poll", type=float, default=DEFAULT_POLL,
                    help="Intervallo lettura ATEM in s (default 0.10)")
    ap.add_argument("--heartbeat", type=float, default=DEFAULT_HEARTBEAT,
                    help="Intervallo heartbeat in s (default 2.0)")
    ap.add_argument("--bind", help="IP NIC locale (best-effort, vedi note)")
    ap.add_argument("--dry-run", action="store_true",
                    help="Solo console, nessun server")
    ap.add_argument("--dump", action="store_true",
                    help="Connette, stampa stato ATEM e termina")
    ap.add_argument("-v", "--verbose", action="count", default=0,
                    help="-v dettagli del driver, -vv anche ogni pacchetto dell'ATEM")
    args = ap.parse_args()

    setup_logging(args.verbose)

    if args.scan:
        ips = scan_subnet(args.scan)
        if not ips:
            log.info("Nessun ATEM trovato.")
        elif not args.atem:
            args.atem = ips[0]
            log.info(f"Uso il primo ATEM trovato: {args.atem}")

    if args.dump:
        if not args.atem:
            ap.error("--dump richiede --atem")
        sw = open_switcher(args.atem, args.verbose)
        if not sw.waitForConnection(infinite=False, timeout=args.timeout):
            log.error(connection_failure_reason(sw, args.atem, args.timeout))
            sw.disconnect()
            sys.exit(1)
        dump_state(sw)
        sw.disconnect()
        return

    if not args.atem:
        ap.error("Serve --atem IP (oppure --scan per trovarlo)")

    driver = TallyDriver(args)

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    def stop(*_):
        driver.running = False
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop)
        except NotImplementedError:
            signal.signal(sig, lambda *_: stop())

    try:
        loop.run_until_complete(driver.run())
    except KeyboardInterrupt:
        pass
    finally:
        loop.close()


if __name__ == "__main__":
    main()
