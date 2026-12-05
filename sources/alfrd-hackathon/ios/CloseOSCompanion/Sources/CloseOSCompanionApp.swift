import SwiftUI

@main
struct CloseOSCompanionApp: App {
    var body: some Scene {
        WindowGroup {
            RootView()
                .preferredColorScheme(.light)
        }
    }
}

struct RootView: View {
    @State private var tab: Int

    init() {
        // Allow `-tab N` launch argument for scripted screenshots.
        let args = ProcessInfo.processInfo.arguments
        if let i = args.firstIndex(of: "-tab"), i + 1 < args.count, let n = Int(args[i + 1]) {
            _tab = State(initialValue: n)
        } else {
            _tab = State(initialValue: 0)
        }
    }

    var body: some View {
        TabView(selection: $tab) {
            MondayView()
                .tabItem { Label("Monday", systemImage: "calendar") }
                .tag(0)
            ApproveView()
                .tabItem { Label("Approve", systemImage: "checkmark.circle") }
                .tag(1)
            ShieldView()
                .tabItem { Label("Shield", systemImage: "shield") }
                .tag(2)
            SignOffView()
                .tabItem { Label("Sign Off", systemImage: "signature") }
                .tag(3)
            VoiceCallView()
                .tabItem { Label("Voice", systemImage: "waveform.circle") }
                .tag(4)
        }
        .tint(Theme.emerald)
    }
}
