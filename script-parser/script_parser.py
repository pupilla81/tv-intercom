"""
script_parser.py
----------------
Carica e valida il copione JSON.
Restituisce una lista piatta di cue pronti per il CueEngine (modalità STT)
o per il TimelineEngine (modalità Timeline).

Tipi di trigger:
  - "line"   → battuta del copione, riconosciuta dallo STT (CueEngine)
  - "manual" → scattato a mano dalla regia (ammesso in entrambe le modalità)
  - "time"   → istante in secondi da T0, campo at_seconds (TimelineEngine)

Un copione non può mescolare cue "line" e cue "time": errore al caricamento.
"""

import json
from dataclasses import dataclass, field
from typing import Optional
from pathlib import Path


@dataclass
class Instruction:
    camera: int
    text: str
    audio_file: Optional[str]
    priority: str  # "normal" | "urgent"


@dataclass
class Trigger:
    type: str               # "line" | "manual" | "time"
    text: Optional[str]
    character: Optional[str]
    match_threshold: Optional[float]
    advance_seconds: float
    at_seconds: Optional[float] = None   # solo per type="time": secondi da T0


@dataclass
class Cue:
    cue_id: str
    act_id: str
    scene_id: str
    trigger: Trigger
    instructions: list[Instruction]
    # Runtime state
    fired: bool = field(default=False, repr=False)


TRIGGER_TYPES = ("line", "manual", "time")


def load_script(path: str) -> tuple[dict, list[Cue]]:
    """
    Carica il file JSON del copione.
    Rileva automaticamente il formato:
      - Formato annidato (acts → scenes → cues): sample_script.json
      - Formato piatto (cues array): output di doc_to_script.py
    Ritorna (metadata, lista_cue) dove lista_cue è ordinata
    nell'ordine di apparizione nello spettacolo.
    Solleva ValueError se il copione non è valido (es. cue line e time insieme).
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return parse_script_data(data)


def parse_script_data(data: dict) -> tuple[dict, list[Cue]]:
    """Come load_script, ma da un dict già letto. Usato anche per validare
    un upload prima di scriverlo su disco."""
    metadata = data["metadata"]
    cues: list[Cue] = []

    if "acts" in data:
        # --- Formato annidato: acts → scenes → cues ---
        for act in data["acts"]:
            for scene in act["scenes"]:
                for cue_data in scene["cues"]:
                    cues.append(_parse_cue(
                        cue_data,
                        act_id=act["act_id"],
                        scene_id=str(scene["scene_id"]),
                    ))

    elif "cues" in data:
        # --- Formato piatto: lista cue con scene_id ---
        for cue_data in data["cues"]:
            cues.append(_parse_cue(
                cue_data,
                act_id=str(cue_data.get("act_id", "A1")),
                scene_id=str(cue_data.get("scene_id", "S1")),
            ))

    else:
        raise ValueError(
            f"Formato copione non riconosciuto: "
            f"mancano sia 'acts' che 'cues' nel JSON"
        )

    _check_not_mixed(cues)
    return metadata, cues


def _check_not_mixed(cues: list[Cue]) -> None:
    """Un copione è STT (cue line) oppure Timeline (cue time), mai entrambi."""
    line = [c for c in cues if c.trigger.type == "line"]
    timed = [c for c in cues if c.trigger.type == "time"]
    if line and timed:
        first_line = line[0]
        first_time = timed[0]
        testo = (first_line.trigger.text or "")[:60]
        raise ValueError(
            f"Copione misto: {len(line)} cue a battuta (STT) e {len(timed)} cue a tempo. "
            f"Uno show è STT oppure Timeline. Prima cue a battuta: {first_line.cue_id} "
            f"(\"{testo}\"), prima cue a tempo: {first_time.cue_id}. "
            f"Controlla la sintassi del testo."
        )

def _parse_cue(cue_data: dict, act_id: str, scene_id: str) -> Cue:
    """Parsing di un singolo cue — gestisce campi opzionali di entrambi i formati."""
    t = cue_data["trigger"]
    cue_id = cue_data.get("cue_id", "?")
    if t.get("type") not in TRIGGER_TYPES:
        raise ValueError(f"Cue {cue_id}: tipo trigger '{t.get('type')}' non valido "
                         f"(ammessi: {', '.join(TRIGGER_TYPES)})")
    at_seconds = t.get("at_seconds")
    if t["type"] == "time":
        if not isinstance(at_seconds, (int, float)) or isinstance(at_seconds, bool) \
                or at_seconds < 0:
            raise ValueError(f"Cue {cue_id}: trigger 'time' senza at_seconds valido "
                             f"(trovato: {at_seconds!r})")
        at_seconds = float(at_seconds)
    trigger = Trigger(
        type=t["type"],
        text=t.get("text"),
        character=t.get("character"),
        match_threshold=t.get("match_threshold"),
        advance_seconds=t.get("advance_seconds", 0.0),
        at_seconds=at_seconds if t["type"] == "time" else None,
    )
    instructions = [
        Instruction(
            camera=i["camera"],
            text=i["text"],
            audio_file=i.get("audio_file"),
            priority=i.get("priority", "normal"),
        )
        for i in cue_data["instructions"]
    ]
    return Cue(
        cue_id=cue_data["cue_id"],
        act_id=act_id,
        scene_id=scene_id,
        trigger=trigger,
        instructions=instructions,
    )


def get_auto_cues(cues: list[Cue]) -> list[Cue]:
    """Restituisce solo i cue con trigger automatico (type='line')."""
    return [c for c in cues if c.trigger.type == "line"]


def get_manual_cues(cues: list[Cue]) -> list[Cue]:
    """Restituisce solo i cue manuali."""
    return [c for c in cues if c.trigger.type == "manual"]


def get_time_cues(cues: list[Cue]) -> list[Cue]:
    """Restituisce solo i cue a tempo (type='time'), nell'ordine del copione."""
    return [c for c in cues if c.trigger.type == "time"]


