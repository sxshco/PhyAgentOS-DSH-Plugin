import {setTimeout as delay} from 'node:timers/promises'

function exited(runtime) {
  if (runtime?.launch !== 'run' || !Number.isSafeInteger(runtime.pid) || runtime.pid <= 1) return false
  try { process.kill(runtime.pid, 0); return false }
  catch (error) { return error.code === 'ESRCH' }
}

export async function ensureVoiceRuntime(tool, name) {
  const start = () => tool('forge_runtime_start', {name, profile: 'mac', mode: 'run'})
  let {runtime} = await start()
  let restarted = false
  const until = Date.now() + 15000
  do {
    try {
      const result = await tool('forge_tool_context', {name, tool_id: 'voice.start'})
      const context = result.context?.data ?? result.context
      if (context?.ready) return
    } catch (error) {
      if (error.code !== 'FORGE_GATEWAY_UNREACHABLE' && !error.message.startsWith('FORGE_GATEWAY_UNREACHABLE:')) throw error
      // Forge 0.2.0 caches state in each DSH process. A separate CLI can stop its
      // flow. Reconcile only a proven exited process, before any device action.
      if (!restarted && exited(runtime)) {
        await tool('forge_runtime_stop', {name})
        runtime = (await start()).runtime
        restarted = true
      }
    }
    await delay(150)
  } while (Date.now() < until)
  throw new Error('Forge 语音节点未就绪，请查看此技能的运行日志')
}
