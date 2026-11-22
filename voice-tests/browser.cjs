// Drive an isolated, already running DSH Web with the two WAVs from prepare_fixture.py.
const fs = require('node:fs')
const path = require('node:path')
const assert = require('node:assert/strict')
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright')

async function run() {
  const [backend, logPath, fixture] = process.argv.slice(2)
  assert(['selfhost', 'bailian'].includes(backend), 'expected backend, DSH startup log and fixture directory')
  const url = fs.readFileSync(logPath, 'utf8').match(/http:\/\/127\.0\.0\.1:\d+\/\?token=\S+/)?.[0]
  assert(url, 'start a loopback DSH Web test profile with --no-open')
  const trace = path.join(fixture, 'device.jsonl')
  const offset = fs.existsSync(trace) ? fs.statSync(trace).size : 0
  const events = () => fs.existsSync(trace) ? fs.readFileSync(trace).subarray(offset).toString()
    .split('\n').filter(Boolean).map(line => JSON.parse(line)) : []
  const browser = await chromium.launch({ channel: process.env.CHROME_CHANNEL || 'chrome' })
  try {
    const page = await browser.newPage()
    await page.goto(url)
    const start = page.getByRole('button', {name: '开始陪伴'})
    await start.waitFor()
    await page.keyboard.press('Escape')
    await page.getByRole('combobox', {name: '语音后端'}).selectOption(backend)
    await start.click()
    const stop = page.getByRole('button', {name: '结束陪伴'})
    await stop.waitFor()
    try {
      const until = Date.now() + 100000
      while (Date.now() < until) {
        const rows = events()
        if (rows.some(e => e.kind === 'native_played' && e.turn === 2)
          || (!process.env.ELDER_TEST_AUDIO_HELPER && rows.some(e => e.kind === 'first_play' && e.turn === 2))) break
        if (await start.isVisible()) throw new Error(await start.locator('..').innerText())
        await page.waitForTimeout(250)
      }
      const rows = events()
      const pairs = [1, 2].map(turn => {
        const clip = rows.find(e => e.kind === 'clip_end' && e.turn === turn)
        const play = rows.find(e => e.kind === 'first_play' && e.turn === turn)
        assert(clip && play, 'missing transcript-to-playback turn ' + turn)
        return Math.round((play.time - clip.time) * 1000)
      })
      const onset = rows.find(e => e.kind === 'clip_start' && e.turn === 2)
      const cut = rows.find(e => e.kind === 'flush' && e.time >= onset.time)
      assert(cut, 'missing interrupt')
      assert(!rows.some(e => e.kind === 'packet' && e.turn === 1 && e.time > cut.time), 'late playback')
      if (process.env.ELDER_TEST_AUDIO_HELPER) assert(rows.some(e => e.kind === 'native_played' && e.turn === 2))
      console.log(JSON.stringify({backend, device_first_packet_ms:pairs,
        device_cut_ms:Math.round((cut.time - onset.time)*1000), stale_packets:0}))
    } finally {
      if (await stop.isVisible()) await stop.click()
      await start.waitFor({timeout:12000})
    }
  } finally { await browser.close() }
}
run().catch(e => { console.error(e.message); process.exitCode = 1 })
