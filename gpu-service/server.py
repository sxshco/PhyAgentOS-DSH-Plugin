"""Single-worker service. Bind to loopback on the GPU host and forward with SSH."""
import asyncio
from contextlib import asynccontextmanager
import hmac
import logging
import os
from pathlib import Path
import queue
import threading

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
import numpy as np
from pydantic import BaseModel, Field
from typing import Literal
import sherpa_onnx
import soxr


SPEAKERS = {"zh": "中文女", "yue": "粤语女", "en": "英文女"}


class Speech(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    language: Literal["zh", "yue", "en"]


@asynccontextmanager
async def lifespan(app):
    from cosyvoice.cli.cosyvoice import AutoModel
    import torch
    # Upstream logs synthesis text at INFO.
    logging.getLogger().setLevel(logging.WARNING)
    if not torch.cuda.is_available():
        raise RuntimeError("GPU 服务需要可用的 CUDA 设备")
    models = Path(os.environ["ELDER_MODEL_DIR"]).resolve()
    app.state.asr = sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=str(models / "model.int8.onnx"), tokens=str(models / "tokens.txt"),
        language="auto", use_itn=True, num_threads=4, provider="cpu")
    app.state.tts = AutoModel(model_dir=str(models / "cosyvoice"), fp16=True)
    voices = set(app.state.tts.list_available_spks())
    if missing := set(SPEAKERS.values()) - voices:
        raise RuntimeError("请安装所需预置音色 " + "、".join(sorted(missing)))
    app.state.asr_lock = asyncio.Lock()
    app.state.tts_lock = threading.Lock()
    yield


app = FastAPI(lifespan=lifespan)


@app.middleware("http")
async def authenticate(request: Request, call_next):
    from fastapi.responses import JSONResponse
    secret = os.getenv("ELDER_VOICE_TOKEN")
    if secret and not hmac.compare_digest(request.headers.get("Authorization", ""), "Bearer " + secret):
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    return await call_next(request)


@app.get("/health")
def health():
    return {"ready": True, "languages": list(SPEAKERS), "asr": "SenseVoiceSmall", "tts": "CosyVoice-300M-SFT"}


@app.post("/asr")
async def transcribe(request: Request):
    audio = bytearray()
    async for part in request.stream():
        if len(audio) + len(part) > 16000 * 2 * 50:
            raise HTTPException(413, "utterance exceeds 50 seconds")
        audio.extend(part)
    if not audio or len(audio) % 2:
        raise HTTPException(422, "expected 16 kHz mono s16le")
    def decode():
        recognizer = app.state.asr
        stream = recognizer.create_stream()
        stream.accept_waveform(16000, np.frombuffer(audio, "<i2").astype(np.float32) / 32768)
        recognizer.decode_stream(stream)
        result = stream.result
        return {"text": result.text, "language": result.lang.strip("<|>").lower(),
                "emotion": result.emotion.strip("<|>").lower()}
    async with app.state.asr_lock:
        return await asyncio.to_thread(decode)


@app.post("/tts")
async def synthesize(speech: Speech):
    cancelled = threading.Event()
    packets = queue.Queue(maxsize=6)

    def deliver(value):
        while not cancelled.is_set():
            try:
                packets.put(value, timeout=0.1)
                return
            except queue.Full:
                continue

    def produce():
        # Advance one CUDA generator on the same thread to completion, including
        # its per-utterance cache cleanup when the client interrupts playback.
        try:
            with app.state.tts_lock:
                if cancelled.is_set():
                    return
                model = app.state.tts
                resampler = soxr.ResampleStream(model.sample_rate, 24000, 1, dtype="float32")
                voice = SPEAKERS[speech.language]
                for result in model.inference_sft(speech.text, voice, stream=True):
                    if cancelled.is_set():
                        continue
                    wave = result["tts_speech"].detach().float().cpu().numpy().reshape(-1)
                    samples = resampler.resample_chunk(wave)
                    if samples.size:
                        deliver((samples.clip(-1, 1) * 32767).astype("<i2").tobytes())
                if not cancelled.is_set():
                    tail = resampler.resample_chunk(np.zeros(0, dtype=np.float32), last=True)
                    if tail.size:
                        deliver((tail.clip(-1, 1) * 32767).astype("<i2").tobytes())
        except Exception:
            deliver(RuntimeError("GPU synthesis failed"))
        finally:
            deliver(None)

    async def stream():
        threading.Thread(target=produce, daemon=True).start()
        try:
            while True:
                try:
                    item = await asyncio.to_thread(packets.get, True, 0.25)
                except queue.Empty:
                    continue
                if item is None:
                    break
                if isinstance(item, Exception):
                    raise item
                yield item
        finally:
            cancelled.set()
    return StreamingResponse(stream(), media_type="application/octet-stream")
