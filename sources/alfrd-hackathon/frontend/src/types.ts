export type BoxNumber = 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9;
export type Health = { status: 'ok'; client: string; this_week_ingested: boolean };
export type VatBox = { box: BoxNumber; label: string; amount_gbp: string; rule: string; evidence_count: number };
export type CloseSummary = {
  kpis: {
    total_volume_gbp: string;
    auto_matched_pct: number | string;
    open_exceptions: number;
    net_vat_due_gbp: string;
    bank_closing_gbp: string;
  };
  vat_return: { period_key: string; boxes: VatBox[] };
  q2_calibration: {
    expected_net_vat: string; computed_net_vat: string; exact_match: boolean;
    computed_boxes?: Partial<Record<BoxNumber, string>>;
  };
  pre_filing_checks?: Partial<Record<'bank_reconciled' | 'vat_split_verified' | 'export_waybills_verified' | 'security_cleared', boolean>>;
};
export type Evidence = {
  id: string; date: string; counterparty: string; channel: string;
  net_gbp: string; vat_gbp: string; vat_rate: string | number; uk_rule: string;
  source_file: string; source_row: number | string; snippet: string;
  receipt_image_url?: string;
  verified_waybill?: string;
};
export type Decision = 'approve' | 'flag' | 'chase';
export type ExceptionItem = {
  id: string; code: string; title: string; amount_gbp: string;
  status: 'open' | 'auto_resolved' | 'approved' | 'flagged';
  evidence: string | Record<string, unknown> | unknown[];
  suggested_action: string;
};
export type AuditActorType = 'deterministic_rule' | 'ai_triage' | 'human';
export type AuditSignOffStatus = 'signed_off' | 'pending_partner_signoff';
export type AuditEvent = Readonly<{
  event_id: string; timestamp: string; actor: string; action: string;
  target_id: string; rule_or_confidence: string; delta_gbp: string; note: string;
  actor_type?: AuditActorType;
  actor_label?: string;
  accountable_owner?: string;
  sign_off_status?: AuditSignOffStatus;
}>;
export type PqcVerifyResult = {
  valid: boolean;
  offline_verified: boolean;
  algorithm: string;
  verified_events: number;
  public_key_bytes: number;
  signature_bytes: number;
  first_failure: string | null;
};
export type PqcTamperResult = {
  event_index: number;
  field: string;
  original_amount: string;
  tampered_amount: string;
  original_event_sha3_256: string;
  tampered_event_sha3_256: string;
  sha3_chain_broken: boolean;
  signature_invalid: boolean;
  signature_error: string | null;
  tamper_detected: boolean;
};
export type SignOffResult = {
  signed_off_by: string;
  events_signed: number;
  total_events: number;
  pqc_verified: boolean;
  audit_event: AuditEvent;
};
export type DecisionResult = { exception: ExceptionItem; updated_summary: CloseSummary; audit_event: AuditEvent };
export type IngestResult = {
  before_vs_after: {
    cleared_exceptions: number | string[]; remaining_exceptions: number | string[];
    vat_delta_gbp: string; voice_note_transcript: string; draft_whatsapp_chase: string;
  };
  audit_event: AuditEvent;
};
export type SecurityAlert = {
  id: string; severity: 'CRITICAL' | 'HIGH' | 'MEDIUM';
  category: 'prompt_injection' | 'bec_phishing' | 'price_variance';
  title: string; source_file: string; status: 'quarantined' | 'blocked' | 'review';
  details: string | Record<string, unknown>;
  comparison?: { claimed: Record<string, string>; verified: Record<string, string> };
};
export type ProfitToCash = {
  operating_profit_gbp: string; bank_net_change_gbp: string; closing_bank_gbp: string;
  bridge_items: { key: string; label: string; amount_gbp: string; explanation: string }[];
};
export type SimulationInput = {
  monthly_kg: number; price_per_kg: string; payment_terms_days: number;
  upfront_deposit_pct: number; credit_facility_gbp: number;
};
export type SimulationResult = {
  min_cash_gbp: string; cash_cliff_week: number | null;
  verdict: 'DO_NOT_TAKE' | 'COUNTER_OFFER' | 'SAFE';
  weekly_series: { week: number; cash_in: string; cash_out: string; closing_balance: string }[];
  recommendation: string;
};
export type Briefing = { script: string; audio_base64?: string | null; audio_url?: string | null; mode: 'elevenlabs' | 'dry_run' };

export interface ConsoleApi {
  health(): Promise<Health>;
  summary(included: boolean): Promise<CloseSummary>;
  evidence(box: BoxNumber, included: boolean, signal?: AbortSignal): Promise<Evidence[]>;
  exceptions(included: boolean): Promise<ExceptionItem[]>;
  decide(id: string, decision: Decision): Promise<DecisionResult>;
  ingest(): Promise<IngestResult>;
  alerts(): Promise<SecurityAlert[]>;
  profitToCash(): Promise<ProfitToCash>;
  simulate(input: SimulationInput, signal?: AbortSignal): Promise<SimulationResult>;
  audit(): Promise<AuditEvent[]>;
  briefing(): Promise<Briefing>;
}

export type PriceAuditLine = {
  supplier: string;
  invoiceId: string;
  description: string;
  agreedUnitPrice: string;
  billedUnitPrice: string;
  variance: string;
  overcharge: boolean;
};

export type PracticeRisk = 'critical' | 'high' | 'medium' | 'low';
export type PracticeClient = {
  id: string;
  name: string;
  deadline: string | null;
  obligation?: string;
  risk: PracticeRisk;
};
