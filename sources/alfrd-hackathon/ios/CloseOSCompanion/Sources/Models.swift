import Foundation

// All monetary values arrive as decimal strings ("3000.00") and are never converted to floating point.

// MARK: - Practice queue (Monday)

struct PracticeQueue: Decodable {
    let asOf: String?
    let reviewer: String?
    let clientCount: Int?
    let riskCounts: [String: Int]?
    let openDecisionsTotal: Int?
    let criticalFlags: [LieFlag]?
    let queue: [QueueItem]

    enum CodingKeys: String, CodingKey {
        case asOf = "as_of", reviewer, clientCount = "client_count", riskCounts = "risk_counts"
        case openDecisionsTotal = "open_decisions_total", criticalFlags = "critical_flags", queue, clients
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        asOf = try c.decodeIfPresent(String.self, forKey: .asOf)
        reviewer = try c.decodeIfPresent(String.self, forKey: .reviewer)
        clientCount = try c.decodeIfPresent(Int.self, forKey: .clientCount)
        riskCounts = try c.decodeIfPresent([String: Int].self, forKey: .riskCounts)
        openDecisionsTotal = try c.decodeIfPresent(Int.self, forKey: .openDecisionsTotal)
        criticalFlags = try c.decodeIfPresent([LieFlag].self, forKey: .criticalFlags)
        // Live practice_triage uses `queue`; the API fallback uses `clients`.
        queue = try c.decodeIfPresent([QueueItem].self, forKey: .queue)
            ?? c.decodeIfPresent([QueueItem].self, forKey: .clients)
            ?? []
    }
}

struct QueueItem: Decodable, Identifiable {
    let slug: String
    let clientName: String
    let nextDeadline: String?
    let daysToDeadline: Int?
    let filingType: String?
    let obligation: String?
    let deadlineStatus: String?
    let riskLevel: String
    let riskReasons: [String]
    let openDecisionsCount: Int?
    let headline: String?
    let rank: Int?

    var id: String { slug }

    enum CodingKeys: String, CodingKey {
        case clientSlug = "client_slug", clientId = "client_id", clientName = "client_name"
        case nextDeadline = "next_deadline", daysToDeadline = "days_to_deadline", filingType = "filing_type"
        case obligation, deadlineStatus = "deadline_status", riskLevel = "risk_level", riskReasons = "risk_reasons"
        case openDecisionsCount = "open_decisions_count", headline, rank
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        slug = try c.decodeIfPresent(String.self, forKey: .clientSlug)
            ?? c.decodeIfPresent(String.self, forKey: .clientId) ?? "unknown"
        clientName = try c.decodeIfPresent(String.self, forKey: .clientName) ?? slug
        nextDeadline = try c.decodeIfPresent(String.self, forKey: .nextDeadline)
        daysToDeadline = try c.decodeIfPresent(Int.self, forKey: .daysToDeadline)
        filingType = try c.decodeIfPresent(String.self, forKey: .filingType)
        obligation = try c.decodeIfPresent(String.self, forKey: .obligation)
        deadlineStatus = try c.decodeIfPresent(String.self, forKey: .deadlineStatus)
        riskLevel = try c.decodeIfPresent(String.self, forKey: .riskLevel) ?? "UNKNOWN"
        riskReasons = try c.decodeIfPresent([String].self, forKey: .riskReasons) ?? []
        openDecisionsCount = try c.decodeIfPresent(Int.self, forKey: .openDecisionsCount)
        headline = try c.decodeIfPresent(String.self, forKey: .headline)
        rank = try c.decodeIfPresent(Int.self, forKey: .rank)
    }
}

struct LieFlag: Decodable, Identifiable {
    let flagId: String
    let severity: String?
    let clientSlug: String?
    let amount: String?
    let transactionDate: String?
    let reviewer: String?
    let summary: String?
    let evidence: [LieEvidence]
    let bankLine: BankLine?
    let audit: FlagAudit?

    var id: String { flagId }

