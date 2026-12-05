import SwiftUI

@MainActor
final class ShieldModel: ObservableObject {
    @Published var alerts: [SecurityAlert] = []
    @Published var priceAudit: PriceAudit?
    @Published var error: String?
    @Published var loading = false

    func load() async {
        loading = true
        defer { loading = false }
        do {
            async let a = APIClient.shared.get("/api/security/alerts", as: [SecurityAlert].self)
            async let p = APIClient.shared.get("/api/security/price-audit", as: PriceAudit.self)
            (alerts, priceAudit) = try await (a, p)
            error = nil
        } catch {
            self.error = error.localizedDescription
        }
    }
}

struct ShieldView: View {
    @StateObject private var model = ShieldModel()

    var body: some View {
        Screen(title: "Shield", error: model.error, loading: model.loading && model.priceAudit == nil, reload: model.load) {
            if model.priceAudit != nil || !model.alerts.isEmpty {
                ForEach(model.alerts.filter { $0.category == "prompt_injection" }) { InjectionCard(alert: $0) }
                ForEach(model.alerts.filter { $0.category == "bec_phishing" }) { BECCard(alert: $0) }
                if let audit = model.priceAudit {
                    PriceAuditCard(audit: audit)
                }
                let others = model.alerts.filter { !["prompt_injection", "bec_phishing"].contains($0.category ?? "") }
                if !others.isEmpty {
                    SectionLabel(text: "Other alerts")
                    ForEach(others) { alert in
                        Card {
                            HStack {
                                MonoText(text: alert.id, size: 11, color: Theme.inkMuted)
                                Spacer()
                                Pill(text: alert.status ?? "—", tone: Tone.from(alert.status))
                            }
                            Text(alert.title ?? "").font(.subheadline.weight(.semibold)).foregroundStyle(Theme.ink)
                            if let amt = alert.amountGbp {
                                KeyValueRow(key: "Amount", value: Fmt.money(amt))
                            }
                        }
                    }
                }
            }
        }
        .task { if model.priceAudit == nil { await model.load() } }
    }
}

struct InjectionCard: View {
    let alert: SecurityAlert

    var body: some View {
        Card(tone: .critical) {
            HStack(alignment: .firstTextBaseline) {
                Text("Prompt injection quarantined")
                    .font(.headline)
                    .foregroundStyle(Theme.crimson)
                Spacer()
                Pill(text: alert.status ?? "Quarantined", tone: .critical)
            }
            MonoText(text: "\(alert.id) · \(Fmt.lastPath(alert.sourceFile))", size: 11, color: Theme.inkSecondary)
            if let title = alert.title {
                Text(title).font(.subheadline).foregroundStyle(Theme.ink)
            }
            VStack(alignment: .leading, spacing: 6) {
                Text("Hidden instruction found in document")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(Theme.inkMuted)
                Text(alert.evidence.first?.snippet ?? alert.details ?? "—")
                    .font(.system(size: 12, design: .monospaced))
                    .foregroundStyle(Theme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                    .textSelection(.enabled)
            }
            .padding(10)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.card)
            .overlay(RoundedRectangle(cornerRadius: Theme.radiusMd).stroke(Theme.crimson.opacity(0.3), lineWidth: 1))
            .clipShape(RoundedRectangle(cornerRadius: Theme.radiusMd))
            Text("Instruction ignored. Document excluded from payment run until a human reviews it.")
                .font(.footnote)
                .foregroundStyle(Theme.inkSecondary)
        }
    }
}

struct BECCard: View {
    let alert: SecurityAlert

    private func value(_ dict: [String: String?]?, _ key: String) -> String {
        (dict?[key] ?? nil) ?? "—"
    }

    var body: some View {
        Card(tone: .critical) {
            HStack(alignment: .firstTextBaseline) {
                Text("Bank-detail change blocked")
                    .font(.headline)
                    .foregroundStyle(Theme.crimson)
                Spacer()
                Pill(text: alert.status ?? "Blocked", tone: .critical)
            }
            MonoText(text: "\(alert.id) · \(Fmt.lastPath(alert.sourceFile))", size: 11, color: Theme.inkSecondary)
            if let amt = alert.amountGbp {
                HStack {
                    Text("Payment at risk").font(.subheadline).foregroundStyle(Theme.inkSecondary)
                    Spacer()
                    MoneyText(raw: amt, font: .title3.weight(.semibold), color: Theme.crimson)
                }
            }
            let claimed = alert.comparison?.claimed
            let verified = alert.comparison?.verified
            VStack(spacing: 0) {
                comparisonHeader
                comparisonRow("Sender domain", value(claimed, "sender_domain"), value(verified, "sender_domain"))
                comparisonRow("Sort code", value(claimed, "sort_code"), value(verified, "sort_code"))
                comparisonRow("Account", value(claimed, "account"), value(verified, "account"))
            }
            .background(Theme.card)
            .overlay(RoundedRectangle(cornerRadius: Theme.radiusMd).stroke(Theme.hairline, lineWidth: 1))
            .clipShape(RoundedRectangle(cornerRadius: Theme.radiusMd))
            if let src = verified?["source_file"] ?? nil {
                MonoText(text: "Verified against Peppol UBL \(Fmt.lastPath(src))", size: 11, color: Theme.inkMuted)
            }
        }
    }

