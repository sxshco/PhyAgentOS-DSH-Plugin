"""Score human transcriptions and independently annotated acoustic markers (milliseconds)."""
import argparse
import csv
from collections import defaultdict
import json
import math
import re


def chars(s):
    return "".join(re.findall(r"[\u3400-\u9fffA-Za-z0-9]", s)).lower()


def distance(a, b):
    row = list(range(len(b) + 1))
    for i, left in enumerate(a, 1):
        new = [i]
        for j, right in enumerate(b, 1):
            new.append(min(row[j] + 1, new[-1] + 1, row[j-1] + (left != right)))
        row = new
    return row[-1]


def score(rows):
    data = defaultdict(lambda: dict(chars=0, edits=0, first=[], interrupt=[]))
    for row in rows:
        key = row["backend"], row["language"]
        if key[0] not in ("bailian", "selfhost") or key[1] not in ("zh", "yue"):
            raise ValueError("invalid backend or language")
        group = data[key]
        ref = chars(row["reference"])
        group["chars"] += len(ref)
        group["edits"] += distance(ref, chars(row["transcript"]))
        for groupkey, begin, end in [("first", "speech_end_ms", "first_audible_ms"),
                                     ("interrupt", "barge_start_ms", "speaker_silent_ms")]:
            if not row[begin] and not row[end]:
                continue
            delta = float(row[end]) - float(row[begin])
            if not math.isfinite(delta) or delta < 0:
                raise ValueError("invalid acoustic markers")
            group[groupkey].append(delta)
    for (backend, language), group in sorted(data.items()):
        def metric(kind, percentile):
            items = sorted(group[kind])
            return items[math.ceil(len(items)*percentile)-1] if items else None
        yield dict(backend=backend, language=language, reference_chars=group["chars"], edits=group["edits"],
                   cer=group["edits"]/group["chars"] if group["chars"] else None,
                   first_n=len(group["first"]), first_p50_ms=metric("first", .5), first_p95_ms=metric("first", .95),
                   interrupt_n=len(group["interrupt"]), interrupt_p95_ms=metric("interrupt", .95))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("csv")
    with open(parser.parse_args().csv, encoding="utf-8-sig", newline="") as f:
        for result in score(csv.DictReader(f)):
            print(json.dumps(result, ensure_ascii=False))
