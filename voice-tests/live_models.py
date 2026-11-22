"""Round-trip fixed, public test sentences through a real ASR/TTS provider."""
import argparse
import asyncio
import audioop
import json
import sys
from pathlib import Path
from time import monotonic
from score_session import chars, distance

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/elder-voice-dialogue/nodes"))
from engines import Bailian, SelfHosted

SAMPLES = {
    "zh": ["今天吃饭的时候，我想起了一位老朋友。", "慢慢说，我想听听你的想法。"],
    "yue": ["我今日好开心，个孙嚟探我呀。", "食完饭，我想同你倾多两句。"],
}


async def run(backend):
    engine = Bailian() if backend == "bailian" else SelfHosted()
    try:
        await engine.check()
        for lang, texts in SAMPLES.items():
            for text in texts:
                start, first = monotonic(), None
                audio = bytearray()
                async for packet in engine.synthesize(text, lang):
                    first = first or monotonic()
                    audio.extend(packet)
                pcm, _ = audioop.ratecv(bytes(audio), 2, 1, 24000, 16000, None)
                async def frames():
                    for i in range(0, len(pcm), 3200):
                        yield pcm[i:i+3200]
                        await asyncio.sleep(0.1)
                    end[0] = monotonic()
                end = [0.]
                out = await engine.recognize(frames())
                a, b = chars(text), chars(out["text"])
                print(json.dumps(dict(backend=backend, expected_language=lang,
                      language=out.get("language"), expected=text, text=out["text"],
                      edit_distance=distance(a, b), reference_chars=len(a),
                      seconds=round(len(pcm) / 32000, 3), tts_first_ms=round((first - start)*1000),
                      asr_final_ms=round((monotonic()-end[0])*1000)), ensure_ascii=False), flush=True)
                if not audio or not b:
                    raise RuntimeError("expected nonempty speech and transcript")
    finally:
        await engine.close()


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("backend", choices=["selfhost", "bailian"])
    asyncio.run(run(args.parse_args().backend))
