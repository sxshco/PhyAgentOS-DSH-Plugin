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
    parser.add_argument("--english-dialogue", action="store_true", help="四轮普通话与英语切换、插话、安静陪伴")
    opts = parser.parse_args()
    opts.directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        script = [SAMPLES[opts.first], SAMPLES["yue" if opts.first == "zh" else "zh"]]
        if opts.english_dialogue:
            script = [("Tingting", ["换英语。", "我今天在折纸风车。"]),
                      ("Samantha", ["My grandpa taught me to make these pinwheels.", "I miss him today."]),
                      ("Samantha", ["I’d like to sit quietly for a while."]),
                      ("Samantha", ["Switch back to Mandarin."])]
        for idx, (voice, clauses) in enumerate(script, 1):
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
            print(idx, voice, "".join(clauses))


if __name__ == "__main__":
    main()
