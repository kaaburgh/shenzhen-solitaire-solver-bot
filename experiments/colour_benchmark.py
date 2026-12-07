"""Paired, non-production experiments with chromatic glyph evidence."""
from __future__ import annotations

import argparse
import importlib
import json
import time
from collections import Counter
from unittest.mock import patch

import cv2
import numpy as np

from shenzhen.cards import BLACK, FLOWER, GREEN, RED, card_code, colour_of, make_card
from shenzhen.textio import parse_board
from shenzhen.vision.benchmark import DEFAULT_BANK, FIXTURES, as_telegram_photo, fixtures
from shenzhen.vision.classify import (
    Guess, TemplateBank, candidates_for_colour, classify, ink_reading, standardise,
)
from shenzhen.vision.layout import LayoutError
from shenzhen.vision.recognize import RecognitionError, recognize
from shenzhen.vision.verify import spot_check

RECOGNIZE = importlib.import_module("shenzhen.vision.recognize")
R5 = make_card(RED, 5)
VARIANTS = ("baseline", "lab-shape", "soft-colour", "lab-soft", "lab-shift")


def correlation(target, template, shifted):
    if not shifted:
        return float(np.mean(target * template))
    # Compensate one normalized pixel of registration error. Compare equal
    # interior areas, normalizing each crop to avoid rewarding lost contrast.
    center = target[1:-1, 1:-1]
    center = (center - center.mean()) / max(float(center.std()), 1e-6)
    best = -1.0
    for y in range(3):
        for x in range(3):
            part = template[y:y+38, x:x+38]
            part = (part - part.mean()) / max(float(part.std()), 1e-6)
            best = max(best, float(np.mean(center * part)))
    return best


def colour_evidence(image):
    # Signed Lab a* residual relative to the cream background. The median
    # is robust to a small glyph occupying only a fraction of the crop.
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB).astype(np.float32)
    a = lab[:, :, 1]
    a = a - np.median(a)
    red = np.maximum(a, 0)
    green = np.maximum(-a, 0)
    # Continuous chromatic evidence vs neutral dark ink; not probabilities.
    luminance = lab[:, :, 0]
    dark = np.maximum(np.median(luminance) - luminance, 0)
    black = dark * np.clip(1 - np.abs(a) / 12, 0, 1)
    strengths = np.array([
        np.maximum(green - 3, 0).sum(),
        np.maximum(red - 3, 0).sum(),
        np.maximum(black - 5, 0).sum(),
    ], dtype=float)
    evidence = strengths / max(float(strengths.sum()), 1e-9)
    return {GREEN: -green, RED: -red}, evidence


def alternative(image, bank, variant):
    colour, certain = ink_reading(image)
    if colour is None:
        return None
    target = standardise(image)
    chroma, evidence = colour_evidence(image)
    chroma = {c: standardise(v) for c, v in chroma.items()}
    use_lab = variant in ("lab-shape", "lab-soft", "lab-shift")
    soft = variant in ("soft-colour", "lab-soft")
    shifted = variant == "lab-shift"
    scores = []
    for card, template in bank.templates.items():
        c = colour_of(card)
        gray = correlation(target, template, shifted)
        score = gray
        if use_lab and c in chroma and card != FLOWER:
            # A weak chroma signal must not become strong merely through
            # contrast normalization. Blend only in proportion to evidence.
            weight = 0.35 * float(evidence[c])
            score = (1 - weight) * gray + weight * correlation(chroma[c], template, shifted)
        if soft:
            support = max(evidence[GREEN], evidence[RED]) if card == FLOWER else evidence[c]
            score -= 0.12 * (1 - float(support))
        scores.append((score, card))
    scores.sort(reverse=True)
    allowed = set(candidates_for_colour(colour))
    shortlist = scores if soft else [s for s in scores if s[1] in allowed] or scores
    best, card = shortlist[0]
    runner = shortlist[1][0] if len(shortlist) > 1 else -1
    return Guess(card, best, best-runner, colour, tuple((c, s) for s, c in scores), certain)


