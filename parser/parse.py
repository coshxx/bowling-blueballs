"""Liest ein Foto einer Bowling-Anzeige per lokalem Vision-LLM (Ollama) aus und schreibt out.json."""

import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from typing import NamedTuple

from bowling import Solution, frame_ok, frames_to_symbols, running_scores, solve, split_symbols, symbols_to_rolls

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
MODEL = os.environ.get("MODEL", "qwen2.5vl:7b")
MAX_ATTEMPTS = int(os.environ.get("MAX_ATTEMPTS", "3"))
INPUT = os.environ.get("INPUT", "/data/input.jpg")
OUTPUT = os.environ.get("OUTPUT", "/out/out.json")

PROMPT = """This is a photo of a bowling alley score display.
Read the scoreboard that is fully visible. Ignore other screens that are cut off at the image border.

Every player has two lines:
- upper line: the roll symbols, left to right
- lower line: the running totals (numbers), left to right

Roll symbols: "X" = strike, "/" = spare, "-" = zero pins, digits = pins knocked down.
A digit drawn inside a small box (split marker) is just that digit.
The display may leave faint ghost copies (afterimages) next to the characters, e.g. a dim "8" beside
a bright "8": read only the bright, sharp characters and ignore dim duplicates.
One player row may be highlighted with a colored background; it has the same two lines as the others,
roll symbols above and running totals below.
"-" is a roll like any other and must not be left out: every frame without a strike has
exactly two symbols (e.g. "9 -", "- 7", "8 /"), the 10th frame can have three.

For each player (top to bottom) return:
- "name": the player name
- "rolls": all roll symbols of the upper line in order, separated by single spaces (e.g. "X 3 / 6 3 - 7")
- "scores": all numbers of the lower line in order (at most 10)
Keep the lines of different players apart: the totals line belongs to "scores" only, never to "rolls",
and the next player's roll line never belongs to the previous player's "scores".
Every player row must be returned, including the last one at the bottom.
Only transcribe what is displayed, do not calculate anything."""

# Wird an PROMPT angehängt, wenn die Spieler vorab gezählt wurden
PLAYERS_HINT = """

The scoreboard shows exactly {count} players, top to bottom: {names}.
Return all {count} of them, in this order."""

NAMES_PROMPT = """This is a photo of a bowling alley score display.
Look at the scoreboard. Count the rows of running totals (the lines with large ascending numbers);
each such row belongs to one player. Return the player names top to bottom, one per totals row.
Names may touch the image border. Do not leave out the last player."""

NAMES_SCHEMA = {
    "type": "object",
    "properties": {"names": {"type": "array", "items": {"type": "string"}}},
    "required": ["names"],
}

SCHEMA = {
    "type": "object",
    "properties": {
        "players": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "rolls": {"type": "string"},
                    "scores": {"type": "array", "items": {"type": "integer"}},
                },
                "required": ["name", "rolls", "scores"],
            },
        }
    },
    "required": ["players"],
}


def log(msg: str) -> None:
    print(f"[parser] {msg}", file=sys.stderr, flush=True)


def api(path: str, payload: dict | None = None, timeout: float = 30):
    req = urllib.request.Request(
        OLLAMA_URL + path,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Content-Type": "application/json"},
    )
    return urllib.request.urlopen(req, timeout=timeout)


def ensure_model() -> None:
    with api("/api/tags") as r:
        names = {m["name"] for m in json.load(r)["models"]}
    if MODEL in names or f"{MODEL}:latest" in names:
        return
    log(f"Lade Modell {MODEL} herunter (einmalig, kann dauern) ...")
    last = 0.0
    with api("/api/pull", {"model": MODEL, "stream": True}, timeout=3600) as r:
        for line in r:
            status = json.loads(line)
            if "error" in status:
                raise RuntimeError(status["error"])
            if time.time() - last > 10 and status.get("total"):
                pct = 100 * status.get("completed", 0) / status["total"]
                log(f"  {status['status']}: {pct:.0f}%")
                last = time.time()
    log("Modell bereit.")


