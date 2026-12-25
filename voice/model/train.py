# SPDX-License-Identifier: Apache-2.0
"""Trains the voice network and writes voice/model/weights.json.

    python voice/model/train.py <folder with mini_speech_commands>

Data: Google "Mini Speech Commands" (CC BY 4.0), 8 words, 1000 one-second clips each.
Speakers are split: nobody heard in training appears in the test set.
"""

import hashlib
import json
import os
import sys
import wave
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import torch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import voice_model as vm

LABEL = {"yes": 1, "no": 2}
LEN = 16384  # 32 frames


def read_wav(path):
    with wave.open(path) as w:
        assert w.getframerate() == 16000 and w.getsampwidth() == 2
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.int64)
    return np.pad(x[:LEN], (0, max(0, LEN - len(x))))


def split_of(name):
    """train / val / test, decided by the speaker id at the start of the file name."""
    h = int(hashlib.sha1(name.split("_nohash_")[0].encode()).hexdigest(), 16) % 100
    return "test" if h < 15 else "val" if h < 25 else "train"


def load(root):
    data = {s: ([], [], []) for s in ("train", "val", "test")}
    for word in sorted(os.listdir(root)):
        folder = os.path.join(root, word)
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            if name.endswith(".wav"):
                xs, ys, ws = data[split_of(name)]
                xs.append(read_wav(os.path.join(folder, name)))
                ys.append(LABEL.get(word, 0))
                ws.append(word)
    return {s: (np.stack(x), np.array(y), np.array(w)) for s, (x, y, w) in data.items()}


def augment(x, seed):
    """Random loudness (-18..+6 dB), time shift (+-100 ms) and background noise."""
    r = np.random.default_rng(seed)
    n = len(x)
    out = np.empty_like(x)
    for i in range(n):
        s = np.roll(x[i], r.integers(-1600, 1601)).astype(float) * 10 ** (r.uniform(-18, 6) / 20)
        noise = r.standard_normal(LEN)
        if r.random() < 0.5:
            noise = np.convolve(noise, np.ones(8) / 3, "same")  # duller noise
        out[i] = np.clip(s + noise * 10 ** r.uniform(0, 2.2), -32768, 32767)
    return out


def noise_only(n, seed):
    r = np.random.default_rng(seed)
    return np.clip(r.standard_normal((n, LEN)) * 10 ** r.uniform(0, 3.3, (n, 1)), -32768, 32767).astype(np.int64)


def job(args):
    x, seed = args
    return vm.features(augment(x, seed) if seed is not None else x)


def fake_round(x):
    return x + (torch.round(x) - x).detach()


def fake_floor(x):
    return x + (torch.floor(x) - x).detach()


def soft_limit(x):
    """Limit to -128..127, but let 10% of the gradient through so a stuck neuron can recover."""
    y = torch.clamp(x, -128, 127)
    return y + 0.1 * ((x - y) - (x - y).detach())


def clip_scores(s):
    """How strongly "yes" / "no" win at their best moment, by the judge's own rule: the lead over
    the best rival must hold for 3 frames in a row, so the smallest of the 3 counts.
    "other" is the fixed reference 0."""
    s = s / 1024
    other, yes, no = s[:, :, 0], s[:, :, 1], s[:, :, 2]
    lead = torch.stack([yes - torch.maximum(other, no), no - torch.maximum(other, yes)], 1)
    worst = -torch.nn.functional.max_pool1d(-lead, vm.HOLD, 1)
    return torch.cat([torch.zeros(len(s), 1), worst.amax(2)], 1)


