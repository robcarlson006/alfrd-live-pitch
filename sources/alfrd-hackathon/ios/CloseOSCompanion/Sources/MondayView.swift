import SwiftUI

@MainActor
final class MondayModel: ObservableObject {
    @Published var data: PracticeQueue?
    @Published var error: String?
    @Published var loading = false

    func load() async {
        loading = true
        defer { loading = false }
        do {
            data = try await APIClient.shared.get("/api/practice/queue", as: PracticeQueue.self)
            error = nil
        } catch {
            self.error = error.localizedDescription
        }
    }
}

struct MondayView: View {
    @StateObject private var model = MondayModel()
    @State private var order: Order = .deadline

    enum Order: String, CaseIterable { case deadline = "HMRC deadline", risk = "Triage rank" }

    var body: some View {
        Screen(title: "Monday", error: model.error, loading: model.loading && model.data == nil, reload: model.load) {
            if let data = model.data {
                header(data)
                ForEach(data.criticalFlags ?? []) { flag in
                    LieDetectorCard(flag: flag, clientName: clientName(for: flag.clientSlug, in: data))
                }
                SectionLabel(text: "Client priority · \(data.queue.count) clients")
                Picker("Order", selection: $order) {
                    ForEach(Order.allCases, id: \.self) { Text($0.rawValue).tag($0) }
                }
                .pickerStyle(.segmented)
                ForEach(sorted(data.queue)) { item in
                    QueueRow(item: item)
                }
            }
        }
        .task { if model.data == nil { await model.load() } }
    }

    private func sorted(_ items: [QueueItem]) -> [QueueItem] {
        switch order {
        case .deadline:
            return items.sorted { ($0.daysToDeadline ?? Int.max, $0.rank ?? 0) < ($1.daysToDeadline ?? Int.max, $1.rank ?? 0) }
        case .risk:
            return items.sorted { ($0.rank ?? Int.max) < ($1.rank ?? Int.max) }
        }
    }

    private func clientName(for slug: String?, in data: PracticeQueue) -> String {
        data.queue.first { $0.slug == slug }?.clientName ?? Fmt.humanize(slug)
    }

    @ViewBuilder
    private func header(_ data: PracticeQueue) -> some View {
        Card {
            HStack {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Keane & Keith practice queue")
                        .font(.headline)
                        .foregroundStyle(Theme.ink)
                    Text("As of \(data.asOf ?? "—") · \(data.reviewer ?? "Reviewer")")
                        .font(.footnote)
                        .foregroundStyle(Theme.inkMuted)
                }
                Spacer()
            }
            HStack {
                KPICell(label: "Clients", value: Fmt.int(data.clientCount ?? data.queue.count))
                KPICell(label: "Open decisions", value: Fmt.int(data.openDecisionsTotal))
                KPICell(label: "Critical", value: Fmt.int(data.riskCounts?["CRITICAL"] ?? 0))
            }
        }
    }
}

struct QueueRow: View {
    let item: QueueItem

    var body: some View {
        Card {
            HStack(alignment: .firstTextBaseline) {
                Text(item.clientName)
                    .font(.headline)
                    .foregroundStyle(Theme.ink)
                Spacer()
                Pill(text: item.riskLevel, tone: Tone.from(item.riskLevel))
            }
            Text(item.filingType ?? item.obligation ?? "—")
                .font(.subheadline)
                .foregroundStyle(Theme.inkSecondary)
            HStack(spacing: 14) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("HMRC deadline").font(.caption).foregroundStyle(Theme.inkMuted)
                    Text(item.nextDeadline ?? "—")
                        .font(.subheadline.weight(.medium))
                        .monospacedDigit()
                        .foregroundStyle(Theme.ink)
                }
                VStack(alignment: .leading, spacing: 2) {
                    Text("Days").font(.caption).foregroundStyle(Theme.inkMuted)
                    Text(daysLabel)
                        .font(.subheadline.weight(.medium))
                        .monospacedDigit()
                        .foregroundStyle(daysTone.foreground)
                }
                VStack(alignment: .leading, spacing: 2) {
                    Text("Open queries").font(.caption).foregroundStyle(Theme.inkMuted)
                    Text(Fmt.int(item.openDecisionsCount))
                        .font(.subheadline.weight(.medium))
                        .monospacedDigit()
                        .foregroundStyle(Theme.ink)
                }
                Spacer()
            }
            if let status = item.deadlineStatus {
                Text(status)
                    .font(.caption)
                    .foregroundStyle(Theme.inkMuted)
            }
            if let reason = item.riskReasons.first {
                Text(reason)
                    .font(.footnote)
                    .foregroundStyle(Theme.inkSecondary)
            }
        }
    }

    private var daysLabel: String {
        guard let d = item.daysToDeadline else { return "—" }
        if d < 0 { return "\(-d) overdue" }
        if d == 0 { return "Due today" }
        return "\(d)"
    }

    private var daysTone: Tone {
        guard let d = item.daysToDeadline else { return .neutral }
        if d <= 0 { return .critical }
        if d <= 14 { return .warning }
        return .neutral
    }
}

