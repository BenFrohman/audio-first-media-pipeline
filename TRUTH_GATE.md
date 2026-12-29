# Truth Gate

Load this file before changing any Lean file or any public claim about the Lean proofs in this repository.

## The trap

A playbook rule is written in English. Lean can compare it with a formal statement only after the English rule is itself written as a Lean proposition, `paper_claim`. If `paper_claim` is defined to be `formal_claim`, or unfolds to it, then `intended_correspondence : formal_claim ↔ paper_claim` is `Iff.rfl` and proves nothing. The gate would then pass any statement.

## The rule

- `Semantics.lean` defines `formal_claim` (what the Lean development proves) and `paper_claim` (an independent transcription of the playbook's English rules in `README.md` and `skill/SKILL.md`).
- The doc comment of `paper_claim` quotes those rules verbatim and records each source path, its sha256, and the line numbers.
- `paper_claim` never refers to `formal_claim`.
- `theorem intended_correspondence : formal_claim ↔ paper_claim` is proved by reasoning through both directions, never by `Iff.rfl` or `rfl`.
- No `sorry`, `admit`, or `native_decide`. Every public theorem uses only `propext`, `Classical.choice`, and `Quot.sound`.
- `truth-gate.lock.json` records the hashes of both statements, the source documents, the toolchain, and the public theorem list. Changing a locked statement or a quoted source needs the playbook author's explicit decision and a new lock.
- If the English rule and the Python checker disagree, report the mismatch. Do not weaken `paper_claim` to fit the code.

## Check

```bash
bash scripts/verify-lock.sh
```

The kernel certifies that the proofs inhabit the locked propositions. Whether `paper_claim` is a faithful reading of the English rules is a separate review by the author.
