#!/usr/bin/env python3
"""Inject fixed 16 kHz speech. Optionally render replies on the real Mac audio device."""
import base64
import json
import os
from pathlib import Path
import sys
import subprocess
import threading
import time
import wave

directory = Path(os.environ["ELDER_VOICE_FIXTURE"])
clock = time.monotonic
lock = threading.Lock()

done = threading.Event()
audio = []
for path in sorted(directory.glob("[0-9]*.wav"), key=lambda p: int(p.stem)):
    assert int(path.stem) == len(audio) + 1
    with wave.open(str(path), "rb") as wav:
        assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) == (1, 2, 16000)
        audio.append(wav.readframes(wav.getnframes()))


playing = [threading.Event() for _ in audio]


def trace(kind, **fields):
    with (directory / "device.jsonl").open("a") as log:
        print(json.dumps(dict(time=clock(), kind=kind, **fields)), file=log)


def emit(**fields):
    with lock:
        print(json.dumps(fields), flush=True)


speaker = None
if path := os.getenv("ELDER_TEST_AUDIO_HELPER"):
    speaker = subprocess.Popen([path], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    for line in speaker.stdout:
        if json.loads(line)["type"] == "ready":
            break
    else:
        raise RuntimeError("Mac audio helper failed to start")

    def observe():
        for line in speaker.stdout:
            item = json.loads(line)
            if item["type"] == "played":
                trace("native_played", turn=item["turn"], sentence=item["sentence"])
                emit(**item)
    threading.Thread(target=observe, daemon=True).start()


def capture():
    emit(type="ready")
    for turn, samples in enumerate(audio, 1):
        if turn > 1 and not playing[turn-2].wait(110):
            return
        if done.wait(12 if turn == 4 and os.getenv("ELDER_TEST_QUIET") else .4):
            return
        trace("clip_start", turn=turn)
        for start in range(0, len(samples) + 64000, 1024):
            if done.is_set():
                return
            if start >= len(samples) and start - 1024 < len(samples):
                trace("clip_end", turn=turn)
            block = samples[start:start+1024].ljust(1024, b"\0")
            emit(type="mic", pcm=base64.b64encode(block).decode())
            if done.wait(0.032):
                return


threading.Thread(target=capture, daemon=True).start()
heard, completions = set(), []
scheduled = 0
for line in sys.stdin:
    item = json.loads(line)
    if speaker:
        speaker.stdin.write(line.encode())
        speaker.stdin.flush()
    if item["type"] == "flush":
        trace("flush")
        for timer in completions:
            timer.cancel()
        completions.clear()
        scheduled = 0
    elif item["type"] == "play":
        pair = (item["turn"], item["sentence"])
        trace("packet", turn=pair[0], sentence=pair[1])
        if pair not in heard:
            heard.add(pair)
            trace("first_play", turn=pair[0], sentence=pair[1])
        if 1 <= pair[0] <= len(playing):
            playing[pair[0]-1].set()
        scheduled = max(scheduled, clock()) + len(base64.b64decode(item["pcm"])) / 48000
        if item["last"] and speaker is None:
            fields = dict(type="played", turn=pair[0], sentence=pair[1])
            timer = threading.Timer(max(0, scheduled - clock()), emit, kwargs=fields)
            timer.daemon = True
            timer.start()
            completions.append(timer)
done.set()
for timer in completions:
    timer.cancel()
if speaker:
    speaker.stdin.close()
    speaker.wait(timeout=5)
trace("closed")