class QNet(torch.nn.Module):
    """Same arithmetic as voice_model.Net, with rounding that lets the gradient through."""

    def __init__(self):
        super().__init__()
        H, B, C = vm.HIDDEN, vm.BANDS, vm.CLASSES
        self.wx = torch.nn.Parameter(torch.randn(H, B) * 4)
        self.wh = torch.nn.Parameter(torch.randn(H, H) * 3)
        self.bh = torch.nn.Parameter(torch.zeros(H))
        self.wo = torch.nn.Parameter(torch.randn(C, H) * 3)
        self.bo = torch.nn.Parameter(torch.zeros(C))
        self.register_buffer("leak", torch.tensor([k % 4 for k in range(H)]))

    def quant(self):
        w = lambda p: fake_round(torch.clamp(p, -31, 31))          # 6-bit weights
        b = lambda p: fake_round(torch.clamp(p, -127, 127))        # 8-bit offsets
        return w(self.wx), w(self.wh), b(self.bh), w(self.wo), b(self.bo)

    def forward(self, feat):
        wx, wh, bh, wo, bo = self.quant()
        h = feat.new_zeros(feat.shape[0], vm.HIDDEN)
        scale = 2.0 ** vm.H_FRAC
        out = []
        for i in range(feat.shape[1]):
            x = feat[:, i] - vm.FEAT_OFFSET
            u = x @ wx.T + fake_floor(h / scale) @ wh.T + bh * 64
            target = soft_limit(fake_floor(u / 2 ** vm.T_SHIFT))
            h = h + fake_floor((target * scale - h) / 2.0 ** self.leak)
            out.append(fake_floor(h / scale) @ wo.T + bo * 64)
        return torch.stack(out, 1)

    def export(self, margin):
        wx, wh, bh, wo, bo = [p.detach().numpy().astype(int).tolist() for p in self.quant()]
        return dict(wx=wx, wh=wh, bh=bh, leak=self.leak.tolist(), wo=wo, bo=bo, margin=margin)


def main():
    root = sys.argv[1]
    here = os.path.dirname(os.path.abspath(__file__))
    torch.manual_seed(1)
    data = load(root)
    print({s: (len(y), np.bincount(y).tolist()) for s, (_, y, _) in data.items()}, flush=True)

    xt, yt, _ = data["train"]
    jobs = [(xt, None)] + [(xt, s) for s in range(1, 8)]
    jobs += [(noise_only(1500, 99), None), (data["val"][0], None)]
    with ProcessPoolExecutor(6) as ex:
        feats = list(ex.map(job, jobs))
    val_f, noise_f = feats.pop(), feats.pop()
    F = torch.tensor(np.concatenate(feats + [noise_f])).float()
    Y = torch.tensor(np.concatenate([yt] * len(feats) + [np.zeros(len(noise_f), int)]))
    print("features ready", tuple(F.shape), flush=True)

    net = QNet()
    epochs, batch = 40, 256
    steps = len(F) // batch
    opt = torch.optim.Adam(net.parameters(), lr=0.04)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, 0.12, total_steps=epochs * steps)
    weight = torch.tensor([1.0, 1.5, 3.0])   # "no" is short and sounds like "go": count it more
    VF, yv, best = torch.tensor(val_f).float(), data["val"][1], (0, None)
    for ep in range(epochs):
        perm = torch.randperm(len(F))
        for k in range(steps):
            idx = perm[k * batch:(k + 1) * batch]
            # First the end of another clip, so the network learns to start from "used" neurons.
            before = int(torch.randint(4, 17, ()))
            x = torch.cat([F[idx.roll(1)][:, -before:], F[idx]], 1)
            s = net(x)[:, before + 3:]
            loss = torch.nn.functional.cross_entropy(clip_scores(s), Y[idx], weight=weight)
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            opt.step()
            sched.step()
        with torch.no_grad():
            pred = clip_scores(net(VF)).argmax(1).numpy()
        acc = np.mean([(pred[yv == c] == c).mean() for c in range(3)])
        if acc > best[0]:
            best = (acc, net.export(0))
        if ep % 5 == 4:
            print(f"epoch {ep + 1}: loss {loss.item():.3f}, validation balanced accuracy {acc:.3f}", flush=True)

    with open(os.path.join(here, "weights.json"), "w") as fh:
        json.dump(best[1], fh)
    print("best validation balanced accuracy", round(float(best[0]), 3))
    print("next: evaluate.py (sets the margin), then export_rom.py")


if __name__ == "__main__":
    main()