    enum CodingKeys: String, CodingKey {
        case flagId = "flag_id", severity, clientSlug = "client_slug", amount
        case transactionDate = "transaction_date", reviewer, summary, evidence
        case bankLine = "bank_line", audit
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        flagId = try c.decode(String.self, forKey: .flagId)
        severity = try c.decodeIfPresent(String.self, forKey: .severity)
        clientSlug = try c.decodeIfPresent(String.self, forKey: .clientSlug)
        amount = try c.decodeIfPresent(String.self, forKey: .amount)
        transactionDate = try c.decodeIfPresent(String.self, forKey: .transactionDate)
        reviewer = try c.decodeIfPresent(String.self, forKey: .reviewer)
        summary = try c.decodeIfPresent(String.self, forKey: .summary)
        evidence = try c.decodeIfPresent([LieEvidence].self, forKey: .evidence) ?? []
        bankLine = try c.decodeIfPresent(BankLine.self, forKey: .bankLine)
        audit = try c.decodeIfPresent(FlagAudit.self, forKey: .audit)
    }
}

struct LieEvidence: Decodable, Identifiable {
    let role: String
    let classification: String?
    let sender: String?
    let timestamp: String?
    let quote: String?
    let sourceFile: String?

    var id: String { role + (sourceFile ?? "") }

    enum CodingKeys: String, CodingKey {
        case role, classification, sender, timestamp, quote, sourceFile = "source_file"
    }
}

struct BankLine: Decodable {
    let id: String?
    let date: String?
    let description: String?
    let amountGbp: String?
    let sourceFile: String?
    let sourceRow: Int?

    enum CodingKeys: String, CodingKey {
        case id, date, description, amountGbp = "amount_gbp", sourceFile = "source_file", sourceRow = "source_row"
    }
}

struct FlagAudit: Decodable {
    let ruleOrConfidence: String?
    let delta: String?
    let actor: String?

    enum CodingKeys: String, CodingKey {
        case ruleOrConfidence = "rule_or_confidence", delta, actor
    }
}

// MARK: - Close summary & exceptions (Approve)

struct CloseSummary: Decodable {
    let period: String?
    let includeThisWeek: Bool?
    let kpis: KPIs
    let vatReturn: VatReturn?
    let q2Calibration: Q2Calibration?

    enum CodingKeys: String, CodingKey {
        case period, includeThisWeek = "include_this_week", kpis, vatReturn = "vat_return", q2Calibration = "q2_calibration"
    }
}

struct KPIs: Decodable {
    let totalVolumeGbp: String?
    let autoMatchedPct: String?
    let bankLines: Int?
    let bankLinesMatched: Int?
    let openExceptions: Int?
    let netVatDueGbp: String?
    let bankClosingGbp: String?

    enum CodingKeys: String, CodingKey {
        case totalVolumeGbp = "total_volume_gbp", autoMatchedPct = "auto_matched_pct", bankLines = "bank_lines"
        case bankLinesMatched = "bank_lines_matched", openExceptions = "open_exceptions"
        case netVatDueGbp = "net_vat_due_gbp", bankClosingGbp = "bank_closing_gbp"
    }
}

struct VatReturn: Decodable {
    let periodKey: String?
    let boxes: [VatBox]

    enum CodingKeys: String, CodingKey { case periodKey = "period_key", boxes }
}

struct VatBox: Decodable, Identifiable {
    let box: Int
    let label: String?
    let amountGbp: String?
    let evidenceCount: Int?

    var id: Int { box }

    enum CodingKeys: String, CodingKey {
        case box, label, amountGbp = "amount_gbp", evidenceCount = "evidence_count"
    }
}

struct Q2Calibration: Decodable {
    let expectedNetVat: String?
    let computedNetVat: String?
    let exactMatch: Bool?

    enum CodingKeys: String, CodingKey {
        case expectedNetVat = "expected_net_vat", computedNetVat = "computed_net_vat", exactMatch = "exact_match"
    }
}

