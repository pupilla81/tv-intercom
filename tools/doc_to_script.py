"""
tools/doc_to_script.py
----------------------
Converte testo libero copione → script.json

Formato supportato:
    TITOLO COPIONE              ← prima riga non vuota = titolo (se --title non specificato)

    SCENA 1 - Titolo scena     ← intestazione scena (opzionale ATTO N ignorato)

    [MANUALE: nota regia]      ← cue manuale di regia
    [CAM1: istruzione]         ← parte del blocco manuale se segue [MANUALE:]
    [CAM2: istruzione]

    PERSONAGGIO                ← nome attore (riga maiuscola) = trigger STT
    Testo della battuta...     ← testo che STT ascolta
    [CAM1: istruzione]         ← cue automatico legato alla battuta sopra
    [CAM2: istruzione]

    SCENA 2 - Altro titolo
    ...

Modalità Timeline (concerti, scalette a tempo) — al posto delle battute:

    SCENA 1 - Brano 1
    [T 1:26 - Inizio ritornello]   ← cue a tempo: secondi da T0 + riferimento per la regia
    [CAM1: Zoom sul cantante]
    [CAM2: Wide sul palco]
    [T 1:39 - Assolo chitarra]
    [CAM3: Stacco sul chitarrista]

    Tempo: [T mm:ss] oppure [T hh:mm:ss], decimali facoltativi ([T 1:26.5]).
    Il testo dopo il tempo è facoltativo ("-" opzionale): come per [MANUALE:],
    serve alla regia per sapere a cosa si riferisce la cue se va scattata a mano.
    Il tempo è l'istante in cui l'istruzione viene detta, non l'azione.

Regole:
    - ATTO N → ignorato (trattato come separatore visivo)
    - Prima riga non vuota → titolo se --title non specificato
    - Blocchi [CAMx:] dopo testo personaggio → cue automatici (trigger STT)
    - Blocchi [MANUALE:] + [CAMx:] seguenti → cue manuale
    - Testo senza brackets → battute / narratore (appare nel prompter)
    - Blocchi [T tempo] + [CAMx:] seguenti → cue a tempo (modalità Timeline)
    - Errore (ValueError con numero di riga) se:
        · un [T ...] ha un tempo scritto male
        · un [T ...] non ha nessun [CAMx:] sotto
        · un [T ...] è prima del [T ...] precedente
        · il copione mescola cue a battuta (STT) e cue a tempo

Uso:
    python doc_to_script.py --input copione.txt --title "Titolo"
    python doc_to_script.py --input copione.txt --output script.json
    python doc_to_script.py --interactive
"""

import re
import json
import argparse
import sys
from pathlib import Path


# ---------------------------------------------------------------------------
# Regex
# ---------------------------------------------------------------------------
RE_SCENE   = re.compile(r'^SCENA\s+(\d+)\s*(?:-\s*(.+))?$', re.IGNORECASE)
RE_ACT     = re.compile(r'^ATTO\s+\d+', re.IGNORECASE)
RE_CAM     = re.compile(r'^\[CAM(\d+):\s*(.+)\]$', re.IGNORECASE)
RE_MANUAL  = re.compile(r'^\[MANUALE:\s*(.+)\]$', re.IGNORECASE)
RE_CHAR    = re.compile(r'^[A-ZÀÈÉÌÒÙÁÉÍÓÚ][A-ZÀÈÉÌÒÙÁÉÍÓÚ\s]{1,30}$')
RE_TIME    = re.compile(r'^\[T\b\s*(.*?)\s*\]?$', re.IGNORECASE)   # qualsiasi riga "[T ..."
RE_TS_MS   = re.compile(r'^(\d+):(\d{1,2})(?:[.,](\d+))?$')            # mm:ss[.d]
RE_TS_HMS  = re.compile(r'^(\d+):(\d{1,2}):(\d{1,2})(?:[.,](\d+))?$')  # hh:mm:ss[.d]


def parse_timestamp(value: str) -> float:
    """'1:26' → 86.0, '0:01:26' → 86.0, '1:26.5' → 86.5. ValueError se non valido."""
    v = value.strip()
    m = RE_TS_HMS.match(v)
    if m:
        h, mi, se, frac = int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)
        if mi >= 60 or se >= 60:
            raise ValueError("minuti e secondi devono essere minori di 60")
        return h * 3600 + mi * 60 + se + (float(f"0.{frac}") if frac else 0.0)
    m = RE_TS_MS.match(v)
    if m:
        mi, se, frac = int(m.group(1)), int(m.group(2)), m.group(3)
        if se >= 60:
            raise ValueError("i secondi devono essere minori di 60")
        return mi * 60 + se + (float(f"0.{frac}") if frac else 0.0)
    raise ValueError("formato atteso mm:ss oppure hh:mm:ss")


