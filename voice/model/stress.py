# SPDX-License-Identifier: Apache-2.0
"""Harder tests of the voice model: other recordings, quiet and loud speech, noise, microphone offset.

    python voice/model/stress.py <folder with mini_speech_commands> <folder with the official test set>

The official test set is "Speech Commands test set v0.02" (CC BY 4.0), 12 folders:
http://download.tensorflow.org/data/speech_commands_test_set_v0.02.tar.gz
Speakers that our training or validation ever used are left out of it.

Everything is measured the way the chip works: clips are glued into long streams, as in evaluate.py.
Nothing here changes the model. The numbers go into docs/VOICE.md.
"""

import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import voice_model as vm
from evaluate import count, scores_of
from train import LABEL, LEN, load, read_wav, split_of

SECONDS = LEN / 16000   # length of one clip


def speaker(name):
    """Speaker id of a file. In the folder _unknown_ the word comes first: bed_0c540988_nohash_0.wav.wav"""
    parts = name.split("_nohash_")[0].split("_")
    return parts[-1]


def load_official(root, seen):
    """Official test set -> (sound, label, word), without speakers in 'seen'.
    Also returns the background-noise clips (folder _silence_) and how many clips were left out."""
    xs, ys, ws, noise, skipped = [], [], [], [], 0
    for word in sorted(os.listdir(root)):
        folder = os.path.join(root, word)
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".wav"):
                continue
            x = read_wav(os.path.join(folder, name))
            if word == "_silence_":
                noise.append(x)
            elif speaker(name) in seen:
                skipped += 1
            else:
                xs.append(x)
                ys.append(LABEL.get(word, 0))
                ws.append(word)
    return (np.stack(xs), np.array(ys), np.array(ws)), np.stack(noise), skipped


def rms(x):
    return np.sqrt((x.astype(float) ** 2).mean(-1))


def gain(x, db):
    return np.clip(np.round(x * 10 ** (db / 20)), -32768, 32767).astype(np.int64)


def add_noise(x, noise, snr_db, seed):
    """Mix each clip with a real background-noise clip. snr_db = speech power / noise power, both
    measured over the whole one-second clip (the word itself is louder than the clip's average)."""
    r = np.random.default_rng(seed)
    loud = noise[rms(noise) > 30]                     # noise clips that are not almost silent
    n = loud[r.integers(0, len(loud), len(x))].astype(float)
    n *= (rms(x) / 10 ** (snr_db / 20) / rms(n))[:, None]
    return np.clip(np.round(x + n), -32768, 32767).astype(np.int64)


def measure(job):
    """One condition: returns its name and the counts."""
    name, x, y, words, margin = job
    s, labels, _ = scores_of((x, y, words, 5))
    return name, count(vm.Net(), s, labels, margin)


def row(name, result):
    h, t, wrong, false = result
    hours = t[0] * SECONDS / 3600
    return (f"{name:34} yes {h[1]:3}/{t[1]:3} ({100 * h[1] / t[1]:3.0f}%)  no {h[2]:3}/{t[2]:3} ({100 * h[2] / t[2]:3.0f}%)  "
            f"mixed up {wrong:2}  false alarms {false:3} in {t[0]:4} clips ({false / hours:4.0f} per hour)")


def main():
    mini_root, official_root = sys.argv[1], sys.argv[2]
    net = vm.Net()
    mini = load(mini_root)
    seen = set()
    for word in os.listdir(mini_root):
        folder = os.path.join(mini_root, word)
        if os.path.isdir(folder):
            seen |= {speaker(n) for n in os.listdir(folder) if n.endswith(".wav") and split_of(n) != "test"}
    official, noise, skipped = load_official(official_root, seen)
    x, y, w = official
    print(f"official test set: {len(x)} clips used, {skipped} left out (speaker known from training), "
          f"{len(noise)} noise clips; typical loudness (rms) {np.median(rms(x)):.0f}")
    print("words:", {k: int((w == k).sum()) for k in sorted(set(w.tolist()))})

    jobs = [("mini test speakers (as evaluate.py)",) + mini["test"] + (net.margin,),
            ("official test set",) + official + (net.margin,)]
    for db in (-42, -36, -30, -24, -18, -12, -6, 6, 12, 18):
        jobs.append((f"loudness {db:+d} dB", gain(x, db), y, w, net.margin))
    for snr in (30, 20, 10, 5, 0):
        jobs.append((f"background noise, SNR {snr} dB", add_noise(x, noise, snr, 11), y, w, net.margin))
    for dc in (300, 3000):
        jobs.append((f"microphone offset +{dc}", np.clip(x + dc, -32768, 32767), y, w, net.margin))
    jobs.append(("noise clips only", np.concatenate([noise, noise[:8]]), np.zeros(len(noise) + 8, int),
                 np.full(len(noise) + 8, "noise"), net.margin))
    with ProcessPoolExecutor(8) as ex:
        for name, result in ex.map(measure, jobs):
            if name == "noise clips only":
                print(f"{name:34} false alarms {result[3]} in {result[1][0]} clips")
            else:
                print(row(name, result))

    # Which words cause the false alarms?
    s, labels, words = scores_of(official + (5,))
    by_word = {}
    for stream, word_row in zip(s, words):
        for frame, _ in net.detect(stream):
            k = word_row[max(0, frame - 2) // 32]
            by_word[k] = by_word.get(k, 0) + 1
    total = {k: int((w == k).sum()) for k in set(w.tolist())}
    print("detections per spoken word:", ", ".join(f"{k} {v}/{total[k]}" for k, v in sorted(by_word.items(), key=lambda kv: -kv[1])))


if __name__ == "__main__":
    main()
