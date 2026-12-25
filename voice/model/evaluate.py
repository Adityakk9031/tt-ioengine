# SPDX-License-Identifier: Apache-2.0
"""Streaming test of the whole voice model, the way the chip uses it.

    python voice/model/evaluate.py <folder with mini_speech_commands>

Clips are glued into long streams (nothing is reset between words). The margin is chosen on the
validation speakers and saved in weights.json; the test speakers are used once, for the result.
"""

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import voice_model as vm

STREAMS = 32
CLIP = 32  # frames


def scores_of(args):
    x, y, words, seed = args
    order = np.random.default_rng(seed).permutation(len(x))
    n = len(order) // STREAMS
    order = order[:n * STREAMS].reshape(STREAMS, n)
    return vm.Net().scores(vm.features(x[order].reshape(STREAMS, -1))), y[order], words[order]


def count(net, scores, y, margin):
    """hits[c], total[c], wrong word, false alarms on other words"""
    hits, total, wrong, false = [0, 0, 0], [0, 0, 0], 0, 0
    for s, labels in zip(scores, y):
        found = {}
        for frame, word in net.detect(s, margin):
            found.setdefault(max(0, frame - 2) // CLIP, []).append(word)
        for i, c in enumerate(labels):
            got = found.get(i, [])
            total[c] += 1
            if c == 0:
                false += len(got)
            else:
                hits[c] += c in got
                wrong += any(g != c for g in got)
    return hits, total, wrong, false


def main():
    from train import load, noise_only
    data = load(sys.argv[1])
    net = vm.Net()
    noise = noise_only(320, 7)
    with ProcessPoolExecutor(4) as ex:
        val, test, quiet = ex.map(scores_of, [data["val"] + (1,), data["test"] + (2,),
                                              (noise, np.zeros(320, int), np.full(320, "noise"), 3)])
    best = None
    for margin in range(0, 40000, 1000):
        h, t, w, f = count(net, val[0], val[1], margin)
        quality = (h[1] + h[2]) / (t[1] + t[2]) - f / t[0]
        if best is None or quality > best[0]:
            best = (quality, margin)
    net.margin = best[1]
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "weights.json")
    with open(path) as fh:
        w = json.load(fh)
    w["margin"] = best[1]
    with open(path, "w") as fh:
        json.dump(w, fh)
    print("margin", best[1])
    for name, (s, y, words) in (("validation", val), ("TEST", test), ("noise only", quiet)):
        h, t, w, f = count(net, s, y, net.margin)
        print(f"{name}: yes {h[1]}/{t[1]}, no {h[2]}/{t[2]}, wrong word {w}, "
              f"false alarms {f} in {t[0]} seconds of other sound")


if __name__ == "__main__":
    main()
