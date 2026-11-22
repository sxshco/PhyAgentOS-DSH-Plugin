"""Build two public, slow, bilingual test utterances with the macOS system voices."""
import argparse
from pathlib import Path
import subprocess
import tempfile
import wave

SAMPLES = {
    "zh": ("Tingting", ["今天我孙女来看我了。", "她带来了我最喜欢的桂花糕。"]),
    "yue": ("Sinji", ["我今日好掛住老朋友。", "我想靜靜哋坐一陣。"]),
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--first", choices=SAMPLES, default="zh")
    opts = parser.parse_args()
    opts.directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        for idx, language in enumerate([opts.first, "yue" if opts.first == "zh" else "zh"], 1):
            voice, clauses = SAMPLES[language]
            parts = []
            for clause in clauses:
                source, target = Path(tmp) / "source.aiff", Path(tmp) / "clip.wav"
                subprocess.run(["say", "-v", voice, "-r", "152", "-o", source, clause], check=True)
                subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", source, target], check=True)
                with wave.open(str(target), "rb") as wav:
                    parts.append(wav.readframes(wav.getnframes()))
                source.unlink()
                target.unlink()
            with wave.open(str(opts.directory / f"{idx}.wav"), "wb") as wav:
                wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                wav.writeframes(bytes(14400).join(parts))  # 450 ms mid-sentence pause
            print(idx, language, "".join(clauses))


if __name__ == "__main__":
    main()
