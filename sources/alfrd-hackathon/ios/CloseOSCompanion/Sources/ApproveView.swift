import SwiftUI

@MainActor
final class ApproveModel: ObservableObject {
    @Published var summary: CloseSummary?
    @Published var exceptions: [ExceptionItem] = []
    @Published var error: String?
    @Published var loading = false
    @Published var busyId: String?
    @Published var ingesting = false
    @Published var ingestResult: BeforeVsAfter?
    @Published var lastAction: String?

    var openExceptions: [ExceptionItem] { exceptions.filter { $0.status == "open" } }

    func load() async {
        loading = true
        defer { loading = false }
        do {
            async let s = APIClient.shared.get("/api/close/summary", as: CloseSummary.self)
            async let e = APIClient.shared.get("/api/exceptions", as: [ExceptionItem].self)
            (summary, exceptions) = try await (s, e)
            error = nil
        } catch {
            self.error = error.localizedDescription
        }
    }

    func decide(_ item: ExceptionItem, _ decision: String) async {
        busyId = item.id
        defer { busyId = nil }
        do {
            let res = try await APIClient.shared.post(
                "/api/exceptions/\(item.id)/decide",
                body: ["decision": decision, "note": "Decided on CloseOS Companion (iPhone)"],
                as: DecideResponse.self
            )
            var msg = "\(item.id) \(decision == "approve" ? "approved" : decision == "flag" ? "flagged" : "chased")"
            if let ev = res.auditEvent?.eventId { msg += " · \(ev)" }
            if let esc = res.escalation { msg += " · n8n \(esc.status ?? esc.mode ?? "queued")" }
            lastAction = msg
            await load()
        } catch {
            self.error = error.localizedDescription
        }
    }

    func ingestThisWeek() async {
        ingesting = true
        defer { ingesting = false }
        do {
            let res = try await APIClient.shared.post("/api/ingest/this-week", as: IngestResponse.self)
            ingestResult = res.beforeVsAfter
            await load()
        } catch {
            self.error = error.localizedDescription
        }
    }
}

struct ApproveView: View {
    @StateObject private var model = ApproveModel()

    var body: some View {
        Screen(title: "Approve", error: model.error, loading: model.loading && model.summary == nil, reload: model.load) {
            if let summary = model.summary {
                kpiHeader(summary)
                ingestCard(summary)
                if let last = model.lastAction {
                    HStack {
                        Image(systemName: "checkmark.circle").foregroundStyle(Theme.emerald)
                        MonoText(text: last, size: 12, color: Theme.ink)
                        Spacer()
                    }
                    .padding(10)
                    .background(Theme.emeraldTint)
                    .clipShape(RoundedRectangle(cornerRadius: Theme.radiusMd))
                }
                SectionLabel(text: "Open exceptions · \(model.openExceptions.count)")
                if model.openExceptions.isEmpty {
                    Card { Text("No open exceptions. Ready for partner sign-off.").foregroundStyle(Theme.inkSecondary) }
                }
                ForEach(model.openExceptions) { item in
                    ExceptionCard(item: item, busy: model.busyId == item.id) { decision in
                        Task { await model.decide(item, decision) }
                    }
                }
            }
        }
        .task { if model.summary == nil { await model.load() } }
    }

