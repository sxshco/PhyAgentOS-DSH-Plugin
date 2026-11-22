"""Mac device owner. Native AEC precedes VAD; barge-in never waits for the network."""
import base64
import json
import os
import queue
import subprocess
import threading
from pathlib import Path

from dora import Node
from carrier import read_control, read_pcm, send_control, send_pcm
from segment import Segmenter, silero


class AudioDevice:
    def __init__(self, node, support):
        self.node = node
        self.support = support
        self.session = None
        self.process = None
        self.turn = 0
        self.last_play = None
        self.inbox = queue.Queue(maxsize=160)

    def event(self, kind, **fields):
        send_control(self.node, "device_event", type=kind, session=self.session, **fields)

    def write(self, kind, **fields):
        self.process.stdin.write((json.dumps({"type": kind, **fields}) + "\n").encode())
        self.process.stdin.flush()

    def start(self, session):
        if self.session:
            raise ValueError("音频设备已在使用中")
        self.session = session
        self.turn = 0
        self.last_play = None
        self.segment = Segmenter(silero(self.support / "silero_vad.onnx"))
        self.process = subprocess.Popen([str(self.support / "audio-device")],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=None, bufsize=0)
        process = self.process
        # Give each process its own queue. Late callbacks from a released device stay isolated.
        inbox = self.inbox = queue.Queue(maxsize=160)

        def read():
            try:
                for line in process.stdout:
                    while process.poll() is None:
                        try:
                            inbox.put(json.loads(line), timeout=0.1)
                            break
                        except queue.Full:
                            continue
            finally:
                process.stdout.close()
        threading.Thread(target=read, daemon=True).start()

    def close(self):
        process, self.process = self.process, None
        try:
            if process:
                process.stdin.close()
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
        finally:
            if self.session:
                self.event("closed")
                self.session = None

    def drain(self):
        if not self.process:
            return
        if self.process.poll() is not None and self.inbox.empty():
            raise RuntimeError("Mac 音频进程已退出，请检查麦克风授权与默认声卡")
        for _ in range(32):
            try:
                item = self.inbox.get_nowait()
            except queue.Empty:
                break
            if item["type"] == "ready":
                self.event("ready")
            elif item["type"] == "played" and item["turn"] == self.turn:
                self.event("played", turn=self.turn, sentence=item["sentence"])
            elif item["type"] == "mic":
                for phase, pcm in self.segment.feed(base64.b64decode(item["pcm"])):
                    if phase == "start":
                        self.turn += 1
                        self.write("flush")
                        self.last_play = None
                    send_pcm(self.node, "capture", pcm, 16000, session=self.session,
                             turn=self.turn, phase=phase)

    def handle(self, event):
        port = event["id"]
        if port == "control":
            msg = read_control(event)
            if msg["type"] == "start" and self.session is None:
                self.start(msg["session"])
            elif msg["type"] == "stop" and self.session == msg["session"]:
                self.close()
        elif port == "playback" and self.process:
            meta = event["metadata"]
            if self.session != meta["session"] or meta["turn"] != self.turn:
                return
            pcm, rate = read_pcm(event)
            if rate != 24000:
                raise ValueError("播放端需要 24 kHz PCM")
            self.write("play", pcm=base64.b64encode(pcm).decode(), turn=self.turn,
                       sentence=meta["sentence"], last=bool(meta["last"]), rate=meta["rate"])
            key = (self.turn, meta["sentence"])
            if self.last_play != key:
                self.last_play = key
                self.event("playing", turn=self.turn, sentence=meta["sentence"])
        self.drain()


def main():
    node = Node()
    device = AudioDevice(node, Path(os.environ["ELDER_VOICE_SUPPORT"]))
    try:
        for event in node:
            if event["type"] == "STOP":
                break
            if event["type"] == "INPUT":
                try:
                    device.handle(event)
                except (RuntimeError, OSError, ValueError) as exc:
                    device.event("error", message=str(exc))
                    device.close()
    finally:
        device.close()


if __name__ == "__main__":
    main()
