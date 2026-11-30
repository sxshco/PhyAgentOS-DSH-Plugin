import { randomUUID } from 'node:crypto'
import { setTimeout as delay } from 'node:timers/promises'
import { createUserMessage } from '@deepseek-ai/dsh-llm'
import { forgeTools, skill } from './forge.js'
import { VoiceTurns } from './turns.js'
import { ensureVoiceRuntime } from './runtime.js'

export const name = 'elder-voice-dialogue'
export const inject = ['commands', 'tools', 'systemPrompt', 'webServer']

const replyStyles = {zh: '普通话', yue: '自然口语粤语', en: '自然、简短的日常英语，每句话都用英语写出',
  minnan: '自然口语闽南语，可用闽南语常用汉字', shandong: '家常的山东话，按对方的用词和口吻接话'}
const routes = {selfhost: ['auto', 'zh', 'yue', 'en'], bailian: ['auto', 'zh', 'yue', 'minnan', 'shandong']}

export function apply(ctx) {
  let current
  let last
  let disposed = false

  async function stop(state) {
    if (state.closing) return state.closing
    state.ended = true
    state.turns?.end()
    state.removePrompt?.()
    state.closing = (async () => {
      try {
        // A start command still awaiting provider admission must settle before close.
        await state.opening?.catch(() => {})
        if (state.started) await state.forge.voice('stop', {session: state.session})
      } finally {
        if (current === state) current = undefined
        last = { lease: state.lease, status: state.error ?? '已结束' }
      }
    })()
    return state.closing
  }

  async function poll(state) {
    let cursor = 0
    while (current === state && !state.ended) {
      if (Date.now() - state.seen > 18000) break
      const {events} = await state.forge.voice('read_events', {session: state.session, after: cursor})
      if (state.ended) break
      for (const event of events) {
        if (event.seq <= cursor) continue
        if (event.seq !== cursor + 1) throw new Error('语音事件序列已中断')
        cursor = event.seq
        switch (event.type) {
          case 'ready': state.status = '收音中'; break
          case 'speech_started': state.turns.interrupt(event.turn); break
          case 'transcript': state.turns.transcript(event); break
          case 'playing': state.status = '播报中'; break
          case 'played': if (event.sentence === state.turns.sentences.length) state.status = '收音中'; break
          case 'closed': return
          case 'utterance_error': state.status = event.message; break
          case 'error': throw new Error(event.message)
        }
      }
      await delay(100)
    }
  }

  async function start(agent, lease, backend, language) {
    if (disposed) throw new Error('插件正在关闭')
    if (current) {
      if (current.lease === lease && current.agent === agent) return
      throw new Error('麦克风正在另一段陪伴对话中使用')
    }
    const state = {agent, lease, session: randomUUID(), forge: forgeTools(ctx, agent),
      status: '连接中', seen: Date.now(), ended: false}
    current = state
    state.opening = (async () => {
      const guide = await state.forge.tool('forge_skill_read', {name: skill})
      await ensureVoiceRuntime(state.forge.tool, skill)
      if (state.ended) return
      state.started = true
      await state.forge.voice('start', {session: state.session, backend, language})
      if (state.ended) return
      state.turns = new VoiceTurns({
        submit(text, remember) {
          const msg = createUserMessage({content: [{type: 'text', text}], source: {kind: 'user'}})
          remember(msg.id)
          agent.followup(msg)
        },
        cancel: () => agent.cancel({kind: 'user'}, {keepInbox: true}),
        speak: args => state.forge.voice('speak', {session: state.session, ...args}),
        status: status => { state.status = status },
      })
      state.turns.language = language === 'auto' ? 'zh' : language
      state.removePrompt = agent.ctx.systemPrompt.section({name: 'elder-voice-dialogue', order: 98, interpolate: false,
        text: () => guide.content + '\n本轮回复使用' + replyStyles[state.turns.language] + '。'
          + (state.turns.emotion ? '\n本轮声音线索（以用户描述为准）：' + state.turns.emotion : '')})
    })()
    try {
      await state.opening
      if (!state.ended) void poll(state).catch(error => { state.error = error.message })
        .finally(() => stop(state)).catch(error => ctx.logger.warn('voice stop:', error.message))
    } catch (error) {
      state.error = error.message
      await stop(state).catch(() => {})
      throw error
    }
  }

  ctx.effect(() => ctx.commands.register({ name: 'elder-voice', recordInput: false,
    description: '开启或结束当前会话的 Mac 语音陪伴',
    handler: async ({agent, rawInput}) => {
      const [verb, lease, backend, language = 'auto'] = rawInput.trim().split(/\s+/)
      try {
        if (!/^[a-f0-9]{32}$/.test(lease)) throw new Error('请通过会话中的「开始陪伴」控制设备')
        if (verb === 'start' && Object.hasOwn(routes, backend) && routes[backend].includes(language)) await start(agent, lease, backend, language)
        else if (verb === 'stop' && current?.lease === lease && current.agent === agent) await stop(current)
        else throw new Error('语音会话或操作无效')
        return {kind: 'success', text: verb === 'start' ? '语音陪伴已开启' : '语音陪伴已结束'}
      } catch (error) { return {kind: 'error', text: error.message} }
    },
  }))
  ctx.on('agent/inbox/claimed', ({agent, message, turn}) => {
    if (current?.agent === agent) current.turns?.claimed(message.id, turn)
  })
  ctx.on('agent/assistant-stream', ({agent, frame}) => {
    if (current?.agent === agent) current.turns?.stream(frame)
  })
  ctx.on('agent/status', ({agent, status}) => {
    if (current?.agent === agent && current.turns && status === 'idle') current.turns.driving = undefined
  })
  ctx.on('agent/error', ({agent, turn}) => {
    if (current?.agent === agent && current.turns?.owner === turn) {
      current.status = '对话模型调用失败，可在 DSH 查看原因；麦克风仍在收音'
    }
  })
  ctx.on('agent/disposed', ({agent}) => {
    if (current?.agent === agent) void stop(current).catch(error => ctx.logger.warn(error.message))
  })
  // Control admission uses the authenticated DSH commands service. This route gives the
  // owning composer only its display state, and expires when its heartbeat disappears.
  ctx.effect(() => ctx.webServer.register({kind: 'exact', path: '/elder-voice/status',
    handler(req, res) {
      const lease = req.headers['x-elder-voice-lease']
      if (req.method !== 'GET' || typeof lease !== 'string' || !/^[a-f0-9]{32}$/.test(lease)) {
        res.writeHead(403); res.end(); return
      }
      const active = current?.lease === lease
      if (active) current.seen = Date.now()
      res.writeHead(200, {'content-type': 'application/json', 'cache-control': 'no-store'})
      res.end(JSON.stringify({active, status: active ? current.status : last?.lease === lease ? last.status : '已结束'}))
    },
  }))
  ctx.effect(() => async () => {
    disposed = true
    if (current) await stop(current)
  })
}
