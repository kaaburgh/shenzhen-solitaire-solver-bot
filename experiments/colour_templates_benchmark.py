"""Held-out source-group comparison of grayscale and actual colour templates."""
from __future__ import annotations

import json
from collections import Counter, defaultdict

import cv2
import numpy as np

from colour_benchmark import run
from shenzhen.cards import card_code
from shenzhen.textio import parse_board
from shenzhen.vision.benchmark import FIXTURES, as_telegram_photo, fixtures
from shenzhen.vision.classify import (
    Guess, PATCH_SIZE, TemplateBank, candidates_for_colour, ink_reading, standardise,
)
from shenzhen.vision.layout import LayoutConfig, LayoutError, corner_patch, detect_layout
from shenzhen.vision.recognize import enlarge


def normalise_vector(x):
    norm = float(np.linalg.norm(x))
    return x / max(norm, 1e-8)


def lab_vector(image):
    # Use real colour samples on both sides. Lab channels in their physical
    # scale, background/mean removed separately; joint normalization preserves
    # the ratio of chromatic to luminance contrast.
    lab = cv2.cvtColor(image.astype(np.float32)/255, cv2.COLOR_BGR2LAB)
    lab = cv2.resize(lab, PATCH_SIZE, interpolation=cv2.INTER_AREA)
    lab -= lab.mean(axis=(0, 1), keepdims=True)
    lab *= np.array([1.0, 1.5, 1.5], dtype=np.float32)
    return normalise_vector(lab)


def collect(cases):
    gray, lab = defaultdict(list), defaultdict(list)
    skipped = []
    config = LayoutConfig()
    for name, image_path, label_path in cases:
        original = cv2.imread(str(image_path))
        board = parse_board(label_path.read_text(), settle=False)
        images = [original]
        if image_path.suffix == ".png":
            images.append(as_telegram_photo(original, 1280, 80))
        for index, image in enumerate(images):
            try:
                layout = detect_layout(image, config)
                image, scale = enlarge(image, layout.card_w)
                if scale > 1:
                    layout = detect_layout(image, config)
            except LayoutError:
                skipped.append((name, index))
                continue
            if len(layout.columns) != len(board.columns) or any(
                len(boxes) != len(cards)
                for boxes, cards in zip(layout.columns, board.columns)
            ) or not layout.grid_anchored or layout.warnings:
                skipped.append((name, index))
                continue
            for boxes, cards in zip(layout.columns, board.columns):
                for box, card in zip(boxes, cards):
                    crop = corner_patch(image, box, layout.card_w, config)
                    gray[card].append(standardise(crop))
                    lab[card].append(lab_vector(crop))
    return gray, lab, skipped


def classifier(gray, lab, method):
    mean_gray = {c: standardise(np.mean(v, axis=0)) for c, v in gray.items()}
    mean_lab = {c: normalise_vector(np.mean(v, axis=0)) for c, v in lab.items()}
    gray_samples = {c: np.stack(v).reshape(len(v), -1) for c, v in gray.items()}
    lab_samples = {c: np.stack(v).reshape(len(v), -1) for c, v in lab.items()}

    def classify(image, bank):
        colour, certain = ink_reading(image)
        if colour is None:
            return None
        g = standardise(image)
        l = lab_vector(image)
        scores = []
        for card in bank.templates:
            if method == "gray-mean":
                score = np.mean(g*mean_gray[card])
            elif method == "lab-mean":
                score = np.sum(l*mean_lab[card])
            elif method == "fused-mean":
                score = 0.65*np.mean(g*mean_gray[card]) + 0.35*np.sum(l*mean_lab[card])
            elif method == "gray-multi":
                score = (gray_samples[card] @ g.ravel() / g.size).max()
            else:
                # The same training crops and same chosen exemplar for both
                # channels: no picking independent maxima from different cards.
                gs = gray_samples[card] @ g.ravel() / g.size
                ls = lab_samples[card] @ l.ravel()
                score = (0.65*gs + 0.35*ls).max()
            scores.append((float(score), card))
        scores.sort(reverse=True)
        allowed = set(candidates_for_colour(colour))
        shortlist = [s for s in scores if s[1] in allowed] or scores
        score, card = shortlist[0]
        margin = score-shortlist[1][0] if len(shortlist) > 1 else score+1
        return Guess(card, score, margin, colour, tuple((c, s) for s, c in scores), certain)
    return classify


def main():
    cases = fixtures(FIXTURES)
    groups = sorted({name.split("/")[0] for name, _, _ in cases})
    methods = ("gray-mean", "lab-mean", "fused-mean", "gray-multi", "fused-multi")
    totals = defaultdict(Counter)
    for group in groups:
        held = [c for c in cases if c[0].split("/")[0] == group]
        train = [c for c in cases if c[0].split("/")[0] != group]
        gray, lab, skipped = collect(train)
        bank = TemplateBank({c: standardise(np.mean(v, axis=0)) for c, v in gray.items()})
        print("FOLD", json.dumps({"group": group, "held": len(held), "train": len(train),
                                 "missing": [card_code(c) for c in bank.missing],
                                 "skipped_training_images": skipped}), flush=True)
        if bank.missing:
            # Exclude incomplete folds from every method, not just colour.
            continue
        for width, quality in [(0, 80), (1280, 80), (1280, 50)]:
            for method in methods:
                row = run(method, width, quality, bank=bank, cases=held,
                          classifier=classifier(gray, lab, method))
                row["held_group"] = group
                totals[(method, width, quality)].update(row["counts"])
                print("FOLD_RESULT", json.dumps(row, sort_keys=True), flush=True)
    for (method, width, quality), counts in totals.items():
        print("TOTAL", json.dumps({"method": method, "width": width, "quality": quality,
                                  "counts": dict(counts)}, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
