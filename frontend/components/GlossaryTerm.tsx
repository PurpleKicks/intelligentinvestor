const GLOSSARY: Record<string, string> = {
  chokepoint:
    "A supply-chain node that is hard to replace quickly (concentrated suppliers, long requalification, few substitutes). Higher score = more fragile dependency.",
  oversubscription:
    "Demand exceeds capacity to deliver. Scored from graph supply tension, market-share gains, pricing power and growth — graph evidence is required for a band.",
  "graph gate":
    "A company only enters the ranked screen if it has a published supply-chain edge to a sufficiently important node (chokepoint >= 20 or dependency >= 0.5).",
  rNPV:
    "Risk-adjusted NPV: each drug program valued at peak sales weighted by its probability of approval, minus development costs, summed across the pipeline.",
  PTRS:
    "Probability of reaching the market (approval) from the current clinical stage, using published industry base rates.",
  "promise regime":
    "How the market price compares with the company's promise: conservative floor vs conditional-PoS global-peak base vs acquisition-lens ceiling. Undervalued / Fairly valued / Overvalued.",
  "monte carlo":
    "Simulated distribution of per-share value around the rNPV base: correlated trial approvals, peak-sales draws, and a financing/dilution state. p10/p50/p90 are percentiles across simulated paths, not targets.",
  "catch score":
    "Pre-regime ranking score: value ratio vs price, oversubscription, chokepoint strength and clinical signal. No market/sector risk included.",
  regime:
    "Market/sector weather state (growing/flat/crashing) from price and macro history. Applied only at final portfolio assembly, never in sector rankings.",
};

export default function GlossaryTerm({ term, children }: { term: string; children: React.ReactNode }) {
  return (
    <span className="ii-term" title={GLOSSARY[term] ?? term}>
      {children}
    </span>
  );
}
