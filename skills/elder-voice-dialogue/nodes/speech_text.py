"""Forge ToolEndpoint and speech conversion node; all Dora I/O is on its owner thread."""
import asyncio
from collections import OrderedDict
from time import monotonic
from uuid import uuid4

from dora import Node
from forge_msgs import ToolMessage
from forge_tool import (TOOL_ENDPOINT_PROTOCOL, ToolAccepted, ToolControlResponse,
                        ToolEndpointDescriptor, ToolEndpointHandler, ToolError, ToolEvent,
                        ToolExecutionStatus, ToolOperationDescriptor, ToolResult,
                        ToolResultResponse, make_registration_envelope)
from forge_tool.dora import DoraToolEndpointBinding, tool_envelope_to_message

from carrier import read_control, read_pcm, send_control, send_pcm
from dialogue import Dialogue


class Operation:
    def __init__(self, dialogue, name):
        self.invoke = getattr(dialogue, name)
        self.results = OrderedDict()
        self.jobs = set()

    async def run(self, args):
        try:
            value = self.invoke(args)
            if asyncio.iscoroutine(value):
                value = await value
            return ToolResult(status="succeeded", outputs=value)
        except Exception as exc:
            # Network exception strings may contain deployment URLs.
            message = str(exc) if isinstance(exc, (ValueError, KeyError)) else type(exc).__name__
            return ToolResult(status="failed", error=ToolError(code="VOICE_OPERATION_FAILED", message=message))

    async def query(self, request, context):
        return await self.run(request.arguments)

    async def start(self, request, context, events):
        key = context.execution_key

        async def complete():
            result = await self.run(request.arguments)
            self.results[key] = result
            while len(self.results) > 512:
                self.results.popitem(last=False)
            kind = "executor_completed" if result.status == "succeeded" else "executor_failed"
            await events.emit(ToolEvent(type=kind))

        job = asyncio.create_task(complete())
        self.jobs.add(job)
        job.add_done_callback(self.jobs.discard)
        return ToolAccepted()

    async def result(self, key):
        result = self.results.get(key)
        return ToolResultResponse(status="available", result=result) if result else ToolResultResponse(status="pending")

    async def status(self, key):
        result = self.results.get(key)
        if not result:
            return ToolExecutionStatus(phase="running")
        if result.status == "failed":
            return ToolExecutionStatus(phase="failed", error=result.error)
        return ToolExecutionStatus(phase="completed")

    async def cancel(self, key, reason=None):
        return ToolControlResponse(command="cancel", status="unsupported")


async def main():
    node = Node()
    instance = uuid4().hex

    def playback(data, session, turn, sentence, last, rate):
        send_pcm(node, "playback", data, 24000, session=session, turn=turn,
                 sentence=sentence, last=int(last), rate=rate)

    def control(kind, **fields):
        send_control(node, "device_control", type=kind, **fields)

    dialogue = Dialogue(control, playback)
    names = ("start", "read_events", "speak", "stop")
    descriptor = ToolEndpointDescriptor(protocol_version=TOOL_ENDPOINT_PROTOCOL,
        endpoint_id="voice.dialogue", operations=tuple(
            ToolOperationDescriptor(name=n, semantics="query" if n == "read_events" else "action",
                                    status_supported=n != "read_events") for n in names))
    operations = {name: Operation(dialogue, name) for name in names}
    handler = ToolEndpointHandler(descriptor, endpoint_instance_id=instance, operations=operations)

    async def publish(batch):
        node.send_output("tool_out", batch.to_struct_array())

    binding = DoraToolEndpointBinding(handler, event_sink=publish)
    renewal = 0
    expiry = None
    try:
        for event in node:
            if event["type"] == "STOP":
                break
            if event["type"] != "INPUT":
                continue
            now = monotonic()
            if now >= renewal:
                registration = make_registration_envelope(descriptor, endpoint_instance_id=instance, request_id=uuid4().hex)
                await publish(tool_envelope_to_message(registration).to_arrow())
                renewal = now + 2
            port = event["id"]
            if port == "tool_in":
                data = event["value"]
                if ToolMessage.from_arrow(data).message_type != "endpoint.registry.response":
                    for response in await binding.dispatch_input(data):
                        await publish(response)
            elif port == "capture":
                pcm, rate = read_pcm(event)
                meta = event["metadata"]
                if rate == 16000:
                    dialogue.capture(meta["session"], meta["turn"], meta["phase"], pcm)
            elif port == "device_event":
                dialogue.device_event(read_control(event))
            if dialogue.session and now - dialogue.lease > 60 and (expiry is None or expiry.done()):
                expiry = asyncio.create_task(dialogue.close())
            await asyncio.sleep(0)
    finally:
        if dialogue.session:
            dialogue.released.set()
        await dialogue.close(wait_for_device=False)


if __name__ == "__main__":
    asyncio.run(main())
