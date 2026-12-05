import AVFoundation
import SwiftUI

@MainActor
struct VoiceCallView: View {
    @StateObject private var audio = VoiceAudioManager()
    @Environment(\.scenePhase) private var scenePhase
    @FocusState private var pinFocused: Bool
    @State private var pin = ""
    @State private var session: VoiceSessionResponse?
    @State private var callAPI: APIClient?
    @State private var scope = VoiceScope(clientID: "larkhall", period: "Q3")
    @State private var operation: Task<Void, Never>?
    @State private var turns: [Turn] = []
    @State private var failure: String?
    @State private var audioNotice: String?

    private let caller = "fiona@keane-keith"
    private let quickAsks = [
        (label: "Larkhall briefing", question: "Give me the Larkhall Q3 briefing."),
        (label: "Why isn't it ready?", question: "Why isn't Larkhall Q3 ready?"),
        (label: "Box 5 provenance", question: "Trace Box 5 for Larkhall Q3."),
        (label: "Mark Larkhall ready", question: "Mark Larkhall ready")
    ]

    private enum Phase: String {
        case idle = "Idle", listening = "Listening", processing = "Processing"
        case speaking = "Speaking", error = "Error"

        var tone: Tone {
            switch self {
            case .idle: return .neutral
            case .listening, .speaking: return .positive
            case .processing: return .warning
            case .error: return .critical
            }
        }
    }

    private struct Turn: Identifiable {
        let id = UUID()
        let speaker: String
        let text: String
        var reply: VoiceQueryResponse?
    }

    private var phase: Phase {
        if failure != nil { return .error }
        if audio.isRecording { return .listening }
        if operation != nil { return .processing }
        if audio.isSpeaking { return .speaking }
        return .idle
    }

    private var canAsk: Bool { session != nil && operation == nil && !audio.isRecording }
    private var clientLabel: String {
        if scope.clientID == "larkhall" { return "Larkhall Coffee Roasters" }
        return scope.clientID.map { Fmt.humanize($0) } ?? "No client selected"
    }

    private var scopeLabel: String { [clientLabel, scope.period].compactMap { $0 }.joined(separator: " · ") }

    var body: some View {
        NavigationStack {
            ScrollViewReader { scroll in
                ScrollView {
                    VStack(alignment: .leading, spacing: 12) {
                        callHeader
                        if session == nil { unlockCard }
                        controls
                        if let failure {
                            Card(tone: .critical) {
                                Label(failure, systemImage: "exclamationmark.circle")
                                    .font(.footnote)
                                    .foregroundStyle(Theme.crimson)
                            }
                            .accessibilityIdentifier("voice-error")
                        }
                        transcript
                        Color.clear.frame(height: 1).id("transcript-end")
                    }
                    .padding(16)
                }
                .scrollDismissesKeyboard(.interactively)
                .onChange(of: turns.count) { _, count in
                    if count > 0 { scroll.scrollTo("transcript-end", anchor: .bottom) }
                }
            }
            .navigationTitle("Call CloseOS")
            .navigationBarTitleDisplayMode(.inline)
            .foregroundStyle(Theme.ink)
            .background(Theme.canvas)
        }
        .onDisappear { endCall() }
        .onChange(of: scenePhase) { _, value in
            if value == .background { endCall() }
        }
        .onChange(of: audio.playbackError) { _, error in
            if let error { failure = error }
        }
        .onReceive(NotificationCenter.default.publisher(for: AVAudioSession.interruptionNotification)) { note in
            guard note.userInfo?[AVAudioSessionInterruptionTypeKey] as? UInt == AVAudioSession.InterruptionType.began.rawValue,
                  audio.isRecording || audio.isSpeaking else { return }
            audio.cancelRecording()
            audio.stopPlayback()
            failure = "Audio was interrupted. Start again when you’re ready."
        }
    }

