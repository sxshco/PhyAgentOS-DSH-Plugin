"""DashScope duplex audio tasks used by the two regional speech routes."""
import asyncio
from contextlib import asynccontextmanager
import json
from uuid import uuid4


DIALECT_VOICES = {"minnan": "longanmin_v3", "shandong": "longanhuan_v3"}


class AudioTask:
    def __init__(self, socket):
        self.socket = socket
        self.id = uuid4().hex

    async def send(self, action, **payload):
        header = {"action": action, "task_id": self.id, "streaming": "duplex"}
        await self.socket.send(json.dumps({"header": header, "payload": {"input": {}, **payload}}))

    async def receive(self):
        message = await asyncio.wait_for(self.socket.recv(), 25)
        if isinstance(message, bytes):
            return "audio", message
        event = json.loads(message)
        header = event["header"]
        if header.get("task_id") != self.id:
            raise ValueError("百炼任务标识不匹配")
        if header["event"] == "task-failed":
            raise RuntimeError("百炼语音请求失败：" + str(header.get("error_code", "unknown")))
        return header["event"], event.get("payload", {})


@asynccontextmanager
async def open_task(connection, task, function, model, parameters):
    async with connection as ws:
        job = AudioTask(ws)
        await job.send("run-task", task_group="audio", task=task, function=function,
                       model=model, parameters=parameters)
        kind, _ = await job.receive()
        if kind != "task-started":
            raise ValueError("百炼语音任务启动失败")
        yield job


def asr_task(connection):
    return open_task(connection, "asr", "recognition", "paraformer-realtime-v2",
                     {"format": "pcm", "sample_rate": 16000, "language_hints": ["zh"]})


async def recognize(connection, frames, language):
    async with asr_task(connection) as job:
        async def upload():
            async for frame in frames:
                if frame:
                    await job.socket.send(frame)
            await job.send("finish-task")

        async def collect():
            sentences = {}
            while True:
                kind, data = await job.receive()
                if kind == "task-finished":
                    return "".join(sentences[k] for k in sorted(sentences))
                if kind == "result-generated":
                    sentence = data["output"]["sentence"]
                    if sentence.get("sentence_end") and not sentence.get("heartbeat"):
                        sentences[sentence["begin_time"]] = sentence["text"]

        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(upload())
            result = tasks.create_task(collect())
        return {"text": result.result(), "language": language}


async def synthesize(connection, text, language):
    params = {"text_type": "PlainText", "format": "pcm", "sample_rate": 24000,
              "voice": DIALECT_VOICES[language]}
    if language == "shandong":
        params["instruction"] = "请用山东话表达。"
    async with open_task(connection, "tts", "SpeechSynthesizer", "cosyvoice-v3-flash", params) as job:
        await job.send("continue-task", input={"text": text})
        await job.send("finish-task")
        while True:
            kind, data = await job.receive()
            if kind == "task-finished":
                return
            if kind == "audio":
                yield data
