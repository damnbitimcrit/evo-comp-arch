# Limits-register proposals from the Recursive evolution workstream

- **Date:** 2026-12-02 · **Session:** `recursive-evolution` · **Status:** proposals. Formal curates the register; the owner adopts. The JSON blocks follow the entry format of `architecture/limits-register/register.json` on `ws/formal` @ `09f4922`.

## RE-1. Correlated judges cannot calibrate one another

| Category | What it rules out | What it rests on | What stays open |
|---|---|---|---|
| Mathematical impossibility (non-identifiability) | Estimating a judge's miss rate, or the rate of bad proposals, from the verdicts of judges alone, when every judge may share a common cause whose effect on their errors is unrestricted | Latent-class identifiability. Without conditional independence of the judges' errors given the truth (Dawid–Skene; Hui–Walter), or a correct, assumed dependence model, the quantity's identified set is the whole interval [0, 1] whenever the judges' acceptance rate is strictly between 0 and 1 | Ground truth from outside the judges' causal ancestry, even a small amount (seeded known-bad items; a verified subset); three or more groups of judges that are conditionally independent and informative (true diversity); an assumed dependence model, at the price of assumptions the verdicts cannot test |

**Why it matters here.** Every judge in this project shares the model family, the prompts and the inputs (`architecture/governance/graphs/self-approval.md`). So agreement between sessions cannot, by itself, tell how often they miss the same defect. The cross-session seeded-defect campaign (P1 there) is the route this entry leaves open: a seeded defect's label is fixed outside the judges, so a judge's miss rate on seeds is a plain binomial proportion.

**Evidence status.** One research agent, not yet independently source-checked. Its sources and access levels:
- Dawid and Skene 1979, *J. R. Stat. Soc. C* 28(1), doi 10.2307/2346806: metadata and abstract only (JSTOR blocked); the conditional-independence assumption confirmed through two secondary descriptions.
- Hui and Walter 1980, *Biometrics* 36(1):167-171: abstract only; conditions confirmed through the Collins and Huynh 2014 review (PMC4199084, opened in full).
- Vacek 1985; Torrance-Rynard and Walter 1997; Spencer 2012: abstracts only. Dependence makes error rates look too low ("error rates for both tests can be substantially underestimated", Vacek).
- Albert and Dodd 2004 (abstract) and 2008 (PMC2755302, opened): with few tests the dependence structure cannot be chosen from the data; a small verified subset largely removes the bias (the 2%, 5% and 20% figures came from a tool extraction and are not byte-verified).
- Allman, Matias and Rhodes 2009, arXiv 0809.5032v2 (opened): three conditionally independent views generically suffice (Kruskal).
- Chen, Rambachan and Tamer, arXiv 2606.15031v2 (opened): for arbitrarily dependent LLM reports, prevalence is completely unidentified, "Identifying power comes instead from" external calibration. The step from prevalence to miss rate is the agent's reasoning.
- Zhang and Martinez, arXiv 2510.23874v5 (opened): a conditional-independence model's 95% intervals for the false-acceptance rate missed the human-label value in 42 of 42 settings.

```json
{
  "id": "RE-1",
  "title": "Correlated judges cannot calibrate one another",
  "category": "mathematical-impossibility",
  "rules_out": "Estimating a judge's miss rate, or the prevalence of bad proposals, from judges' verdicts alone when all judges may share a common cause with unrestricted effect on their errors given the truth",
  "rests_on": "Latent-class identifiability: without conditional independence of errors given the truth (Dawid-Skene; Hui-Walter) or a correct assumed dependence model, the identified set is [0,1] whenever acceptance is strictly between 0 and 1 (Chen, Rambachan and Tamer 2026, Proposition 1, for prevalence)",
  "stays_open": "Ground truth from outside the judges' causal ancestry, even a small verified subset or seeded known-bad items (Albert and Dodd 2008); three or more conditionally independent informative judge groups (Allman, Matias and Rhodes 2009); assumed dependence models, whose assumptions the verdicts cannot test (Albert and Dodd 2004)",
  "status": "proposed",
  "origin": "recursive-evolution, 2026-12-02, architecture/limits-register/proposals/2026-12-02-recursive-evolution-entries.md",
  "evidence": [
    "Single research agent, primary sources as listed with access levels; not yet independently source-checked [source/unverified mix]",
    "Application to this project's sessions: architecture/governance/graphs/self-approval.md [reasoned]"
  ]
}
```

## On existing proposals

- **Formal's L123 (Authorization regress, Theorem 23.1).** Supported. This workstream's authority model reaches the same conclusion in a running lifecycle: without the outside authority every layer above policies freezes (`architecture/governance/authority-model.md`, configuration C4; two encodings agree to the state).
- **L6 (self-certification), as amended by Prior-art's NEW-F13F14-02 and Formal's Theorem 23.2.** Supported, with the qualification this session's independent re-check added: the hypotheses include that consistency and soundness are stated with a standard provability predicate (`architecture/proposals/2026-12-02-recursive-evolution-prior-art-f13f14-reverification.md`).
- **Partial adoption is not a limit.** That a verified bundle's evidence does not carry over to its parts is a property of the evidence, not of nature: it is removed by binding approvals to content (`architecture/governance/notes/partial-adoption.md`). It is listed here only so that nobody files it as one.
