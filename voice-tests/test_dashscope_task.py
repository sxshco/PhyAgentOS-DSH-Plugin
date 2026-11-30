import asyncio
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/elder-voice-dialogue/nodes"))
import dashscope_task as speech


class Socket:
    def __init__(self, fail=False):
        self.queue = asyncio.Queue()
        self.sent = []
        self.fail = fail
        self.closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        self.closed = True

    async def send(self, data):
        if isinstance(data, bytes):
            self.sent.append(data)
            return
        req = json.loads(data)
        self.sent.append(req)
        header = req["header"]
        def emit(kind, payload=None):
            self.queue.put_nowait(json.dumps({"header":{"event":kind, "task_id":header["task_id"],
                                                        "error_code":"InvalidParameter"},
                                              "payload":payload or {}}))
        if header["action"] == "run-task":
            self.task = req["payload"]["task"]
            emit("task-failed" if self.fail else "task-started")
        if header["action"] == "finish-task":
            if self.task == "asr":
                for t, text, final in [(0,"还在说",False),(220,"白花。",True),(0,"阿母。",True),(0,"阿母。",True)]:
                    emit("result-generated", {"output":{"sentence":{"begin_time":t,"text":text,"sentence_end":final}}})
            else:
                self.queue.put_nowait(b"pcm")
            emit("task-finished")

    async def recv(self):
        return await self.queue.get()


class DialectProtocol(unittest.IsolatedAsyncioTestCase):
    async def test_only_final_segments_once_in_order(self):
        ws = Socket()
        async def frames():
            yield b"abc"
        out = await speech.recognize(ws, frames(), "minnan")
        self.assertEqual(out, {"text":"阿母。白花。", "language":"minnan"})
        self.assertEqual(ws.sent[0]["payload"]["model"], "paraformer-realtime-v2")
        self.assertEqual(ws.sent[1], b"abc")
        self.assertTrue(ws.closed)

    async def test_voices_and_regional_instruction(self):
        for lang, voice in speech.DIALECT_VOICES.items():
            ws = Socket()
            self.assertEqual([v async for v in speech.synthesize(ws, "好。", lang)], [b"pcm"])
            run, text, finish = ws.sent
            self.assertEqual(run["payload"]["model"], "cosyvoice-v3-flash")
            params = run["payload"]["parameters"]
            self.assertEqual(params["voice"], voice)
            self.assertEqual(params.get("instruction"), "请用山东话表达。" if lang == "shandong" else None)
            self.assertEqual(text["payload"]["input"], {"text":"好。"})
            self.assertEqual(finish["header"]["task_id"], run["header"]["task_id"])

    async def test_failed_admission_propagates_and_closes_socket(self):
        ws = Socket(fail=True)
        with self.assertRaisesRegex(RuntimeError, "InvalidParameter"):
            async with speech.asr_task(ws):
                self.fail("unexpected task admission")
        self.assertTrue(ws.closed)
