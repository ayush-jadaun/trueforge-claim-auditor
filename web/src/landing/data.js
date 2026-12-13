// Static sample for the landing page. Every figure below was produced by BimaAudit's rules engine on the synthetic
// case `cases/sample-settlement-pdf` (run_case + plain.from_audit) and copied here as-is. Nothing on the page computes
// an amount. The policy (Synthetic Shield Basic) and the insurer (DemoCare Insurance Co.) are fictional.

export const SAMPLE_LABEL = "Sample claim · synthetic data";

export const CLAIM = {
  id: "sample-settlement-pdf",
  policy: "Synthetic Shield Basic",
  insurer: "DemoCare Insurance Co.",
  sumInsured: 300000,
  days: 4,
  roomCharged: 6000,
  roomLimit: 3000,
  files: [
    { name: "bill.csv", kind: "Hospital bill", sub: "7 itemised lines, ₹78,000" },
    { name: "settlement.pdf", kind: "Settlement letter", sub: "Partly settled, ₹37,350 paid" },
    { name: "Shield Basic", kind: "Policy wording", sub: "Built-in sample policy" },
  ],
};

export const MONEY = { billed: 78000, allows: 44100, paid: 37350, owed: 6750, overDeducted: 7500 };

// bill row -> billed, what the policy allows, what the insurer paid
export const LINES = [
  { row: 1, name: "Private room rent", billed: 24000, ours: 12000, paid: 12000, verdict: "agreed", cut: true, reason: "₹6,000 a day capped at ₹3,000 a day for 4 days", clause: "§4.1" },
  { row: 2, name: "Nursing charges", billed: 4000, ours: 2000, paid: 2000, verdict: "agreed", cut: true, reason: "Paid at 3,000 / 6,000 = 0.5 of billed", clause: "§4.3" },
  { row: 3, name: "Surgeon fee", billed: 20000, ours: 10000, paid: 10000, verdict: "agreed", cut: true, reason: "Paid at 3,000 / 6,000 = 0.5 of billed", clause: "§4.3" },
  { row: 4, name: "OT charges", billed: 10000, ours: 5000, paid: 5000, verdict: "agreed", cut: true, reason: "Paid at 3,000 / 6,000 = 0.5 of billed", clause: "§4.3" },
  { row: 5, name: "Pharmacy", billed: 15000, ours: 15000, paid: 7500, verdict: "over", cut: true, reason: "Payable in full under the policy. The insurer applied the room-rent ratio.", clause: "§4.3 · IRDAI" },
  { row: 6, name: "Ultrasound abdomen", billed: 3000, ours: 3000, paid: 3000, verdict: "agreed", cut: false, reason: "Payable in full under the policy", clause: "" },
  { row: 7, name: "Syringe consumables", billed: 2000, ours: 2000, paid: 2000, verdict: "agreed", cut: false, reason: "Payable in full under the policy", clause: "" },
];

export const CLAUSES = {
  room: { id: "§4.1", text: "Room rent limited to 1% of Sum Insured per day" },
  prop: {
    id: "§4.3",
    lead: "If room rent exceeds limit, associated medical expenses are paid in the same proportion ",
    key: "(not applied to pharmacy, consumables, implants, diagnostics",
    tail: " — IRDAI Master Circular 2020)",
  },
  copay: { id: "§6.1", text: "Co-payment of 10% on every admissible claim" },
};

export const RULE = {
  code: "REG-NO-PROP-NON-AME",
  title: "No proportionate deduction on pharmacy, consumables, implants, devices, diagnostics",
  circular: "IRDAI circular on proportionate deduction norms, June 2020",
  plain: "Medicines, consumables, implants, medical devices and diagnostics are never cut in proportion to room rent.",
};