    private var callHeader: some View {
        Card {
            HStack(alignment: .center) {
                VStack(alignment: .leading, spacing: 6) {
                    Pill(text: phase.rawValue, tone: phase.tone)
                        .accessibilityIdentifier("voice-phase")
                    Text(scopeLabel)
                        .font(.system(.caption, design: .monospaced))
                        .foregroundStyle(Theme.inkSecondary)
                        .padding(.horizontal, 7)
                        .padding(.vertical, 4)
                        .background(Theme.subtleTint, in: RoundedRectangle(cornerRadius: Theme.radiusSm))
                        .accessibilityLabel("Active scope, \(scopeLabel)")
                }
                Spacer(minLength: 8)
                Button("End Call", role: .destructive, action: endCall)
                    .font(.subheadline.weight(.semibold))
                    .tint(Theme.crimson)
                    .buttonStyle(.bordered)
                    .disabled(session == nil && operation == nil && !audio.isRecording && !audio.isSpeaking && turns.isEmpty)
            }
        }
    }

    private var unlockCard: some View {
        Card {
            Label("Partner PIN", systemImage: "lock.shield")
                .font(.subheadline.weight(.semibold))
            Text(caller)
                .font(.system(.caption, design: .monospaced))
                .foregroundStyle(Theme.inkSecondary)
            HStack(spacing: 10) {
                SecureField("2468", text: $pin)
                    .keyboardType(.numberPad)
                    .font(.system(.body, design: .monospaced))
                    .padding(10)
                    .background(Theme.subtleTint, in: RoundedRectangle(cornerRadius: Theme.radiusMd))
                    .accessibilityLabel("Four digit partner PIN")
                    .accessibilityIdentifier("voice-pin")
                    .focused($pinFocused)
                    .onChange(of: pin) { _, value in
                        let digits = String(value.filter { "0123456789".contains($0) }.prefix(4))
                        if pin != digits { pin = digits }
                    }
                Button("Unlock", action: unlock)
                    .buttonStyle(.borderedProminent)
                    .tint(Theme.emerald)
                    .disabled(pin.count != 4 || operation != nil)
            }
        }
    }

