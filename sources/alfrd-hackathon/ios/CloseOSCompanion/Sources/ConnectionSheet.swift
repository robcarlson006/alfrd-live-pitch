import SwiftUI

/// Lets the user point the app at a different CloseOS server (LAN IP, hotspot, tunnel) without rebuilding.
struct ConnectionSheet: View {
    @Environment(\.dismiss) private var dismiss
    @State private var draft: String = ServerConfig.current
    @State private var testing = false
    @State private var result: (ok: Bool, text: String)?
    var onSaved: () -> Void = {}

    private struct Health: Decodable {
        let status: String?
        let client: String?
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField("http://10.201.91.105:8000", text: $draft)
                        .font(.system(.body, design: .monospaced))
                        .keyboardType(.URL)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                } header: {
                    Text("Server base URL")
                } footer: {
                    Text("Build default: \(ServerConfig.buildDefault). If campus Wi-Fi blocks device-to-device traffic, use a phone hotspot IP or an HTTPS tunnel URL.")
                }

                Section {
                    Button {
                        Task { await test() }
                    } label: {
                        HStack {
                            Text("Test connection")
                            Spacer()
                            if testing { ProgressView() }
                        }
                    }
                    .disabled(testing)
                    if let result {
                        Text(result.text)
                            .font(.system(.footnote, design: .monospaced))
                            .foregroundStyle(result.ok ? Theme.emerald : Theme.crimson)
                    }
                }

                Section {
                    Button("Reset to build default", role: .destructive) {
                        ServerConfig.override = nil
                        draft = ServerConfig.buildDefault
                        result = nil
                    }
                }
            }
            .navigationTitle("Connection")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Save") {
                        if let normalized = ServerConfig.normalize(draft) {
                            ServerConfig.override = normalized == ServerConfig.buildDefault ? nil : normalized
                            onSaved()
                            dismiss()
                        } else {
                            result = (false, "Enter a valid host or URL")
                        }
                    }
                    .fontWeight(.semibold)
                }
            }
        }
    }

    private func test() async {
        guard let normalized = ServerConfig.normalize(draft), let url = URL(string: normalized) else {
            result = (false, "Enter a valid host or URL")
            return
        }
        testing = true
        defer { testing = false }
        do {
            let h = try await APIClient(base: url).get("/api/health", as: Health.self)
            result = (true, "OK · status \(h.status ?? "—") · client \(h.client ?? "—")")
        } catch {
            result = (false, error.localizedDescription)
        }
    }
}