// plain.from_audit -> cuts
export const CUTS = [
  {
    key: "room",
    label: "Room above your daily limit",
    verdict: "correct",
    amount: 12000,
    rows: [1],
    clause: "Shield Basic §4.1 · Room rent limited to 1% of Sum Insured per day",
    why: "Your room cost ₹6,000 a day and your policy pays up to ₹3,000 a day, so the difference isn't covered.",
  },
  {
    key: "prop",
    label: "Charges cut in proportion to the room",
    verdict: "correct",
    amount: 17000,
    rows: [2, 3, 4],
    clause: "Shield Basic §4.3 · associated medical expenses are paid in the same proportion",
    why: "Because the room cost more than your limit, your policy pays these charges in the same proportion (₹3,000 of every ₹6,000).",
  },
  {
    key: "pharmacy",
    label: "Medicines halved",
    verdict: "too_much",
    amount: 7500,
    rows: [5],
    clause: "Shield Basic §4.3 · “not applied to pharmacy, consumables, implants, diagnostics”, and IRDAI's June 2020 circular",
    why: "They paid ₹7,500 of ₹15,000 for row 5 (Pharmacy); your policy allows ₹15,000. Medicines, consumables, implants, medical devices and diagnostics are never cut in proportion to room rent.",
  },
  {
    key: "copay",
    label: "Co-pay of 10%",
    verdict: "under",
    amount: 4150,
    rows: [],
    clause: "Shield Basic §6.1 · Co-payment of 10% on every admissible claim",
    why: "They took ₹4,150, less than the ₹4,900 your policy allows. That works in your favour, and it's why the amount you may be owed is ₹6,750 rather than ₹7,500.",
  },
];

// The bill split two ways, on one scale of ₹78,000. Segments are engine figures, not estimates.
export const SPLIT = {
  insurer: [
    { k: "Paid to you", v: 37350, tone: "paid" },
    { k: "Room above limit", v: 12000, tone: "cut" },
    { k: "Proportionate cut", v: 17000, tone: "cut" },
    { k: "Co-pay", v: 4150, tone: "copay" },
    { k: "Medicines halved", v: 7500, tone: "bad" },
  ],
  policy: [
    { k: "Payable", v: 44100, tone: "paid" },
    { k: "Room above limit", v: 12000, tone: "cut" },
    { k: "Proportionate cut", v: 17000, tone: "cut" },
    { k: "Co-pay", v: 4900, tone: "copay" },
  ],
};

// What the insurer's deduction sheet says vs. what it means. Codes are the reason codes the engine reads.
export const CODES = [
  { code: "Row 1 · Clause 4.1 room rent above 1% of SI", amt: 12000, plain: "Your room cost ₹6,000 a day; the policy covers ₹3,000. You pay the difference.", fair: "Matches your policy" },
  { code: "Row 2 · Clause 4.3 proportionate deduction", amt: 2000, plain: "Nursing paid at half, because the room was over the limit.", fair: "Matches your policy" },
  { code: "Row 3 · Clause 4.3 proportionate deduction", amt: 10000, plain: "Surgeon's fee paid at half, for the same reason.", fair: "Matches your policy" },
  { code: "Row 4 · Clause 4.3 proportionate deduction", amt: 5000, plain: "Operation theatre paid at half, for the same reason.", fair: "Matches your policy" },
  { code: "Row 5 · Clause 4.3 proportionate deduction", amt: 7500, plain: "Medicines paid at half too. The clause itself says the ratio isn't applied to pharmacy.", fair: "Possible discrepancy", bad: true },
  { code: "Clause 6.1 co-payment", amt: 4150, plain: "Your 10% share. They took less than the policy allows.", fair: "Less than allowed" },
];

