"""Print only public dialogue; check two fixture transcripts each occur once in a DSH session."""
import json
from pathlib import Path
import subprocess
import sys

rows = subprocess.check_output(["zstd", "-dc", str(Path(sys.argv[1]))]).splitlines()
users, answers = [], []
for line in rows:
    event = json.loads(line)
    data = event.get("data", {})
    if event["type"] == "user/message" and data["source"]["kind"] == "user":
        users.append("".join(b["text"] for b in data["content"] if b["type"] == "text"))
    if event["type"] == "assistant/message":
        answers.append("".join(b["text"] for b in data["message"]["content"] if b["type"] == "text"))
if len(users) != 2 or len(set(users)) != 2 or len(answers) != 2:
    raise SystemExit("expected two distinct user messages and two public replies")
print(json.dumps(dict(users=users, answers=answers), ensure_ascii=False))