    @ViewBuilder
    private func kpiHeader(_ s: CloseSummary) -> some View {
        let box5 = s.vatReturn?.boxes.first { $0.box == 5 }
        Card {
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Larkhall Coffee Roasters")
                        .font(.headline)
                        .foregroundStyle(Theme.ink)
                    Text("Q3 close · \(s.period ?? s.vatReturn?.periodKey ?? "—")")
                        .font(.footnote)
                        .monospacedDigit()
                        .foregroundStyle(Theme.inkMuted)
                }
                Spacer()
                if let q2 = s.q2Calibration {
                    HStack(spacing: 4) {
                        Image(systemName: q2.exactMatch == true ? "checkmark.seal" : "exclamationmark.triangle")
                        Text("Q2 Calibrated \(Fmt.money(q2.computedNetVat))")
                            .monospacedDigit()
                    }
                    .font(.system(size: 11, weight: .semibold))
                    .foregroundStyle(q2.exactMatch == true ? Theme.emerald : Theme.crimson)
                    .padding(.horizontal, 7)
                    .padding(.vertical, 4)
                    .background(q2.exactMatch == true ? Theme.emeraldTint : Theme.crimsonTint)
                    .clipShape(RoundedRectangle(cornerRadius: Theme.radiusSm))
                }
            }
            VStack(alignment: .leading, spacing: 4) {
                Text("Box 5 · \(box5?.label ?? "Net VAT")")
                    .font(.caption)
                    .foregroundStyle(Theme.inkMuted)
                    .lineLimit(1)
                MoneyText(raw: box5?.amountGbp ?? s.kpis.netVatDueGbp, font: .system(size: 30, weight: .semibold))
            }
            Divider().overlay(Theme.hairline)
            HStack {
                KPICell(label: "Volume", value: Fmt.money(s.kpis.totalVolumeGbp))
                KPICell(label: "Auto-matched", value: s.kpis.autoMatchedPct.map { "\($0)%" } ?? "—")
            }
            HStack {
                KPICell(label: "Bank lines", value: "\(Fmt.int(s.kpis.bankLinesMatched)) / \(Fmt.int(s.kpis.bankLines))")
                KPICell(label: "Open exceptions", value: Fmt.int(s.kpis.openExceptions))
            }
            KPICell(label: "Bank closing balance", value: Fmt.money(s.kpis.bankClosingGbp))
        }
    }

    @ViewBuilder
    private func ingestCard(_ s: CloseSummary) -> some View {
        Card {
            HStack {
                VStack(alignment: .leading, spacing: 2) {
                    Text("This week (1-4 Dec)")
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(Theme.ink)
                    Text("Voice note, receipt photos, client email")
                        .font(.footnote)
                        .foregroundStyle(Theme.inkMuted)
                }
                Spacer()
                if s.includeThisWeek == true {
                    Pill(text: "Ingested", tone: .positive)
                }
            }
            ActionButton(
                title: "Ingest This Week (1-4 Dec)",
                systemImage: "tray.and.arrow.down",
                tone: .positive,
                prominent: s.includeThisWeek != true,
                busy: model.ingesting
            ) {
                Task { await model.ingestThisWeek() }
            }
            if let r = model.ingestResult {
                VStack(alignment: .leading, spacing: 6) {
                    KeyValueRow(key: "Cleared", value: Fmt.int(r.clearedExceptions?.count), tone: .positive)
                    KeyValueRow(key: "Remaining", value: Fmt.int(r.remainingExceptions?.count))
                    KeyValueRow(key: "VAT delta", value: Fmt.money(r.vatDeltaGbp))
                    ForEach(r.clearedExceptions ?? []) { c in
                        HStack(alignment: .firstTextBaseline) {
                            MonoText(text: c.id, size: 11)
                            Text(c.title ?? "")
                                .font(.caption)
                                .foregroundStyle(Theme.inkSecondary)
                                .lineLimit(1)
                            Spacer()
                            MoneyText(raw: c.amountGbp, font: .caption.weight(.semibold))
                        }
                    }
                }
                .padding(10)
                .background(Theme.subtleTint)
                .clipShape(RoundedRectangle(cornerRadius: Theme.radiusMd))
            }
        }
    }
}

struct ExceptionCard: View {
    let item: ExceptionItem
    let busy: Bool
    let decide: (String) -> Void

    var body: some View {
        Card {
            HStack(alignment: .firstTextBaseline) {
                MonoText(text: item.id, size: 11, color: Theme.inkMuted)
                Spacer()
                Pill(text: Fmt.humanize(item.category), tone: .neutral)
                Pill(text: "Review", tone: .warning)
            }
            Text(item.title)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(Theme.ink)
                .fixedSize(horizontal: false, vertical: true)
            HStack {
                KPICell(label: "Amount", value: Fmt.money(item.amountGbp))
                KPICell(label: "VAT at stake", value: Fmt.money(item.vatAtStakeGbp))
            }
            if let action = item.suggestedAction {
                Text(action)
                    .font(.footnote)
                    .foregroundStyle(Theme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if let ev = item.evidence.first {
                MonoText(
                    text: "\(Fmt.lastPath(ev.sourceFile))\(ev.sourceRow.map { " row \($0)" } ?? "")",
                    size: 11,
                    color: Theme.inkMuted
                )
            }
            if busy {
                HStack { Spacer(); ProgressView(); Spacer() }.padding(.vertical, 6)
            } else {
                HStack(spacing: 8) {
                    ActionButton(title: "Approve", tone: .positive) { decide("approve") }
                    ActionButton(title: "Flag", tone: .critical) { decide("flag") }
                    ActionButton(title: "Chase", tone: .warning) { decide("chase") }
                }
            }
        }
    }
}
