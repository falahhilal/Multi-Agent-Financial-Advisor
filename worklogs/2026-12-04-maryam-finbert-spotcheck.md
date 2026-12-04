# Session 2026-12-04 — FinBERT hand check

**Who:** Maryam Asif

Previous worklog: [2026-12-03-maryam-debate-unresolved.md](2026-12-03-maryam-debate-unresolved.md).

## Work done

All by Maryam:

- **Hand-labelled the 60-article blind spot-check sheet**
  (`news/tags/tags-v1/spotcheck_blind.csv`): market articles with text, 20
  per FinBERT label, shuffled, FinBERT's answers hidden. Labels: 23
  positive, 20 negative, 17 neutral.
- Compared with FinBERT (`spotcheck_key.csv`): **43 of 60 agree (71.7%,
  95% CI 59% to 82%); Cohen's kappa 0.575.** FinBERT precision / recall:
  positive 0.85 / 0.74, negative 0.70 / 0.70, neutral 0.60 / 0.71.
- Labels uploaded to HF as `news/tags/tags-v1/spotcheck_labels.csv` (IDs and
  labels only, no article text), revision `c04e51db`.
- `docs/data-sources.md` and `docs/maryam-components.md` updated with the
  results.

### Datasets touched

| Dataset | Rows | Notes |
|---|---|---|
| `news_ticker_tags` (`spotcheck_labels.csv` added) | 60 | one annotator |

## Problems found

- **FinBERT sometimes reverses the direction of daily market reports**:
  "Stock market gains 591.78 points" and "Despite pre budget jitters PSX
  ends in green" labelled negative; "Stocks lose 518 points" and "Further
  rupee fall, interest rate hike expected" labelled positive.
- It labels flat sessions negative with high confidence ("Stocks close flat
  in range-bound session", 0.97) and non-Pakistani news as market news
  ("South Korea's forex trading falls", 0.98).
- The sample is balanced by FinBERT label (20 each), so the figures do not
  describe the archive's label mix; one annotator only.

## Still open

- A second annotator (Falah or Mahrukh) on the same 60 would give an
  inter-annotator agreement figure.
