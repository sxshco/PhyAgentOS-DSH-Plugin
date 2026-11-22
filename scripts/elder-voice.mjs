#!/usr/bin/env node
import { execFileSync } from 'node:child_process'
import { mkdir } from 'node:fs/promises'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { ForgeOperations, packageSkill, resolveForgeHome } from '../packages/core/lib/index.js'

const root = fileURLToPath(new URL('../', import.meta.url))
const outputDir = join(root, 'dist/elder-voice')
const command = process.argv[2] ?? 'pack'
if (!['pack', 'install'].includes(command)) throw new Error('Usage: node scripts/elder-voice.mjs pack|install')
await mkdir(outputDir, {recursive:true})
const skill = await packageSkill({bundleDir: join(root, 'skills/elder-voice-dialogue'), outputDir, force:true})
const [plugin] = JSON.parse(execFileSync('npm', ['pack', '--ignore-scripts', '--json', '--pack-destination', outputDir],
  {cwd:join(root, 'voice-plugin'), encoding:'utf8'}))
if (command === 'install') {
  const operations = new ForgeOperations({home:resolveForgeHome()})
  await operations.runtime.load()
  await operations.installLocal(skill.archivePath)
}
console.log(JSON.stringify({skill: skill.archivePath, plugin:join(outputDir, plugin.filename), sha256:skill.sha256}, null, 2))
