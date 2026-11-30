/* DSH Web's classic-script module factory. Audio devices belong to the Mac host. */
window.__ModuleLoader__.load({id: 'dsh-elder-voice-dialogue', factory: require => {
  const React = require('react')
  const h = React.createElement

  function VoiceControls({sessionId, execute}) {
    const [backend, setBackend] = React.useState(() => localStorage.getItem('elder-voice.backend') === 'bailian' ? 'bailian' : 'selfhost')
    const [language, setLanguage] = React.useState('auto')
    const labels = {auto:'自动', zh:'普通话', yue:'粤语', en:'英语', minnan:'闽南语', shandong:'山东话'}
    const languages = backend === 'selfhost' ? ['auto','zh','yue','en'] : ['auto','zh','yue','minnan','shandong']
    const [status, setStatus] = React.useState('')
    const [lease, setLease] = React.useState(null)
    const ref = React.useRef(null)
    React.useEffect(() => {
      return () => {
        const item = ref.current
        if (item) void item.execute('stop ' + item.lease).catch(() => {})
        ref.current = null
      }
    }, [sessionId])
    React.useEffect(() => {
      if (!lease) return
      let closed = false
      let timer
      const controller = new AbortController()
      async function watch() {
        try {
          const resp = await fetch('/elder-voice/status', {headers: {'x-elder-voice-lease': lease}, signal: controller.signal})
          if (!resp.ok) throw new Error('无法读取设备状态')
          const view = await resp.json()
          if (closed) return
          if (view.active || ref.current?.admitted) setStatus(view.status)
          if (!view.active && ref.current?.admitted) { ref.current = null; setLease(null); return }
        } catch (error) {
          if (!closed) setStatus('正在重连设备状态')
        }
        if (!closed) timer = setTimeout(watch, 600)
      }
      void watch()
      return () => { closed = true; clearTimeout(timer); controller.abort() }
    }, [lease])
    async function toggle() {
      if (ref.current) {
        const item = ref.current
        try { await execute('stop ' + item.lease) }
        catch (error) { setStatus(error.message); return }
        if (ref.current === item) { ref.current = null; setLease(null); setStatus('已结束') }
        return
      }
      const bytes = crypto.getRandomValues(new Uint8Array(16))
      const id = Array.from(bytes, x => x.toString(16).padStart(2, '0')).join('')
      const item = {lease: id, execute, admitted: false}
      ref.current = item
      setLease(id)
      setStatus('连接中')
      try { await execute('start ' + id + ' ' + backend + ' ' + language); item.admitted = true }
      catch (error) {
        if (ref.current === item) { ref.current = null; setLease(null); setStatus(error.message) }
      }
    }
    return h('span', {style: {display: 'inline-flex', alignItems: 'center', gap: 6}},
      h('select', {value: backend, 'aria-label': '语音后端', disabled: !!lease, onChange: e => {
        setBackend(e.target.value); setLanguage('auto'); localStorage.setItem('elder-voice.backend', e.target.value)
      }}, h('option', {value:'selfhost'}, '局域网语音'), h('option', {value:'bailian'}, '百炼语音')),
      h('select', {value:language, 'aria-label':'对话语言', disabled:!!lease, onChange:e => setLanguage(e.target.value)},
        languages.map(code => h('option', {key:code, value:code}, labels[code]))),
      h('button', {type:'button', onClick: toggle}, lease ? '结束陪伴' : '开始陪伴'),
      h('span', {role: 'status', 'aria-live':'polite'}, status))
  }

  return {name: 'elder-voice-dialogue-client', inject: ['slots', 'remote', 'remote.commands'],
    apply(ctx) {
      ctx.slots.inject('conversation.input.right', () => ctx.slots.register({
        name: 'conversation.input.right', id: 'elder-voice-dialogue',
        inject: sessionId => ({execute: async operation => {
          const response = await ctx.remote.commands.execute(sessionId, '/elder-voice ' + operation, [])
          if (!response.ok) throw new Error(response.error?.message ?? 'DSH 连接失败')
          const outcome = response.value?.result
          if (outcome?.kind !== 'success') throw new Error(outcome?.text ?? 'DSH 语音命令未就绪')
        }}),
      }, props => h(VoiceControls, {...props, key: props.sessionId})))
    },
  }
}})
