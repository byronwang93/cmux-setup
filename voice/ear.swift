// ear: the microphone and the voice of voice mode. Everything stays on this Mac.
//
// stdin   one JSON command per line:
//   {"cmd":"say","id":"1","text":"..."}   speak (queued)
//   {"cmd":"hush"}                        stop speaking, drop the queue
//   {"cmd":"sound","name":"Tink"}         play a system sound
//   {"cmd":"pause","seconds":1.2}         silence that ends an utterance
//   {"cmd":"words","list":["cmux"]}       words the recogniser should expect
// stdout  one JSON event per line: ready, partial, heard, spoke, error
//
//   ear --file clip.wav   listens to a file at real-time speed instead of the mic (tests)
//   ear --mute            says nothing aloud, but reports "spoke" (tests)
import AVFoundation
import AppKit
import Speech

setvbuf(stdout, nil, _IOLBF, 0)
let outLock = NSLock()
func emit(_ e: [String: Any]) {
  guard let d = try? JSONSerialization.data(withJSONObject: e), let s = String(data: d, encoding: .utf8) else { return }
  outLock.lock(); print(s); outLock.unlock()
}
func fail(_ m: String) -> Never { emit(["event": "error", "message": m]); exit(1) }

let args = CommandLine.arguments
let filePath = args.firstIndex(of: "--file").map { args[$0 + 1] }
let mute = args.contains("--mute")

// MARK: speaking

@MainActor final class Mouth: NSObject, AVSpeechSynthesizerDelegate {
  let synth = AVSpeechSynthesizer()
  var ids: [ObjectIdentifier: String] = [:]
  private(set) var lastEnd = Date.distantPast
  // True while we're audible, plus a moment for the tail to reach the mic.
  var audible: Bool { synth.isSpeaking || Date().timeIntervalSince(lastEnd) < 0.6 }
  lazy var voice: AVSpeechSynthesisVoice? = AVSpeechSynthesisVoice.speechVoices()
    .filter { $0.language == "en-US" && ($0.quality != .default || $0.name == "Samantha") }
    .max { $0.quality.rawValue < $1.quality.rawValue }

  override init() { super.init(); synth.delegate = self }
  func say(_ id: String, _ text: String) {
    if mute { emit(["event": "spoke", "id": id, "finished": true]); return }
    let u = AVSpeechUtterance(string: text)
    u.voice = voice
    ids[ObjectIdentifier(u)] = id
    synth.speak(u)
  }
  func done(_ key: ObjectIdentifier, _ finished: Bool) {
    lastEnd = Date()
    if let id = ids.removeValue(forKey: key) { emit(["event": "spoke", "id": id, "finished": finished]) }
  }
  nonisolated func speechSynthesizer(_ s: AVSpeechSynthesizer, didFinish u: AVSpeechUtterance) {
    let k = ObjectIdentifier(u); Task { @MainActor in self.done(k, true) }
  }
  nonisolated func speechSynthesizer(_ s: AVSpeechSynthesizer, didCancel u: AVSpeechUtterance) {
    let k = ObjectIdentifier(u); Task { @MainActor in self.done(k, false) }
  }
}

// MARK: listening

@MainActor final class Ear {
  let mouth: Mouth
  let analyzer: SpeechAnalyzer
  var transcriber: DictationTranscriber
  let engine = AVAudioEngine()
  var feed: AsyncStream<AnalyzerInput>.Continuation?
  var pause = 1.2
  // The utterance being heard: settled pieces plus the still-changing tail.
  var settled = ""
  var tail = ""
  var lastChange = Date()
  var overlapped = false          // any of it was heard while we were talking
  var cutoff = CMTime.zero        // audio up to here already went out as an utterance
  var latest = CMTime.zero

  init(mouth: Mouth, model: SFSpeechLanguageModel.Configuration?) {
    self.mouth = mouth
    transcriber = DictationTranscriber(
      locale: Locale(identifier: "en-US"),
      contentHints: model.map { [.customizedLanguage(modelConfiguration: $0)] } ?? [],
      transcriptionOptions: [.punctuation], reportingOptions: [.volatileResults, .frequentFinalization, .alternativeTranscriptions],
      attributeOptions: [.audioTimeRange])
    analyzer = SpeechAnalyzer(modules: [transcriber])
  }

