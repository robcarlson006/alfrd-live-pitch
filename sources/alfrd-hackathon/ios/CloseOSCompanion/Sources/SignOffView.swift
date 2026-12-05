import SwiftUI

@MainActor
final class SignOffModel: ObservableObject {
    @Published var events: [AuditEvent] = []
    @Published var pqc: PQCVerify?
    @Published var tamper: TamperTest?
    @Published var signOff: SignOffResponse?
    @Published var error: String?
    @Published var loading = false
    @Published var verifying = false
    @Published var tampering = false
    @Published var signing = false

    var pendingCount: Int { events.filter { $0.signOffStatus != "signed_off" }.count }

    func load() async {
        loading = true
        defer { loading = false }
        do {
            async let e = APIClient.shared.get("/api/audit-log", as: [AuditEvent].self)
            async let p = APIClient.shared.post("/api/audit/verify-pqc", as: PQCVerify.self)
            (events, pqc) = try await (e, p)
            error = nil
        } catch {
            self.error = error.localizedDescription
        }
    }

    func verify() async {
        verifying = true
        defer { verifying = false }
        do {
            pqc = try await APIClient.shared.post("/api/audit/verify-pqc", as: PQCVerify.self)
        } catch {
            self.error = error.localizedDescription
        }
    }

    func tamperTest() async {
        tampering = true
        defer { tampering = false }
        do {
            tamper = try await APIClient.shared.post("/api/audit/tamper-test", as: TamperTest.self)
        } catch {
            self.error = error.localizedDescription
        }
    }

    func signOffAsFiona() async {
        signing = true
        defer { signing = false }
        do {
            signOff = try await APIClient.shared.post(
                "/api/audit/sign-off",
                body: ["reviewer": "Fiona Keane, ACA (Engagement Partner)",
                       "note": "Signed off on CloseOS Companion (iPhone)"],
                as: SignOffResponse.self
            )
            await load()
        } catch {
            self.error = error.localizedDescription
        }
    }
}

struct SignOffView: View {
    @StateObject private var model = SignOffModel()

    var body: some View {
        Screen(title: "Sign Off", error: model.error, loading: model.loading && model.pqc == nil, reload: model.load) {
            if model.pqc != nil || !model.events.isEmpty {
                sealCard
                if let t = model.tamper { tamperCard(t) }
                signOffCard
                SectionLabel(text: "Recent audit events · \(Fmt.int(model.events.count)) total")
                ForEach(model.events.suffix(12).reversed()) { AuditRow(event: $0) }
            }
        }
        .task { if model.pqc == nil { await model.load() } }
    }

