"""Both transports consume 16 kHz PCM and yield headerless 24 kHz mono s16le."""
import asyncio
import base64
import csv
import json
import os
import re
from uuid import uuid4

import dashscope_task
import httpx
from websockets.asyncio.client import connect
from language import LANGUAGES


class SelfHosted:
    def __init__(self):
        address = os.environ.get("ELDER_VOICE_URL", "").rstrip("/")
        if not address:
            raise ValueError("请配置自托管服务地址 ELDER_VOICE_URL")
        token = os.environ.get("ELDER_VOICE_TOKEN")
        headers = {"Authorization": "Bearer " + token} if token else {}
        self.client = httpx.AsyncClient(base_url=address, headers=headers, timeout=60, trust_env=False)

    async def check(self, language="auto"):
        response = await self.client.get("/health")
        response.raise_for_status()
        offered = response.json().get("languages", ["zh", "yue"])
        self.languages = tuple(code for code in LANGUAGES["selfhost"] if code in offered)
        if language == "en" and "en" not in self.languages:
            raise ValueError("请升级局域网语音服务以使用英语音色")

    async def recognize(self, frames, language="auto"):
        audio = bytearray()
        async for chunk in frames:
            audio.extend(chunk)
        response = await self.client.post("/asr", content=bytes(audio),
                                          headers={"Content-Type": "application/octet-stream"})
        response.raise_for_status()
        return response.json()

    async def synthesize(self, text, language):
        async with self.client.stream("POST", "/tts", json={"text": text, "language": language}) as response:
            response.raise_for_status()
            async for data in response.aiter_bytes():
                yield data

    async def close(self):
        await self.client.aclose()


async def send(ws, kind, **fields):
    await ws.send(json.dumps({"type": kind, "event_id": uuid4().hex, **fields}))


async def receive(ws):
    event = json.loads(await asyncio.wait_for(ws.recv(), 25))
    if event["type"] == "error":
        raise RuntimeError("百炼语音请求失败：" + str(event.get("error", {}).get("code", "unknown")))
    return event


class Bailian:
    def __init__(self):
        profile = {}
        if filename := os.environ.get("DASHSCOPE_CREDENTIAL_FILE"):
            with open(filename, encoding="utf-8-sig", newline="") as file:
                profile = dict(csv.reader(file))
        key = os.environ.get("DASHSCOPE_API_KEY") or profile.get("apiKey")
        if not key:
            raise ValueError("请在启动 DSH 的环境中配置 DASHSCOPE_API_KEY")
        self.headers = {"Authorization": "Bearer " + key}
        workspace = os.environ.get("DASHSCOPE_WORKSPACE_ID") or profile.get("workspaceId")
        if workspace:
            self.headers["X-DashScope-WorkSpace"] = workspace
        region = os.environ.get("ELDER_VOICE_REGION", "beijing")
        host = {"beijing": "dashscope.aliyuncs.com", "singapore": "dashscope-intl.aliyuncs.com"}[region]
        dedicated = os.environ.get("DASHSCOPE_API_HOST") or profile.get("apiHost")
        if dedicated:
            if not re.fullmatch(r"[a-zA-Z0-9-]+\.(cn-beijing|ap-southeast-1|cn-hongkong|us-east-1)\.maas\.aliyuncs\.com", dedicated):
                raise ValueError("请使用百炼控制台提供的工作空间专属主机名")
            host = dedicated
        self.url = "wss://" + host + "/api-ws/v1/"
        self.beijing = dedicated.endswith(".cn-beijing.maas.aliyuncs.com") if dedicated else region == "beijing"
        self.languages = LANGUAGES["bailian"] if self.beijing else ("zh", "yue")

    def socket(self, model):
        return connect(self.url + "realtime?model=" + model, additional_headers=self.headers, open_timeout=12, close_timeout=2)

    def inference(self):
        if not self.beijing:
            raise ValueError("闽南语和山东话使用百炼北京业务空间")
        return connect(self.url + "inference", additional_headers=self.headers, open_timeout=12, close_timeout=2)

    async def configure(self, ws, settings):
        await send(ws, "session.update", session=settings)
        while (await receive(ws))["type"] != "session.updated":
            pass

    async def check(self, language="auto"):
        if language in dashscope_task.DIALECT_VOICES:
            async with dashscope_task.asr_task(self.inference()):
                return
        # Admission checks the credential before the Mac opens its microphone.
        async with self.socket("qwen3-asr-flash-realtime") as ws:
            await self.configure(ws, self.asr_settings())

    @staticmethod
    def asr_settings():
        return {"modalities": ["text"], "input_audio_format": "pcm", "sample_rate": 16000,
                "input_audio_transcription": {}, "turn_detection": None}

    async def recognize(self, frames, language="auto"):
        if language in dashscope_task.DIALECT_VOICES:
            return await dashscope_task.recognize(self.inference(), frames, language)
        async with self.socket("qwen3-asr-flash-realtime") as ws:
            await self.configure(ws, self.asr_settings())
            async for data in frames:
                await send(ws, "input_audio_buffer.append", audio=base64.b64encode(data).decode())
            await send(ws, "input_audio_buffer.commit")
            while True:
                event = await receive(ws)
                if event["type"] == "conversation.item.input_audio_transcription.completed":
                    return {"text": event["transcript"], "language": event.get("language"),
                            "emotion": event.get("emotion")}
                if event["type"].endswith(".failed"):
                    raise RuntimeError("百炼转写失败")

    async def synthesize(self, text, language):
        if language in dashscope_task.DIALECT_VOICES:
            async for chunk in dashscope_task.synthesize(self.inference(), text, language):
                yield chunk
            return
        async with self.socket("qwen3-tts-flash-realtime") as ws:
            await self.configure(ws, {"mode": "commit", "voice": "Kiki" if language == "yue" else "Cherry",
                                      "response_format": "pcm", "sample_rate": 24000})
            await send(ws, "input_text_buffer.append", text=text)
            await send(ws, "input_text_buffer.commit")
            while True:
                event = await receive(ws)
                if event["type"] == "response.audio.delta":
                    yield base64.b64decode(event["delta"], validate=True)
                if event["type"] == "response.done":
                    if event.get("response", {}).get("status", "completed") != "completed":
                        raise RuntimeError("百炼播报中止")
                    return

    async def close(self):
        pass
