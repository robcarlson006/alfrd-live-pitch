import SwiftUI

// MARK: - Formatting (display only; no arithmetic on money)

enum Fmt {
    private static let gbp: NumberFormatter = {
        let f = NumberFormatter()
        f.numberStyle = .decimal
        f.locale = Locale(identifier: "en_GB")
        f.minimumFractionDigits = 2
        f.maximumFractionDigits = 2
        f.roundingMode = .halfUp
        return f
    }()

    /// "3000.00" -> "£3,000.00", "-767.62" -> "-£767.62". Parses via Decimal, never Double.
    static func money(_ raw: String?) -> String {
        guard let raw, let dec = Decimal(string: raw, locale: Locale(identifier: "en_US_POSIX")) else { return "—" }
        let negative = dec < 0
        let magnitude = negative ? -dec : dec
        let body = gbp.string(from: NSDecimalNumber(decimal: magnitude)) ?? raw
        return (negative ? "-£" : "£") + body
    }

    /// Drops a trailing ".00" for headline use: "3000.00" -> "£3,000".
    static func moneyCompact(_ raw: String?) -> String {
        let full = money(raw)
        return full.hasSuffix(".00") ? String(full.dropLast(3)) : full
    }

    static func int(_ value: Int?) -> String {
        guard let value else { return "—" }
        return NumberFormatter.localizedString(from: NSNumber(value: value), number: .decimal)
    }

    static func humanize(_ raw: String?) -> String {
        guard let raw, !raw.isEmpty else { return "—" }
        return raw.replacingOccurrences(of: "_", with: " ").capitalized
    }

    static func shortTime(_ iso: String?) -> String {
        guard let iso else { return "—" }
        let parser = ISO8601DateFormatter()
        guard let date = parser.date(from: iso) else { return iso }
        let out = DateFormatter()
        out.locale = Locale(identifier: "en_GB")
        out.dateFormat = "d MMM HH:mm:ss"
        out.timeZone = TimeZone(identifier: "UTC")
        return out.string(from: date) + " UTC"
    }

    static func lastPath(_ path: String?) -> String {
        guard let path else { return "—" }
        return (path as NSString).lastPathComponent
    }
}

// MARK: - Building blocks

struct Card<Content: View>: View {
    var tone: Tone? = nil
    @ViewBuilder var content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 10) { content }
            .padding(14)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(tone?.background ?? Theme.card)
            .overlay(
                RoundedRectangle(cornerRadius: Theme.radiusLg)
                    .stroke(tone.map { $0.foreground.opacity(0.35) } ?? Theme.hairline, lineWidth: 1)
            )
            .clipShape(RoundedRectangle(cornerRadius: Theme.radiusLg))
    }
}

struct Pill: View {
    let text: String
    var tone: Tone = .neutral

    var body: some View {
        Text(text.uppercased())
            .font(.system(size: 10, weight: .semibold))
            .tracking(0.4)
            .foregroundStyle(tone.foreground)
            .padding(.horizontal, 7)
            .padding(.vertical, 3)
            .background(tone.background)
            .overlay(RoundedRectangle(cornerRadius: Theme.radiusSm).stroke(tone.foreground.opacity(0.25), lineWidth: 1))
            .clipShape(RoundedRectangle(cornerRadius: Theme.radiusSm))
    }
}

struct MoneyText: View {
    let raw: String?
    var font: Font = .body
    var color: Color = Theme.ink

    var body: some View {
        Text(Fmt.money(raw))
            .font(font)
            .monospacedDigit()
            .foregroundStyle(color)
    }
}

struct MonoText: View {
    let text: String
    var size: CGFloat = 12
    var color: Color = Theme.inkSecondary

    var body: some View {
        Text(text)
            .font(.system(size: size, design: .monospaced))
            .foregroundStyle(color)
    }
}

struct SectionLabel: View {
    let text: String
    var body: some View {
        Text(text.uppercased())
            .font(.system(size: 11, weight: .semibold))
            .tracking(0.6)
            .foregroundStyle(Theme.inkMuted)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.top, 6)
    }
}