  func words(_ list: [String]) async {
    let c = AnalysisContext(); c.contextualStrings[.general] = list
    try? await analyzer.setContext(c)
  }

  func start() async throws {
    if let r = try await AssetInventory.assetInstallationRequest(supporting: [transcriber]) {
      emit(["event": "status", "message": "loading the speech model (the first time can take a minute)"]); try await r.downloadAndInstall()
    }
    guard let format = await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: [transcriber]) else {
      fail("speech recognition isn't available on this Mac")
    }
    let (stream, cont) = AsyncStream<AnalyzerInput>.makeStream()
    feed = cont
    try await analyzer.start(inputSequence: stream)
    Task { await self.readResults() }
    Task { await self.watchForSilence() }
    if let filePath { Task { try await self.playFile(filePath, format) } } else { try listen(format) }
    emit(["event": "ready"])
  }

  func readResults() async {
    do {
      for try await r in transcriber.results {
        let end = r.range.end
        if r.range.start < cutoff { continue }  // the settled copy of an utterance already sent
        var text = String(r.text.characters)
        // The wake word is often the second guess: "hey Mark" with "hey cmux" behind it.
        if settled.isEmpty, !text.lowercased().contains("cmux"),
          let better = r.alternatives.prefix(5).map({ String($0.characters) })
            .first(where: { $0.lowercased().trimmingCharacters(in: .whitespaces).hasPrefix("hey cmux") }) { text = better }
        latest = max(latest, end)
        let before = settled + tail
        if r.isFinal { settled += text; tail = "" } else { tail = text }
        let now = settled + tail
        if now != before {
          lastChange = Date()
          if mouth.audible { overlapped = true }
          emit(["event": "partial", "text": now, "overlap": overlapped])
        }
      }
    } catch { fail("listening stopped: \(error.localizedDescription)") }
  }

  func watchForSilence() async {
    while true {
      try? await Task.sleep(for: .milliseconds(100))
      let text = (settled + tail).trimmingCharacters(in: .whitespacesAndNewlines)
      guard !text.isEmpty, Date().timeIntervalSince(lastChange) > pause else { continue }
      emit(["event": "heard", "text": text, "overlap": overlapped])
      settled = ""; tail = ""; overlapped = false; cutoff = latest
      try? await analyzer.finalize(through: latest)
    }
  }

  func listen(_ format: AVAudioFormat) throws {
    let input = engine.inputNode
    let from = input.outputFormat(forBus: 0)
    guard from.sampleRate > 0, let conv = AVAudioConverter(from: from, to: format) else { fail("no microphone found") }
    let cont = feed!
    input.removeTap(onBus: 0)
    input.installTap(onBus: 0, bufferSize: 4096, format: from) { buf, _ in
      let cap = AVAudioFrameCount(Double(buf.frameLength) * format.sampleRate / from.sampleRate) + 32
      guard let out = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: cap) else { return }
      var used = false
      conv.convert(to: out, error: nil) { _, status in
        if used { status.pointee = .noDataNow; return nil }
        used = true; status.pointee = .haveData; return buf
      }
      if out.frameLength > 0 { cont.yield(AnalyzerInput(buffer: out)) }
    }
    engine.prepare(); try engine.start()
  }

  // AirPods connecting or dropping changes the input device: start again on the new one.
  func watchDevices(_ format: AVAudioFormat) {
    NotificationCenter.default.addObserver(forName: .AVAudioEngineConfigurationChange, object: engine, queue: .main) { _ in
      Task { @MainActor in
        try? await Task.sleep(for: .milliseconds(500))
        self.engine.stop()
        do { try self.listen(format); emit(["event": "status", "message": "microphone changed"]) }
        catch { fail("the microphone went away") }
      }
    }
  }

  func playFile(_ path: String, _ format: AVAudioFormat) async throws {
    let f = try AVAudioFile(forReading: URL(fileURLWithPath: path), commonFormat: format.commonFormat, interleaved: format.isInterleaved)
    guard f.processingFormat.sampleRate == format.sampleRate else { fail("test clip must be \(format.sampleRate) Hz") }
    let chunk = AVAudioFrameCount(format.sampleRate / 10)
    while f.framePosition < f.length {
      let b = AVAudioPCMBuffer(pcmFormat: f.processingFormat, frameCapacity: chunk)!
      try f.read(into: b, frameCount: chunk)
      feed?.yield(AnalyzerInput(buffer: b))
      try await Task.sleep(for: .milliseconds(100))
    }
    for _ in 0..<30 {
      let b = AVAudioPCMBuffer(pcmFormat: f.processingFormat, frameCapacity: chunk)!; b.frameLength = chunk
      feed?.yield(AnalyzerInput(buffer: b)); try await Task.sleep(for: .milliseconds(100))
    }
    emit(["event": "end"]); exit(0)
  }
}