def ask_model(image_b64: str, temperature: float, prompt: str = PROMPT, schema: dict = SCHEMA) -> dict:
    payload = {
        "model": MODEL,
        "stream": False,
        "format": schema,
        "options": {"temperature": temperature, "num_ctx": 8192},
        "messages": [{"role": "user", "content": prompt, "images": [image_b64]}],
    }
    with api("/api/chat", payload, timeout=1800) as r:
        return json.loads(json.load(r)["message"]["content"])


def read_names(image_b64: str, tries: int = 2) -> list[str] | None:
    """Fragt nur die Spielernamen ab (kurze Antwort, schnell), um die Spielerzahl zu kennen.
    Das Modell übersieht dabei gelegentlich den letzten Spieler, auch bei temperature 0;
    deshalb mehrmals fragen und die längste Liste nehmen. None, wenn das Modell nichts
    Brauchbares liefert; dann läuft die Analyse ohne diese Prüfung."""
    best: list[str] | None = None
    for attempt in range(tries):
        try:
            raw = ask_model(image_b64, 0.0 if attempt == 0 else 0.3, NAMES_PROMPT, NAMES_SCHEMA)
            names = [str(n).strip() for n in raw["names"] if str(n).strip()]
        except (KeyError, TypeError, AttributeError, json.JSONDecodeError) as e:
            log(f"  Spielernamen nicht lesbar: {e!r}")
            continue
        log(f"  Spieler laut Namensabfrage: {names}")
        if 1 <= len(names) <= 8 and (best is None or len(names) > len(best)):
            best = names
    return best


class PlayerResult(NamedTuple):
    name: str
    frames: list[list[int]]  # regelkonforme Frames ([] wenn die Lesung keine ergibt)
    texts: list[str]  # 10 Frame-Texte für den Editor, notfalls die rohe (ungültige) Lesung
    marks: list[str | None]  # pro Frame: "error" = sicher falsch, "unsure" = bitte prüfen
    problems: list[str]
    scores: list[int]  # vom Modell gelesene Zwischenstände
    cost: float  # Abstand zwischen Lesung und Ergebnis

    def rank(self) -> tuple[int, int, float]:
        """Kleiner = besser: erst wenige sichere Fehler, dann wenige unsichere Frames."""
        return (self.marks.count("error"), self.marks.count("unsure"), self.cost)


def pad(values: list, fill=None) -> list:
    return (values + [fill] * 10)[:10]


