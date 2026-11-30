"""One device lease, one current voice turn. All state transitions run on the Dora loop."""
import asyncio
from collections import deque
from time import monotonic

from engines import Bailian, SelfHosted
from language import LANGUAGES, reply_language, requested_language, speaking_rate


class Dialogue:
    def __init__(self, control, playback, engines=None):
        self.control = control
        self.playback = playback
        self.engines = engines or {"selfhost": SelfHosted, "bailian": Bailian}
        self.session = None
        self.engine = None
        self.turn = 0
        self.serial = 0
        self.events = deque(maxlen=256)
        self.jobs = set()
        self.frames = None
        self.tts = None
        self.lease = 0
        self.ready = False
        self.closed_session = None
        self.last_error = None
        self.tts_job = None
        self.finals = {}
        self.device_requested = False
        self.closing = None

    def emit(self, kind, **fields):
        self.serial += 1
        self.events.append({"seq": self.serial, "type": kind, "turn": self.turn, **fields})

    def owned(self, args):
        if not self.session or args.get("session") != self.session:
            raise ValueError("语音会话已结束或由其他会话占用")

    async def start(self, args):
        session = args["session"]
        if not isinstance(session, str) or not 16 <= len(session) <= 128:
            raise ValueError("无效的语音会话标识")
        if self.session:
            self.owned(args)
            if not self.ready:
                raise ValueError("语音设备正在切换状态")
            return {"active": True}
        backend = args["backend"]
        if backend not in self.engines:
            raise ValueError("请选择 selfhost 或 bailian")
        self.supported = LANGUAGES[backend]
        self.preference = args.get("language", "auto")
        if self.preference != "auto" and self.preference not in self.supported:
            raise ValueError("请选择当前语音后端提供的语言")
        self.engine = self.engines[backend]()
        self.session = session
        self.last_error = None
        self.events.clear()
        self.serial = self.turn = self.sentence = 0
        self.finals.clear()
        self.next_final = 1
        self.opened = asyncio.Event()
        self.released = asyncio.Event()
        self.language = "zh" if self.preference == "auto" else self.preference
        self.rate = 1.0
        self.lease = monotonic()
        try:
            await asyncio.wait_for(self.engine.check(self.preference), 15)
            self.supported = getattr(self.engine, "languages", self.supported)
            if self.preference != "auto" and self.preference not in self.supported:
                raise ValueError("当前语音服务未提供选定语种")
            if self.session != session or self.closing:
                raise ValueError("语音会话已结束")
            self.device_requested = True
            self.control("start", session=session)
            await asyncio.wait_for(self.opened.wait(), 48)
            if self.session != session or not self.ready or self.closing:
                raise ValueError(self.last_error or "Mac 音频设备未就绪")
        except BaseException:
            if self.session == session:
                await self.close()
            raise
        return {"active": True}

    def read_events(self, args):
        self.owned(args)
        self.lease = monotonic()
        after = args["after"]
        if type(after) is not int or not 0 <= after <= self.serial:
            raise ValueError("事件游标无效")
        if self.events and after < self.events[0]["seq"] - 1:
            raise ValueError("事件游标已过期，请重新开始陪伴")
        return {"events": [e for e in self.events if e["seq"] > after]}

    def task(self, coro):
        job = asyncio.create_task(coro)
        self.jobs.add(job)
        job.add_done_callback(self.jobs.discard)
        return job

    def invalidate(self):
        if self.tts_job:
            self.tts_job.cancel()
        self.tts_job = None
        self.frames = self.tts = None
        self.sentence = 0

    def capture(self, session, turn, phase, data):
        if session != self.session or not self.ready:
            return
        if phase == "start" and turn > self.turn:
            self.invalidate()
            self.turn = turn
            self.emit("speech_started")
            self.frames = asyncio.Queue(maxsize=1500)
            self.task(self.transcribe(self.frames, turn, self.preference))
        if turn != self.turn or self.frames is None:
            return
        self.frames.put_nowait(data)
        if phase == "end":
            self.frames.put_nowait(None)
            self.frames = None

    async def transcribe(self, queue, turn, language):
        async def frames():
            while (chunk := await queue.get()) is not None:
                yield chunk
        try:
            result = await asyncio.wait_for(self.engine.recognize(frames(), language), 85)
            self.finals[turn] = result
        except Exception as error:
            self.finals[turn] = {}
            self.emit("utterance_error", turn=turn, message="收音中，请再讲一次（" + type(error).__name__ + "）")
        # Network completions can overtake. Preserve the user's order in the DSH inbox.
        while self.next_final in self.finals:
            item = self.finals.pop(self.next_final)
            number = self.next_final
            self.next_final += 1
            text = item.get("text", "").strip()
            if text:
                request = requested_language(text)
                if request and request not in self.supported:
                    route = "支持英语的局域网服务" if request == "en" else "百炼北京语音服务"
                    self.emit("utterance_error", turn=number, message="切换该语言需要" + route)
                    continue
                if request:
                    self.preference = request
                self.language = reply_language(text, item.get("language"), self.language, self.preference, self.supported)
                self.rate = speaking_rate(text, self.rate)
                self.emit("transcript", turn=number, text=text, language=self.language,
                          emotion=item.get("emotion") or "")

    def speak(self, args):
        self.owned(args)
        turn, sentence, text = args["turn"], args["sentence"], args["text"]
        if turn != self.turn or turn < 1 or not self.ready:
            return {"queued": False}
        if not isinstance(text, str) or not 0 < len(text) <= 2000 or args["language"] not in self.supported:
            raise ValueError("句子或语种无效")
        if type(sentence) is not int or sentence < 1:
            raise ValueError("句序号无效")
        if sentence <= self.sentence:
            return {"queued": False}
        if sentence != self.sentence + 1:
            raise ValueError("句子序号不连续")
        if self.tts is None:
            self.tts = asyncio.Queue(maxsize=64)
            self.tts_job = self.task(self.synthesize(self.tts, turn))
        self.tts.put_nowait((sentence, text, args["language"]))
        self.sentence = sentence
        return {"queued": True}

    async def synthesize(self, queue, turn):
        while True:
            sentence, text, language = await queue.get()
            try:
                # Keep one playable frame so the last packet carries the actual audible boundary.
                pending = bytearray()
                async with asyncio.timeout(60):
                    async for chunk in self.engine.synthesize(text, language):
                        pending.extend(chunk)
                        while len(pending) > 3840:
                            self.playback(bytes(pending[:3840]), self.session, turn, sentence, False, self.rate)
                            del pending[:3840]
                            await asyncio.sleep(0)
                    if not pending or len(pending) % 2:
                        raise ValueError("invalid TTS PCM")
                    self.playback(bytes(pending), self.session, turn, sentence, True, self.rate)
            except Exception as error:
                self.emit("utterance_error", turn=turn, message="本句播报失败（" + type(error).__name__ + "）")

    def device_event(self, event):
        if event.get("session") != self.session:
            return
        kind = event["type"]
        if kind == "ready" and not self.closing:
            self.ready = True
            self.opened.set()
            self.emit("ready")
        elif kind in {"playing", "played"} and event["turn"] == self.turn:
            self.emit(kind, sentence=event["sentence"])
        elif kind in {"error", "closed"}:
            self.ready = False
            if kind == "error":
                self.last_error = event["message"]
                self.opened.set()
                self.emit("error", message=self.last_error)
            else:
                self.released.set()
                self.opened.set()
                self.emit("closed")

    async def stop(self, args):
        if args.get("session") != self.closed_session or self.session:
            self.owned(args)
            await self.close()
        return {"closed": True}

    async def close(self, wait_for_device=True):
        if self.closing:
            return await asyncio.shield(self.closing)
        if self.session is None:
            return
        self.closing = asyncio.create_task(self._release(wait_for_device))
        try:
            await asyncio.shield(self.closing)
        finally:
            self.closing = None

    async def _release(self, wait_for_device):
        session = self.session
        self.ready = False
        self.opened.set()
        self.invalidate()
        for job in tuple(self.jobs):
            job.cancel()
        if self.device_requested:
            self.control("stop", session=session)
        await asyncio.gather(*tuple(self.jobs), return_exceptions=True)
        try:
            await self.engine.close()
            if self.device_requested and wait_for_device:
                await asyncio.wait_for(self.released.wait(), 4)
        finally:
            self.device_requested = False
            self.closed_session = session
            self.session = self.engine = None
            self.events.clear()
            self.finals.clear()
