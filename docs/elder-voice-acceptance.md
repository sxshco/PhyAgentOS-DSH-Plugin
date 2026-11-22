# 普通话与粤语语音陪伴验收

2026 年 11 月 22 日在 Apple Silicon Mac（macOS 27.2.1）和 Pro5000 运行。语音后端分别使用局域网 SenseVoiceSmall／CosyVoice-300M-SFT 和百炼实时 ASR／TTS。四次连续对话均由 DSH 当前会话的 DeepSeek V4.1 Flash 产生回复。验收材料记录固定样句、公开回复和计时结果。

## 自动测试与安装

| 项目 | 结果 |
| --- | --- |
| 仓库构建、插件与 Forge 回归 | `pnpm test` 100/100 通过。覆盖流式正文过滤、重试去重、语音轮次打断和键盘输入隔离。额外使用真实 Gateway 验证在外部 CLI 停止 dataflow 后，同一宿主能重新启动已退出的进程。上游环境测试按运行平台检查 Linux x64 的 pass 与 macOS arm64 的 warn。 |
| 节点回归 | 5/5 通过。覆盖句首补齐、停顿、语言继承、显式切换、变速、Forge AudioChunk、旧音频丢弃、乱序识别、游标重读和并发释放。 |
| 发布包安装 | 技能通过 Forge 安装接口导入。全新 DSH Web 配置从 npm tarball 完成安装，生成的配置中同时出现 `forge-skill` 和 `elder-voice-dialogue`。 |
| Mac 官方运行时 | Dora CLI 1.0.1 启动上游 Gateway、speech-text、audio-device。真实 DSH 控件经 `forge_tool_call` 完成 start、read_events、speak、stop；动作以 Gateway invocation 结果确认。 |

## 两种语音后端的模型测试

每个格子使用两条固定短句，将该后端的真实 TTS 音频按自然速度送入其真实 ASR。识别返回的普通话／粤语标签 8/8 与参考相符。CER 为去标点后的字符编辑距离除以参考字符数，保留繁简差异。此组音频由模型合成。

| 后端 | 语言 | 编辑数／参考字数 | CER | TTS 请求至首包，逐条 ms | 最后一个输入包至最终转写，逐条 ms |
| --- | --- | ---: | ---: | --- | --- |
| Pro5000 | 普通话 | 0/27 | 0% | 1830、938 | 290、144 |
| Pro5000 | 粤语 | 2/23 | 8.7% | 1037、1001 | 142、156 |
| 百炼 | 普通话 | 0/27 | 0% | 483、624 | 1314、1313 |
| 百炼 | 粤语 | 7/23 | 30.4% | 486、503 | 1369、1295 |

百炼粤语两条结果中有六处繁简字形差异，统一字形后剩一处句末「呀／啊」，为 1/23（4.3%）。Pro5000 的两处差异为「呀／啊」和「食完饭／食晚饭」。

## 连续对话与插话

每个后端分别运行「普通话 → 粤语」及「粤语 → 普通话」。输入为 macOS Tingting、Sinji 生成的固定 WAV，按实际时间送入设备节点的 16 kHz 收音边界。两句均以每分钟 152 词生成，两个分句之间额外插入 450 ms 静音。第二轮在首轮播报开始后 400 ms 开口。四次独立会话中，DSH 持久化记录共 8 条普通用户消息、8 条助手公开回复。各轮均只提交一次，首句后的停顿均保留为同一轮。

| 后端 | 输入顺序 | 第一轮／第二轮句尾到设备首包 ms | 第二轮开口至设备 flush ms | 播放终点 |
| --- | --- | --- | ---: | --- |
| Pro5000 | 普 → 粤 | 5125 / 4377 | 183 | 按音频时钟消费的测试端 |
| 百炼 | 普 → 粤 | 5137 / 5669 | 180 | 按音频时钟消费的测试端 |
| Pro5000 | 粤 → 普 | 4126 / 5236 | 237 | Mac 原生 AVAudioEngine，收到第二轮实际播放回调 |
| 百炼 | 粤 → 普 | 5075 / 5611 | 252 | Mac 原生 AVAudioEngine，收到第二轮实际播放回调 |

按 nearest-rank 计算，每格各 2 次。到设备首包的 P50/P95 分别为 Pro5000 普通话 5125/5236 ms、粤语 4126/4377 ms，百炼普通话 5137/5611 ms、粤语 5075/5669 ms。设备停止命令 P95 为 **252 ms**（4 次）。两组原生播放测试逐包检查，第二轮 flush 之后送给播放器的旧轮 PCM 包均为 **0**。这些时间戳取自输入样本和播放器指令边界。

