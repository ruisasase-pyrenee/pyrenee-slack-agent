import json, numpy as np, scipy.io.wavfile as W, pyopenjtalk, os

SR = 48000
GAP = 0.42          # pause after each line
SCENE_GAP = 0.85    # extra pause between scenes
SPEED = 0.92        # slightly slower than default for clarity

data = json.load(open("script.json", encoding="utf-8"))
chunks, timing = [], []
clock = 0.0

def say(text):
    labels = pyopenjtalk.extract_fullcontext(text)
    x, sr = pyopenjtalk.synthesize(labels, speed=SPEED)
    return np.asarray(x, dtype=np.float64), sr

for sc in data["scenes"]:
    sc_start = clock
    lines = []
    for ln in sc["lines"]:
        x, sr = say(ln["s"])
        assert sr == SR, sr
        dur = len(x) / SR
        lines.append({"t": ln["t"], "at": round(clock - sc_start, 3), "dur": round(dur, 3)})
        chunks.append(x)
        chunks.append(np.zeros(int(GAP * SR)))
        clock += dur + GAP
    chunks.append(np.zeros(int(SCENE_GAP * SR)))
    clock += SCENE_GAP
    timing.append({"key": sc["key"], "label": sc["label"],
                   "start": round(sc_start, 3), "dur": round(clock - sc_start, 3),
                   "lines": lines})

audio = np.concatenate(chunks)
peak = float(np.abs(audio).max()) or 1.0
audio = (audio / peak * 0.92 * 32767).astype(np.int16)
W.write("narration.wav", SR, audio)

json.dump(timing, open("timing.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("total %.1f s (%d:%02d)" % (clock, int(clock // 60), int(clock % 60)))
for s in timing:
    print("  %-9s %6.1fs  %d lines" % (s["key"], s["dur"], len(s["lines"])))