struct ExceptionItem: Decodable, Identifiable {
    let id: String
    let code: String?
    let title: String
    let amountGbp: String?
    let status: String
    let evidence: [EvidenceRef]
    let suggestedAction: String?
    let category: String?
    let vatAtStakeGbp: String?
    let clientChase: Bool?
    let decision: Decision?

    enum CodingKeys: String, CodingKey {
        case id, code, title, amountGbp = "amount_gbp", status, evidence, suggestedAction = "suggested_action"
        case category, vatAtStakeGbp = "vat_at_stake_gbp", clientChase = "client_chase", decision
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        code = try c.decodeIfPresent(String.self, forKey: .code)
        title = try c.decodeIfPresent(String.self, forKey: .title) ?? id
        amountGbp = try c.decodeIfPresent(String.self, forKey: .amountGbp)
        status = try c.decodeIfPresent(String.self, forKey: .status) ?? "open"
        evidence = try c.decodeIfPresent([EvidenceRef].self, forKey: .evidence) ?? []
        suggestedAction = try c.decodeIfPresent(String.self, forKey: .suggestedAction)
        category = try c.decodeIfPresent(String.self, forKey: .category)
        vatAtStakeGbp = try c.decodeIfPresent(String.self, forKey: .vatAtStakeGbp)
        clientChase = try c.decodeIfPresent(Bool.self, forKey: .clientChase)
        decision = try c.decodeIfPresent(Decision.self, forKey: .decision)
    }
}

struct Decision: Decodable {
    let decision: String?
    let note: String?
}

struct EvidenceRef: Decodable {
    let sourceFile: String?
    let sourceRow: Int?
    let snippet: String?

    enum CodingKeys: String, CodingKey { case sourceFile = "source_file", sourceRow = "source_row", snippet }
}

struct DecideResponse: Decodable {
    let exception: ExceptionItem?
    let auditEvent: AuditEvent?
    let escalation: Escalation?

    enum CodingKeys: String, CodingKey { case exception, auditEvent = "audit_event", escalation }
}

struct Escalation: Decodable {
    let mode: String?
    let status: String?
}

struct IngestResponse: Decodable {
    let beforeVsAfter: BeforeVsAfter?
    let auditEvent: AuditEvent?

    enum CodingKeys: String, CodingKey { case beforeVsAfter = "before_vs_after", auditEvent = "audit_event" }
}

struct BeforeVsAfter: Decodable {
    let clearedExceptions: [ClearedException]?
    let remainingExceptions: [String]?
    let vatDeltaGbp: String?

    enum CodingKeys: String, CodingKey {
        case clearedExceptions = "cleared_exceptions", remainingExceptions = "remaining_exceptions"
        case vatDeltaGbp = "vat_delta_gbp"
    }
}

struct ClearedException: Decodable, Identifiable {
    let id: String
    let title: String?
    let amountGbp: String?
    let resolution: String?

    enum CodingKeys: String, CodingKey { case id, title, amountGbp = "amount_gbp", resolution }
}

// MARK: - Security (Shield)

struct SecurityAlert: Decodable, Identifiable {
    let id: String
    let severity: String?
    let category: String?
    let title: String?
    let sourceFile: String?
    let status: String?
    let details: String?
    let comparison: Comparison?
    let targetRef: String?
    let evidence: [EvidenceRef]
    let amountGbp: String?

    enum CodingKeys: String, CodingKey {
        case id, severity, category, title, sourceFile = "source_file", status, details, comparison
        case targetRef = "target_ref", evidence, amountGbp = "amount_gbp"
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        severity = try c.decodeIfPresent(String.self, forKey: .severity)
        category = try c.decodeIfPresent(String.self, forKey: .category)
        title = try c.decodeIfPresent(String.self, forKey: .title)
        sourceFile = try c.decodeIfPresent(String.self, forKey: .sourceFile)
        status = try c.decodeIfPresent(String.self, forKey: .status)
        details = try c.decodeIfPresent(String.self, forKey: .details)
        comparison = try? c.decodeIfPresent(Comparison.self, forKey: .comparison)
        targetRef = try c.decodeIfPresent(String.self, forKey: .targetRef)
        evidence = try c.decodeIfPresent([EvidenceRef].self, forKey: .evidence) ?? []
        amountGbp = try c.decodeIfPresent(String.self, forKey: .amountGbp)
    }
}

