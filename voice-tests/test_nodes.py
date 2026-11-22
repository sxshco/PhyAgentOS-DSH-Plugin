"""Offline contract tests for the two Forge nodes. Run with the Mac dependency venv."""
import asyncio
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/elder-voice-dialogue/nodes"))
from audio_device import AudioDevice
from carrier import read_pcm, send_pcm
from dialogue import Dialogue
from language import reply_language, speaking_rate
from segment import Segmenter


class SignalTests(unittest.TestCase):
    def test_pause_head_tail_and_silence(self):
        seg = Segmenter(lambda frame: frame == b"v", frame_bytes=1, onset=3, quiet=8)
        self.assertEqual(list(seg.feed(b"_" * 20)), [])
        frames = list(seg.feed(b"vvv_" + b"_" * 5 + b"vv" + b"_" * 10))
        self.assertEqual([p for p, _ in frames].count("start"), 1)
        self.assertEqual(frames[0][1], b"_" * 7 + b"vvv")
        self.assertEqual(frames[-1][0], "end")

    def test_full_turn_short_reply_and_switch(self):
        for old in ("zh", "yue"):
            self.assertEqual(reply_language("好呀。", "zh", old), old)
        self.assertEqual(reply_language("換普通話", "yue", "yue"), "zh")
        self.assertEqual(reply_language("講返廣東話", "zh", "zh"), "yue")
        self.assertEqual(reply_language("我挂住我阿妈。", "yue", "zh"), "yue")
        self.assertEqual(speaking_rate("講慢啲", 1.0), 0.82)

    def test_audiochunk_roundtrip_and_stale_playback(self):
        out = []
        node = SimpleNamespace(send_output=lambda *parts: out.append(parts))
        send_pcm(node, "playback", bytes(960), 24000, turn=3, rate=0.82)
        _, arrow, meta = out[0]
        self.assertEqual(meta["rate"], 0.82)
        self.assertEqual(read_pcm({"value": arrow}), (bytes(960), 24000))
        device = AudioDevice(node, Path("."))
        device.session, device.turn, device.process = "a", 4, object()
        device.handle({"id": "playback", "metadata": {"session": "a", **meta}})
        device.handle({"id": "playback", "metadata": {"session": "other", "turn": 4}})


class Engine:
    def __init__(self):
        self.release = asyncio.Event()

    async def check(self):
        pass

    async def recognize(self, frames):
        pcm = b"".join([p async for p in frames])
        if pcm == b"one":
            await self.release.wait()
        return {"text": pcm.decode(), "language": "zh"}

    async def synthesize(self, text, language):
        yield bytes(4800)

    async def close(self):
        pass


class DialogueTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.session = {"session": "regression-test-lease"}
        self.commands, self.playback = [], []
        self.engine = Engine()
        def control(kind, **fields):
            self.commands.append(kind)
            ack = "ready" if kind == "start" else "closed"
            asyncio.get_running_loop().call_soon(self.d.device_event, {"type": ack, **fields})
        self.d = Dialogue(control, lambda *a: self.playback.append(a), {"selfhost": lambda: self.engine})
        await self.d.start({**self.session, "backend": "selfhost"})

    async def asyncTearDown(self):
        await self.d.stop(self.session)

    async def test_reordered_finals_cursor_and_foreign_lease(self):
        key = self.session["session"]
        for turn, pcm in [(1, b"one"), (2, b"two")]:
            self.d.capture(key, turn, "start", pcm)
            self.d.capture(key, turn, "end", b"")
        await asyncio.sleep(0.03)
        cursor = self.d.serial
        self.assertFalse(any(e["type"] == "transcript" for e in self.d.events))
        self.engine.release.set()
        await asyncio.sleep(0.03)
        def read(after): return self.d.read_events({**self.session, "after": after})["events"]
        self.assertEqual([e["text"] for e in read(cursor)], ["one", "two"])
        self.assertEqual(read(cursor), read(cursor))
        self.assertEqual(read(self.d.serial), [])
        with self.assertRaises(ValueError):
            self.d.read_events({"session": "other", "after": 0})

    async def test_playback_ids_interrupt_and_release(self):
        key = self.session["session"]
        self.d.capture(key, 1, "start", b"a")
        self.d.capture(key, 1, "end", b"")
        args = {**self.session, "turn": 1, "sentence": 1, "text": "好呀。", "language": "yue"}
        self.assertTrue(self.d.speak(args)["queued"])
        self.assertFalse(self.d.speak(args)["queued"])
        await asyncio.sleep(0.02)
        self.assertEqual([row[4] for row in self.playback], [False, True])
        self.d.capture(key, 2, "start", b"b")
        self.assertFalse(self.d.speak({**args, "sentence": 2})["queued"])
        await asyncio.gather(self.d.stop(self.session), self.d.stop(self.session))
        self.assertEqual(self.commands, ["start", "stop"])
        await self.d.start({**self.session, "backend": "selfhost"})
        self.assertEqual(self.d.turn, 0)
        self.assertEqual([e["type"] for e in self.d.events], ["ready"])


if __name__ == "__main__":
    unittest.main()
