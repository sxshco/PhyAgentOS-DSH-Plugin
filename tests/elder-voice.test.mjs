import test from 'node:test'
import assert from 'node:assert/strict'
import { VoiceTurns } from '../voice-plugin/turns.js'
import { ensureVoiceRuntime } from '../voice-plugin/runtime.js'

function fixture() {
  const spoken = [], prompts = [], cancelled = []
  const voice = new VoiceTurns({
    submit(text, remember) { prompts.push(text); remember('u' + prompts.length) },
    cancel() { cancelled.push(true) },
    speak: async args => { spoken.push(args) }, status() {},
  })
  const start = (turn, language, text) => {
    voice.interrupt(turn); voice.transcript({turn, language, text}); voice.claimed('u' + prompts.length, turn + 3)
  }
  const frame = (id, turn, text) => {
    voice.stream({type:'start', attemptId:id, turn, step:1})
    voice.stream({type:'chunk', attemptId:id, index:0, chunk:{type:'reasoning-delta', text:'私有推理'}})
    voice.stream({type:'chunk', attemptId:id, index:1, chunk:{type:'text-delta', text}})
  }
  return {voice, start, frame, spoken, prompts, cancelled}
}

test('ordinary DSH user turns, bilingual sentences, replay and reasoning filtering', async () => {
  const {voice, start, frame, spoken, prompts} = fixture()
  start(1, 'yue', '我想坐一阵'); voice.transcript({turn:1, text:'重复'})
  frame('a', 4, '好呀。你慢慢讲。')
  frame('retry', 4, '好呀。你慢慢讲。')
  await voice.serial
  assert.deepEqual(prompts, ['我想坐一阵'])
  assert.deepEqual(spoken.map(x=>[x.sentence,x.text,x.language]), [[1,'好呀。','yue'],[2,'你慢慢讲。','yue']])
})

test('barge-in drops old text and queued audio; unrelated typed turns stay uncancelled', async () => {
  const {voice, start, frame, spoken, cancelled} = fixture()
  start(1,'zh','说说今天'); frame('old',4,'第一句。第二句。')
  voice.interrupt(2)
  voice.stream({type:'chunk',attemptId:'old',index:8,chunk:{type:'text-delta',text:'过期。'}})
  await voice.serial
  assert.equal(spoken.length,0)
  assert.equal(cancelled.length,1)
  voice.claimed('keyboard',7)
  frame('typed',7,'键盘输入的回复。')
  voice.interrupt(3)
  await voice.serial
  assert.equal(cancelled.length,1)
  assert.equal(spoken.length,0)
})

test('committed reply without punctuation is flushed exactly once', async () => {
  const {voice,start,frame,spoken} = fixture()
  start(1,'zh','好'); frame('a',4,'我听着')
  voice.stream({type:'end',attemptId:'a',outcome:{eventType:'assistant/message'}})
  await voice.serial
  assert.deepEqual(spoken.map(x=>x.text), ['我听着'])
})

test('reconciles an externally stopped Dora process before opening the microphone', async () => {
  const calls = []
  let registrations = 0
  await ensureVoiceRuntime(async name => {
    calls.push(name)
    if (name === 'forge_runtime_start') return {runtime:{launch:'run', pid:2147483647}}
    if (name === 'forge_tool_context' && ++registrations === 1) {
      throw Object.assign(new Error('Gateway unavailable'), {code:'FORGE_GATEWAY_UNREACHABLE'})
    }
    return {context:{data:{ready:true}}}
  }, 'elder-voice-dialogue')
  assert.deepEqual(calls, ['forge_runtime_start', 'forge_tool_context', 'forge_runtime_stop',
    'forge_runtime_start', 'forge_tool_context'])
})

test('English sentence streaming preserves abbreviations and decimals across chunks and drops interrupted speech', async () => {
  const {voice, start, frame, spoken, cancelled} = fixture()
  start(1,'en','Change to English')
  frame('a',4,'Dr. Lin kept 2.')
  voice.stream({type:'chunk',attemptId:'a',index:2,chunk:{type:'text-delta',text:'5 yards. Your grandpa taught you.'}})
  await voice.serial
  assert.deepEqual(spoken.map(s => s.text), ['Dr. Lin kept 2.5 yards.'])
  voice.stream({type:'end',attemptId:'a',outcome:{eventType:'assistant/message'}})
  await voice.serial
  assert.deepEqual(spoken.map(s => [s.language,s.sentence]), [['en',1],['en',2]])
  start(2,'zh','换回普通话')
  voice.stream({type:'chunk',attemptId:'a',index:3,chunk:{type:'text-delta',text:'Late audio.'}})
  frame('b',5,'好。')
  await voice.serial
  assert.deepEqual(spoken.map(s => s.text), ['Dr. Lin kept 2.5 yards.','Your grandpa taught you.','好。'])
  assert.equal(cancelled.length,1)
})