struct Comparison: Decodable {
    let claimed: [String: String?]?
    let verified: [String: String?]?
}

struct PriceAudit: Decodable {
    let period: String?
    let findings: [PriceFinding]
    let lines: [PriceLine]
    let totalOverchargeNetGbp: String?
    let totalOverchargeVatGbp: String?
    let totalOverchargeGrossGbp: String?

    enum CodingKeys: String, CodingKey {
        case period, findings, lines, totalOverchargeNetGbp = "total_overcharge_net_gbp"
        case totalOverchargeVatGbp = "total_overcharge_vat_gbp", totalOverchargeGrossGbp = "total_overcharge_gross_gbp"
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        period = try c.decodeIfPresent(String.self, forKey: .period)
        findings = try c.decodeIfPresent([PriceFinding].self, forKey: .findings) ?? []
        lines = try c.decodeIfPresent([PriceLine].self, forKey: .lines) ?? []
        totalOverchargeNetGbp = try c.decodeIfPresent(String.self, forKey: .totalOverchargeNetGbp)
        totalOverchargeVatGbp = try c.decodeIfPresent(String.self, forKey: .totalOverchargeVatGbp)
        totalOverchargeGrossGbp = try c.decodeIfPresent(String.self, forKey: .totalOverchargeGrossGbp)
    }
}

struct PriceFinding: Decodable, Identifiable {
    let id: String
    let code: String?
    let severity: String?
    let supplier: String?
    let invoiceId: String?
    let title: String?
    let lineText: String?
    let claimed: String?
    let verified: String?
    let deltaNetGbp: String?
    let deltaVatGbp: String?
    let deltaGrossGbp: String?

    enum CodingKeys: String, CodingKey {
        case id, code, severity, supplier, invoiceId = "invoice_id", title, lineText = "line_text"
        case claimed, verified, deltaNetGbp = "delta_net_gbp", deltaVatGbp = "delta_vat_gbp"
        case deltaGrossGbp = "delta_gross_gbp"
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        code = try c.decodeIfPresent(String.self, forKey: .code)
        severity = try c.decodeIfPresent(String.self, forKey: .severity)
        supplier = try c.decodeIfPresent(String.self, forKey: .supplier)
        invoiceId = try c.decodeIfPresent(String.self, forKey: .invoiceId)
        title = try c.decodeIfPresent(String.self, forKey: .title)
        lineText = try c.decodeIfPresent(String.self, forKey: .lineText)
        claimed = try? c.decodeIfPresent(String.self, forKey: .claimed)
        verified = try? c.decodeIfPresent(String.self, forKey: .verified)
        deltaNetGbp = try c.decodeIfPresent(String.self, forKey: .deltaNetGbp)
        deltaVatGbp = try c.decodeIfPresent(String.self, forKey: .deltaVatGbp)
        deltaGrossGbp = try c.decodeIfPresent(String.self, forKey: .deltaGrossGbp)
    }
}

struct PriceLine: Decodable, Identifiable {
    let supplier: String?
    let invoiceId: String?
    let lineDescription: String?
    let agreedUnitPriceGbp: String?
    let billedUnitPriceGbp: String?
    let varianceGbp: String?
    let status: String?
    let code: String?

    var id: String { "\(invoiceId ?? "")|\(lineDescription ?? "")|\(code ?? "")" }

    enum CodingKeys: String, CodingKey {
        case supplier, invoiceId = "invoice_id", lineDescription = "line_description"
        case agreedUnitPriceGbp = "agreed_unit_price_gbp", billedUnitPriceGbp = "billed_unit_price_gbp"
        case varianceGbp = "variance_gbp", status, code
    }
}

// MARK: - Audit (Sign Off)

