"""Frame the near-end voice signal. A confirmed onset takes the floor immediately."""
from collections import deque


class Segmenter:
    def __init__(self, classify, frame_bytes=1024, onset=3, quiet=38, max_frames=1400):
        self.classify = classify
        self.frame_bytes = frame_bytes
        self.onset = onset
        self.quiet = quiet
        self.max_frames = max_frames
        self.buffer = bytearray()
        self.pre = deque(maxlen=10)
        self.active = False
        self.voiced = self.silent = self.length = 0

    def feed(self, pcm):
        self.buffer.extend(pcm)
        while len(self.buffer) >= self.frame_bytes:
            frame = bytes(self.buffer[:self.frame_bytes])
            del self.buffer[:self.frame_bytes]
            speech = self.classify(frame)
            if not self.active:
                self.pre.append(frame)
                self.voiced = self.voiced + 1 if speech else 0
                if self.voiced < self.onset:
                    continue
                self.active = True
                self.silent = self.length = 0
                yield "start", b"".join(self.pre)
                self.pre.clear()
                continue
            self.length += 1
            self.silent = 0 if speech else self.silent + 1
            end = self.silent >= self.quiet or self.length >= self.max_frames
            yield ("end" if end else "data"), frame
            if end:
                self.active = False
                self.voiced = 0


def silero(model_path):
    import numpy as np
    import sherpa_onnx
    config = sherpa_onnx.VadModelConfig()
    config.silero_vad.model = str(model_path)
    config.silero_vad.min_speech_duration = 0.064
    config.silero_vad.min_silence_duration = 0.08
    config.sample_rate = 16000
    detector = sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=60)

    def classify(frame):
        detector.accept_waveform(np.frombuffer(frame, "<i2").astype(np.float32) / 32768.0)
        result = detector.is_speech_detected()
        while not detector.empty():
            detector.pop()
        return result

    return classify