struct LieDetectorCard: View {
    let flag: LieFlag
    let clientName: String

    var body: some View {
        Card(tone: .critical) {
            HStack(alignment: .firstTextBaseline) {
                Text("Agent-to-Agent Lie Detector (\(clientName) · \(Fmt.moneyCompact(flag.amount)))")
                    .font(.headline)
                    .monospacedDigit()
                    .foregroundStyle(Theme.crimson)
                Spacer(minLength: 6)
                Pill(text: flag.severity ?? "Critical", tone: .critical)
            }
            if let summary = flag.summary {
                Text(summary)
                    .font(.subheadline)
                    .foregroundStyle(Theme.ink)
            }
            ForEach(flag.evidence) { ev in
                EvidenceQuote(evidence: ev)
            }
            if let line = flag.bankLine {
                VStack(alignment: .leading, spacing: 4) {
                    Text("Bank evidence").font(.caption.weight(.semibold)).foregroundStyle(Theme.inkMuted)
                    HStack {
                        MonoText(text: line.id ?? "—", size: 11)
                        Spacer()
                        MoneyText(raw: line.amountGbp, font: .subheadline.weight(.semibold))
                    }
                    Text("\(line.date ?? "—") · \(line.description ?? "")")
                        .font(.footnote)
                        .monospacedDigit()
                        .foregroundStyle(Theme.inkSecondary)
                    if let file = line.sourceFile {
                        MonoText(text: "\(Fmt.lastPath(file)) row \(line.sourceRow.map(String.init) ?? "—")", size: 11, color: Theme.inkMuted)
                    }
                }
                .padding(10)
                .background(Theme.card)
                .clipShape(RoundedRectangle(cornerRadius: Theme.radiusMd))
            }
            HStack {
                Text("Requires review: \(flag.reviewer ?? "Fiona Keane, ACA")")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(Theme.crimson)
                Spacer()
            }
            if let rule = flag.audit?.ruleOrConfidence {
                MonoText(text: rule, size: 11, color: Theme.inkMuted)
            }
        }
    }
}

struct EvidenceQuote: View {
    let evidence: LieEvidence

    private var isAssistant: Bool { evidence.role.contains("assistant") }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(isAssistant ? "Client AI assistant (email)" : "Client's own voice note")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(Theme.ink)
                Spacer()
                Pill(text: Fmt.humanize(evidence.classification), tone: isAssistant ? .warning : .positive)
            }
            Text("\u{201C}\(evidence.quote ?? "")\u{201D}")
                .font(.footnote)
                .foregroundStyle(Theme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            MonoText(text: evidence.sender ?? Fmt.lastPath(evidence.sourceFile), size: 11, color: Theme.inkMuted)
        }
        .padding(10)
        .background(Theme.card)
        .overlay(RoundedRectangle(cornerRadius: Theme.radiusMd).stroke(Theme.hairline, lineWidth: 1))
        .clipShape(RoundedRectangle(cornerRadius: Theme.radiusMd))
    }
}