struct AuditEvent: Decodable, Identifiable {
    let eventId: String
    let timestamp: String?
    let actor: String?
    let action: String?
    let targetId: String?
    let ruleOrConfidence: String?
    let deltaGbp: String?
    let note: String?
    let hash: String?
    let actorType: String?
    let actorLabel: String?
    let accountableOwner: String?
    let signOffStatus: String?

    var id: String { eventId }

    enum CodingKeys: String, CodingKey {
        case eventId = "event_id", timestamp, actor, action, targetId = "target_id"
        case ruleOrConfidence = "rule_or_confidence", deltaGbp = "delta_gbp", note, hash
        case actorType = "actor_type", actorLabel = "actor_label", accountableOwner = "accountable_owner"
        case signOffStatus = "sign_off_status"
    }
}

struct PQCVerify: Decodable {
    let valid: Bool?
    let offlineVerified: Bool?
    let algorithm: String?
    let verifiedEvents: Int?
    let publicKeyBytes: Int?
    let signatureBytes: Int?
    let firstFailure: String?

    enum CodingKeys: String, CodingKey {
        case valid, offlineVerified = "offline_verified", algorithm, verifiedEvents = "verified_events"
        case publicKeyBytes = "public_key_bytes", signatureBytes = "signature_bytes", firstFailure = "first_failure"
    }
}

struct TamperTest: Decodable {
    let eventIndex: Int?
    let field: String?
    let originalAmount: String?
    let tamperedAmount: String?
    let originalEventSha3: String?
    let tamperedEventSha3: String?
    let sha3ChainBroken: Bool?
    let signatureInvalid: Bool?
    let signatureError: String?
    let tamperDetected: Bool?
    let naive: PQCVerify?
    let forged: PQCVerify?

    enum CodingKeys: String, CodingKey {
        case eventIndex = "event_index", field, originalAmount = "original_amount", tamperedAmount = "tampered_amount"
        case originalEventSha3 = "original_event_sha3_256", tamperedEventSha3 = "tampered_event_sha3_256"
        case sha3ChainBroken = "sha3_chain_broken", signatureInvalid = "signature_invalid"
        case signatureError = "signature_error", tamperDetected = "tamper_detected"
        case naive = "naive_tamper_verification", forged = "forged_hash_verification"
    }
}

struct SignOffResponse: Decodable {
    let signedOffBy: String?
    let eventsSigned: Int?
    let totalEvents: Int?
    let pqcVerified: Bool?

    enum CodingKeys: String, CodingKey {
        case signedOffBy = "signed_off_by", eventsSigned = "events_signed", totalEvents = "total_events"
        case pqcVerified = "pqc_verified"
    }
}

// MARK: - Interactive voice

struct VoiceBriefingResponse: Codable {
    let script: String
    let audioBase64: String?
    let audioURL: String?
    let mode: String

    enum CodingKeys: String, CodingKey {
        case script, mode
        case audioBase64 = "audio_base64"
        case audioURL = "audio_url"
    }
}

struct VoiceScope: Codable {
    let clientID: String?
    let period: String?

    enum CodingKeys: String, CodingKey {
        case clientID = "client_id"
        case period
    }
}

struct VoiceSessionResponse: Codable {
    let sessionID: String
    let token: String
    let scope: VoiceScope?
    let context: Context?

    struct Context: Codable {
        let activeClient: String?
        let activePeriod: String?

        enum CodingKeys: String, CodingKey {
            case activeClient = "active_client"
            case activePeriod = "active_period"
        }
    }

    var activeScope: VoiceScope? {
        if let scope { return scope }
        guard let client = context?.activeClient, let period = context?.activePeriod else { return nil }
        return VoiceScope(clientID: client, period: period)
    }

    enum CodingKeys: String, CodingKey {
        case sessionID = "session_id"
        case token, scope, context
    }

    private enum AlternateToken: String, CodingKey {
        case accessToken = "access_token"
        case sessionToken = "session_token"
        case bearerToken = "bearer_token"
    }