// MARK: the word "cmux"

// Teaches the recogniser how "cmux" sounds; otherwise it hears "see Mark". Built once
// and kept in ~/Library/Caches/cmux-voice.
func cmuxModel() async -> SFSpeechLanguageModel.Configuration? {
  let dir = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask)[0].appending(path: "cmux-voice/v1")
  let asset = dir.appending(path: "words.bin")
  let config = SFSpeechLanguageModel.Configuration(languageModel: dir.appending(path: "lm"), vocabulary: dir.appending(path: "vocab"))
  if FileManager.default.fileExists(atPath: dir.appending(path: "lm").path) { return config }
  do {
    try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    let data = SFCustomLanguageModelData(locale: Locale(identifier: "en_US"), identifier: "cmux-voice", version: "1") {
      SFCustomLanguageModelData.CustomPronunciation(grapheme: "cmux", phonemes: ["s i m V k s"])
      SFCustomLanguageModelData.PhraseCount(phrase: "hey cmux", count: 2000)
      for next in ["read", "tell", "go to", "repeat that", "stop", "list my tabs", "what needs me", "new tab", "compact this", "send"] {
        SFCustomLanguageModelData.PhraseCount(phrase: "hey cmux \(next)", count: 500)
      }
    }
    try await data.export(to: asset)
    try await SFSpeechLanguageModel.prepareCustomLanguageModel(for: asset, configuration: config)
    return config
  } catch {
    emit(["event": "status", "message": "couldn't teach the recogniser the word cmux: \(error.localizedDescription)"])
    return nil
  }
}

// MARK: main

let awake = ProcessInfo.processInfo.beginActivity(options: [.userInitiated, .idleSystemSleepDisabled], reason: "cmux voice mode")
Task { @MainActor in
  let mouth = Mouth(), ear = Ear(mouth: mouth, model: await cmuxModel())
  if filePath == nil, await !AVCaptureDevice.requestAccess(for: .audio) {
    fail("cmux isn't allowed to use the microphone. Turn it on in System Settings, Privacy and Security, Microphone.")
  }
  do {
    try await ear.start()
    if filePath == nil, let f = await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: [ear.transcriber]) { ear.watchDevices(f) }
  } catch { fail("couldn't start listening: \(error.localizedDescription)") }

  let lines = AsyncStream<String> { c in
    Thread.detachNewThread { while let l = readLine() { c.yield(l) }; c.finish() }
  }
  for await line in lines {
    guard let d = line.data(using: .utf8), let o = try? JSONSerialization.jsonObject(with: d) as? [String: Any] else { continue }
    switch o["cmd"] as? String {
    case "say": mouth.say(o["id"] as? String ?? "", o["text"] as? String ?? "")
    case "hush": mouth.synth.stopSpeaking(at: .immediate)
    case "sound": if !mute { let s = NSSound(named: o["name"] as? String ?? "Tink"); s?.stop(); s?.play() }
    case "pause": ear.pause = o["seconds"] as? Double ?? 1.2
    case "words": await ear.words(o["list"] as? [String] ?? [])
    default: break
    }
  }
  if filePath == nil { exit(0) }  // the controller went away
}
RunLoop.main.run()