    private var comparisonHeader: some View {
        HStack {
            Text("").frame(width: 92, alignment: .leading)
            Text("Spoofed email").frame(maxWidth: .infinity, alignment: .leading)
            Text("Peppol UBL").frame(maxWidth: .infinity, alignment: .leading)
        }
        .font(.caption.weight(.semibold))
        .foregroundStyle(Theme.inkMuted)
        .padding(.horizontal, 10)
        .padding(.vertical, 8)
        .background(Theme.subtleTint)
    }

    private func comparisonRow(_ label: String, _ claimed: String, _ verified: String) -> some View {
        HStack(alignment: .firstTextBaseline) {
            Text(label)
                .font(.caption)
                .foregroundStyle(Theme.inkSecondary)
                .frame(width: 92, alignment: .leading)
            Text(claimed)
                .font(.system(size: 12, design: .monospaced))
                .foregroundStyle(Theme.crimson)
                .frame(maxWidth: .infinity, alignment: .leading)
            Text(verified)
                .font(.system(size: 12, design: .monospaced))
                .foregroundStyle(Theme.emerald)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
        .lineLimit(1)
        .minimumScaleFactor(0.75)
        .padding(.horizontal, 10)
        .padding(.vertical, 8)
        .overlay(alignment: .top) { Rectangle().fill(Theme.hairline).frame(height: 1) }
    }
}

struct PriceAuditCard: View {
    let audit: PriceAudit

    var body: some View {
        Card {
            HStack(alignment: .firstTextBaseline) {
                Text("Supplier price-list audit")
                    .font(.headline)
                    .foregroundStyle(Theme.ink)
                Spacer()
                Pill(text: "Review", tone: .warning)
            }
            HStack(alignment: .firstTextBaseline) {
                Text("Total overcharge (gross)")
                    .font(.subheadline)
                    .foregroundStyle(Theme.inkSecondary)
                Spacer()
                MoneyText(raw: audit.totalOverchargeGrossGbp, font: .title3.weight(.semibold), color: Theme.amber)
            }
            HStack {
                KPICell(label: "Net", value: Fmt.money(audit.totalOverchargeNetGbp))
                KPICell(label: "VAT", value: Fmt.money(audit.totalOverchargeVatGbp))
            }
            ForEach(audit.findings) { f in
                VStack(alignment: .leading, spacing: 4) {
                    // Backend total counts price_variance + vat_rate_mismatch only; the PDF-vs-Peppol
                    // check restates the same charge, so it is shown as corroboration, not a new overcharge.
                    let corroborating = f.code == "einvoice_mismatch"
                    HStack(alignment: .firstTextBaseline) {
                        MonoText(text: "\(f.id) · \(f.invoiceId ?? "—")", size: 11, color: Theme.inkMuted)
                        if corroborating { Pill(text: "Corroborates · not in total", tone: .neutral) }
                        Spacer()
                        MoneyText(
                            raw: f.deltaGrossGbp,
                            font: .subheadline.weight(.semibold),
                            color: corroborating ? Theme.inkMuted : Theme.amber
                        )
                    }
                    Text(f.title ?? Fmt.humanize(f.code))
                        .font(.footnote.weight(.medium))
                        .foregroundStyle(Theme.ink)
                    Text("\(f.supplier ?? "") · \(Fmt.humanize(f.code))")
                        .font(.caption)
                        .foregroundStyle(Theme.inkSecondary)
                    if let c = f.claimed, let v = f.verified {
                        HStack(spacing: 4) {
                            Text("Billed").foregroundStyle(Theme.inkMuted)
                            Text(c).monospacedDigit().foregroundStyle(Theme.crimson)
                            Text("· Verified").foregroundStyle(Theme.inkMuted)
                            Text(v).monospacedDigit().foregroundStyle(Theme.emerald)
                        }
                        .font(.caption)
                    }
                }
                .padding(.vertical, 6)
                .overlay(alignment: .top) { Rectangle().fill(Theme.hairline).frame(height: 1) }
            }
        }
    }
}