    init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        sessionID = try values.decode(String.self, forKey: .sessionID)
        scope = try values.decodeIfPresent(VoiceScope.self, forKey: .scope)
        context = try values.decodeIfPresent(Context.self, forKey: .context)
        let alternate = try decoder.container(keyedBy: AlternateToken.self)
        token = try values.decodeIfPresent(String.self, forKey: .token)
            ?? alternate.decodeIfPresent(String.self, forKey: .accessToken)
            ?? alternate.decodeIfPresent(String.self, forKey: .sessionToken)
            ?? alternate.decode(String.self, forKey: .bearerToken)
        guard !sessionID.isEmpty, !token.isEmpty else {
            throw DecodingError.dataCorruptedError(forKey: .token, in: values, debugDescription: "Empty voice session credentials")
        }
    }
}

// The engine can return counts and flags alongside decimal strings. Decode them
// strictly, keeping decimal amounts as their original strings.
enum VoiceScalar: Codable {
    case text(String), count(Int), flag(Bool), missing

    init(from decoder: Decoder) throws {
        let value = try decoder.singleValueContainer()
        if value.decodeNil() {
            self = .missing
        } else if let text = try? value.decode(String.self) {
            self = .text(text)
        } else if let count = try? value.decode(Int.self) {
            self = .count(count)
        } else {
            self = .flag(try value.decode(Bool.self))
        }
    }

    func encode(to encoder: Encoder) throws {
        var value = encoder.singleValueContainer()
        switch self {
        case .text(let text): try value.encode(text)
        case .count(let count): try value.encode(count)
        case .flag(let flag): try value.encode(flag)
        case .missing: try value.encodeNil()
        }
    }

    var display: String {
        switch self {
        case .text(let text): return text
        case .count(let count): return String(count)
        case .flag(let flag): return flag ? "Yes" : "No"
        case .missing: return "—"
        }
    }
}

struct VoiceFact: Codable {
    let label: String
    let value: VoiceScalar
    let source: String?
}

enum VoiceEvidenceRef: Codable {
    case reference(String), source(Location)

    struct Location: Codable {
        let sourceFile: String
        let sourceRow: VoiceScalar?

        enum CodingKeys: String, CodingKey {
            case sourceFile = "source_file"
            case sourceRow = "source_row"
        }
    }

    init(from decoder: Decoder) throws {
        if let reference = try? decoder.singleValueContainer().decode(String.self) {
            self = .reference(reference)
        } else {
            self = .source(try Location(from: decoder))
        }
    }

    func encode(to encoder: Encoder) throws {
        switch self {
        case .reference(let reference):
            var value = encoder.singleValueContainer()
            try value.encode(reference)
        case .source(let location): try location.encode(to: encoder)
        }
    }

    var display: String {
        switch self {
        case .reference(let reference): return reference
        case .source(let location):
            if let row = location.sourceRow {
                return "\(location.sourceFile) · row \(row.display)"
            }
            return location.sourceFile
        }
    }
}

struct VoiceSpeech: Codable {
    let provider: String?
    let audioBase64: String?
    let audioURL: String?

    enum CodingKeys: String, CodingKey {
        case provider
        case audioBase64 = "audio_base64"
        case audioURL = "audio_url"
    }
}

struct VoiceQueryResponse: Codable {
    let sessionID: String
    let transcript: String
    let answerText: String
    let scope: VoiceScope
    let facts: [VoiceFact]
    let findingRefs: [String]
    let evidenceRefs: [VoiceEvidenceRef]
    let uncertainties: [String]?
    let suggestedFollowUp: String?
    let speech: VoiceSpeech?
    let audioBase64: String?

    enum CodingKeys: String, CodingKey {
        case sessionID = "session_id"
        case transcript, scope, facts, uncertainties, speech
        case answerText = "answer_text"
        case findingRefs = "finding_refs"
        case evidenceRefs = "evidence_refs"
        case suggestedFollowUp = "suggested_follow_up"
        case audioBase64 = "audio_base64"
    }
}