def script_mode(cues: list[Cue]) -> str:
    """'timeline' se il copione contiene cue a tempo, altrimenti 'stt'."""
    return "timeline" if any(c.trigger.type == "time" for c in cues) else "stt"


def format_seconds(seconds: float) -> str:
    """86 → '01:26', 3723.5 → '1:02:03.5'. Per log e messaggi alla regia."""
    whole = int(seconds)
    frac = seconds - whole
    h, rem = divmod(whole, 3600)
    m, s = divmod(rem, 60)
    out = f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
    if frac >= 0.05:
        out += f".{int(round(frac * 10)) % 10}"
    return out


def summary(metadata: dict, cues: list[Cue]) -> str:
    """Stampa un sommario leggibile del copione caricato."""
    auto = get_auto_cues(cues)
    manual = get_manual_cues(cues)
    timed = get_time_cues(cues)
    cameras = set()
    for c in cues:
        for i in c.instructions:
            cameras.add(i.camera)

    lines = [
        f"📄 {metadata['title']}",
        f"   Data: {metadata['date']} — {metadata['location']}",
        f"   Camere: {sorted(cameras)}",
        f"   Modalità: {script_mode(cues)}",
        f"   Cue totali: {len(cues)} ({len(auto)} automatici, {len(manual)} manuali, "
        f"{len(timed)} a tempo)",
        "",
    ]
    for cue in cues:
        cam_list = [str(i.camera) for i in cue.instructions]
        if cue.trigger.type == "time":
            trigger_str = f"[T {format_seconds(cue.trigger.at_seconds)}]"
        elif cue.trigger.text:
            trigger_str = f'"{cue.trigger.text[:50]}..."'
        else:
            trigger_str = "[MANUALE]"
        lines.append(
            f"  [{cue.cue_id}] → Cam {', '.join(cam_list)} | {trigger_str}"
        )

    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    path = sys.argv[1] if len(sys.argv) > 1 else "sample_script.json"
    meta, cues = load_script(path)
    print(summary(meta, cues))