def is_character(line: str) -> bool:
    """Riga di personaggio: tutto maiuscolo, breve, nessun bracket."""
    return bool(RE_CHAR.match(line.strip())) and '[' not in line


def parse_script(text: str, title: str = "", date: str = "", location: str = "") -> dict:
    lines = text.splitlines()
    cues = []
    script_lines_out = []   # per il prompter: lista di blocchi testo/cue in ordine

    # --- Auto-titolo dalla prima riga non vuota ---
    if not title:
        for line in lines:
            stripped = line.strip()
            if stripped and not RE_SCENE.match(stripped) and not RE_ACT.match(stripped):
                title = stripped
                break

    current_scene_id   = 1
    current_scene_name = ""
    cue_counter        = 0

    # Stato parser
    line_no              = 0      # riga corrente (1-based) per i messaggi d'errore
    cue_src_line         = {}     # cue_id → riga del testo (solo per i messaggi)
    in_time_block        = False  # siamo dentro un blocco [T ...]
    time_at              = 0.0
    time_label           = ""
    time_desc            = ""     # riferimento per la regia ([T 1:26 - Ritornello])
    time_line_no         = 0
    time_cams            = []     # {cam, text}
    last_time            = None   # (secondi, etichetta, riga) del [T] precedente
    pending_trigger_line = 0
    orphan_cams          = []     # righe [CAMx:] che non appartengono a nessuna cue
    pending_trigger_text = None   # testo STT in attesa di [CAMx:]
    pending_char         = None   # nome personaggio corrente
    in_manual_block      = False  # siamo dentro un blocco [MANUALE:]
    manual_desc          = ""
    manual_cams          = []     # {cam, text}

    def flush_manual():
        nonlocal in_manual_block, manual_desc, manual_cams, cue_counter
        if not manual_cams:
            in_manual_block = False
            return
        cue_counter += 1
        cue_id = f"S{current_scene_id}-M{cue_counter:02d}"
        cues.append({
            "cue_id": cue_id,
            "scene_id": current_scene_id,
            "scene_name": current_scene_name,
            "trigger": {"type": "manual", "text": manual_desc, "match_threshold": None},
            "instructions": [{"camera": c["cam"], "text": c["text"]} for c in manual_cams],
            "fired": False,
        })
        script_lines_out.append({"type": "cue_ref", "cue_id": cue_id})
        in_manual_block = False
        manual_desc     = ""
        manual_cams     = []

    def flush_time():
        nonlocal in_time_block, time_cams, cue_counter
        if not in_time_block:
            return
        if not time_cams:
            raise ValueError(
                f"Riga {time_line_no}: [T {time_label}] senza istruzioni [CAMx: ...] sotto"
            )
        cue_counter += 1
        cue_id = f"S{current_scene_id}-T{cue_counter:02d}"
        cues.append({
            "cue_id": cue_id,
            "scene_id": current_scene_id,
            "scene_name": current_scene_name,
            "trigger": {"type": "time", "at_seconds": time_at,
                        "text": time_desc or None, "match_threshold": None},
            "instructions": [{"camera": c["cam"], "text": c["text"]} for c in time_cams],
            "fired": False,
        })
        cue_src_line[cue_id] = time_line_no
        # Riga di riferimento nel prompter (come manual_desc per le manuali)
        script_lines_out.append({"type": "time_desc", "at_seconds": time_at,
                                 "text": time_desc})
        script_lines_out.append({"type": "cue_ref", "cue_id": cue_id})
        in_time_block = False
        time_cams     = []

    def flush_auto():
        nonlocal pending_trigger_text, pending_char, cue_counter
        # non fare nulla se non ci sono cam raccolte — il testo è solo narratore
        pending_trigger_text = None
        pending_char         = None

    # Raccoglitore cam per cue automatico corrente
    auto_cams = []

    def commit_auto():
        nonlocal pending_trigger_text, pending_char, cue_counter, auto_cams
        if pending_trigger_text and auto_cams:
            cue_counter += 1
            cue_id = f"S{current_scene_id}-A{cue_counter:02d}"
            cues.append({
                "cue_id": cue_id,
                "scene_id": current_scene_id,
                "scene_name": current_scene_name,
                "trigger": {"type": "line", "text": pending_trigger_text, "match_threshold": 0.75},
                "instructions": [{"camera": c["cam"], "text": c["text"]} for c in auto_cams],
                "fired": False,
            })
            cue_src_line[cue_id] = pending_trigger_line
            script_lines_out.append({"type": "cue_ref", "cue_id": cue_id})
        pending_trigger_text = None
        pending_char         = None
        auto_cams            = []

    i = 0
    while i < len(lines):
        raw  = lines[i]
        line = raw.strip()
        i   += 1
        line_no = i

        if not line:
            continue

        # --- ATTO → ignorato ---
        if RE_ACT.match(line):
            continue

        # --- SCENA ---
        m = RE_SCENE.match(line)
        if m:
            # Chiudi eventuali blocchi aperti
            commit_auto()
            flush_manual()
            flush_time()
            current_scene_id   = int(m.group(1))
            current_scene_name = (m.group(2) or "").strip()
            script_lines_out.append({
                "type": "scene_header",
                "scene_id": current_scene_id,
                "scene_name": current_scene_name,
            })
            continue

        # --- [MANUALE:] ---
        m = RE_MANUAL.match(line)
        if m:
            commit_auto()
            flush_manual()
            flush_time()
            in_manual_block = True
            manual_desc     = m.group(1).strip()
            manual_cams     = []
            script_lines_out.append({"type": "manual_desc", "text": manual_desc})
            continue

        # --- [T tempo] ---
        m = RE_TIME.match(line)
        if m:
            commit_auto()
            flush_manual()
            flush_time()
            # "[T 1:26 - Inizio ritornello]" → tempo "1:26", descrizione "Inizio ritornello"
            parts = m.group(1).split(None, 1)
            label = parts[0].rstrip(":") if parts else ""   # "[T 2:10: Finale]"
            desc  = parts[1].lstrip("-–—: ").strip() if len(parts) > 1 else ""
            if not line.endswith("]"):
                raise ValueError(f"Riga {line_no}: '{line}' — manca la parentesi ] di chiusura")
            try:
                seconds = parse_timestamp(label)
            except ValueError as e:
                raise ValueError(
                    f"Riga {line_no}: tempo non valido '{line}' ({e}). "
                    f"Usa [T mm:ss] oppure [T hh:mm:ss]"
                ) from None
            if last_time is not None and seconds < last_time[0]:
                raise ValueError(
                    f"Riga {line_no}: [T {label}] è prima del tempo precedente "
                    f"[T {last_time[1]}] (riga {last_time[2]}). I tempi vanno in ordine"
                )
            last_time     = (seconds, label, line_no)
            in_time_block = True
            time_at       = seconds
            time_label    = label
            time_desc     = desc
            time_line_no  = line_no
            time_cams     = []
            continue

        # --- [CAMx:] ---
        m = RE_CAM.match(line)
        if m:
            cam_id   = int(m.group(1))
            cam_text = m.group(2).strip()
            if in_time_block:
                time_cams.append({"cam": cam_id, "text": cam_text})
            elif in_manual_block:
                manual_cams.append({"cam": cam_id, "text": cam_text})
            else:
                # Cue automatico: collegato al testo trigger corrente
                if pending_trigger_text is None:
                    orphan_cams.append(line_no)   # nessuna battuta: verrà ignorata
                auto_cams.append({"cam": cam_id, "text": cam_text})
            continue

        # --- Qualsiasi altra riga: chiude blocchi cam aperti ---
        # Prima chiudi manuale / tempo se non è [CAMx:]
        if in_manual_block:
            flush_manual()
        flush_time()

        # Chiudi eventuale cue automatico precedente
        if auto_cams:
            commit_auto()
        elif pending_trigger_text is not None:
            flush_auto()

        # --- Personaggio (tutto maiuscolo) ---
        if is_character(line):
            pending_char         = line
            pending_trigger_text = None
            auto_cams            = []
            script_lines_out.append({"type": "character", "text": line})
            continue

        # --- Testo dialogo/narratore ---
        # Se c'è un personaggio in attesa, questo è il suo testo trigger
        if pending_char and pending_trigger_text is None:
            pending_trigger_text = line
            pending_trigger_line = line_no
        elif pending_trigger_text:
            # Seconda riga di dialogo: commit del precedente, nuova riga trigger
            commit_auto()
            pending_trigger_text = line
            pending_trigger_line = line_no

        script_lines_out.append({"type": "dialogue", "text": line, "char": pending_char or ""})

    # Chiudi eventuali blocchi aperti a fine file
    if auto_cams:
        commit_auto()
    flush_manual()
    flush_time()

    # Uno show è STT (cue a battuta) oppure Timeline (cue a tempo), mai entrambi
    line_cues = [c for c in cues if c["trigger"]["type"] == "line"]
    time_cues = [c for c in cues if c["trigger"]["type"] == "time"]
    if line_cues and time_cues:
        lc, tc = line_cues[0], time_cues[0]
        raise ValueError(
            f"Copione misto: {len(line_cues)} cue a battuta (STT) e {len(time_cues)} "
            f"cue a tempo. Uno show è STT oppure Timeline. "
            f"Prima cue a battuta: riga {cue_src_line.get(lc['cue_id'], '?')} "
            f"(\"{lc['trigger']['text'][:50]}\"), "
            f"prima cue a tempo: riga {cue_src_line.get(tc['cue_id'], '?')}. "
            f"Se non volevi una cue a battuta, controlla le righe [CAMx:] dopo "
            f"un nome in MAIUSCOLO seguito da testo"
        )

    # In uno show a tempo, un [CAMx:] fuori da un blocco [T] andrebbe perso in silenzio
    if time_cues and orphan_cams:
        righe = ", ".join(str(n) for n in orphan_cams[:5])
        raise ValueError(
            f"Riga {righe}: [CAMx: ...] fuori da un blocco [T ...]. "
            f"Le istruzioni vanno subito sotto il loro [T tempo], senza righe di testo in mezzo"
        )

    # Indice scene
    scenes = {}
    for cue in cues:
        sid = cue["scene_id"]
        if sid not in scenes:
            scenes[sid] = cue["scene_name"]

    return {
        "metadata": {
            "title":    title or "Copione",
            "date":     date,
            "location": location,
            "scenes":   [{"scene_id": k, "scene_name": v} for k, v in sorted(scenes.items())],
        },
        "script_lines": script_lines_out,
        "cues": cues,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Converti copione testo → JSON")
    parser.add_argument("--input",       "-i", help="File testo input")
    parser.add_argument("--output",      "-o", default="script.json", help="File JSON output")
    parser.add_argument("--title",       "-t", default="", help="Titolo (default: prima riga)")
    parser.add_argument("--date",        "-d", default="", help="Data evento")
    parser.add_argument("--location",    "-l", default="", help="Luogo")
    parser.add_argument("--interactive", action="store_true", help="Incolla testo interattivo")
    parser.add_argument("--preview",     action="store_true", help="Mostra riepilogo senza salvare")
    args = parser.parse_args()

    if args.interactive:
        print("Incolla il testo del copione, poi premi Ctrl+D (Linux/Mac) o Ctrl+Z (Windows):")
        text = sys.stdin.read()
    elif args.input:
        text = Path(args.input).read_text(encoding="utf-8")
    else:
        parser.print_help()
        sys.exit(1)

    try:
        script = parse_script(text, args.title, args.date, args.location)
    except ValueError as e:
        print(f"\n✗ Errore nel copione: {e}")
        sys.exit(2)
    meta   = script["metadata"]
    cues   = script["cues"]
    auto   = [c for c in cues if c["trigger"]["type"] == "line"]
    manual = [c for c in cues if c["trigger"]["type"] == "manual"]
    timed  = [c for c in cues if c["trigger"]["type"] == "time"]

    print(f"\n{'='*50}")
    print(f"  {meta['title']}")
    print(f"{'='*50}")
    print(f"  Scene:   {len(meta['scenes'])}")
    print(f"  Modalità: {'timeline' if timed else 'stt'}")
    print(f"  Cue tot: {len(cues)}  (auto: {len(auto)}, manuali: {len(manual)}, "
          f"a tempo: {len(timed)})")
    for s in meta["scenes"]:
        sc = [c for c in cues if c["scene_id"] == s["scene_id"]]
        print(f"  SCENA {s['scene_id']} — {s['scene_name'] or '—'}  ({len(sc)} cue)")

    if args.preview:
        print("\n[PREVIEW — file non salvato]")
        return

    out = Path(args.output)
    out.write_text(json.dumps(script, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n✓ Salvato in: {out.resolve()}")


if __name__ == "__main__":
    main()
