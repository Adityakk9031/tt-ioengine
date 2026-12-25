# SPDX-License-Identifier: Apache-2.0
"""Picks 3 short recordings (test speakers) for the hardware tests: voice/test/clips.npz.

    python voice/model/make_clips.py <folder with mini_speech_commands>

The clips are chosen so that the Python model gets them right: the hardware tests check that the
chip does what the model does. How often the model is right is measured by evaluate.py.
"""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import voice_model as vm
from train import load


def hear(net, clip):
    return net.detect(net.scores(vm.features(clip))[0])


def trim(net, clip, word):
    """Cut the silence before the word and everything after the detection (faster simulation).
    Returns None if the model does not hear exactly this word in the short clip."""
    found = hear(net, clip)
    if [w for _, w in found] != [word]:
        return None
    end = (found[0][0] + 1) * vm.FRAME
    for frames in range(9, 20):                    # the shortest piece that still works
        short = clip[max(0, end - frames * vm.FRAME):end]
        if [w for _, w in hear(net, short)] == [word]:
            return short
    return None


def main():
    x, y, _ = load(sys.argv[1])["test"]
    net = vm.Net()
    other = next(c for c, label in zip(x, y) if label == 0 and hear(net, c) == [])[4096:12288]
    yes = next(s for s in (trim(net, c, 1) for c, label in zip(x, y) if label == 1)
               if s is not None and [w for _, w in hear(net, np.concatenate([other, s]))] == [1])
    # Between the words: quiet microphone noise, so the judge has finished resting.
    gap = np.random.default_rng(1).integers(-40, 41, (vm.QUIET + 4) * vm.FRAME)
    for no in (trim(net, c, 2) for c, label in zip(x, y) if label == 2):
        if no is not None:
            stream = np.concatenate([other, yes, gap, no])
            if [w for _, w in hear(net, stream)] == [1, 2]:
                break
    else:
        raise SystemExit("no suitable clips")
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "test", "clips.npz")
    np.savez_compressed(path, stream=stream.astype(np.int16), yes=yes.astype(np.int16), no=no.astype(np.int16))
    print("wrote", os.path.normpath(path))


if __name__ == "__main__":
    main()
