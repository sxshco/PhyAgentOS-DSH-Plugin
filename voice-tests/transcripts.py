"""Check distinct fixture messages and public replies in a DSH session log."""
import argparse
import json
from pathlib import Path
import subprocess

parser = argparse.ArgumentParser()
parser.add_argument("log", type=Path)
parser.add_argument("--turns", type=int, default=2)
opts = parser.parse_args()
rows = subprocess.check_output(["zstd", "-dc", str(opts.log)]).splitlines()
users, answers = [], []
for line in rows:
    event = json.loads(line)
    data = event.get("data", {})
    if event["type"] == "user/message" and data["source"]["kind"] == "user":
        users.append("".join(b["text"] for b in data["content"] if b["type"] == "text"))
    if event["type"] == "assistant/message":
        answers.append("".join(b["text"] for b in data["message"]["content"] if b["type"] == "text"))
if len(users) != opts.turns or len(set(users)) != opts.turns or len(answers) != opts.turns:
    raise SystemExit(f"expected {opts.turns} distinct user messages and {opts.turns} public replies")
print(json.dumps(dict(users=users, answers=answers), ensure_ascii=False))