def run(variant, width, quality, *, bank=None, cases=None, classifier=None):
    if bank is None:
        bank = TemplateBank.load(DEFAULT_BANK)
    if cases is None:
        cases = fixtures(FIXTURES)
    counts = Counter()
    confusions = Counter()
    events = []
    durations = []
    r5_diagnostics = []
    for name, image_path, labels_path in cases:
        image = cv2.imread(str(image_path))
        if image is None:
            raise RuntimeError(f"unreadable fixture {image_path}")
        if width and image_path.suffix == ".png":
            image = as_telegram_photo(image, width, quality)
        raw = parse_board(labels_path.read_text(), settle=False)
        expected = parse_board(labels_path.read_text())
        truth = {f"{i+1}.{j+1}": card for i, col in enumerate(raw.columns)
                 for j, card in enumerate(col)}
        truth.update({f"free{i+1}": c for i, c in enumerate(raw.free)
                      if c is not None and c >= 0})
        counts["boards"] += 1
        counts["r5_total"] += sum(c == R5 for c in truth.values())
        counts["slots"] += len(truth)
        started = time.perf_counter()
        try:
            fn = classifier or (classify if variant == "baseline" else (
                lambda image, bank: alternative(image, bank, variant)
            ))
            with patch.object(RECOGNIZE, "classify", fn):
                result = recognize(image, bank)
        except (RecognitionError, LayoutError) as exc:
            counts["rejected"] += 1
            reads = getattr(exc, "reads", [])
            events.append({"fixture": name, "reject": str(exc)})
        else:
            reads = result.reads
            exact = result.state == expected
            counts["exact"] += exact
            resolution = result.resolution
            check = spot_check(reads, resolution, grid_anchored=result.grid_anchored)
            opens = resolution.open if resolution else ()
            zero = not opens and check is None and not result.warnings
            counts["zero_touch"] += zero
            counts["zero_touch_wrong"] += zero and not exact
            counts["open_slots"] += len(opens)
            counts["spot_checks"] += check is not None
            if check:
                counts["geometry_checks" if check.card == reads[check.index].card
                       else "deck_override_checks"] += 1
            if not zero or not exact:
                indices = list(opens) + ([check.index] if check else [])
                events.append({"fixture": name, "exact": exact, "warnings": result.warnings,
                               "question_slots": [reads[i].where for i in indices],
                               "question_cards": [card_code(reads[i].card) for i in indices],
                               "check_card": card_code(check.card) if check else None})
                counts["r5_question_boards"] += any(
                    truth.get(reads[i].where) == R5 or reads[i].card == R5
                    for i in indices
                ) or (check is not None and check.card == R5)
        durations.append(time.perf_counter() - started)
        by_slot = {r.where: r for r in reads}
        for where, want in truth.items():
            read = by_slot.get(where)
            if read is None:
                counts["missing"] += 1
                continue
            correct = read.card == want
            counts["raw_right"] += correct
            counts["confident_wrong"] += not correct and read.confident
            counts["r5_right"] += want == R5 and correct
            if not correct:
                confusions[f"{card_code(want)}->{card_code(read.card)}"] += 1
            if want == R5:
                r5_diagnostics.append({"fixture": name, "slot": where,
                                       "winner": card_code(read.card),
                                       "margin": round(read.guess.margin, 4),
                                       "score": round(read.guess.confidence, 4),
                                       "colour_certain": read.guess.colour_certain})
    return {"variant": variant, "width": width, "quality": quality,
            "counts": dict(counts), "confusions": dict(confusions),
            "median_ms": round(float(np.median(durations))*1000, 2),
            "events": events, "r5": r5_diagnostics}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variants", nargs="+", choices=VARIANTS, default=VARIANTS)
    args = parser.parse_args()
    for width, quality in [(0, 80), (1280, 80), (1280, 50)]:
        for variant in args.variants:
            print("VISION", json.dumps(run(variant, width, quality), sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
