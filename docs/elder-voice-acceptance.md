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

## 固定音频的连续对话与插话

每个后端分别运行「普通话 → 粤语」及「粤语 → 普通话」。输入为 macOS Tingting、Sinji 生成的固定 WAV，按实际时间送入设备节点的 16 kHz 收音边界。两句均以每分钟 152 词生成，两个分句之间额外插入 450 ms 静音。第二轮在首轮播报开始后 400 ms 开口。四次独立会话中，DSH 持久化记录共 8 条普通用户消息、8 条助手公开回复。各轮均只提交一次，首句后的停顿均保留为同一轮。

| 后端 | 输入顺序 | 第一轮／第二轮句尾到设备首包 ms | 第二轮开口至设备 flush ms | 播放终点 |
| --- | --- | --- | ---: | --- |
| Pro5000 | 普 → 粤 | 5125 / 4377 | 183 | 按音频时钟消费的测试端 |
| 百炼 | 普 → 粤 | 5137 / 5669 | 180 | 按音频时钟消费的测试端 |
| Pro5000 | 粤 → 普 | 4126 / 5236 | 237 | Mac 原生 AVAudioEngine，收到第二轮实际播放回调 |
| 百炼 | 粤 → 普 | 5075 / 5611 | 252 | Mac 原生 AVAudioEngine，收到第二轮实际播放回调 |

按 nearest-rank 计算，每格各 2 次。到设备首包的 P50/P95 分别为 Pro5000 普通话 5125/5236 ms、粤语 4126/4377 ms，百炼普通话 5137/5611 ms、粤语 5075/5669 ms。设备停止命令 P95 为 **252 ms**（4 次）。两组原生播放测试逐包检查，第二轮 flush 之后送给播放器的旧轮 PCM 包均为 **0**。这些时间戳取自输入样本和播放器指令边界。

## 两段手机录音的现场结果

测试者使用 Mac 内置麦克风和扬声器，说普通话，在第一段末轮用「讲广东话」切换播报语言。手机独立录下两段室内声音，时长分别为 39.68 秒和 26.03 秒。两次开启沿用同一个 DSH 对话，共收到 5 条用户转写、5 条公开回复，每段发言提交一次。以下时间取自手机录音，以每段录音开头为零点。

| 语音后端 | 发言内容 | 说完（秒） | 听见首句（秒） | 间隔（秒） |
| --- | --- | ---: | ---: | ---: |
| Pro5000 | 孙女来访 | 6.37 | 13.11 | 6.74 |
| Pro5000 | 带来桂花糕 | 20.59 | 25.73 | 5.14 |
| Pro5000 | 要求讲广东话，随后听到粤语回复 | 27.43 | 32.44 | 5.01 |
| 百炼 | 饭时想起老朋友 | 8.52 | 14.14 | 5.62 |
| 百炼 | 想安静地坐一会儿 | 16.80 | 22.43 | 5.63 |

真人句尾到可闻首句的 P50 为 **5.62 秒**，P95 为 **6.74 秒**（5 轮，nearest-rank）。Pro5000 的 P50/P95 为 5.14/6.74 秒（3 轮），百炼为 5.62/5.63 秒（2 轮）。用每句实际播放的 PCM 定位回复，再以手机录音的 20 ms 能量窗确定句尾和可闻起点。

| 打断发言 | 人声起点（秒） | 旧回复静音点（秒） | 声学打断延迟 |
| --- | ---: | ---: | ---: |
| Pro5000，要求讲广东话 | 约 26.72 | 约 27.16 | 约 440 ms |
| 百炼，请求安静 | 约 15.68 | 约 16.09 | 约 410 ms |

两次插话后，旧回复均停止。测试者确认切换粤语时的打断可用，并表示实际延迟可以接受。**本次真人声学打断 P95 约 440 ms，工程目标为 ≤ 300 ms。** 发布版保留这次试讲使用的收音、语音检测和播放配置。

分析时将实际播报波形与手机录音对齐，使用测试者开口前的播放片段估计房间回声，再分辨重叠的人声与扬声器余音。两段回声拟合分别解释约 87% 和 82% 的能量。百炼那次落在原句的音节间隙，静音点约有数十毫秒的标注误差。手机原录音和逐帧声音留在本机。

### 转写与陪伴效果

- 以试讲家庭关系中的「孙女」「她」及书面语「安静地」为参考，Pro5000 的三段普通话出现 2/27 个字符差异（7.4%），百炼的两段出现 1/25（4.0%）。其中「她／他」和「地／的」在录音中同音，另有一处把「孙女」写成「孙你」。两套后端的真人粤语输入 CER 与母语听者自然度评分仍待采样。
- 在真人来访对话中，Agent 记住了桂花糕，却把「孙你」说成「孙子」，下一句又沿用了这个称谓。技能已加入含混亲属称谓的回应示例，先接住来访带来的喜悦，待称谓明确后再沿用。
- 在真人挂念老朋友的对话中，测试者随后说想安静地坐一会儿，Agent 回答「好，我陪你坐一会儿。」录音余下时间保持安静。另两组固定粤语发言得到「好呀，我喺度。你想講嘢嗰陣，我聽你講。」下一轮由测试输入主动开启。

### Mac 声卡与回声

首次真人试讲发现，Mac 语音处理单元给出七个离散声道时，默认混音会把近端收音变为数字零。同一测试信号的 16-bit 峰值在默认混音下为 0，选取近端声道后为 3277。修复后两段手机试讲均产生了转写。安装脚本会用非零测试信号检查实机声道转换。

使用同一台 Mac 的内置扬声器单独播放普通话 5.89 秒和粤语 5.20 秒，同时通过修复后的麦克风路径收音 8.70 秒和 7.89 秒。两段均收到实际播放完成回调，Silero 检出的误触发为 **0/2 段**。真实 DSH 会话也验证了设备结束后重新开启，以及 Gateway 在外部停止后的自动恢复。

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