## Mac 实机和情感对话

- 在当前 AirPods Pro 路由上，两套后端分别通过 DSH 按钮打开真实麦克风、进入「收音中」、结束并释放。设备支持随后重新开启。
- 首次纯回声检查使用 AirPods 播放两段参考音频。后续真人试讲发现七声道转单声道时近端信号也会静音，因此本报告撤回该轮回声误触发数。版本 0.1.1 显式选取近端声道。相同七声道测试信号经默认矩阵转换后峰值为 0，经修复路径转换后峰值为 3277（16-bit PCM），并加入安装时的非零近端信号检查。
- 粤语发言「我今日好掛住老朋友，我想靜靜哋坐一陣。」在两组反向切换测试中均得到「好呀，我喺度。你想講嘢嗰陣，我聽你講。」Agent 留下继续说话的选择。随后由测试用户主动开启下一轮。
- 普通话发言提到孙女送来最喜欢的桂花糕。实际回复包括「孙女来看你，还带着你喜欢的点心，这日子多暖。」文字复核可定位到来访的人和礼物。较早的样例出现连续追问，最终技能文档已收紧为多数回复一两句、每轮至多一个问题。

**现场验收项。** 真人慢速发言 CER、房间扬声器的纯回声、从说完到实际听见首句的 P50/P95、从开口到实际静音的 P95，以及粤语母语听者的听感评分，均需现场采样。此处的工程目标为声学打断 **P95 ≤ 300 ms**。

## 复测

在仓库根目录运行，`voice_py` 指向部署指南建立的 Mac 环境。模型往返测试使用固定公开句子，百炼分支会产生模型调用。

```sh
pnpm test
voice_forge_home="${DSH_FORGE_HOME:-${DSH_HOME:-$HOME/.dsh}/forge}"
voice_support="${ELDER_VOICE_SUPPORT:-$voice_forge_home/support/elder-voice}"
voice_py="$voice_support/venv/bin/python"
"$voice_py" -B voice-tests/test_nodes.py -v
"$voice_py" -B voice-tests/live_models.py selfhost
"$voice_py" -B voice-tests/live_models.py bailian
"$voice_py" voice-tests/prepare_fixture.py /tmp/elder-test-input --first yue
"$voice_py" -B voice-tests/mac_echo.py "$voice_support" /tmp/elder-test-input/1.wav
```

复测完整 DSH 控件时，使用单独的 `DSH_HOME`，在此配置安装两包并准备真实模型。将测试支持目录的 `venv`、`gateway` 和 `silero_vad.onnx` 链接到 Mac 支持目录，将 `audio-device` 链接到本仓库 `voice-tests/replay_device.py`。用该测试目录作 `ELDER_VOICE_SUPPORT`，以 `ELDER_VOICE_FIXTURE=/tmp/elder-test-input` 启动 DSH。为同时验证实际播放，将 `ELDER_TEST_AUDIO_HELPER` 指向编译好的 Swift 可执行文件。浏览器驱动使用本机 Chrome 和 Playwright，环境中可用 `PLAYWRIGHT_MODULE` 指定其模块位置。

```sh
umask 077
dsh web --no-open --port 19239 > "$DSH_HOME/accept-web.log" 2>&1
# 另一终端继承相同的测试变量后运行
node voice-tests/browser.cjs selfhost "$DSH_HOME/accept-web.log" "$ELDER_VOICE_FIXTURE"
node voice-tests/browser.cjs bailian "$DSH_HOME/accept-web.log" "$ELDER_VOICE_FIXTURE"
python3 voice-tests/transcripts.py /path/to/test-session/session.v4.jsonl.zstd
```

真人试讲时，使用部署指南中的原生设备配置。每个后端和语种覆盖喜事分享、挂念、静坐、慢说、停顿续说、再次开启及播放中插话。听者分别记录粤语用词及发音是否自然、回应是否贴合当事人提到的人和事、请求安静后是否停住。采用同一外部时间轴标注发言末尾、首个可闻回复、插话起点和扬声器静音点。以下为 CSV 表头，时间单位为毫秒。运行 `python3 voice-tests/score_session.py observations.csv` 得到逐组字错率和延迟分位数。

```csv
backend,language,reference,transcript,speech_end_ms,first_audible_ms,barge_start_ms,speaker_silent_ms
```
