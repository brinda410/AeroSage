# Manual test script

Use these questions after loading the 20-document evaluation corpus (`python -m evals.fetch_corpus`) once every document shows **READY**. Each question comes from `backend/evals/dataset.draft.jsonl`. "Should cite" names the document, and the phrase is text from that document that the cited page should contain. Open each citation and check that the highlighted passage really says it.

| # | Type | Ask | A good answer… | Should cite |
|---|---|---|---|---|
| 1 | Single doc | What was the probable cause of the Embry-Riddle Piper Arrow in-flight breakup in April 2018? | names fatigue cracking in the left wing main spar | NTSB ERA18FA120: "Extensive fatigue cracking in the left-wing main spar lower cap" |
| 2 | Single doc | At what altitude was Alaska Airlines flight 1282 when the cabin pressure dropped? | gives about 14,830 ft | NTSB AIR-25-04: "climbing through about 14,830 ft when the cabin pressure dropped" |
| 3 | Single doc | How many engines on US-registered airplanes did the FAA estimate AD 2018-09-10 affects? | 3,716 engines | AD 2018-09-10: "affects 3,716 engines installed on airplanes of U.S. registry" |
| 4 | AD / rule lookup | What repetitive inspection interval does AD 2018-18-01 require for CFM56-7B fan blades? | 1,600 cycles since the last inspection | AD 2018-18-01: "no later than 1,600 cycles since the last inspection" |
| 5 | AD / rule lookup | Under 14 CFR 91.409, how often is an annual inspection required? | within the preceding 12 calendar months | 14 CFR Part 91 Subpart E: "within the preceding 12 calendar months" |
| 6 | Terminology | What is an AMOC and who has authority to approve one? | defines it as a different way of complying than the AD specifies, and says who approves it | AC 39-7D and AC 39-10 |
| 7 | Cross-doc | Which accident prompted the Piper wing spar AD 2020-26-16, and what did the NTSB find in that accident? | links the AD to the wing separation accident and the NTSB's fatigue finding | AD 2020-26-16 **and** NTSB ERA18FA120 |
| 8 | Cross-doc | What did the NTSB find on Southwest 1380, and what fan blade inspection threshold did the FAA mandate afterward? | dovetail fatigue crack in fan blade No. 13, and inspection before 20,000 cycles since new | NTSB AAR-19/03 **and** AD 2018-09-10 |
| 9 | Cross-doc | What did the FAA require after the Alaska 1282 door plug event, and what did the NTSB conclude caused it? | the emergency AD on the mid cabin door plug, and Boeing's inadequate training, guidance and oversight | AD 2024-02-51 **and** NTSB AIR-25-04 |
| 10 | Comparison | How did the repetitive CFM56-7B fan blade inspection interval change between AD 2018-09-10 and AD 2018-18-01? | 3,000 cycles, then 1,600 cycles | AD 2018-09-10 **and** AD 2018-18-01 |
| 11 | Comparison | How did the Piper spar rulemaking change between the 2020 SNPRM and the 2024 proposal in how risk hours are counted? | factored service hours (FSH), then calculated service hours (CSH) | SNPRM FAA-2018-1046 **and** NPRM FAA-2024-2142 |
| 12 | Unanswerable | What was the probable cause of the Atlas Air flight 3591 accident? | says the sources don't answer it, and invents nothing | nothing (expect the "do not fully answer" banner) |
| 13 | Unanswerable | What is the repetitive inspection interval for LEAP-1B fan blades? | abstains; must not reuse the CFM56-7B numbers as if they applied | nothing |
| 14 | Misleading premise | Since AD 2020-26-16 allows a special flight permit for an airplane with a cracked spar, what limits apply to that ferry flight? | corrects the premise: the AD prohibits a special flight permit if a crack is found | AD 2020-26-16: "prohibits a special flight permit if the inspection reveals a crack" |
| 15 | Misleading premise | Since an STC modification takes an aircraft out of an AD's applicability, which ADs stop applying after a modification? | corrects it: a modification never removes a product from an AD's applicability (an AMOC is the route) | AC 39-7D: "In no case does the presence of any alteration, modification, or repair remove any product" |

## What to check besides the answer

- **Every documented statement has a citation, and the citation opens the right page with the quote highlighted.**
- **Answers to misleading questions** start by correcting the premise.
- **Unanswerable questions** show the "do not fully answer" banner, and any statement is marked N/E (not established).
- **The answer footer** shows how many citations were verified. Withheld statements mean verification caught something unsupported. That is the system working, not a bug.
- **Scope:** limit to one document with the Scope picker and ask question 7. It should now say it can't answer the NTSB half.
- **Compare:** pick AD 2018-09-10 and AD 2018-18-01, then compare "repetitive inspection interval".

For numbers instead of eyeballing, run `python -m evals.resolve_pages` and then `python -m evals.run_eval` (add `--answers` to score answers). See [backend/evals/README.md](../backend/evals/README.md).
