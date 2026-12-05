import SwiftUI

/// FinOps design tokens mirrored from templates/fintech-tokens.css.
enum Theme {
    static let canvas = Color(hex: 0xF8F9FA)
    static let card = Color(hex: 0xFFFFFF)
    static let hairline = Color(hex: 0xE5E7EB)
    static let ink = Color(hex: 0x111827)
    static let inkSecondary = Color(hex: 0x4B5563)
    static let inkMuted = Color(hex: 0x6B7280)

    static let emerald = Color(hex: 0x0F766E)
    static let amber = Color(hex: 0xB45309)
    static let crimson = Color(hex: 0xB91C1C)

    static let emeraldTint = Color(hex: 0xECFDF5)
    static let amberTint = Color(hex: 0xFFFBEB)
    static let crimsonTint = Color(hex: 0xFEF2F2)
    static let subtleTint = Color(hex: 0xF3F4F6)

    static let radiusSm: CGFloat = 4
    static let radiusMd: CGFloat = 6
    static let radiusLg: CGFloat = 8
}

extension Color {
    init(hex: UInt32) {
        self.init(
            .sRGB,
            red: Double((hex >> 16) & 0xFF) / 255,
            green: Double((hex >> 8) & 0xFF) / 255,
            blue: Double(hex & 0xFF) / 255,
            opacity: 1
        )
    }
}

enum Tone {
    case positive, warning, critical, neutral

    var foreground: Color {
        switch self {
        case .positive: return Theme.emerald
        case .warning: return Theme.amber
        case .critical: return Theme.crimson
        case .neutral: return Theme.inkSecondary
        }
    }

    var background: Color {
        switch self {
        case .positive: return Theme.emeraldTint
        case .warning: return Theme.amberTint
        case .critical: return Theme.crimsonTint
        case .neutral: return Theme.subtleTint
        }
    }

    /// Map backend severity / risk / status strings to a semantic tone.
    static func from(_ raw: String?) -> Tone {
        switch (raw ?? "").lowercased() {
        case "critical", "blocked", "quarantined", "high", "flagged", "overdue", "error", "failed":
            return .critical
        case "medium", "review", "open", "warning", "due_soon", "pending", "pending_partner_signoff", "chase", "chased":
            return .warning
        case "low", "matched", "verified", "approved", "auto_resolved", "resolved", "signed_off", "ok", "clear":
            return .positive
        default:
            return .neutral
        }
    }
}
