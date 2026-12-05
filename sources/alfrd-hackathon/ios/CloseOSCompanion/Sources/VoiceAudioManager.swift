import AVFoundation
import Foundation

@MainActor
final class VoiceAudioManager: NSObject, ObservableObject {
    @Published private(set) var isRecording = false
    @Published private(set) var isSpeaking = false
    @Published private(set) var playbackError: String?

    private var session: AVAudioSession?
    private var recorder: AVAudioRecorder?
    private var player: AVAudioPlayer?

    func startRecording() async throws {
        guard await AVAudioApplication.requestRecordPermission() else {
            throw AudioError.microphoneDenied
        }
        try Task.checkCancellation()
        stopPlayback()
        try activate()
        let file = FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString).appendingPathExtension("m4a")
        do {
            let recording = try AVAudioRecorder(url: file, settings: [
                AVFormatIDKey: kAudioFormatMPEG4AAC,
                AVSampleRateKey: 16_000,
                AVNumberOfChannelsKey: 1,
                AVEncoderAudioQualityKey: AVAudioQuality.high.rawValue
            ])
            guard recording.record() else { throw AudioError.cannotRecord }
            recorder = recording
            isRecording = true
        } catch {
            try? FileManager.default.removeItem(at: file)
            deactivate()
            throw error
        }
    }

    func finishRecording() throws -> Data {
        guard let recorder else { throw AudioError.cannotRecord }
        let duration = recorder.currentTime
        recorder.stop()
        self.recorder = nil
        isRecording = false
        deactivate()
        defer { try? FileManager.default.removeItem(at: recorder.url) }
        guard duration >= 0.25 else { throw AudioError.recordingTooShort }
        let data = try Data(contentsOf: recorder.url)
        guard !data.isEmpty else { throw AudioError.cannotRecord }
        return data
    }

    func cancelRecording() {
        guard let recorder else { return }
        recorder.stop()
        try? FileManager.default.removeItem(at: recorder.url)
        self.recorder = nil
        isRecording = false
        deactivate()
    }

    func playMP3(base64: String) throws {
        guard let bytes = Data(base64Encoded: base64), !bytes.isEmpty else {
            throw AudioError.invalidAudio
        }
        stopPlayback()
        playbackError = nil
        try activate()
        do {
            let playback = try AVAudioPlayer(data: bytes, fileTypeHint: AVFileType.mp3.rawValue)
            playback.delegate = self
            guard playback.play() else { throw AudioError.cannotPlay }
            player = playback
            isSpeaking = true
        } catch {
            deactivate()
            throw error
        }
    }

    func stopPlayback() {
        guard let player else { return }
        self.player = nil
        player.stop()
        isSpeaking = false
        deactivate()
    }

    private func activate() throws {
        let audioSession = AVAudioSession.sharedInstance()
        try audioSession.setCategory(.playAndRecord, mode: .default, options: [.defaultToSpeaker])
        try audioSession.setActive(true)
        session = audioSession
    }

    private func deactivate() {
        if let session {
            try? session.setActive(false, options: .notifyOthersOnDeactivation)
            self.session = nil
        }
    }

    private func finishPlayback(_ identity: ObjectIdentifier, successful: Bool) {
        guard let player, ObjectIdentifier(player) == identity else { return }
        stopPlayback()
        if !successful { playbackError = AudioError.cannotPlay.localizedDescription }
    }

    private enum AudioError: LocalizedError {
        case microphoneDenied, cannotRecord, recordingTooShort, invalidAudio, cannotPlay

        var errorDescription: String? {
            switch self {
            case .microphoneDenied: return "Allow microphone access in Settings to record a question."
            case .cannotRecord: return "CloseOS could not record this question."
            case .recordingTooShort: return "Speak for a moment before sending your question."
            case .invalidAudio: return "CloseOS received invalid audio."
            case .cannotPlay: return "CloseOS could not play this audio."
            }
        }
    }
}

extension VoiceAudioManager: AVAudioPlayerDelegate {
    nonisolated func audioPlayerDidFinishPlaying(_ player: AVAudioPlayer, successfully flag: Bool) {
        let identity = ObjectIdentifier(player)
        Task { @MainActor [weak self] in self?.finishPlayback(identity, successful: flag) }
    }

    nonisolated func audioPlayerDecodeErrorDidOccur(_ player: AVAudioPlayer, error: Error?) {
        let identity = ObjectIdentifier(player)
        Task { @MainActor [weak self] in self?.finishPlayback(identity, successful: false) }
    }
}
