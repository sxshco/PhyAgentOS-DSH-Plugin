"""Prepare pinned model assets. Both the primary and mirror must yield identical bytes."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def matches(path, spec):
    size = spec.get("bytes", spec.get("size"))
    if not path.is_file() or path.stat().st_size != size:
        return False
    digest = hashlib.sha256() if "sha256" in spec else hashlib.sha1()
    if "git_blob" in spec:
        digest.update(("blob " + str(size) + "\0").encode())
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest() == spec.get("sha256", spec.get("git_blob"))


def fetch(dest, spec, urls):
    if matches(dest, spec):
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent, prefix=".model-", delete=False) as f:
        temp = Path(f.name)
    try:
        for url in urls:
            status = subprocess.run(["curl", "-fsSL", "--retry", "2", "--connect-timeout", "10",
                                     "--speed-limit", "1024", "--speed-time", "30", "-o", str(temp), url])
            if status.returncode == 0 and matches(temp, spec):
                os.replace(temp, dest)
                print("Verified", dest.name, flush=True)
                return
        raise RuntimeError("model unavailable or checksum mismatch: " + dest.name)
    finally:
        temp.unlink(missing_ok=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("target", choices=["mac", "gpu"])
    p.add_argument("directory", type=Path)
    args = p.parse_args()
    sense = json.loads((HERE / "sensevoice-assets.json").read_text())
    host = os.getenv("HF_ENDPOINT", "https://huggingface.co").rstrip("/")
    work = []
    files = [sense["vad"]] if args.target == "mac" else [sense["models"]["int8"], sense["tokens"]]
    for spec in files:
        url = spec["url"]
        work.append((args.directory / spec["name"], spec,
                     list(dict.fromkeys([url.replace("https://huggingface.co", host), url]))))
    if args.target == "gpu":
        lock = json.loads((HERE / "cosyvoice-assets.json").read_text())
        for name, spec in lock["files"].items():
            path = "/FunAudioLLM/CosyVoice-300M-SFT/resolve/" + lock["revision"] + "/" + name
            mirror = "https://modelscope.cn/models/iic/CosyVoice-300M-SFT/resolve/master/" + name
            sources = [mirror, host + path] if os.getenv("ELDER_USE_MODELSCOPE") == "1" else [host + path, mirror]
            work.append((args.directory / "cosyvoice" / name, spec, sources))
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [pool.submit(fetch, *item) for item in work]
        for job in jobs:
            job.result()


if __name__ == "__main__":
    main()
