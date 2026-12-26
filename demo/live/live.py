#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""live.py: the live demo. Speak into your microphone; the simulated chip hears "yes" or "no".

    python demo/live/live.py          then open http://localhost:8765 in Chrome

What runs: the real Verilog of the demo chip (voice/rtl/voice_chip.v = IO Engine core + voice block),
compiled by Verilator into a fast simulator (sim_live.cpp). The browser sends your microphone's
sound to it; the simulator sends back what the chip's pins did. Needs: verilator, python 3.
"""
import json, os, queue, shutil, subprocess, sys, threading, time, wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
BUILD = os.environ.get("LIVE_SIM_BUILD", os.path.expanduser("~/.cache/ioengine_live"))  # no spaces: make needs that
sys.path.insert(0, os.path.join(ROOT, "asm"))
from ioasm import assemble  # noqa: E402

HALF, PAD = 4, 0                       # fastest microphone clock: 516 chip clocks per sample
CLOCKS_PER_SAMPLE = 128 * HALF + PAD + 4


def build():
    """Copy the sources to a folder without spaces in its name and compile them with Verilator."""
    os.makedirs(BUILD, exist_ok=True)
    src = [os.path.join(ROOT, "src", n) for n in
           ("io_core.v", "engine.v", "host_link.v", "spi_target.v", "prog_mem.v", "fifo.v", "recorder.v", "rec_buffer.v")]
    src += [os.path.join(ROOT, "voice", "rtl", n) for n in
            ("voice_chip.v", "voice_block.v", "voice_features.v", "voice_net.v", "voice_rom.v")]
    src += [os.path.join(ROOT, "test", "sram_model", n) for n in
            ("RM_IHPSG13_1P_1024x32_c2_bm_bist.v", "RM_IHPSG13_1P_core_behavioral_bm_bist.v")]
    src.append(os.path.join(HERE, "sim_live.cpp"))
    exe = os.path.join(BUILD, "obj", "sim_live")
    if os.path.exists(exe) and all(os.path.getmtime(s) < os.path.getmtime(exe) for s in src):
        return exe
    for s in src:
        shutil.copy(s, BUILD)
    print("building the simulator (about a minute, only the first time)...", flush=True)
    subprocess.run(["verilator", "--cc", "--exe", "--build", "-j", "8", "-O3", "--x-assign", "fast", "--x-initial", "fast",
                    "--noassert", "-Wno-fatal", "-Wno-lint", "-Wno-TIMESCALEMOD", "--no-timing", "-DSIM", "-DFUNCTIONAL", "--top-module", "voice_chip", "-Mdir", "obj",
                    "-o", "sim_live", "-CFLAGS", "-O3"] + [os.path.basename(s) for s in src],
                   cwd=BUILD, check=True, stdout=subprocess.DEVNULL)
    return exe


def boot_file():
    """Assemble the two programs and write down what the board's microcontroller sends at power-on."""
    def text(name):
        return open(name).read()
    mic = assemble(text(os.path.join(ROOT, "programs", "i2s_rx.s")), 0, {"HALF": HALF, "PAD": PAD})
    sw = assemble(text(os.path.join(HERE, "switch.s")), 0, {})
    lines = []
    for engine, p in ((0, mic), (1, sw)):
        c, base = p.config, 0x10 + 0x10 * engine
        lines.append("P %d %s" % (64 * engine + p.origin, " ".join(str(w) for w in p.words)))
        lines.append("R %d %d" % (base + 0, c["start"]))
        lines.append("R %d %d" % (base + 1, c.get("out_base", 0) | c.get("set_base", 0) << 4
                                  | c.get("in_base", 0) << 8 | c.get("jmp_pin", 0) << 12))
        lines.append("R %d %d" % (base + 2, c.get("out_msb", 0) | c.get("in_msb", 0) << 1))
    lines.append("R 2 1")              # stream port on: engine 0's samples go to the voice block
    lines.append("R 1 3")              # run both engines
    path = os.path.join(BUILD, "boot.txt")
    open(path, "w").write("\n".join(lines) + "\n")
    return path, len(mic.words), len(sw.words)


class Sim:
    """The running simulator process. Sound goes in, JSON lines come out to every listening page."""

    def __init__(self, exe, boot):
        self.exe, self.boot, self.listeners, self.lock = exe, boot, [], threading.Lock()
        self.start()

    def start(self):
        self.proc = subprocess.Popen([self.exe, self.boot], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.fed, self.t0, self.rest, self.boot_msg = 0, None, b"", None
        threading.Thread(target=self.reader, args=(self.proc,), daemon=True).start()

    def reader(self, proc):
        for line in proc.stdout:
            msg = json.loads(line)
            if "boot" in msg:
                self.boot_msg = msg                           # kept for pages that connect later
            if "smp" in msg and self.t0:                      # how far the simulation is behind the sound
                msg["wall"] = round(time.time() - self.t0, 3)
                msg["fed"] = self.fed
            with self.lock:
                for q in self.listeners:
                    q.put(msg)

    def feed(self, data):
        """Give the simulator sound: raw 16-bit samples. It takes whole blocks of 512 samples."""
        with self.lock:
            if self.t0 is None:
                self.t0 = time.time()
            data = self.rest + data
            n = len(data) // 1024 * 1024
            self.rest = data[n:]
            self.fed += n // 2
            self.proc.stdin.write(data[:n])
            self.proc.stdin.flush()

    def restart(self):
        self.proc.kill()
        self.start()


def clip(name):
    """One of the test recordings (voice/test/clips.npz) as raw samples, with half a second of silence after it."""
    import numpy as np
    x = np.load(os.path.join(ROOT, "voice", "test", "clips.npz"))[name]
    return x.astype("<i2").tobytes() + bytes(16000)


class Handler(BaseHTTPRequestHandler):
    sim = None
    info = {}

    def log_message(self, *a):
        pass

    def reply(self, body, kind="application/json"):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            self.reply(open(os.path.join(HERE, "index.html"), "rb").read(), "text/html; charset=utf-8")
        elif self.path == "/info":
            self.reply(json.dumps(self.info).encode())
        elif self.path == "/events":                          # a stream of JSON lines, one per 32 ms of sound
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            q = queue.Queue()
            if self.sim.boot_msg:
                q.put(self.sim.boot_msg)
            with self.sim.lock:
                self.sim.listeners.append(q)
            try:
                while True:
                    try:
                        self.wfile.write(b"data: " + json.dumps(q.get(timeout=10)).encode() + b"\n\n")
                    except queue.Empty:
                        self.wfile.write(b": still here\n\n")
                    self.wfile.flush()
            except OSError:
                pass
            finally:
                with self.sim.lock:
                    self.sim.listeners.remove(q)
        else:
            self.send_error(404)

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path == "/audio":
            self.sim.feed(body)
            self.reply(b"{}")
        elif self.path.startswith("/clip/"):                  # play a test recording into the microphone
            data = clip(self.path.split("/")[2])
            self.sim.feed(data)
            self.reply(data, "application/octet-stream")
        elif self.path == "/reset":
            self.sim.restart()
            self.reply(b"{}")
        else:
            self.send_error(404)


def main():
    exe = build()
    boot, n_mic, n_sw = boot_file()
    Handler.sim = Sim(exe, boot)
    Handler.info = {"clocks_per_sample": CLOCKS_PER_SAMPLE, "mic_words": n_mic, "switch_words": n_sw}
    port = int(os.environ.get("PORT", 8765))
    print(f"live demo: open http://localhost:{port} in Chrome   (stop with Ctrl+C)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
