"""Play only the supplied fixture through AVAudioEngine. Count local post-AEC VAD onsets."""
import argparse
import audioop
import base64
import json
from pathlib import Path
import queue
import subprocess
import sys
import threading
from time import monotonic
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/elder-voice-dialogue/nodes"))
from segment import Segmenter, silero


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("support", type=Path)
    parser.add_argument("wav", type=Path)
    args = parser.parse_args()
    with wave.open(str(args.wav), "rb") as wav:
        assert wav.getsampwidth() == 2 and wav.getnchannels() == 1
        pcm, _ = audioop.ratecv(wav.readframes(wav.getnframes()), 2, 1, wav.getframerate(), 24000, None)
    vad = Segmenter(silero(args.support / "silero_vad.onnx"))
    proc = subprocess.Popen([str(args.support / "audio-device")], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    inbox = queue.Queue()
    def read():
        for line in proc.stdout:
            inbox.put(json.loads(line))
        inbox.put(None)
    threading.Thread(target=read, daemon=True).start()
    spoken = onsets = captured = 0
    heard = False
    deadline = monotonic() + 55
    try:
        while monotonic() < deadline:
            try:
                msg = inbox.get(timeout=min(1, max(0.01, deadline - monotonic())))
            except queue.Empty:
                continue
            if msg is None:
                raise RuntimeError("audio process ended")
            if msg["type"] == "ready":
                # A short settling period precedes the public playback clip.
                deadline = monotonic() + len(pcm) / 48000 + 8
            elif msg["type"] == "mic":
                samples = base64.b64decode(msg["pcm"])
                captured += len(samples) // 2
                onsets += sum(phase == "start" for phase, _ in vad.feed(samples))
                if captured >= 16000 and not spoken:
                    for i in range(0, len(pcm), 3840):
                        packet = dict(type="play", turn=1, sentence=1, rate=1,
                                      last=i+3840 >= len(pcm), pcm=base64.b64encode(pcm[i:i+3840]).decode())
                        proc.stdin.write(json.dumps(packet).encode() + b"\n")
                    proc.stdin.flush()
                    spoken = len(pcm) // 2
            elif msg["type"] == "played":
                heard = True
                deadline = monotonic() + 1.5
        if not heard:
            raise RuntimeError("missing native playback completion")
        print(json.dumps(dict(capture_seconds=round(captured/16000, 2),
              playback_seconds=round(spoken/24000, 2), played=heard, vad_onsets=onsets)))
    finally:
        proc.stdin.close()
        proc.wait(timeout=5)
        proc.stdout.close()


if __name__ == "__main__":
    main()