    private var controls: some View {
        Card {
            HStack(spacing: 8) {
                Button(action: morningBriefing) {
                    Label("Play Morning Briefing", systemImage: "play.circle")
                        .frame(maxWidth: .infinity, minHeight: 28)
                }
                .buttonStyle(.bordered)
                .tint(Theme.emerald)
                .disabled(operation != nil || audio.isRecording)

                if audio.isSpeaking {
                    Button("Stop Audio", action: audio.stopPlayback)
                        .buttonStyle(.bordered)
                        .tint(Theme.inkSecondary)
                }
            }
            Button(action: toggleMicrophone) {
                Label(audio.isRecording ? "Send Recording" : "Tap to Record",
                      systemImage: audio.isRecording ? "stop.circle.fill" : "mic.fill")
                    .frame(maxWidth: .infinity, minHeight: 34)
            }
            .buttonStyle(.borderedProminent)
            .tint(audio.isRecording ? Theme.crimson : Theme.emerald)
            .disabled(session == nil || operation != nil)
            .accessibilityIdentifier("voice-microphone")
            .accessibilityHint(audio.isRecording ? "Stops recording and submits your question." : "Starts recording a question.")
            if session == nil {
                Text("Unlock to ask questions by voice or use a quick ask.")
                    .font(.caption)
                    .foregroundStyle(Theme.inkSecondary)
            }
            if let audioNotice {
                Text(audioNotice)
                    .font(.caption)
                    .foregroundStyle(Theme.inkSecondary)
            }
            Text("Quick asks").font(.subheadline.weight(.semibold))
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 137), spacing: 8)], alignment: .leading, spacing: 8) {
                ForEach(Array(quickAsks.enumerated()), id: \.offset) { _, prompt in
                    Button { ask(prompt.question) } label: {
                        Text(prompt.label).frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .font(.footnote.monospacedDigit())
                    .buttonStyle(.bordered)
                    .tint(Theme.ink)
                    .disabled(!canAsk)
                }
            }
        }
    }

    private var transcript: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Transcript").font(.headline).accessibilityAddTraits(.isHeader)
            if turns.isEmpty {
                Card {
                    Text("Briefings and answers appear here.")
                        .font(.footnote)
                        .foregroundStyle(Theme.inkSecondary)
                }
            }
            ForEach(turns) { turn in
                Card {
                    Pill(text: turn.speaker, tone: turn.reply != nil || turn.speaker == "ASSURE" ? .positive : .neutral)
                    Text(turn.text).font(.subheadline).monospacedDigit()
                    if let reply = turn.reply {
                        if !reply.facts.isEmpty { factPills(reply.facts) }
                        if !reply.findingRefs.isEmpty { references("Findings", reply.findingRefs) }
                        if !reply.evidenceRefs.isEmpty { references("Evidence", reply.evidenceRefs.map(\.display)) }
                        ForEach(Array((reply.uncertainties ?? []).enumerated()), id: \.offset) { _, uncertainty in
                            Text(uncertainty).font(.caption).foregroundStyle(Theme.inkSecondary)
                        }
                        if let followUp = reply.suggestedFollowUp, !followUp.isEmpty {
                            Button { ask(followUp) } label: {
                                Label(followUp, systemImage: "arrow.turn.down.right")
                                    .font(.footnote.weight(.semibold))
                                    .multilineTextAlignment(.leading)
                            }
                            .tint(Theme.emerald)
                            .disabled(!canAsk)
                        }
                    }
                }
            }
        }
    }

    private func factPills(_ facts: [VoiceFact]) -> some View {
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 132), alignment: .leading)], alignment: .leading, spacing: 6) {
            ForEach(Array(facts.enumerated()), id: \.offset) { _, fact in
                VStack(alignment: .leading, spacing: 3) {
                    Text(fact.label).font(.caption2).foregroundStyle(Theme.inkSecondary)
                    Text(fact.value.display).font(.system(.caption, design: .monospaced).weight(.semibold))
                    if let source = fact.source {
                        Text(source).font(.system(.caption2, design: .monospaced)).foregroundStyle(Theme.inkMuted)
                    }
                }
                .padding(6)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(Theme.subtleTint, in: RoundedRectangle(cornerRadius: Theme.radiusSm))
            }
        }
        .accessibilityLabel("Deterministic facts")
    }

    private func references(_ label: String, _ refs: [String]) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(label).font(.caption.weight(.semibold)).foregroundStyle(Theme.inkSecondary)
            ScrollView(.horizontal) {
                HStack(spacing: 6) {
                    ForEach(Array(refs.enumerated()), id: \.offset) { _, ref in
                        Text(ref)
                            .font(.system(.caption2, design: .monospaced))
                            .padding(5)
                            .background(Theme.subtleTint, in: RoundedRectangle(cornerRadius: Theme.radiusSm))
                    }
                }
            }
        }
    }

    private func unlock() {
        guard pin.count == 4, operation == nil else { return }
        pinFocused = false
        let api = APIClient(base: APIClient.shared.baseURL)
        let credentials = ["caller_id": caller, "pin": pin, "channel": "ios"]
        pin = ""
        perform {
            let opened = try await api.post("/api/voice/sessions", body: credentials, as: VoiceSessionResponse.self)
            try Task.checkCancellation()
            session = opened
            callAPI = api
            if let openedScope = opened.activeScope { scope = openedScope }
        }
    }

    private func morningBriefing() {
        guard operation == nil, !audio.isRecording else { return }
        let api = callAPI ?? .shared
        let token = session?.token
        perform {
            let reply = try await api.post("/api/voice/briefing", bearerToken: token, as: VoiceBriefingResponse.self)
            try Task.checkCancellation()
            turns.append(Turn(speaker: "ASSURE", text: reply.script))
            try speak(reply.audioBase64)
        }
    }

    private func ask(_ question: String) {
        guard canAsk, let session, let callAPI else { return }
        let fields = queryFields(session)
        perform {
            let requested = fields.merging(["transcript": question]) { _, new in new }
            let reply = try await callAPI.post(
                "/api/voice/query", body: requested, bearerToken: session.token, as: VoiceQueryResponse.self
            )
            try receive(reply, for: session, fallbackQuestion: question)
        }
    }

    private func toggleMicrophone() {
        guard operation == nil, let session, let callAPI else { return }
        if audio.isRecording {
            let fields = queryFields(session)
            perform {
                let recording = try audio.finishRecording()
                let reply = try await callAPI.postMultipart(
                    path: "/api/voice/ask", fields: fields, fileField: "audio",
                    filename: "question.m4a", mimeType: "audio/mp4", fileData: recording,
                    bearerToken: session.token, as: VoiceQueryResponse.self
                )
                try receive(reply, for: session, fallbackQuestion: "Voice question")
            }
        } else {
            perform { try await audio.startRecording() }
        }
    }

    private func queryFields(_ session: VoiceSessionResponse) -> [String: String] {
        ["session_id": session.sessionID, "client_id": scope.clientID, "period": scope.period].compactMapValues { $0 }
    }

    private func receive(_ reply: VoiceQueryResponse, for opened: VoiceSessionResponse, fallbackQuestion: String) throws {
        try Task.checkCancellation()
        guard reply.sessionID == opened.sessionID else {
            throw APIError.decoding("The answer belongs to a different voice session.")
        }
        scope = VoiceScope(clientID: reply.scope.clientID ?? scope.clientID, period: reply.scope.period ?? scope.period)
        turns.append(Turn(speaker: "Caller", text: reply.transcript.isEmpty ? fallbackQuestion : reply.transcript))
        turns.append(Turn(speaker: "ASSURE", text: reply.answerText, reply: reply))
        try speak(reply.speech?.audioBase64 ?? reply.audioBase64)
    }

    private func speak(_ base64: String?) throws {
        guard let base64, !base64.isEmpty else {
            audioNotice = "Audio is unavailable for this response. The transcript is below."
            return
        }
        try audio.playMP3(base64: base64)
    }

    private func perform(_ work: @escaping @MainActor () async throws -> Void) {
        guard operation == nil else { return }
        audio.stopPlayback()
        failure = nil
        audioNotice = nil
        operation = Task {
            defer {
                if !Task.isCancelled { operation = nil }
            }
            do {
                try await work()
            } catch {
                guard !Task.isCancelled else { return }
                switch error {
                case APIError.http(401, _) where session != nil:
                    session = nil
                    callAPI = nil
                    turns = []
                    scope = VoiceScope(clientID: "larkhall", period: "Q3")
                    failure = "Your voice session expired. Unlock to start again."
                case APIError.http(401, _) where session == nil,
                     APIError.http(403, _) where session == nil:
                    failure = "Partner access was declined. Check your PIN and try again."
                case APIError.http(404, let path) where path.hasPrefix("/api/voice/") && path != "/api/voice/briefing":
                    failure = "Interactive voice is unavailable on this server."
                default:
                    failure = error.localizedDescription
                }
            }
        }
    }

    private func endCall() {
        let opened = session
        let api = callAPI
        operation?.cancel()
        operation = nil
        audio.cancelRecording()
        audio.stopPlayback()
        session = nil
        callAPI = nil
        scope = VoiceScope(clientID: "larkhall", period: "Q3")
        pin = ""
        pinFocused = false
        turns = []
        failure = nil
        audioNotice = nil
        if let opened, let api,
           !opened.sessionID.isEmpty,
           opened.sessionID.range(of: "^[A-Za-z0-9_-]+$", options: .regularExpression) != nil {
            Task {
                // Clear local credentials immediately even if the server is unreachable.
                _ = try? await api.post(
                    "/api/voice/sessions/\(opened.sessionID)/end", bearerToken: opened.token, as: VoiceEndResponse.self
                )
            }
        }
    }

    private struct VoiceEndResponse: Decodable {}
}
