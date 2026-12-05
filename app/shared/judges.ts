import type { Slide } from './schema.ts';

export const JUDGE_TOPICS = ['determinism', 'fx', 'roi', 'pqc', 'pocket-fd'] as const;
export type JudgeTopic = (typeof JUDGE_TOPICS)[number];

const spec = 'CloseOS locked specification';
const progress = 'CloseOS build ledger';

const answer = (topic: JudgeTopic, title: string, bullets: string[], sources: string[]): Slide => ({
  id: `qa-judge-${topic}`,
  answer: true,
  layout: 'statement',
  title,
  bullets,
  sources,
});

export const judgeAnswers: Record<JudgeTopic, { label: string; question: string; slide: Slide }> = {
  determinism: {
    label: 'ALFRD / Determinism',
    question: 'How does CloseOS keep VAT calculations deterministic?',
    slide: answer('determinism', 'Deterministic VAT, traceable to the receipt', [
      'Python Decimal and explicit UK VAT rules compute each return box.',
      'The Q2 result matches the HMRC worked example to the penny.',
      'Each figure links to its source file, row and rule. The audit log records the decision.',
    ], [`${spec}, sections 2.1 and 3`]),
  },
  fx: {
    label: 'Wise / FX',
    question: 'How does CloseOS handle FX and rounding?',
    slide: answer('fx', 'Foreign-currency invoices retain their lineage', [
      'US dollar export invoices use HMRC monthly rates for the VAT calculation.',
      'The calculation uses Decimal with half-up rounding and exports exact decimal strings.',
      'Lineage identifies the source invoice and UK VAT rule. Pocket FD tracks the FX effect on cash.',
    ], [`${spec}, sections 2.1, 2.4 and 3`]),
  },
  roi: {
    label: 'McKinsey / ROI',
    question: 'Where does a bookkeeping practice save time, and how would you measure it?',
    slide: answer('roi', 'Measure reviewer time per close', [
      'Each VAT box links to source evidence, so reviewers can start from the figure under review.',
      'The Chase flow groups unresolved receipts into one follow-up for the founder.',
      'A pilot can compare reviewer time per close, outstanding exceptions and correction rates.',
    ], [`${spec}, sections 2.1 and 2.2`]),
  },
  pqc: {
    label: 'Meta / PQC',
    question: 'What does the post-quantum seal prove?',
    slide: answer('pqc', 'The audit seal detects tampering', [
      'A hash chain records the sequence of audit events.',
      'The post-quantum signature seals the audit log and Q3 VAT return together.',
      'The verification demo detects a penny change. Partner sign-off records accountability.',
    ], [`${progress}, Post-Quantum Audit Seal and Live Reviewer Feedback`]),
  },
  'pocket-fd': {
    label: 'Kickstart / Pocket FD',
    question: 'How does Pocket FD help Maya decide whether to take the wholesale deal?',
    slide: answer('pocket-fd', 'Model the deal from reconciled cash', [
      'Pocket FD reconciles operating profit with bank movements, including equipment and VAT.',
      'The Steamline simulator starts with the reconciled bank balance and projects weekly cash.',
      'Maya can test terms, deposit, price and credit before committing to the deal.',
    ], [`${spec}, sections 2.4 and 5`]),
  },
};
