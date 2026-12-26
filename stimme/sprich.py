"""Liest Sätze (JSON auf stdin) und spricht sie mit Piper. Eigener Prozess je Auftrag: Das Sprachmodell belegt rund 300 MB,
die nach dem Sprechen sofort wieder frei sind. Ausgabe (JSON auf stdout):
  zeiten: [[Beginn, Ende], ...] je Satz in Sekunden
  mund:   25 Werte je Sekunde, je zwei Ziffern 0–9: wie weit offen, wie breit (0 = rund wie „o“, 9 = breit wie „i“ oder „s“)
  mp3:    der Ton, base64"""
import base64
import json
import os
import sys

import lameenc
import numpy as np
from piper_tts import PiperVoice

FPS = 25


def mund(ton, rate):
    """Mundbewegung aus dem Ton: Lautstärke -> offen, Anteil hoher Töne -> breit."""
    n = rate // FPS
    offen, breit = [], []
    fenster = np.hanning(n)
    f = np.fft.rfftfreq(n, 1 / rate)
    for i in range(0, len(ton) - n + 1, n):
        x = ton[i:i + n].astype(np.float32) / 32768
        s = np.abs(np.fft.rfft(x * fenster)) ** 2
        offen.append(float(np.sqrt(np.mean(x ** 2))))
        breit.append(float(s[f > 1500].sum() / (s[f > 100].sum() + 1e-9)))
    if not offen:
        return ""
    laut = np.percentile(offen, 95) or 1e-6
    a = np.clip(np.sqrt(np.array(offen) / laut) * 9, 0, 9).round().astype(int)
    still = np.array(offen) < 0.004
    a[still] = 0
    b = np.array(breit)
    lo, hi = np.percentile(b[~still], (10, 90)) if (~still).any() else (0, 1)
    b = np.where(still, 4, np.clip((b - lo) / (hi - lo + 1e-9) * 9, 0, 9)).round().astype(int)
    return "".join(f"{x}{y}" for x, y in zip(a, b))


def main():
    saetze = json.load(sys.stdin)["saetze"]
    voice = PiperVoice.load(os.environ["STIMME_MODELL"])
    rate = voice.config.sample_rate
    teile, zeiten, t = [], [], 0
    for s in saetze:
        stuecke = [np.frombuffer(c.audio_int16_bytes, dtype=np.int16) for c in voice.synthesize(s["text"])]
        ton = np.concatenate(stuecke) if stuecke else np.zeros(0, np.int16)
        pause = np.zeros(int(rate * float(s.get("pause", 0.3))), np.int16)
        zeiten.append([round(t / rate, 2), round((t + len(ton)) / rate, 2)])
        teile += [ton, pause]
        t += len(ton) + len(pause)
        print(f"SATZ {len(zeiten)}", file=sys.stderr, flush=True)       # Fortschritt für main.py
    ton = np.concatenate(teile)
    enc = lameenc.Encoder()
    enc.set_bit_rate(64)
    enc.set_in_sample_rate(rate)
    enc.set_channels(1)
    enc.set_quality(3)
    enc.silence()
    mp3 = bytes(enc.encode(ton.tobytes()) + enc.flush())
    json.dump({"dauer": round(len(ton) / rate, 2), "zeiten": zeiten, "mund": mund(ton, rate), "fps": FPS,
               "mp3": base64.b64encode(mp3).decode()}, sys.stdout)


if __name__ == "__main__":
    main()
