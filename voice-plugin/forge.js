import { randomUUID } from 'node:crypto'
import { setTimeout as delay } from 'node:timers/promises'
import { executeToolBatch, ToolExecutionPipeline } from '@deepseek-ai/dsh-tools/pipeline'

export const skill = 'elder-voice-dialogue'

// The same guarded native pipeline DSH uses for root calls and PTC subcalls.
// Service calls carry their agent scope and never create a fabricated model step.
export function forgeTools(ctx, agent) {
  const pipeline = new ToolExecutionPipeline(ctx)
  async function tool(name, args, signal = AbortSignal.timeout(120000)) {
    const batch = await executeToolBatch({ agent, signal, calls: [{type: 'tool-call', name,
      id: randomUUID(), arguments: JSON.stringify(args)}] }, pipeline, () => 1)
    const result = batch.results[0]?.result
    if (!result || result.isError) throw new Error(result?.error?.message ?? ('工具调用失败：' + name))
    if (result.value?.ok === false) {
      const error = new Error(result.value.message ?? result.value.error ?? name)
      error.code = result.value.code
      throw error
    }
    return result.value
  }

  async function voice(op, args) {
    const result = await tool('forge_tool_call', {name: skill, tool_id: 'voice.' + op, arguments: args})
    if (!result.invocationId) {
      const payload = result.data?.data?.response?.result
      if (payload?.error) throw new Error(payload.error.message)
      if (!result.outputs) throw new Error('Gateway 未返回工具结果')
      return result.outputs
    }
    const deadline = Date.now() + 60000
    do {
      const record = await tool('forge_invocation_read', {name: skill, invocation_id: result.invocationId})
      const state = record.result?.data ?? record.result
      if (state?.status === 'available') {
        if (state.result?.status !== 'succeeded') throw new Error(state.result?.error?.message ?? '语音操作失败')
        return state.result.outputs
      }
      await delay(60)
    } while (Date.now() < deadline)
    throw new Error('语音操作确认超时')
  }
  return {tool, voice}
}
