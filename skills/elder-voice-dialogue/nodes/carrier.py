"""Dora transports AudioChunk as a one-row Arrow struct, control as UTF-8 JSON."""
import json
import pyarrow as pa
from forge_msgs import AudioChunk


def send_control(node, port, **fields):
    node.send_output(port, pa.array([json.dumps(fields, ensure_ascii=False)]))


def read_control(event):
    return json.loads(event["value"][0].as_py())


def send_pcm(node, port, pcm, sample_rate, **metadata):
    chunk = AudioChunk(sample_rate=sample_rate, channels=1, sample_format="s16le",
                       frame_count=len(pcm) // 2, data=pcm)
    node.send_output(port, chunk.to_arrow().to_struct_array(), metadata)


def read_pcm(event):
    chunk = AudioChunk.from_arrow(event["value"])
    if chunk.channels != 1 or chunk.sample_format != "s16le":
        raise ValueError("expected mono signed 16-bit PCM")
    return chunk.data, chunk.sample_rate