struct KPICell: View {
    let label: String
    let value: String

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(label)
                .font(.caption)
                .foregroundStyle(Theme.inkMuted)
            Text(value)
                .font(.system(size: 17, weight: .semibold))
                .monospacedDigit()
                .foregroundStyle(Theme.ink)
                .lineLimit(1)
                .minimumScaleFactor(0.7)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

struct KeyValueRow: View {
    let key: String
    let value: String
    var mono: Bool = false
    var tone: Tone? = nil

    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            Text(key)
                .font(.subheadline)
                .foregroundStyle(Theme.inkSecondary)
            Spacer(minLength: 12)
            Group {
                if mono {
                    Text(value).font(.system(.subheadline, design: .monospaced))
                } else {
                    Text(value).font(.subheadline.weight(.medium)).monospacedDigit()
                }
            }
            .foregroundStyle(tone?.foreground ?? Theme.ink)
            .multilineTextAlignment(.trailing)
        }
    }
}

struct RetryBanner: View {
    let message: String
    let retry: () -> Void

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: "exclamationmark.triangle")
                .foregroundStyle(Theme.crimson)
            VStack(alignment: .leading, spacing: 4) {
                Text("CloseOS server unavailable")
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(Theme.crimson)
                Text(message)
                    .font(.footnote)
                    .foregroundStyle(Theme.inkSecondary)
                Text("Change the server from the network icon (top right).")
                    .font(.caption)
                    .foregroundStyle(Theme.inkMuted)
            }
            Spacer()
            Button("Retry", action: retry)
                .font(.subheadline.weight(.semibold))
                .buttonStyle(.bordered)
                .tint(Theme.crimson)
        }
        .padding(12)
        .background(Theme.crimsonTint)
        .overlay(RoundedRectangle(cornerRadius: Theme.radiusLg).stroke(Theme.crimson.opacity(0.3), lineWidth: 1))
        .clipShape(RoundedRectangle(cornerRadius: Theme.radiusLg))
    }
}

struct ActionButton: View {
    let title: String
    var systemImage: String? = nil
    var tone: Tone = .neutral
    var prominent: Bool = false
    var busy: Bool = false
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: 6) {
                if busy {
                    ProgressView().controlSize(.small).tint(prominent ? .white : tone.foreground)
                } else if let systemImage {
                    Image(systemName: systemImage)
                }
                Text(title)
            }
            .font(.subheadline.weight(.semibold))
            .frame(maxWidth: .infinity)
            .padding(.vertical, prominent ? 13 : 9)
            .foregroundStyle(prominent ? Color.white : tone.foreground)
            .background(prominent ? tone.foreground : Theme.card)
            .overlay(
                RoundedRectangle(cornerRadius: Theme.radiusMd)
                    .stroke(prominent ? Color.clear : tone.foreground.opacity(0.4), lineWidth: 1)
            )
            .clipShape(RoundedRectangle(cornerRadius: Theme.radiusMd))
        }
        .buttonStyle(.plain)
        .disabled(busy)
    }
}

/// Shared scaffold: canvas background, nav title, pull-to-refresh, retry banner.
struct Screen<Content: View>: View {
    let title: String
    let error: String?
    let loading: Bool
    let reload: () async -> Void
    @ViewBuilder var content: Content
    @State private var showConnection = false

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 12) {
                    if let error {
                        RetryBanner(message: error) { Task { await reload() } }
                    }
                    if loading && error == nil {
                        ProgressView()
                            .padding(.top, 40)
                    }
                    content
                }
                .frame(maxWidth: .infinity)
                .padding(.horizontal, 16)
                .padding(.bottom, 24)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(Theme.canvas.ignoresSafeArea())
            .refreshable { await reload() }
            .navigationTitle(title)
            .toolbarBackground(Theme.canvas, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button {
                        showConnection = true
                    } label: {
                        Image(systemName: "network")
                    }
                    .tint(error == nil ? Theme.inkSecondary : Theme.crimson)
                    .accessibilityLabel("Server connection")
                }
            }
            .sheet(isPresented: $showConnection) {
                ConnectionSheet { Task { await reload() } }
            }
        }
    }
}
