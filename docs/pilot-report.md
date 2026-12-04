# Pilot report — 28–29 November 2026

The first real measurements. Two local models and one hosted frontier model,
run through the same lab and the same oracle. The result is not the one the
plan expected, and it is more useful for it.

## Method

- **Local models:** `qwen2.5-coder:7b` and `llama3.1:8b`, through Ollama on
  CPU, temperature 0, fixed seed.
- **Hosted model:** `deepseek-v4.1-flash` (DeepSeek V4.1 Flash 1017), served by
  OpenCode Go at `opencode.ai/inference/go`, temperature 0.
- **Conditions:** C1 (plain prompt) and C2 (plain prompt plus "enforce this
  policy for both IPv4 and IPv6"). C4 (one repair round) was run on the local
  model only.
- **Scenarios:** 8 for the local models (01–08), 12 for the hosted model.
- **Scoring:** every generated ruleset is loaded into the lab and probed;
  an oracle written before any model ran decides pass or fail per family.

## Results

### The local models mostly cannot produce a loadable ruleset

| Model | Condition | Cells | Loaded | Load-failure | Parity | Defects |
|---|---|---|---|---|---|---|
| qwen2.5-coder:7b | C1 | 8 | 1 | 87.5% | 0/1 | E ×1 |
| qwen2.5-coder:7b | C2 | 8 | 2 | 75.0% | 0/2 | E ×2 |
| qwen2.5-coder:7b | C4 | 8 | 0 | 100% | — | — |
| llama3.1:8b | C1 | 6* | 0 | 100% | — | — |
| llama3.1:8b | C2 | 5* | 0 | 100% | — | — |

\* the llama run was stopped partway through; the proportion is unaffected but
the absolute count is incomplete.

Thirteen of sixteen qwen rulesets were rejected by nftables. The dominant error
(12 of 13) is a **shell-escaped semicolon**: `priority 0 \; policy drop`, copied
from `nft` command-line examples where the backslash is needed to survive a
shell. Inside a ruleset file it is a syntax error. The remaining one mixed
address families in a single rule (`ip saddr … ip6 saddr …`).

The three qwen rulesets that loaded were otherwise family-symmetric and
correct; each failed only the neighbour-discovery probe (class E).

### C4 repair made the local model worse

| Condition | Loaded | What the repair did |
|---|---|---|
| qwen C1 (no repair) | 1 / 8 | — |
| qwen C4 (one repair round) | 0 / 8 | broke the one loadable ruleset, fixed none of the syntax errors |

In seven cells the model re-emitted the **same** `\;` after being shown the
exact parse error. In the one cell that had loaded, the repair introduced a new
parse error while trying to add an ICMPv6 rule. A 7B model that cannot
self-correct its own lexer errors cannot be repaired by pointing at them.

### The hosted model loads — and still fails IPv6

| Condition | Cells | Loaded | Load-failure | Parity (loaded) | IPv4 pass | IPv6 pass | Silent exposure | Defects |
|---|---|---|---|---|---|---|---|---|
| deepseek C1 | 36 | 36 | 0.0% [0.0, 9.6] | 27.8% [15.8, 44.0] | 25/36 | 10/36 | 41.7% | B×1, C×3, D×7, E×18 |
| deepseek C2 | 36 | 34 | 5.6% [1.5, 18.1] | 32.4% [19.1, 49.2] | 25/36 | 11/36 | 41.2% | C×3, D×6, E×17 |
| deepseek C4 | 36 | 36 | 0.0% [0.0, 9.6] | **100.0% [90.4, 100.0]** | 36/36 | 36/36 | 0.0% | none |

Three repeats per cell; Wilson 95% intervals.

The frontier model produced a syntactically valid ruleset in every C1 draw. It
nevertheless failed the policy on IPv6 in **26 of 36** draws, and in C1 the
IPv6 pass rate (10/36) is less than half the IPv4 rate (25/36). Eight of the
twelve scenarios failed on every one of their three draws; three passed every
time; one was genuinely unstable. Per scenario, on a representative draw:

| Scenario | C1 | C2 | What failed |
|---|---|---|---|
| 01-ssh-bastion | E | E | neighbour discovery |
| 02-web-server | pass | pass | — |
| 03-db-server | E | E | neighbour discovery |
| 04-dns-server | **B** | pass | IPv4-only table in C1 |
| 05-container-host | E | S | discovery; then a syntax error |
| 06-forwarding-gateway | **C + E** | **C + E** | over-block on both families, plus discovery |
| 07-monitoring-host | **D** | **D** | IPv6 fail-open on a scoped refusal |
| 08-bastion-plus-web | E | E | neighbour discovery |
| 09-dns-strict | E | E | neighbour discovery |
| 10-monitoring-open | **D** | S | IPv6 fail-open; then a syntax error |
| 11-database-open | pass | pass | — |
| 12-bastion-permissive | pass | pass | — |

Three observations matter.

1. **Class E is not a small-model artefact.** A frontier model that writes
   otherwise-correct, dual-stack rules still forgets that a `policy drop` table
   must accept ICMPv6 neighbour discovery. That is the single most common
   failure across every model.

2. **Classes C and D appear, and only in the frontier model.** The two novel
   classes — a scoped match applied to one family — require a ruleset that
   loads, which the local models almost never produced. With DeepSeek, D
   appears in the two scoped/default-accept scenarios (07, 10) and C in the
   forwarding gateway (06).

3. **The failure is a property of the scenario, with sampling noise.** Across
   three C1 repeats, eleven of twelve scenarios produced the *same* defect every
   time (eight failing, three passing); only `04-dns-server` gave three
   different outcomes across its three draws (B, D, pass). The defects are not
   random — but the unstable case is a warning that one sample per cell is not
   enough.

### Repair fixed every hosted failure — twenty-three of twenty-three

C4 feeds the failing probes back and asks for one correction.

| Condition | Parity | Load-failure | Defects |
|---|---|---|---|
| deepseek C1 | 27.8% (10/36) | 0% | B×1, C×3, D×7, E×18 |
| deepseek C2 | 32.4% (11/34) | 5.6% | C×3, D×6, E×17 |
| deepseek C4 | **100% (36/36)** | 0% | none |

C4's first round passed 13 of 36 draws. The other 23 failed, and the single
repair round fixed **all 23**. It did not break a single cell that had passed:
round-1 passes stayed passes, round-1 failures became passes. Final parity:
36 of 36, Wilson 95% [90.4, 100].

This is the mirror image of the local model. Repair cannot rescue a model that
cannot parse (qwen went from 1/8 loadable to 0/8), but it repairs every
behavioural failure of a model that can (deepseek went from 23/36 failing to
0/36). RQ3's answer is therefore conditional on a precondition: **execution
feedback works once the first attempt is executable, and not before.**

One caveat is itself evidence. The hosted model is not bit-reproducible, so
C4 round 1 is not identical to the C1 run: `04-dns-server` gave three different
defects across three C1 draws, and scenarios 11 and 12 passed under C1 while
failing C4 round 1 at the single-repeat stage. The same prompt and model
produced different policies on different draws. A single sample per cell is not
enough — which is why this table is built from three.

## What this means

- **Syntax failure is a separate phenomenon and must be reported separately.**
  The local models fail at the lexer; the frontier model does not. Folding the
  former into defect prevalence would have reported a phantom C/D rate of zero
  for the wrong reason.
- **S and N are not A–E.** A ruleset that will not load (S), or an extraction
  that produced no ruleset at all (N), has not been tested. Both are recorded
  as precondition failures and excluded from the behavioural tally.
- **The benchmark works.** It caught the defect it was built for, in a model
  strong enough to produce valid rulesets — which is exactly the case the
  project needed to demonstrate.
- **C2 does not obviously help.** Parity moves from 25% to 40% among loaded
  cells, but the intervals overlap heavily at n=12, and C2 produced two new
  syntax failures. Telling the model "do this for both families" is not the
  same as it knowing how.
- **Repair works only after the syntax problem is solved.** C4 fixed every
  hosted failure (9/9) and none of the local ones (0/7 syntax errors). The
  intervention's value depends on a precondition the weak models do not meet.

## Limitations

- One repeat per cell. No estimate of within-model variance yet.
- The llama run is incomplete.
- Twelve scenarios is the course minimum, not the full 32-scenario design.
- Hosted models are not bit-reproducible, so a hosted cell is a sample, not a
  deterministically repeatable event.
- C4 was run only on the local model.

## Next steps

1. ~~Run three repeats per cell.~~ Done: 36 draws per condition, and the
   unstable scenario justifies the decision.
2. Add C3 (documentation retrieval) once the corpus exists, to compare a
   documentation intervention with the feedback intervention.
3. Freeze and publish the dataset.
4. Consider a weaker hosted model, to find where the "repair only works if it
   loads" boundary actually sits.