    private var sealCard: some View {
        let p = model.pqc
        let valid = p?.valid == true
        return Card {
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Post-Quantum Audit Seal")
                        .font(.headline)
                        .foregroundStyle(Theme.ink)
                    Text("NIST FIPS 204 · ML-DSA-65")
                        .font(.footnote)
                        .foregroundStyle(Theme.inkSecondary)
                }
                Spacer()
                Pill(text: valid ? "Verified" : (p == nil ? "Unknown" : "Invalid"), tone: valid ? .positive : .critical)
            }
            VStack(spacing: 6) {
                KeyValueRow(key: "Algorithm", value: p?.algorithm ?? "—", mono: true)
                KeyValueRow(key: "Public key", value: p?.publicKeyBytes.map { "\(Fmt.int($0))B" } ?? "—")
                KeyValueRow(key: "Signature", value: p?.signatureBytes.map { "\(Fmt.int($0))B" } ?? "—")
                KeyValueRow(key: "Events verified", value: Fmt.int(p?.verifiedEvents))
                KeyValueRow(
                    key: "Offline verification",
                    value: p?.offlineVerified == true ? "Passed" : "Not run",
                    tone: p?.offlineVerified == true ? .positive : .neutral
                )
                if let failure = p?.firstFailure {
                    KeyValueRow(key: "First failure", value: failure, mono: true, tone: .critical)
                }
            }
            HStack(spacing: 8) {
                ActionButton(title: "Verify Offline Seal", systemImage: "checkmark.shield", tone: .positive, busy: model.verifying) {
                    Task { await model.verify() }
                }
                ActionButton(title: "1p Tamper Test", systemImage: "exclamationmark.triangle", tone: .critical, busy: model.tampering) {
                    Task { await model.tamperTest() }
                }
            }
        }
    }

    private func tamperCard(_ t: TamperTest) -> some View {
        Card(tone: t.tamperDetected == true ? .positive : .critical) {
            HStack {
                Text(t.tamperDetected == true ? "Tampering detected" : "Tampering NOT detected")
                    .font(.headline)
                    .foregroundStyle(t.tamperDetected == true ? Theme.emerald : Theme.crimson)
                Spacer()
                Pill(text: t.signatureError ?? "—", tone: .critical)
            }
            Text("Event \(t.eventIndex.map(String.init) ?? "—") · \(t.field ?? "—")")
                .font(.system(size: 12, design: .monospaced))
                .foregroundStyle(Theme.inkSecondary)
            HStack {
                KPICell(label: "Original", value: Fmt.money(t.originalAmount))
                KPICell(label: "Tampered", value: Fmt.money(t.tamperedAmount))
            }
            VStack(alignment: .leading, spacing: 4) {
                hashLine("SHA3-256 before", t.originalEventSha3)
                hashLine("SHA3-256 after", t.tamperedEventSha3)
            }
            VStack(spacing: 6) {
                KeyValueRow(key: "SHA3 chain broken", value: yesNo(t.sha3ChainBroken), tone: t.sha3ChainBroken == true ? .positive : .critical)
                KeyValueRow(key: "Signature invalid", value: yesNo(t.signatureInvalid), tone: t.signatureInvalid == true ? .positive : .critical)
            }
            if let f = t.naive?.firstFailure { MonoText(text: f, size: 11, color: Theme.inkSecondary) }
            if let f = t.forged?.firstFailure { MonoText(text: f, size: 11, color: Theme.inkSecondary) }
        }
    }

    private var signOffCard: some View {
        Card {
            HStack {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Partner sign-off")
                        .font(.headline)
                        .foregroundStyle(Theme.ink)
                    Text("\(Fmt.int(model.pendingCount)) automated entries awaiting review")
                        .font(.footnote)
                        .monospacedDigit()
                        .foregroundStyle(Theme.inkSecondary)
                }
                Spacer()
                Pill(text: model.pendingCount == 0 ? "Signed off" : "Pending", tone: model.pendingCount == 0 ? .positive : .warning)
            }
            ActionButton(
                title: "Sign Off as Fiona Keane, ACA",
                systemImage: "signature",
                tone: .positive,
                prominent: true,
                busy: model.signing
            ) {
                Task { await model.signOffAsFiona() }
            }
            if let s = model.signOff {
                VStack(spacing: 6) {
                    KeyValueRow(key: "Signed by", value: s.signedOffBy ?? "—")
                    KeyValueRow(key: "Entries signed", value: Fmt.int(s.eventsSigned))
                    KeyValueRow(key: "Ledger events", value: Fmt.int(s.totalEvents))
                    KeyValueRow(key: "PQC re-seal", value: s.pqcVerified == true ? "Verified" : "Failed",
                                tone: s.pqcVerified == true ? .positive : .critical)
                }
                .padding(10)
                .background(Theme.emeraldTint)
                .clipShape(RoundedRectangle(cornerRadius: Theme.radiusMd))
            }
        }
    }

    private func hashLine(_ label: String, _ hash: String?) -> some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(label).font(.caption).foregroundStyle(Theme.inkMuted)
            Text(hash ?? "—")
                .font(.system(size: 10, design: .monospaced))
                .foregroundStyle(Theme.ink)
                .lineLimit(1)
                .truncationMode(.middle)
        }
    }

    private func yesNo(_ b: Bool?) -> String { b == true ? "Yes" : (b == false ? "No" : "—") }
}

struct AuditRow: View {
    let event: AuditEvent

    var body: some View {
        Card {
            HStack(alignment: .firstTextBaseline) {
                MonoText(text: event.eventId, size: 11, color: Theme.inkMuted)
                Text(Fmt.shortTime(event.timestamp))
                    .font(.caption)
                    .monospacedDigit()
                    .foregroundStyle(Theme.inkMuted)
                Spacer()
                Pill(text: Fmt.humanize(event.signOffStatus), tone: Tone.from(event.signOffStatus))
            }
            HStack(alignment: .firstTextBaseline) {
                Text(Fmt.humanize(event.action))
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(Theme.ink)
                Spacer()
                if let d = event.deltaGbp, d != "0.00" {
                    MoneyText(raw: d, font: .subheadline.weight(.semibold))
                }
            }
            MonoText(text: event.targetId ?? "—", size: 11)
            VStack(spacing: 4) {
                KeyValueRow(key: "Executed By", value: event.actorLabel ?? event.actor ?? "—")
                KeyValueRow(key: "Accountable Owner", value: event.accountableOwner ?? "—")
            }
            if let hash = event.hash {
                MonoText(text: "hash \(hash)", size: 10, color: Theme.inkMuted)
            }
        }
    }
}
