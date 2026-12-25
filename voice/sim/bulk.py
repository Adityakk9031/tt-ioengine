# SPDX-License-Identifier: Apache-2.0
"""Hours of speech through the Verilog voice block, compared with the Python model number by number.

    python voice/sim/bulk.py <folder with mini_speech_commands> <folder with the official test set>

The normal tests (voice/test) use Icarus Verilog and three short recordings. This one uses
Verilator, a simulator that turns the Verilog into a C++ program and is about 1000 times faster.
For every 32 ms frame it compares: the 16 loudness values, the 3 scores, and the result register.
Needs: verilator (brew install verilator). The simulator is built in ~/.cache/voice_sim (or $VOICE_SIM_BUILD).
"""

import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "model"))
import voice_model as vm
from stress import add_noise, gain, load_official, speaker
from train import load, split_of

BUILD = os.environ.get("VOICE_SIM_BUILD", os.path.expanduser("~/.cache/voice_sim"))
SIM = os.path.join(BUILD, "obj", "voice_sim")
STREAMS = 32


def build():
    """Copy the sources to a folder without spaces in its name (make needs that) and compile them."""
    os.makedirs(BUILD, exist_ok=True)
    names = ["tb_bulk.v", "sim_main.cpp"] + ["../rtl/" + n for n in
             ("voice_block.v", "voice_features.v", "voice_net.v", "voice_rom.v")]
    for n in names:
        shutil.copy(os.path.join(HERE, n), BUILD)
    files = [os.path.basename(n) for n in names]
    subprocess.run(["verilator", "--cc", "--exe", "--build", "-j", "8", "-O3", "--x-assign", "fast",
                    "--x-initial", "fast", "--noassert", "-Wno-fatal", "-Wno-WIDTHTRUNC", "-Wno-WIDTHEXPAND",
                    "--top-module", "tb_bulk", "-Mdir", "obj", "-o", "voice_sim", "-CFLAGS", "-O3"] + files,
                   cwd=BUILD, check=True, stdout=subprocess.DEVNULL)


def hardware(job):
    """One stream through the Verilog. Returns loudness, scores, results, and the number of clocks."""
    stream, folder, k = job
    path = os.path.join(folder, f"s{k}")
    stream.astype("<i2").tofile(path + ".i16")
    out = subprocess.run([SIM, path + ".i16", path], check=True, capture_output=True, text=True).stdout
    return (np.fromfile(path + ".feats", np.uint8).reshape(-1, vm.BANDS),
            np.fromfile(path + ".scores", "<i4").reshape(-1, vm.CLASSES),
            np.fromfile(path + ".results", "<u2"), int(out.split()[2]))


def model(streams):
    feats = vm.features(streams)
    return feats, vm.Net().scores(feats)


def check(name, x, seed, pool):
    """Glue the clips of x into STREAMS long streams, run both, compare. Returns (frames, words heard)."""
    order = np.random.default_rng(seed).permutation(len(x))
    n = len(order) // STREAMS
    streams = x[order[:n * STREAMS].reshape(STREAMS, n)].reshape(STREAMS, -1)
    net = vm.Net()
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(8) as threads:
        soft = pool.submit(model, streams)
        hard = list(threads.map(hardware, [(s, folder, k) for k, s in enumerate(streams)]))
        feats, scores = soft.result()
    words, clocks = 0, 0
    for k, (f, s, r, c) in enumerate(hard):
        assert np.array_equal(f, feats[k]), f"{name}, stream {k}: loudness differs"
        assert np.array_equal(s, scores[k]), f"{name}, stream {k}: scores differ"
        found = net.detect(scores[k])
        want = np.zeros(len(r), int)                 # the result register after every frame
        for i, (frame, word) in enumerate(found):
            want[frame:] = (i + 1) % 256 << 8 | word
        assert np.array_equal(r, want), f"{name}, stream {k}: result register differs"
        words += len(found)
        clocks += c
    frames = sum(len(r) for _, _, r, _ in hard)
    print(f"{name:34} {streams.size / 16000 / 60:5.1f} minutes of sound, {frames:6} frames, "
          f"{clocks / 1e9:5.2f} billion clocks, {words:4} words heard: all equal", flush=True)
    return frames, words


def main():
    mini_root, official_root = sys.argv[1], sys.argv[2]
    build()
    seen = set()
    for word in os.listdir(mini_root):
        folder = os.path.join(mini_root, word)
        if os.path.isdir(folder):
            seen |= {speaker(n) for n in os.listdir(folder) if n.endswith(".wav") and split_of(n) != "test"}
    (x, _, _), noise, _ = load_official(official_root, seen)
    r = np.random.default_rng(1)
    nasty = np.concatenate([r.integers(-32768, 32768, (64, 16384)),                       # loudest noise
                            np.where(r.random((64, 16384)) < 0.5, 32767, -32768),         # only extremes
                            np.zeros((32, 16384), int), r.integers(-3, 4, (32, 16384))])  # silence, tiny noise
    sets = [("mini test speakers", load(mini_root)["test"][0]),
            ("official test set", x),
            ("official, 36 dB quieter", gain(x, -36)),
            ("official, 18 dB louder (clips)", gain(x, 18)),
            ("official + noise, SNR 10 dB", add_noise(x, noise, 10, 11)),
            ("background noise clips", noise),
            ("made-up worst-case sound", nasty)]
    total = [0, 0]
    with ProcessPoolExecutor(4) as pool:
        for k, (name, data) in enumerate(sets):
            frames, words = check(name, data, k, pool)
            total[0] += frames
            total[1] += words
    print(f"TOTAL: {total[0]} frames ({total[0] * vm.FRAME / 16000 / 3600:.2f} hours of sound), {total[1]} words: "
          "the Verilog and the Python model agree on every number")


if __name__ == "__main__":
    main()
