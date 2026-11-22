import Foundation
import AVFoundation

// Stdin carries playback/flush requests. Stdout is a bounded, in-process pipe to the Dora node.
let writer = DispatchQueue(label: "elder.voice.capture")
let available = DispatchSemaphore(value: 12)
func emit(_ event: [String: Any]) {
    guard let data = try? JSONSerialization.data(withJSONObject: event) else { return }
    var line = data
    line.append(10)
    FileHandle.standardOutput.write(line)
}

func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data((message + "\n").utf8))
    exit(1)
}

if CommandLine.arguments.contains("--probe") {
    let permission = AVCaptureDevice.authorizationStatus(for: .audio)
    emit(["permission": permission.rawValue,
          "input": AVCaptureDevice.default(for: .audio)?.localizedName ?? ""])
    exit(0)
}

let permission = AVCaptureDevice.authorizationStatus(for: .audio)
if permission == .notDetermined {
    let done = DispatchSemaphore(value: 0)
    AVCaptureDevice.requestAccess(for: .audio) { _ in done.signal() }
    guard done.wait(timeout: .now() + 45) == .success else { fail("麦克风授权等待超时") }
}
guard AVCaptureDevice.authorizationStatus(for: .audio) == .authorized else {
    fail("请在系统设置的「隐私与安全性 → 麦克风」中授权启动 DSH 的应用。")
}
if CommandLine.arguments.contains("--authorize") { exit(0) }
let engine = AVAudioEngine()
let player = AVAudioPlayerNode()
let pace = AVAudioUnitTimePitch()
let input = engine.inputNode
do { try input.setVoiceProcessingEnabled(true) } catch { fail("语音回声处理启动失败 \(error)") }
let source = input.outputFormat(forBus: 0)
guard source.sampleRate > 0, source.channelCount > 0,
      let micFormat = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16000,
                                    channels: 1, interleaved: false),
      let playFormat = AVAudioFormat(standardFormatWithSampleRate: 24000, channels: 1),
      let converter = AVAudioConverter(from: source, to: micFormat)
else { fail("请检查 Mac 的默认音频输入和输出设备。") }
// VoiceProcessingIO can expose the near-end stream with a discrete multichannel
// layout. Core Audio's default layout-to-mono matrix can contain only zeros.
converter.channelMap = [0]
if CommandLine.arguments.contains("--check-converter") {
    guard let signal = AVAudioPCMBuffer(pcmFormat: source, frameCapacity: 4800),
          let samples = signal.floatChannelData,
          let output = AVAudioPCMBuffer(pcmFormat: micFormat, frameCapacity: 2048)
    else { fail("无法建立转换器测试音频") }
    signal.frameLength = signal.frameCapacity
    for channel in 0..<Int(source.channelCount) {
        for n in 0..<Int(signal.frameLength) {
            samples[channel][n * signal.stride] = channel == 0 ? 0.1 * sinf(Float(n) * 0.025) : 0
        }
    }
    var supplied = false
    var error: NSError?
    _ = converter.convert(to: output, error: &error) { _, status in
        if supplied { status.pointee = .noDataNow; return nil }
        supplied = true; status.pointee = .haveData; return signal
    }
    guard error == nil, let mono = output.int16ChannelData,
          (0..<Int(output.frameLength)).contains(where: { abs(Int(mono[0][$0])) > 1000 })
    else { fail("近端声道在转换后静音") }
    emit(["channels": Int(source.channelCount), "frames": Int(output.frameLength), "nearEnd": true])
    exit(0)
}
engine.attach(player)
engine.attach(pace)
engine.connect(player, to: pace, format: playFormat)
engine.connect(pace, to: engine.mainMixerNode, format: playFormat)
// VoiceProcessingIO requires the same client format on both sides of its duplex bus.
engine.connect(engine.mainMixerNode, to: engine.outputNode, format: source)
input.installTap(onBus: 0, bufferSize: 512, format: source) { buffer, _ in
    let capacity = AVAudioFrameCount(ceil(Double(buffer.frameLength) * 16000 / source.sampleRate) + 8)
    guard let dest = AVAudioPCMBuffer(pcmFormat: micFormat, frameCapacity: capacity) else { return }
    var supplied = false
    var error: NSError?
    _ = converter.convert(to: dest, error: &error) { _, status in
        if supplied { status.pointee = .noDataNow; return nil }
        supplied = true
        status.pointee = .haveData
        return buffer
    }
    guard error == nil, dest.frameLength > 0, let samples = dest.int16ChannelData,
          available.wait(timeout: .now()) == .success else { return }
    let data = Data(bytes: samples[0], count: Int(dest.frameLength) * 2)
    writer.async {
        emit(["type": "mic", "pcm": data.base64EncodedString()])
        available.signal()
    }
}
do { try engine.start() } catch { fail("音频设备启动失败 \(error)") }
writer.sync { emit(["type": "ready"]) }
while let line = readLine() {
    guard let json = try? JSONSerialization.jsonObject(with: Data(line.utf8)) as? [String: Any],
          let op = json["type"] as? String else { continue }
    if op == "stop" { break }
    if op == "flush" { player.stop(); continue }
    guard op == "play", let b64 = json["pcm"] as? String,
          let pcm = Data(base64Encoded: b64), pcm.count > 0, pcm.count % 2 == 0,
          let buf = AVAudioPCMBuffer(pcmFormat: playFormat, frameCapacity: AVAudioFrameCount(pcm.count / 2)),
          let output = buf.floatChannelData else { continue }
    buf.frameLength = buf.frameCapacity
    pcm.withUnsafeBytes { raw in
        for i in 0..<Int(buf.frameLength) {
            let sample = raw.loadUnaligned(fromByteOffset: i * 2, as: Int16.self)
            output[0][i] = Float(Int16(littleEndian: sample)) / 32768
        }
    }
    let turn = json["turn"] as? Int ?? 0
    pace.rate = Float(max(0.75, min(1.1, json["rate"] as? Double ?? 1.0)))
    let sentence = json["sentence"] as? Int ?? 0
    let last = json["last"] as? Bool == true
    player.scheduleBuffer(buf, completionCallbackType: .dataPlayedBack) { _ in
        if last { writer.async { emit(["type": "played", "turn": turn, "sentence": sentence]) } }
    }
    if !player.isPlaying { player.play() }
}
player.stop()
engine.stop()
input.removeTap(onBus: 0)
