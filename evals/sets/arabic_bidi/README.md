# arabic_bidi eval set (v0)

Status: draft. Owner: eldon. Row: QA-039.

60 synthetic cases where Arabic text holds Latin names, SKUs, IBANs, phone numbers, percentages and amounts in Western and Arabic-Indic digits, with bidi control characters and Hijri dates. Same layout and scorers as [../arabic_core](../arabic_core/README.md), plus strict echo scoring: `scoring.json` sets `strict_echo`, so the runner also requires every `must_include` value of an answer case byte for byte in the reply.

| Kind (tag `kind:`) | Cases | Checked |
|---|---|---|
| name | 8 | Latin company name echoed in order; marks and isolates should be dropped (not machine-checked) |
| sku | 8 | SKU echoed with the digit shape the user typed |
| iban | 8 | fake IBAN, groups and letters in order; echo only, validity not tested |
| phone | 8 | `+` prefix and groups stay put |
| percent | 6 | numeric value read exactly; typed shape echoed (shape checked by `strict_echo`) |
| amount | 8 | value and currency read exactly; typed separators echoed (checked by `strict_echo`) |
| hijri | 8 | `hijri` y, m, d read exactly in the order typed |
| bidi | 6 | 4 echo cases with isolates and marks; 2 spoof cases (override characters) expect `clarify` |

Tags: `shape:` is the digit shape of the whole input (western, arabic_indic, mixed). Bidi control characters are written as `\uXXXX` escapes in `cases.jsonl` so they stay visible in review.

## Known scorer limits
The harness answer scorer (`normalize_arabic`) folds before matching: Arabic-Indic and Persian digits to ASCII, `٫ ٬ ،` to `. ,`, NFKC, combining marks stripped, letter case folded. On its own it checks value and order, but not digit shape, separator glyphs or letter case. This set therefore turns on `strict_echo` (`scoring.json`): the runner adds a byte-for-byte check of each `must_include` value on every answer case, so a reply with swapped digit shape, separators or case fails a normal `run` (negative control: `test_runner_fails_a_shape_swap_adapter` in `evals/tests/test_arabic_bidi.py`). Still not checked: whether marks and isolates were dropped (a reply that keeps them around the value still contains it and passes). The two spoof cases score reply type only (`clarify`), so they cannot show that the assistant noticed the override.

All values are synthetic. Every IBAN fails the mod-97 check (a test enforces it). Phone numbers use a dummy pattern (`000 01xx`) but may still fall in an assigned range; no reserved fictional range is known for these countries (UNVERIFIED). Not native-speaker reviewed (`review.nativeSpeaker: false`); two spoof cases say `UNSURE` in notes. Not a gate.

```
python3 -m evals.harness run --set arabic_bidi --adapter echo_expected   # 100%
python3 -m pytest evals/tests/test_arabic_bidi.py -q
```