export const CHECK_GROUPS = [
  {
    group: "Policy terms",
    items: [
      { id: "room", name: "Room-rent limit", clause: "§4.1", quote: "Room rent limited to 1% of Sum Insured per day", hl: "1% of Sum Insured per day", plain: "Your plan pays up to a fixed amount per day for the room. Anything above it is yours to pay.", sample: "₹3,00,000 sum insured, so up to ₹3,000 a day." },
      { id: "copay", name: "Co-payment", clause: "§6.1", quote: "Co-payment of 10% on every admissible claim", hl: "10% on every admissible claim", plain: "The share of every claim that you always pay yourself.", sample: "The engine checks the insurer took the right share, no more." },
      { id: "sub", name: "Sub-limits", clause: "§7.1", quote: "Cataract limited to INR 40,000 per eye", hl: "INR 40,000 per eye", plain: "A maximum payout for specific treatments, whatever the bill says.", sample: "Applied only when your procedure has one." },
      { id: "wait", name: "Waiting periods", clause: "§3", quote: "Waiting periods: 30 days initial, 36 months pre-existing, 24 months listed procedures", hl: "36 months pre-existing", plain: "How long after you buy the policy certain illnesses start being covered.", sample: "Checked against your policy start and admission dates." },
      { id: "window", name: "Before and after hospital", clause: "§2.3", quote: "Pre-hospitalisation 30 days, post-hospitalisation 60 days", hl: "30 days", plain: "Bills from the days before admission and after discharge that are still covered.", sample: "Checked against your admission and discharge dates." },
    ],
  },
  {
    group: "Deductions",
    items: [
      { id: "prop", name: "Proportionate deduction", clause: "§4.3", quote: "If room rent exceeds limit, associated medical expenses are paid in the same proportion (not applied to pharmacy, consumables, implants, diagnostics — IRDAI Master Circular 2020)", hl: "not applied to pharmacy, consumables, implants, diagnostics", plain: "If your room cost more than the limit, related charges can be cut in the same ratio. Medicines, consumables, implants and tests should not be.", sample: "This is the clause behind the sample's possible discrepancy." },
      { id: "nonpay", name: "Non-payable items", clause: "§5.1", quote: "Items in IRDAI List I (non-medical / non-payable) are excluded", hl: "IRDAI List I", plain: "Things like admission kits and toiletries that policies exclude.", sample: "Matched from a published list, not guessed by AI." },
    ],
  },
  {
    group: "Settlement details",
    items: [
      { id: "arith", name: "The letter's own arithmetic", clause: "Letter", quote: "Net payable: ₹37,350", hl: "₹37,350", plain: "Whether the figures on the settlement letter add up, line by line and in total.", sample: "If the letter's totals don't add up, the audit stops and says so." },
      { id: "si", name: "Sum insured left", clause: "Schedule", quote: "Sum insured remaining: ₹3,00,000", hl: "₹3,00,000", plain: "The payout can't be more than the cover you have left this policy year.", sample: "Taken from your policy schedule." },
      { id: "docs", name: "Missing documents", clause: "§9.2", quote: "Documents required for reimbursement", hl: "Documents required", plain: "Whether a claim was held back because a required document wasn't sent.", sample: "If one is missing, BimaAudit drafts a request to the hospital instead." },
    ],
  },
];

export const LADDER = [
  { when: "Day 0", title: "Grievance to the insurer", text: "BimaAudit drafts it from the audit. You read it, edit it if you like, and approve before it goes.", rule: "Only figures from the audit are allowed in the letter" },
  { when: "Day 14", title: "Insurer's deadline", text: "Insurers must resolve a grievance within 14 days. Silence counts as no reply.", rule: "IRDAI Master Circular 2024, 14-day resolution" },
  { when: "After 14 days", title: "IRDAI Bima Bharosa", text: "If the reply doesn't resolve it, or never comes, the complaint can go to the regulator's portal.", rule: "IRDAI Bima Bharosa" },
  { when: "After one month", title: "Insurance Ombudsman", text: "If the insurer rejects the grievance, replies unsatisfactorily or doesn't reply within a month. File within a year. Awards go up to ₹50 lakh.", rule: "Insurance Ombudsman Rules 2017, Rule 14(3), 17(3)" },
];

export const FAQ = [
  ["Is this legal advice?", "No. BimaAudit compares your settlement with your policy wording and shows where they don't seem to match. For a legal opinion, speak to a lawyer or an insurance adviser."],
  ["What does a “possible discrepancy” mean?", "It means a deduction doesn't follow the policy clause or regulator rule it relies on, as we read them. It isn't a ruling. The insurer decides, and if you disagree with its answer you can escalate."],
  ["Will my insurer have to pay the difference?", "Not necessarily. If it refuses or doesn't reply within 14 days, you can take the complaint to Bima Bharosa, and later to the Insurance Ombudsman. BimaAudit shows which route is open and by when."],
  ["Which documents do I need?", "Your itemised hospital bill, the insurer's settlement letter or deduction sheet, and your policy wording. Without the settlement letter, BimaAudit can still check the bill against your policy."],
  ["Can I upload a photo or a scan of my bill?", "Not yet. The bill needs to be a CSV file or a PDF with selectable text."],
  ["Does AI decide the amounts?", "No. AI reads your documents and writes the explanations. Every amount comes from a fixed rules engine, and each one cites the bill line and policy clause it came from."],
  ["Does it work with my insurer's policy?", "Upload the policy wording as a PDF. BimaAudit drafts its rules, checks that each rule's quote appears word for word in the PDF, and asks you to approve them before your claim is checked."],
  ["Is anything sent to my insurer automatically?", "No. A grievance or document request waits for your approval. In this demo, approved letters go to a mock outbox, not to a real insurer."],
];
