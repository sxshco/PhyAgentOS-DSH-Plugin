/** Bridge one claimed DSH user message to one numbered stream of audible sentences. */
function sentenceEnd(text, final) {
  for (const match of text.matchAll(/[。！？!?；;\n]|\.+/gu)) {
    const end = match.index + match[0].length
    if (!match[0].startsWith('.')) return end
    // Wait for the next character to distinguish a sentence from a decimal or a domain.
    if (end === text.length && !final) continue
    if (end < text.length && !/[\s"'”’)]/u.test(text[end])) continue
    if (/(?:\b(?:Mr|Mrs|Ms|Dr|Prof|St|e\.g|i\.e)|\b[A-Z])\.$/u.test(text.slice(0,end))) continue
    return end
  }
  return 0
}

export class VoiceTurns {
  constructor({ submit, cancel, speak, status }) {
    Object.assign(this, { submit, cancel, speak, status })
    this.turn = 0
    this.pending = new Map()
    this.sentences = []
    this.serial = Promise.resolve()
    this.language = 'zh'
  }

  interrupt(turn) {
    if (turn <= this.turn) return
    if (this.owner !== undefined && this.owner === this.driving) this.cancel()
    this.turn = turn
    this.owner = this.attempt = undefined
    this.sentences = []
    this.buffer = ''
    this.status('收音中')
  }

  transcript(event) {
    if (!event.text || event.turn <= (this.submitted ?? 0)) return
    this.submitted = event.turn
    this.language = event.language
    this.emotion = ['happy', 'sad', 'angry', 'surprised', 'neutral'].includes(event.emotion) ? event.emotion : ''
    this.submit(event.text, id => this.pending.set(id, event.turn))
    this.status('思考中')
  }

  claimed(id, dshTurn) {
    this.driving = dshTurn
    const voiceTurn = this.pending.get(id)
    this.pending.delete(id)
    if (voiceTurn === this.turn) this.owner = dshTurn
  }

  stream(frame) {
    if (frame.type === 'start') {
      this.attempt = this.owner !== undefined && frame.turn === this.owner ? frame.attemptId : undefined
      if (!this.attempt) return
      if (this.step !== frame.step || this.dshTurn !== frame.turn) this.stepStart = this.sentences.length
      this.dshTurn = frame.turn
      this.step = frame.step
      this.position = this.stepStart
      this.index = -1
      this.buffer = ''
      this.inCode = false
      return
    }
    if (!this.attempt || frame.attemptId !== this.attempt) return
    if (frame.type === 'end') {
      if (frame.outcome?.eventType === 'assistant/message') this.flush(true)
      this.attempt = undefined
    } else if (frame.type === 'chunk' && frame.index > this.index) {
      this.index = frame.index
      if (frame.chunk.type === 'text-delta') {
        this.buffer += frame.chunk.text
        this.flush(false)
      }
    }
  }

  flush(final) {
    while (this.buffer) {
      const boundary = sentenceEnd(this.buffer, final)
      if (!boundary && !final && this.buffer.length < 200) return
      const size = boundary || Math.min(this.buffer.length, 200)
      const raw = this.buffer.slice(0, size)
      this.buffer = this.buffer.slice(size)
      const pieces = raw.split('\x60\x60\x60')
      let sentence = ''
      for (let i = 0; i < pieces.length; i++) {
        if (i) this.inCode = !this.inCode
        if (!this.inCode) sentence += pieces[i]
      }
      sentence = sentence.replace(/\[([^\]]+)\]\([^)]+\)/gu, '$1').replace(/[*#\x60]/gu, '').trim()
      if (!sentence) continue
      // An attempt retried within the same step can repeat already played positions.
      if (this.position++ < this.sentences.length) continue
      const args = {turn: this.turn, sentence: this.sentences.push(sentence), text: sentence, language: this.language}
      this.serial = this.serial.then(async () => {
        if (this.turn === args.turn && !this.ended) await this.speak(args)
      }).catch(error => this.status('播报失败：' + error.message))
    }
  }

  end() {
    this.ended = true
    if (this.owner !== undefined && this.owner === this.driving) this.cancel()
    this.pending.clear()
  }
}