def _plausible(values: list[int | None], forced: int = -1) -> tuple[int, list[int | None]] | None:
    """Die plausibelste Zwischenstandsfolge zu einer Lesung: pro Wert v selbst oder, falls das
    Modell eine Geisterziffer mitgelesen hat, v // 10 (hinten, 19 -> 199) bzw. v % 100 (vorne,
    50 -> 150), je 1 Änderung. Die Stelle forced (und None-Werte) bleibt unbekannt. Plausibel heißt
    aufsteigend, höchstens 30 pro Frame, höchstens 300. Liefert (Änderungen, Folge) oder None."""
    # best[(letzter bekannter Wert, Frames seitdem)] = (Änderungen, Folge)
    best: dict[tuple[int, int], tuple[int, list[int | None]]] = {(0, 0): (0, [])}
    for i, v in enumerate(values):
        if v is None or i == forced:
            options: list[tuple[int | None, int]] = [(None, 0)]
        else:
            options = [(v, 0)] + ([(v // 10, 1)] if v >= 10 else []) + ([(v % 100, 1)] if v >= 100 else [])
        nxt: dict[tuple[int, int], tuple[int, list[int | None]]] = {}
        for (prev, since), (n, seq) in best.items():
            for cand, changed in options:
                if cand is None:
                    key = (prev, since + 1)
                elif prev <= cand <= min(prev + 30 * (since + 1), 300):
                    key = (cand, 0)
                else:
                    continue
                if n + changed < nxt.get(key, (99, []))[0]:
                    nxt[key] = (n + changed, seq + [cand])
        if not nxt:
            return None
        best = nxt
    return min(best.values(), key=lambda b: b[0])


def repair_totals(values: list[int]) -> list[tuple[int, list[int | None]]]:
    """Mögliche Korrekturen gelesener Zwischenstände, die zu keiner Frame-Folge passen, als
    (Kosten, Folge), billigste zuerst: Geisterziffern (siehe _plausible), ein Wert zu viel, ein
    fehlender oder ein verlesener Wert (der dann unbekannt bleibt, None)."""
    bases: list[tuple[int, list[int | None]]] = []
    if len(values) <= 10:
        bases.append((0, list(values)))
    if len(values) == 11:
        bases += [(1, values[:k] + values[k + 1:]) for k in range(11)]
    if len(values) == 9:
        bases += [(2, values[:k] + [None] + values[k:]) for k in range(10)]
    found: dict[tuple[int | None, ...], int] = {}
    for base_cost, base in bases:
        forced_options = [-1] if None in base else [-1, *range(len(base))]
        for forced in forced_options:
            res = _plausible(base, forced)
            if res is None:
                continue
            cost = base_cost + res[0] + (2 if forced >= 0 else 0)
            key = tuple(res[1])
            if key != tuple(values) and cost < found.get(key, 99):
                found[key] = cost
    return sorted(((c, list(k)) for k, c in found.items()), key=lambda f: f[0])


def score_variants(rolls: str, shown: list[int]) -> list[tuple[int, str, list[int | None], str]]:
    """Weitere Deutungen einer Lesung, falls deren Zwischenstände zu keiner Frame-Folge passen,
    als (Kosten, Würfe, Zwischenstände, Erklärung): korrigierte Zwischenstände (repair_totals) und
    vertauschte Zeilen (das Modell liefert die Zwischenstände als "rolls" und die Wurfziffern
    als "scores", gern bei der farbig hinterlegten Zeile)."""
    readings: list[tuple[int, str, list[int], str]] = []
    lines = _split_line(rolls.split())
    totals = [v for kind, v in lines if kind == "totals"]
    # Ohne die Wurfziffern aus "scores" bliebe keine Lesung übrig, nur die Zwischenstände: zu unsicher
    if len(totals) == 1 and shown and not _is_totals(shown):
        rest = " ".join(str(v) for kind, v in lines if kind == "rolls")
        swapped_rolls = " ".join([rest] + [str(s) for s in shown]).strip()
        readings.append((0, swapped_rolls, totals[0], "Würfe und Zwischenstände vertauscht"))
    variants: list[tuple[int, str, list[int | None], str]] = list(readings)
    for c, r, s, why in [(0, rolls, shown, "")] + readings:
        for cost, fixed in repair_totals(s):
            fix = f"Zwischenstände korrigiert {s} -> {['?' if v is None else v for v in fixed]}"
            variants.append((c + cost, r, fixed, ", ".join(filter(None, [why, fix]))))
    return sorted(variants, key=lambda v: v[0])


def check_player(p: dict) -> PlayerResult:
    """Rekonstruiert die Frames eines Spielers aus den gelesenen Zwischenständen und der
    Wurfzeile. Klappt das nicht, kommt die rohe Lesung zurück, mit den falschen Frames markiert."""
    name = p["name"].strip()
    shown = [int(s) for s in p["scores"]]
    rolls = str(p["rolls"])

    solution = solve(rolls, shown)
    if solution is None:
        # Billigste Korrektur, die eine Frame-Folge ergibt; bei gleichen Kosten die zur Wurfzeile passendste
        found: list[tuple[int, Solution, str, list[int | None], str]] = []
        for cost, r, s, why in score_variants(rolls, shown):
            if found and cost > found[0][0]:
                break
            if (sol := solve(r, s)) is not None:
                found.append((cost, sol, r, s, why))
        if found:
            _, solution, rolls, guessed, why = min(found, key=lambda f: (f[0], f[1].cost))
            log(f"  {name}: {why}")
            calc = running_scores(solution.frames)
            shown = [calc[i] if v is None else v for i, v in enumerate(guessed)]
    if solution is not None:
        texts = [frames_to_symbols([f]) for f in solution.frames]
        marks = ["unsure" if i in solution.unsure else None for i in range(len(texts))]
        problems = []
        if solution.unsure:
            frames = ", ".join(str(i + 1) for i in solution.unsure)
            problems.append(f"{name}: Frame {frames} nicht eindeutig lesbar, bitte prüfen")
        if solution.cost:
            log(f"  {name}: Würfe aus den Zwischenständen rekonstruiert: {' '.join(texts)}")
        return PlayerResult(name, solution.frames, pad(texts, ""), pad(marks), problems, shown, solution.cost)

    # Zwischenstände passen zu keiner möglichen Frame-Folge: rohe Lesung, Fehler markieren
    texts = split_symbols(rolls)[:10]
    marks: list[str | None] = []
    frames: list[list[int]] = []
    for i, text in enumerate(texts):
        try:
            f = symbols_to_rolls(text)
        except ValueError:
            f = None
        ok = f is not None and frame_ok(f, i) and frames_to_symbols([f]) == text and len(frames) == i
        if ok:
            frames.append(f)
        marks.append(None if ok else "error")
    if not _is_totals(shown) and len(frames) == len(texts) == 10:
        # Keine Zwischenstände gelesen (z. B. nochmal die Wurfziffern), die Würfe sind aber
        # regelkonform: übernehmen, aber ohne Gegenprüfung nur als unsicher
        log(f"  {name}: keine Zwischenstände lesbar, Würfe ungeprüft übernommen")
        problems = [f"{name}: Zwischenstände nicht lesbar, Würfe bitte prüfen"]
        return PlayerResult(name, frames, texts, ["unsure"] * 10, problems, [], 1000.0)
    for i, (s, calc) in enumerate(zip(shown, running_scores(frames))):
        if s != calc:
            marks[i] = "error"
    for i in range(len(texts), min(len(shown), 10)):
        marks.append("error")  # Zwischenstand ohne gelesene Würfe
    bad = [i + 1 for i, m in enumerate(marks) if m]
    problems = [f"{name}: Frame {', '.join(map(str, bad))} passt nicht zu den Zwischenständen"] if bad else []
    return PlayerResult(name, frames, pad(texts, ""), pad(marks), problems, shown, float("inf") if bad else 0.0)


def _is_totals(values: list[int]) -> bool:
    """Ob eine Zahlenfolge wie eine Zeile mit Zwischenständen aussieht."""
    return 0 < len(values) <= 10 and all(0 <= v <= 300 for v in values) and values == sorted(values)


def _split_line(tokens: list[str]) -> list[tuple[str, object]]:
    """Zerlegt eine gelesene Zeile in Wurf- und Zwischenstandszeilen. Das Modell hängt manchmal
    Zwischenstände und sogar die Wurfzeile des nächsten Spielers an. Als Zwischenstände gilt
    eine aufsteigende Zahlenfolge mit mindestens drei Zahlen, davon mindestens zwei zweistellig
    (Würfe sind einstellig, bis auf zusammengezogene wie "73" im 10. Frame)."""
    lines: list[tuple[str, object]] = []
    rolls: list[str] = []
    i = 0
    while i < len(tokens):
        j = i
        while j < len(tokens) and tokens[j].isdigit() and (j == i or int(tokens[j]) >= int(tokens[j - 1])):
            j += 1
        values = [int(t) for t in tokens[i:j]][-10:]
        if len(values) >= 3 and sum(v >= 10 for v in values) >= 2 and all(v <= 300 for v in values):
            rolls += tokens[i:j - len(values)]
            if rolls:
                lines.append(("rolls", " ".join(rolls)))
                rolls = []
            lines.append(("totals", values))
            i = j
        else:
            rolls.append(tokens[i])
            i += 1
    if rolls:
        lines.append(("rolls", " ".join(rolls)))
    return lines


def realign(players: list[dict], names: list[str] | None = None) -> list[dict] | None:
    """Repariert eine typische Verschiebung des Modells bei mehreren Spielern: Es hängt die
    Zwischenstände eines Spielers an dessen Wurfzeile, liefert die Wurfzeile des nächsten als
    dessen "scores" und so weiter, oder quetscht einen ganzen weiteren Spieler in eine Zeile.
    Alle Zeilen werden der Reihe nach neu als Würfe bzw. Zwischenstände eingeordnet und wieder
    den Spielern zugeteilt; übrig gebliebene Zeilenpaare werden zu weiteren Spielern (Name aus
    der Namensabfrage, sonst ein Platzhalter). None, wenn nichts verschoben ist."""
    lines: list[tuple[str, object]] = []  # ("rolls", str) | ("totals", list[int])
    for p in players:
        lines += _split_line(str(p["rolls"]).split())
        scores = [int(s) for s in p["scores"]]
        if scores:
            # Eine nicht aufsteigende "Zwischenstand"-Zeile ist die verlesene Wurfzeile des nächsten Spielers
            lines.append(("totals", scores) if _is_totals(scores) else ("rolls", " ".join(map(str, scores))))

    fixed: list[dict] = []
    i = 0
    while i < len(lines):
        rolls = ""
        if lines[i][0] == "rolls":
            rolls = lines[i][1]
            i += 1
        if i >= len(lines) or lines[i][0] != "totals":
            return None
        k = len(fixed)
        if k < len(players):
            name = players[k]["name"]
        elif names and k < len(names):
            name = names[k]
        else:
            name = f"Spieler {k + 1}"
        fixed.append({"name": name, "rolls": rolls, "scores": lines[i][1]})
        i += 1
    if len(fixed) < len(players) or (len(fixed) == len(players) and all(
            f["rolls"] == str(p["rolls"]) and f["scores"] == list(p["scores"]) for f, p in zip(fixed, players))):
        return None
    return fixed


def count_key(players: list[PlayerResult], expected: int | None) -> tuple[int, int]:
    """Kleiner = besser. Fehlende Spieler (gemessen an der Namensabfrage) wiegen am schwersten.
    Die Namensabfrage kann aber auch zu wenige liefern: Weitere Spieler zählen positiv, sofern
    ihre Würfe zu den Zwischenständen passen (also kein Lesemüll sind)."""
    if expected is None:
        return 0, -len(players)
    extra = sum(1 for r in players[expected:] if "error" not in r.marks)
    return max(0, expected - len(players)), -extra


def check_players(raw_players: list[dict], names: list[str] | None = None) -> list[PlayerResult]:
    players = [check_player(p) for p in raw_players]
    fixed = realign(raw_players, names)
    if fixed is not None:
        alt = [check_player(p) for p in fixed]
        expected = len(names) if names else len(players)
        total = lambda rs: (count_key(rs, expected), tuple(map(sum, zip(*(r.rank() for r in rs)))))  # noqa: E731
        if total(alt) < total(players):
            log(f"  Verschobene Zeilen neu zugeordnet: {json.dumps(fixed, ensure_ascii=False)}")
            return alt
    return players


def format_json(data: dict) -> str:
    """Wie json.dumps(indent=2), aber jeder Frame in einer Zeile: [9, 1]."""
    text = json.dumps(data, ensure_ascii=False, indent=2)
    return re.sub(r"\[\s+(\d+(?:,\s+\d+)*)\s+\]",
                  lambda m: "[" + ", ".join(re.findall(r"\d+", m.group(1))) + "]", text)


class ParseError(Exception):
    pass


def parse_image(image_b64: str) -> tuple[dict, list[str], list[list[int]]]:
    """Liest das Bild bis zu MAX_ATTEMPTS-mal aus und übernimmt für jeden Spieler die beste
    Transkription aus allen Versuchen. Liefert das Ergebnis und die verbliebenen
    Abweichungen (leer = alle Zwischenstände stimmen) sowie die gelesenen Zwischenstände
    pro Spieler (gleiche Reihenfolge wie result["players"])."""
    ensure_model()

    names = read_names(image_b64)
    expected = len(names) if names else None
    prompt = PROMPT + PLAYERS_HINT.format(count=expected, names=", ".join(names)) if names else PROMPT

    def count_problems(players: list[PlayerResult]) -> list[str]:
        if expected is None or len(players) >= expected:
            return []
        return [f"{len(players)} von {expected} Spielern erkannt ({', '.join(names)}), bitte prüfen"]

    def count_rank(players: list[PlayerResult]) -> tuple[int, int]:
        return count_key(players, expected)

    best: list[PlayerResult] | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        temperature = 0.0 if attempt == 1 else 0.5
        log(f"Versuch {attempt}/{MAX_ATTEMPTS} mit {MODEL} (temperature={temperature}) ...")
        start = time.time()
        try:
            raw = ask_model(image_b64, temperature, prompt)
            log(f"  Antwort nach {time.time() - start:.0f}s: {json.dumps(raw, ensure_ascii=False)}")
            players = check_players(raw["players"], names)
        except (KeyError, TypeError, AttributeError, json.JSONDecodeError) as e:
            log(f"  Unbrauchbare Antwort: {e!r}")
            continue
        if not players:
            log("  Keine Spieler erkannt.")
            continue

        # Spieler werden über ihre Position zugeordnet, Namen können zwischen Versuchen abweichen.
        # Eine passendere Spielerzahl schlägt alles andere: ein fehlender Spieler fällt sonst nicht auf.
        if best is None or count_rank(players) < count_rank(best):
            best = players
        elif len(players) != len(best):
            log(f"  {len(players)} statt {len(best)} Spieler erkannt, Versuch wird nicht übernommen.")
        else:
            best = [new if new.rank() < old.rank() else old for old, new in zip(best, players)]

        open_problems = count_problems(best) + [p for r in best for p in r.problems]
        if not open_problems:
            log("  Alle Zwischenstände stimmen.")
            break
        for p in open_problems:
            log(f"  Offen: {p}")

    if best is None:
        raise ParseError("Kein verwertbares Ergebnis vom Modell")
    result = {"players": [{"name": r.name, "frames": r.frames, "texts": r.texts, "marks": r.marks} for r in best]}
    return result, count_problems(best) + [p for r in best for p in r.problems], [r.scores for r in best]


def main() -> int:
    if not os.path.isfile(INPUT):
        log(f"Kein Bild gefunden unter {INPUT} (IMAGE=... setzen)")
        return 1
    with open(INPUT, "rb") as fh:
        image_b64 = base64.b64encode(fh.read()).decode()

    try:
        result, problems, _ = parse_image(image_b64)
    except ParseError as e:
        log(str(e))
        return 1

    with open(OUTPUT, "w", encoding="utf-8") as fh:
        fh.write(format_json(result) + "\n")
    log(f"Geschrieben: {OUTPUT}")
    if problems:
        log("WARNUNG: Ergebnis passt nicht vollständig zu den angezeigten Zwischenständen.")
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except urllib.error.URLError as e:
        log(f"Ollama nicht erreichbar: {e}")
        sys.exit(1)
