# 在 Mac 上使用普通话与粤语语音陪伴

打开 DSH Web 中要继续的会话。在输入框旁选「局域网语音」或「百炼语音」，点「开始陪伴」。显示「收音中」后就可以开口。「思考中」表示转写已经进入当前 Agent，「播报中」表示回复开始送往 Mac。说话可打断播报，点「结束陪伴」释放设备。网页使用 DSH 宿主 Mac 的麦克风和扬声器。

说「讲广东话」或「换普通话」可立即换语言。完整发言的识别结果决定本轮回复语言，「嗯」「好呀」沿用前一轮。「讲慢啲」降低播放速度，「再说一遍」让 Agent 重述上一段。说「想静静坐一会儿」，Agent 简短回应，然后等你再次开口。

## 安装

准备 Apple Silicon Mac、Xcode Command Line Tools、uv、Node.js 24.9 或更新版本、pnpm 和 DSH Web。此版本使用 DSH `0.2.2-rc.1` 与 `@x-era/dsh-forge@0.2.0` 实测。在 DSH 里先选好一个能正常文字对话的模型。正式使用沿用该会话选择的提供方和模型。

**从发布包安装。** 从发布页下载 `dsh-elder-voice-dialogue-0.1.0.tgz`、`elder-voice-dialogue-0.1.0.tar.gz` 和 `SHA256SUMS`，在下载目录执行下列命令。[发布包](https://github.com/sxshco/PhyAgentOS-DSH-Plugin/releases/tag/elder-voice-v0.1.0)

```sh
shasum -a 256 -c SHA256SUMS
dsh plugin --profile web add @x-era/dsh-forge@0.2.0 "$PWD/dsh-elder-voice-dialogue-0.1.0.tgz"
dsh web
```

在 DSH 对话里请 Agent 调用 `forge_skill_install_local`，参数 `path` 填写技能压缩包的绝对路径。然后准备 Mac 运行环境。准备脚本会请求麦克风权限，按 macOS 提示为启动 DSH 的应用授权。

```sh
voice_forge_home="${DSH_FORGE_HOME:-${DSH_HOME:-$HOME/.dsh}/forge}"
sh "$voice_forge_home/skills/elder-voice-dialogue/support/setup.sh"
```

**从源码安装。** 在 fork 根目录执行以下命令。安装脚本生成两个发布包，并通过 Forge 的本地安装接口注册技能。随后运行上面的 Mac 环境准备命令。

```sh
pnpm install --frozen-lockfile
pnpm build
node scripts/elder-voice.mjs install
dsh plugin --profile web add @x-era/dsh-forge@0.2.0 "$PWD/dist/elder-voice/dsh-elder-voice-dialogue-0.1.0.tgz"
```

Mac 准备脚本建立 Python 3.12 虚拟环境、安装 Dora 1.0.1、检出固定版本的官方 Gateway、核验 Silero VAD、编译 Swift 音频进程，再输出当前设备和麦克风授权状态。运行资源默认位于 Forge 的 `support/elder-voice`。「局域网语音」和「百炼语音」共用这套 Mac 环境。Gateway 使用 Mac 回环端口 19237。

## 配置局域网语音

在 Linux GPU 服务器检出本 fork，准备能导入 CUDA 版 torch 和对应 torchaudio 的 Python 3.11，以及 git、curl 和 C/C++ 编译器。在仓库根目录运行以下命令。根据服务器分配设置 `CUDA_VISIBLE_DEVICES`。

```sh
export CUDA_PYTHON=/path/to/cuda-env/bin/python
export ELDER_SERVICE_HOME="$HOME/elder-voice-service"
sh gpu-service/setup.sh
sh gpu-service/serve.sh
```

安装脚本建立独立虚拟环境、检出 CosyVoice 及 Matcha-TTS、下载并逐个校验模型。可通过 `HF_ENDPOINT` 选择 Hugging Face 镜像，通过 `ELDER_USE_MODELSCOPE=1` 先从 ModelScope 获取 CosyVoice 权重。自托管识别在服务器 CPU 上执行 DSH 清单中的 SenseVoiceSmall INT8 模型，CosyVoice-300M-SFT 在 CUDA 上用「中文女」和「粤语女」合成。语音服务默认仅监听服务器的回环端口 19238。

Mac 上打开一个终端建立 SSH 转发，另一个终端启动 DSH。示例中的 `Pro5000` 是验收使用的 SSH 别名。可在两端通过 `ELDER_VOICE_TOKEN` 配置相同的服务令牌。

```sh
ssh -N -L 127.0.0.1:19238:127.0.0.1:19238 Pro5000
```

```sh
export ELDER_VOICE_URL=http://127.0.0.1:19238
dsh web
```

## 配置百炼语音

在启动 DSH 的 Mac 终端设置 `DASHSCOPE_API_KEY`，或把 `DASHSCOPE_CREDENTIAL_FILE` 指向百炼导出的业务空间凭据 CSV。CSV 为两列键值对，读取 `apiKey`、`apiHost` 和 `workspaceId`。工作空间专属域名和 API Key 须配套。公共端点默认北京，新加坡可设置 `ELDER_VOICE_REGION=singapore`。重启 DSH 并重新启动该技能运行时，使新环境生效。然后在会话输入框旁选择「百炼语音」。

```sh
export DASHSCOPE_CREDENTIAL_FILE="$HOME/path/to/workspace-api-key.csv"
dsh web
```

Mac 的转换节点直接连接 `qwen3-asr-flash-realtime` 和 `qwen3-tts-flash-realtime`。普通话使用 Cherry，粤语使用 Kiki。音频仅流向选中的语音服务，DSH 的对话模型收到转写文本。DSH 按当前会话设置保存对话，设备节点在内存中处理原始 PCM。[百炼 ASR 服务端事件](https://www.alibabacloud.com/help/en/model-studio/qwen-asr-realtime-server-events) · [百炼音色表](https://help.aliyun.com/zh/model-studio/qwen-tts-voice-list)

## 会话和节点接口

| 组件 | 数据与生命周期 |
| --- | --- |
| DSH 会话插件 | 在当前 Agent 作用域加载技能文档。通过现有 `forge_tool_call` 发起语音操作，通过 `forge_invocation_read` 等待动作完成。最终转写通过 `agent.followup()` 提交。仅播报归属本次语音输入的助手正文。 |
| 上游 Gateway | Forge 2 ToolSpec 将四个工具绑定至 `voice.dialogue`。Action 返回 invocation ID，Query 同步返回事件。 |
| `audio-device` | Swift AVAudioEngine 的 VoiceProcessingIO 同时管理输入和播放。AEC 后的 16 kHz 音频用本地 Silero 检测；保留约 320 ms 句首，容许约 1.2 s 停顿。一旦确认新发言，即在 Mac 停播及换轮。 |
| `speech-text` | 按会话、轮次和句序处理 16 kHz 输入及 24 kHz 合成音频。将识别结果按发言顺序提交，对失效轮次停止合成。两个节点使用 Forge `AudioChunk` 单声道 s16le。 |

| 工具 | 参数 | 结果 |
| --- | --- | --- |
| `voice.start` | `session, backend` | 后端及 Mac 设备就绪后返回 `active` |
| `voice.read_events` | `session, after` | 读取序号大于游标的事件并续租 |
| `voice.speak` | `session, turn, sentence, text, language` | 本轮句子按序进入合成队列，旧轮和重复句返回 `queued=false` |
| `voice.stop` | `session` | 确认设备释放，返回 `closed` |

同一时刻一个会话持有设备。切换会话或浏览器离开后，宿主结束该会话，失联时另有节点租约兜底。运行时空闲时可以保留 Gateway，麦克风随语音会话关闭。在升级技能前结束陪伴并调用 `forge_runtime_stop`，然后安装新版技能。凭据、模型及运行日志均在发布包之外。

## 社区来源

- DSH 官方 SenseVoice 的模型清单、校验值和 Silero 句首补齐处理。模型清单随技能分发，MIT 许可证在 `support/DSH-LICENSE`。[SenseVoice 推理源码](https://github.com/deepseek-ai/deepseek-harness/blob/dsh-v0.2.2-rc.1/packages/experimental/speech-to-text-sensevoice/src/inference.ts)
- 实时语音社区插件的百炼请求、轮次编号与串行队列设计。此 fork 把去重与播放移至宿主和 Forge 节点，插件包附社区 MIT 许可证。[百炼代理](https://github.com/zfu691531-hash/dsh-realtime-voice/blob/91aae229357e647964bbf2e50ec7602c4ce55d4a/src/host/qwen-speech-proxy.ts) · [轮次协调器](https://github.com/zfu691531-hash/dsh-realtime-voice/blob/91aae229357e647964bbf2e50ec7602c4ce55d4a/src/client/turn-coordinator.ts)
- Banter 的打断与迟到回复案例用于设计验收。设备与会话状态机在本 fork 实现。[Banter 轮次管理](https://github.com/arvindvenkataramani/banter/blob/a45286305b9b8600da7c987ff976d709be20c73f/voice-engine/src/turn-manager.ts) · [Apache 2.0 许可证](https://github.com/arvindvenkataramani/banter/blob/a45286305b9b8600da7c987ff976d709be20c73f/LICENSE)
- Gateway 使用上游实现，模型由准备脚本从原发布方获取。[Forge Gateway](https://github.com/PhyAgentOS/adapter-forge-gateway/tree/56b459653ed96c10fdf1779ee09747080df9faf8) · [Forge AudioChunk](https://github.com/PhyAgentOS/forge/blob/b7ab3aaf833522d02009401f16a9603f420923a3/interfaces/forge_msgs/SCHEMA.md#audiochunk) · [CosyVoice-300M-SFT](https://huggingface.co/FunAudioLLM/CosyVoice-300M-SFT)
