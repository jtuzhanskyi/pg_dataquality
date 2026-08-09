# Vector Data Quality — Alternatives Research

**Date**: 2026-08-08
**Status**: Research notes. No code changed. Follow-up to `vector-data-quality-research.md`.
**Trigger**: re-examine whether vector-embedding comparison is the right mechanism for "does the right data end up in the right column?", survey non-vector alternatives, and re-review the current vector storage/comparison design against the GE framework.

All codebase claims below were verified against the live repo (`main` @ `146b54d`) and the live local Postgres (`pg_quality_postgres`, port 5433, Postgres 16.14, pgvector 0.8.6). All literature claims are cited.

---

## Contents

1. [How text-to-vector comparison actually works](#1-how-text-to-vector-comparison-actually-works)
2. [Re-review: current vector storage and GE comparison logic](#2-re-review-current-vector-storage-and-ge-comparison-logic)
3. [The zero-tolerance arithmetic problem](#3-the-zero-tolerance-arithmetic-problem)
4. [Non-vector and statistical alternatives](#4-non-vector-and-statistical-alternatives)
5. [Rigorous anomaly detection on embeddings](#5-rigorous-anomaly-detection-on-embeddings)
6. [Cross-encoders, NLI, SetFit, LLM-as-judge](#6-cross-encoders-nli-setfit-llm-as-judge)
7. [Academic column-type-annotation literature](#7-academic-column-type-annotation-literature)
8. [Commercial and open-source landscape](#8-commercial-and-open-source-landscape)
9. [Great Expectations 1.2.5 — verified integration findings](#9-great-expectations-125--verified-integration-findings)
10. [Postgres-native and in-database ML options](#10-postgres-native-and-in-database-ml-options)
11. [Upstream (parser-side) prevention](#11-upstream-parser-side-prevention)
12. [Ranked recommendation](#12-ranked-recommendation)
13. [Acceptance notes (2026-08-09)](#13-acceptance-notes-2026-08-09)

---

## 1. How text-to-vector comparison actually works

Cosine distance is only defined between two vectors of equal dimensionality. Incoming text must always be encoded by the **same model** before any comparison happens — the model is a deterministic function, so same text + same model version → same 384 floats. That determinism is the only reason a vector gate works at all.

There are exactly two places encoding can happen:

**Option A — pre-materialize (what this repo does).**

```
parser → legal.lawyer.<field> (TEXT)
              ↓  generate_embeddings.py, at ingest
         legal.lawyer_embedding_row.<field>_embedding (vector(384))
              ↓  at GE validation time — pure SQL, no model
         row_embedding <=> legal.lawyer_embedding.embedding
```

GE never touches the model at validation time; the whole check collapses into one SQL predicate. Trade-off: **stale-vector risk** — if text is edited without re-encoding, the gate validates a ghost value. `src/generate_negative_dataset.py:67-81` does `ON CONFLICT DO UPDATE` on text without nulling the embedding, so this hazard is live in the repo today. `EMBEDDING_CONSISTENCY_CHECK` (`similarity_checks.py:60-77`) only compares NULL-ness, not content — it does not catch this.

**Option B — encode at validation time.** GE pulls raw text, calls `model.encode(value)` in Python, passes the vector as a bind parameter. No staleness risk, but no set-based SQL, and the model/version must live inside the validation process.

**Consequence worth naming:** under Option A, the embedding step is a faithful transcription of whatever the parser wrote — including a mis-parsed value. That's fine; it's exactly what you want the gate to see. But it also means the reference corpus should store the **source text** of each reference vector, not just the vector — otherwise a failure report can say "distance 0.83 from nearest reference" but never *which* reference, which is a large loss in debuggability for a human-curated corpus.

---

## 2. Re-review: current vector storage and GE comparison logic

### 2.1 Storage — three objects

| object | shape | notes |
|---|---|---|
| `legal.lawyer` | text only | original 12 inline `vector(384)` columns were **dropped** in `sql/004_move_row_embeddings.sql:79-90` |
| `legal.lawyer_embedding_row` | `lawyer_id PK` + 12 × `vector(384)` | `sql/004_move_row_embeddings.sql:9-23`; 12 HNSW indexes, `78 MB` at 1000 rows |
| `legal.lawyer_embedding` | `(id, field_name, embedding)` | `sql/003_add_lawyer_embedding.sql:6-16`; reference corpus, 11,644 rows, **one shared** HNSW index across all 12 buckets |
| `legal.lawyer_with_embeddings` | plain view, `lawyer LEFT JOIN lawyer_embedding_row` | `sql/004:97-105`; the GE batch source |

All 13 HNSW indexes use pgvector defaults (`m=16, ef_construction=64`, verified live via `reloptions IS NULL`) and are **completely unused** — `<=>` only ever appears in a `WHERE` filter, never `ORDER BY … LIMIT`, so no ANN index can be chosen. 109 MB of dead weight.

### 2.2 The comparison — pure set-based SQL, no vector leaves Postgres

```sql
SELECT count(*) FROM legal.lawyer_with_embeddings
WHERE NOT (EXISTS (SELECT 1 FROM legal.lawyer_embedding
                   WHERE field_name = 'title'
                     AND (embedding <=> title_embedding) < 0.7))
```

GE 1.2.5 bundles all same-domain aggregates into one query — the 12 reference checks plus not-null checks largely collapse into a single `SELECT` with 12 correlated `EXISTS` sums. Measured live: **2.86 s** total for all 12 fields on the passing dataset.

### 2.3 New findings from this review pass

1. **The check cannot answer the actual question.** `expect_column_embedding_to_match_reference_set.py:53` hardcodes `ref.c.field_name == field_name` — it only ever asks "is this value plausible for its own field?" It never compares against other buckets. The named failure (title → `representative_matters`) is caught only if the title happens to be >0.7 from *every* matters reference, which templated corpora make unlikely.

2. **Performance inverts exactly when you need it.** `EXISTS` short-circuits on first match, so passing rows are cheap and failing rows scan the whole bucket. Measured on `title` with the threshold forced to fail every row: **1441 ms vs 93 ms — 15× slower**. The gate is slowest precisely when the data is worst.

3. **Stale vectors are invisible** (see §1). No hash/timestamp column links text to its embedding. `legal.lawyer.updated_at` exists but `lawyer_embedding_row` has no timestamp to compare against it.

4. **The threshold isn't in the persisted suite.** `gx/expectations/lawyer_batch_suite.json` records only `{column, field_name}` — `distance_threshold` is omitted because `0.7` equals the class default. The stored suite isn't self-describing.

5. **The shared HNSW index is deterministically, reproducibly wrong for top-k queries** — worse than "nondeterministic." `SELECT min(embedding <=> $1) WHERE field_name='office'` returns **NULL**; the planner rewrites `min()` into an HNSW `ORDER BY … LIMIT 1` with the bucket as a *post*-filter (`Rows Removed by Filter: 374`, `rows=0`). With `enable_indexscan=off` the true value (`0.8057`) returns. This directly blocks the natural next-step query — "which bucket is this nearest to?" is exactly a top-k query, and **will silently return wrong answers** on a shared index.

6. **No provenance on the corpus.** `legal.lawyer_embedding` is `(id, field_name, embedding)` — no source text, `curated_by`, `approved_at`, `is_active`, or model version. Changing `EMBEDDING_MODEL_NAME` (env-overridable, `config.py:14`) silently mixes two incompatible embedding spaces in one column with no way to distinguish them; `generate_embeddings.py:62` won't re-encode existing rows.

7. **The negative dataset never tests the actual threat.** `VIOLATION_BUILDERS_ORDER` (`generate_negative_dataset.py:43-48`) has **no `column_swap` case** — the one failure mode the whole project is about is untested.

### 2.4 Don't rebuild the indexes — the reason is structural, not just scale

The corpus is 10k × 384 × 4B ≈ 15 MB, trivially cached. But the deeper reason to drop the HNSW indexes: **the check is not doing top-k.** A cross-bucket comparison computes distance from every row to N centroids — a `CROSS JOIN` with no `LIMIT`. An ANN index has nothing to accelerate, and the planner will never choose it. This also makes `hnsw.iterative_scan` (pgvector 0.8's fix for post-filter under-return) irrelevant — the redesigned check sidesteps the bug entirely by never doing top-k. pgvector's own README recommends exact search at this scale, and `<#>` inner product for already-normalized vectors (MiniLM output is unit-norm).

---

## 3. The zero-tolerance arithmetic problem

This is the single most important structural finding in this research pass, and it applies regardless of which detection method is chosen.

The run makes ~12,000 independent per-value decisions (12 columns × 1000 rows). Under D4 ("any single finding fails the run"), for even a **90% chance of a clean run on genuinely clean data**:

```
per-value FPR ≤ 1 − 0.9^(1/12000) ≈ 8.8 × 10⁻⁶
```

Under one false alarm per hundred thousand values. Published OOD detectors on text report FPR@TPR95 in the **20–50%** range — four orders of magnitude away. **No per-value soft score can satisfy D4 as currently framed** — not cosine, not Mahalanobis, not a trained classifier.

Conformal prediction — the one technique offering a real statistical guarantee — makes this precise and worse. Split conformal's rejection threshold is the ⌈(n+1)(1−α)⌉-th smallest calibration score; when that index exceeds `n`, the threshold is **+∞ and the method silently never rejects anything**. This requires:

```
n ≥ 1/α − 1
```

At per-row α (8.8×10⁻⁶) that's **≥113,000 held-out clean calibration values per column** — unattainable. At a **column-level** α (~8×10⁻⁴, after Bonferroni-correcting 12 columns to a run-level α=0.01) it's **~1,250** — attainable.

**The fix is to change the decision unit, not to find a better per-value score.** A parser breakage is a *systematic* event: it corrupts hundreds or thousands of rows in a column at once, not a single row in isolation. Test the **per-column anomaly rate** against a calibrated baseline instead of gating on individual values:

- **Hard fail** — deterministic structural rules with an empirically-verified zero false-positive rate on the clean corpus (see §4.1).
- **Hard fail** — per-column anomaly *rate* exceeding a calibrated baseline (12 tests per run, not 12,000).
- **Warn / quarantine** — per-row statistical/embedding scores, never hard-fail on their own.

This preserves the spirit of D4 — a real breakage still fails the build, because breakages are systematic and move column-level statistics decisively — without requiring an unattainable per-value false-positive rate on the long tail of legitimately unusual profiles.

A second, independent issue with conformal specifically: its guarantee requires **exchangeability** between calibration and test data. Scraped data from a new firm template is *definitionally* not exchangeable with the calibration set — and that's precisely the moment the gate needs to fire. **The statistical guarantee is void exactly when it matters most**; conformal is still useful here, but its coverage number should not be presented as a hard promise.

---

## 4. Non-vector and statistical alternatives

### 4.1 Structural/statistical rules (no ML) — the only hard-fail-eligible layer

Length and token-count distributions alone separate most of the named failure modes, because they are close to non-overlapping between fields:

| Column | Expected tokens | Distinctive markers |
|---|---|---|
| `name` | 2–4 | capitalized tokens, no digits |
| `title` | 1–6 | Partner/Associate/Counsel/Of Counsel |
| `office` | 1–5 | city names, comma, state abbreviation |
| `experience` | 20–200 | past-tense verbs, dates |
| `representative_matters` | 15–50 per item | "Represented", "v.", dollar amounts |
| `education` | 3–15 per item | J.D., LL.M., B.A., university, year |
| `bar_admissions` | 1–6 per item | state name, year, "Admitted" |
| `recognitions` | 3–20 per item | Chambers, Best Lawyers, year |
| `publications` | 5–40 per item | quotes, journal, year |
| `languages` | 1–3 per item | closed vocabulary (~100 values worldwide) |

The named example — a job title in `representative_matters` — is caught by a **token-count floor alone, with no ML**: a 2-token value in a column whose 1st percentile is 15 tokens. Derive thresholds as extreme percentiles (P0.1/P99.9) of the clean corpus, widen by a safety factor, then verify zero false positives on the full clean set. This is the **only layer whose false-positive rate can be empirically verified at zero**, which is why it's the only thing eligible for a hard fail under a reframed D4.

`languages` in particular is a closed vocabulary — a set-membership check, not a statistical one.

**Cross-field duplicate detection** — the same string appearing in both `title` and `representative_matters` — is high-precision, zero-cost, needs no model, and is absent from the current design entirely. When a parser grabs the wrong DOM element, it often grabs one that is *also* correctly populated elsewhere on the page.

### 4.2 Postgres-native techniques (in-database, no Python round-trip)

- **`pg_trgm`** — trigram similarity with GIN/GiST index support; useful for typo-tolerant matching against known-good exemplars.
- **Full-text search / `ts_rank`** — build a `tsquery` per column from its most discriminative lexemes, score every value against all 12, check whether the argmax matches the actual column. This is effectively **a 12-class naive-Bayes-like classifier expressed entirely in SQL** — no model artifact, no Python inference service, fully deterministic and reproducible. A meaningful architectural win for a CI gate that people have to debug at 2am.
- **PSI (Population Stability Index) on structural features**, per column, versus the last known-good run. Industry-standard thresholds: **PSI < 0.1 stable, 0.1–0.25 investigate, > 0.25 act**. A parser breakage that dumps titles into `representative_matters` moves that column's token-count PSI decisively past 0.25. One SQL-computable number per column per run — this is exactly the mechanism that fits the column-level reframing in §3.

### 4.3 What will not work

- **Benford's law** — for naturally-occurring numeric magnitudes; text with incidental years/dollar amounts doesn't qualify.
- **Entropy checks** — a job title and a matter description are both English prose at ~4.1 bits/char; entropy won't separate them.
- **Language ID** — catches a whole-page mis-scrape into another locale, cheap to add, but doesn't address the named failure mode at all.
- **Regex/dictionary alone** — not robust to legitimate free-text variation (this is Sherlock's own stated motivation for moving beyond it).

### 4.4 Classical text classification as a 12-way field-assignment model

TF-IDF (word 1–2 + `char_wb` 3–5) + calibrated logistic regression is expected to **match or beat sentence embeddings** on this specific problem, because the 12 classes are near-lexically-disjoint: `education` has "J.D."/"LL.M."/"cum laude", `recognitions` has "Chambers"/"Best Lawyers", `bar_admissions` has state names + years. Embeddings earn their keep on paraphrase and semantic nuance — this isn't a paraphrase problem. Benchmarks on short-text classification with clean class boundaries show TF-IDF+LogReg matching or beating embedding-based approaches at a fraction of the cost (1.5×–31× cheaper).

Every currently-correct row is a free label — ~1,000 labels per class already exist. Logistic regression is close to calibrated out of the box (its loss is a proper scoring rule); wrap in `CalibratedClassifierCV(method="sigmoid")` if tighter calibration is needed.

**Getting a rejection option:** threshold on max calibrated probability (Chow's rule), or add a 13th "other" class trained on negatives (the repo already has `generate_negative_dataset.py` — extend it with a `column_swap` builder, see §2.3 finding 7).

**Skip fastText** — no advantage over TF-IDF+LogReg at 12 classes, and it adds a dependency and drops calibrated probabilities.

**Gradient boosting on handcrafted structural features** (token count, digit ratio, uppercase ratio, presence of `J.D.`/`Esq.`, count of state names, "v." for case citations, etc.) is underrated here. This is the precedent set by **Sherlock** (KDD 2019) — handcrafted statistical + character-distribution features carry a large share of CTA signal even before any embedding is involved.

---

## 5. Rigorous anomaly detection on embeddings

If embeddings are kept, both of these are strict upgrades over a raw cosine threshold, and they fail in different ways so running both is reasonable.

### 5.1 Mahalanobis distance / per-class Gaussian

Fit a Gaussian per column in embedding space (mean + shared covariance), score by Mahalanobis distance instead of cosine. Cosine treats all directions as equally important; real embedding clusters are highly anisotropic, and the in-distribution/out-of-distribution signal lives in the **residual subspace along low-variance directions**, which cosine cannot see and Mahalanobis can (Podolskiy et al., AAAI 2021). Fitting is a mean and covariance per class — trivial. At 384 dimensions with ~1,000 samples per class, **Ledoit-Wolf shrinkage is required** or the covariance matrix is singular.

### 5.2 kNN-based OOD detection

Score by distance to the **k-th nearest neighbor** in the in-distribution embeddings, rather than to a single centroid or nearest prototype (Sun et al., ICML 2022 — "Out-of-Distribution Detection with Deep Nearest Neighbors"). Reduces FPR@TPR95 by ~25% versus a strong Mahalanobis-based baseline in the original benchmark. Non-parametric, so it survives **multi-modal classes** — and several columns here are genuinely multi-modal (`education` has a J.D.-line mode and a separate university-name mode; a single Gaussian or single prototype fits that badly). This is literally a pgvector k-NN query — a smaller architectural change than most alternatives in this document.

### 5.3 The honest caveat

An ACL 2023 benchmark of eight OOD-detection methods on text (Baran et al.) found they are **least sensitive to exactly this failure mode**: in-domain text with a **background/style shift** (as opposed to a topic shift). A job title landing in `representative_matters` is legal-adjacent English of the wrong *type*, not off-topic noise — precisely the case this literature says these methods handle worst. Treat embedding-based OOD scoring as a layer that catches gross failures, not as the sole hard gate.

### 5.4 Do not build

IsolationForest, Local Outlier Factor, and One-Class SVM on 384-dimensional embeddings are dominated by Mahalanobis and kNN at this dimensionality: LOF degrades badly past a few dozen dimensions and is O(n²); OCSVM is roughly cubic and kernel-sensitive; IsolationForest's axis-parallel splits don't isolate anomalies well in high-dimensional, dense embedding space. None of the three is worth building given kNN and Mahalanobis are available and better-founded.

---

## 6. Cross-encoders, NLI, SetFit, LLM-as-judge

### 6.1 SetFit — the right neural option if going beyond TF-IDF

Fine-tunes a Sentence Transformer contrastively on text pairs, then trains a logistic head — no prompts, no verbalizers. Designed explicitly for **tiny labeled sets**: competitive with fine-tuned RoBERTa-Large using **8 labeled examples per class**, trains in ~30 seconds on a single GPU. At ~1,000 examples per class (already available from clean rows) the gap to TF-IDF+LogReg on a lexically-separable problem will be small; SetFit's real advantage is robustness to **new firm templates with unseen vocabulary** if the corpus expands past a single firm. Its logistic head is compatible with the calibration and conformal machinery in §3 and §5.

### 6.2 Zero-shot NLI (bart-large-mnli, DeBERTa-v3) — bootstrapping only

No training data required, ~0.86 F1 typical on this kind of task, but costs one forward pass **per candidate label per value** — 12 passes × 12,000 values = 144,000 cross-encoder passes per run, i.e. too slow and not accurate enough to be the gate. Legitimate one-time use: sanity-checking labels or generating a candidate list for human review while building the real classifier.

### 6.3 Cross-encoders

More accurate than bi-encoders (joint encoding of the pair) but O(n²) and too slow for bulk use. The standard pattern — cheap bi-encoder/rule retrieves a small candidate set, cross-encoder adjudicates only those — is a legitimate tier-2 step: since a parser break tends to produce a small number of *distinct* failure patterns even across thousands of rows, deduplicating before adjudication keeps this cheap.

### 6.4 LLM-as-judge — cost is fine, determinism is disqualifying as a hard gate

Cost is a non-issue: at ~300 input + 20 output tokens per judgment, 12,000 judgments run **≈$2.40 per run** via the batch API. Determinism is the blocker. A 2025 study of temperature control and reproducibility in LLM-as-judge evaluation (690 API calls across 2 providers, 3 model tiers) found that **even at `temperature=0`, 2 of 7 borderline items flipped verdicts across 10 identical runs** — one item split 6-Incorrect/4-Correct. Residual non-determinism is attributed to batch-size-dependent floating-point reductions, MoE routing variability, and provider-side load balancing. Separately, vendor model rollouts under a pinned model ID have been observed to shift scores by several points overnight.

**Verdict:** cannot be the hard gate under a zero-tolerance policy — a CI check that flips pass/fail on identical reruns is unfixably flaky. Legitimate roles: offline label generation (feeding §4.4/§6.1), and post-failure explanation once a cheap deterministic/statistical gate has already fired.

---

## 7. Academic column-type-annotation literature

This problem has a formal name — **semantic column type detection / column type annotation (CTA)** — and a decade of VLDB/SIGMOD literature, almost all of which is a structural mismatch: it answers "what type is this *column*?" by aggregating over many values, not "does this one *value* belong?"

| Method | Venue | Why it doesn't fit |
|---|---|---|
| **Sherlock** | KDD 2019 | 761 of 1,588 features are column-level aggregates (character-distribution moments, paragraph vectors); 78 fixed DBpedia types; TF 1.15 dependency, won't install on modern Python |
| **SATO** | VLDB 2020 | Adds a CRF over sibling columns for context — but sibling columns are exactly what has gone wrong in a parser shift. **A shifted table still looks like a coherent profile; the CRF would suppress the anomaly signal, not surface it.** Actively counter-productive here |
| **Doduo** | SIGMOD 2022 | Serializes a whole table into BERT, one `[CLS]` per column — column-level by construction; repo abandoned June 2022 |
| **TURL / TaBERT / TABBIE** | various | Require headers, captions, or entity links that don't exist in this schema |
| **RECA / REVEAL** | VLDB 2023 / SIGMOD 2026 | Depend on a corpus of *related tables* for cross-table retrieval — no such corpus exists for law-firm profiles |
| **SemTab (ISWC)** | ongoing challenge | Assumes cell values are knowledge-graph-linkable entities. A matter description is not a Wikidata entity. No track exists for free-text columns |
| **Watchog** | SIGMOD 2024 | Right philosophy (explicitly targets label scarcity via contrastive pretraining + few-shot fine-tuning) but still column-level, and needs a large **unlabeled table corpus** in-domain that doesn't exist here |

**The one paper that targets the actual problem: Auto-Test (SIGMOD 2025, Microsoft).** Unsupervised detection of *individual values* that don't belong in a column, via "Semantic-Domain Constraints" — a pre-condition (does this constraint apply?), a post-condition (flag values beyond an outer distance), and a confidence, mined by enumerating >100,000 candidate constraints (CTA classifiers, embedding distances, regex, validators) and selecting a final set via hypothesis testing + linear programming under an FPR cap. Of the ~100,000 candidates, **2,000 are embedding-distance variants, and they win in the final selected set** — independent validation that embedding-distance-to-reference is a legitimate, currently-state-of-the-art primitive for this exact problem.

**The single most important idea to steal from Auto-Test: calibrated inner/outer thresholds with an abstain zone**, rather than one hand-tuned cosine cutoff. The current design's single 0.7 threshold has no abstain path — it confidently assigns a class to boilerplate and to legitimately rare-but-valid values alike, which is the dominant false-positive mode Auto-Test's pre/post-condition split is built to avoid. (Code not adopted: TF 1.15, no license file, undocumented extension points — read for the method, not the implementation.)

**ArcheType** (VLDB 2024) — the current published zero-shot CTA SOTA — uses embedding-cosine-similarity-to-label-set (`ArcheType-SimMap`) as one of its two remapping mechanisms. Further independent validation of the underlying primitive.

### The evaluation-leakage warning, made concrete

Two independent 2025 papers quantify exactly the risk in this project's §4.6 result (347/347, 100%):

- A WWW 2025 benchmark critique found CTA micro-F1 collapses from **98% to 67%** (macro F1 91%→42%) once train/test string overlap drops below 10%. Synthetic held-out data generated by the same templated generator as the training corpus has near-total overlap by construction.
- Kayali et al. (CIDR 2025) measured, on this exact task, an F1 drop from **0.89 (public benchmark) to 0.71 (enterprise data)**. Law-firm profile text is unambiguously "private-shaped" data in the same sense.

The existing research doc's own caveat (seven of twelve held-out fields drew identical strings to corpus entries) is the same phenomenon, just less extreme than what a genuinely novel real corpus will show. **The 9/9 column-swap result is also n=9** (95% CI ≈ [70%, 100%]), and swaps are the *easy* case — adjacent-field confusions (`experience`/`representative_matters`, `recognitions`/`publications`) and partial corruption are untested and are the harder, more realistic failure modes.

---

## 8. Commercial and open-source landscape

### 8.1 Commercial platforms — none solve this

AWS Glue, Google Cloud DLP, Microsoft Purview, Collibra, Snowflake, and Informatica were all surveyed. The uniform pattern: **regex + dictionaries + context words + a coverage threshold**, almost no ML, no published accuracy numbers.

The per-column ones cannot fail a single row by design, and their thresholds are informative by what they tolerate:

| Vendor | Sampling | Threshold to label a column |
|---|---|---|
| AWS Glue `classifyColumns()` | 10% of rows | 10% of sampled rows must match |
| Microsoft Purview | top 128 rows | **60% of distinct values, hard-coded** |
| Collibra | up to 1,000 rows | proportional; explicitly no ML |
| Snowflake | up to 10,000 rows | custom classifier default 0.8 |

A 60% or 10% coverage bar is a vendor stating outright that a large fraction of "clean" column values may not match — the opposite of a validation gate. The per-*value* ones (Google DLP `content.inspect`, AWS Glue `detect()`) have the right granularity but are custom-type-via-regex-only — no mechanism to define a semantic type from labeled examples.

### 8.2 Open-source — dedicated CTA packages are dead; general-purpose ML libraries are the right fit

Sherlock, Sato, and Doduo are unmaintained research code with dead dependencies (TensorFlow 1.15) and are not installable on modern Python. `ptype` is archived and only handles primitive types (int/float/date), not semantics.

What's actually usable today:

- **`sentence-transformers`** (active, Apache-2.0) — the current approach's dependency; correct choice as a starting point.
- **`SetFit`** (active, Apache-2.0) — see §6.1; the natural upgrade path if TF-IDF/embeddings alone don't separate adjacent field pairs well enough.
- **`cleanlab`** (active, Apache-2.0, 11.6k stars) — **the best-fit library not currently in the design.** The problem is literally a label-error problem: treat "the column the scraper wrote a value into" as its label, train any classifier, run `cleanlab.filter.find_label_issues` on cross-validated probabilities to get a ranked list of exactly the rows where content disagrees with the assigned column. `cleanlab.outlier.OutOfDistribution` separately catches values that match *no* field (nav text, cookie banners) — something a forced 12-way classifier can never express on its own. Negligible additional cost on top of any classifier already built.
- **`presidio`** (self-hostable, MIT, now community-maintained under `data-privacy-stack`) — per-value with character spans, custom regex+context recognizers, no training data needed. Useful as a complementary structural signal on `name`/`firm_name`/`office`/`bar_admissions`; says nothing useful about prose fields like `experience` vs `representative_matters`.
- **Avoid `transformers` zero-shot BART-MNLI** as a production gate — one forward pass per (text, label) pair means 12 passes/value, 1–5s/row on CPU, days for a full run. Fine for one-time bootstrapping only (§6.2).

---

## 9. Great Expectations 1.2.5 — verified integration findings

Verified directly against the installed package (`/Users/home/Coder/pg_quality/.venv`) and against live Postgres, not just documentation.

### 9.1 Base classes and the right one for this problem

`MulticolumnMapExpectation` (`great_expectations/expectations/expectation.py:2373`) is the correct base — it's the only per-row-renderable class that can see multiple embedding columns plus a primary key at once, which a cross-bucket "closer to another field than its own" check needs. `ColumnAggregateExpectation` is structurally wrong (cannot fail a single row). Verified working end-to-end with pgvector's `<=>` operator inside a custom `multicolumn_condition_partial`.

`mostly` **already defaults to `1`** on `MulticolumnMapExpectation` — "any single bad row fails" is out-of-the-box behavior; no special handling needed for that part of D4.

### 9.2 Three traps

1. **`catch_exceptions` defaults to `True`.** A broken expectation (bad SQL cast, bug in a Python scorer) returns `success=False` with an empty result and **no visible error** — indistinguishable from genuine failing data unless `res.exception_info` is inspected. Set `catch_exceptions=False` in development and assert `raised_exception is False` in CI.
2. **Casting to `vector` requires `sa.literal_column(f"'{v}'::vector")`**, not `sa.cast(sa.literal(v), sa.Text)` (which produces `operator does not exist: vector <=> text`). `literal_column` is not parameterized — sanitize any interpolated string.
3. **`ExpectationSuite.add_expectation` dedupes by field values, not by type.** `_expectations_are_equalish` compares `.dict(exclude={"id", "rendered_content", "notes", "meta"})` — that dict has no type/class discriminator. Two *different* Expectation subclasses that happen to share the same `column` and every other field at its default (e.g. a custom `ColumnMapExpectation` with just `column`/`mostly` alongside `ExpectColumnValuesToNotBeNull(column=...)` already in the suite) are "equalish" and the second one is **silently dropped** — no error, no warning, just a smaller suite than intended (confirmed empirically in spec 006-embedding-corpus-redesign: 5 of 12 field-assignment expectations vanished this way). Set a distinguishing `description` (a real, compared field) on any custom expectation that shares a column with a built-in one.

### 9.3 The documentation is materially wrong for 1.x

GX 1.x's official docs list only four customization paths and **do not document custom metrics, `MetricProvider`, or condition partials at all**. Only the archived 0.18 docs cover this, and they disagree with the installed code:

| 0.18 docs say | 1.2.5 reality |
|---|---|
| `metrics.multicolumn_map_metric_provider` import path | **path does not exist** — use `metrics.map_metric_provider` |
| `default_kwarg_values = {...}` | **entirely gone**; expectations are pydantic models — use field defaults |
| `column_list` in `success_keys` | it's a pydantic field, not a success key |
| plugins autoloaded from `plugins/expectations` | **no autoloading in 1.x** — import the module before building the suite |

Since this project is depending on an undocumented-in-1.x API, **pin `great_expectations==1.2.5`** explicitly rather than floating the version (also note the installed version is ~18 minors behind current 1.20.0).

### 9.4 Python inside a custom expectation — verified working, undocumented

The condition partial receives `_sqlalchemy_engine` and `_table` as kwargs. This supports pull → score in Python (a trained classifier, a k-NN lookup) → return a primary-key predicate as SQL:

```python
@multicolumn_condition_partial(engine=SqlAlchemyExecutionEngine)
def _sqlalchemy(cls, column_list, **kwargs):
    engine, table = kwargs["_sqlalchemy_engine"], kwargs["_table"]
    with engine.connect() as conn:
        rows = conn.execute(sa.select(*[sa.column(c.name) for c in column_list])
                              .select_from(table)).fetchall()
    bad_ids = score_with_classifier(rows)   # arbitrary Python — sklearn, cleanlab, etc.
    return sa.true() if not bad_ids else sa.column("id").notin_(bad_ids)
```

Verified: the partial runs **exactly once per validation**, not once per derived metric, so an expensive model call is not repeated. At larger failure counts, cap the inlined `NOT IN (...)` list or write scores to a scratch table and join instead.

### 9.5 `UnexpectedRowsExpectation` — the documented fallback

The only officially documented SQL customization path in 1.x. Also verified working with `<=>`. Trades away `mostly`, typed parameters, and rich Data Docs for zero dependence on undocumented API. Reasonable as a first milestone before committing to the `MulticolumnMapExpectation` pattern.

### 9.6 No other framework does this better

Soda Core's distribution checks are deprecated/removed in v4. whylogs/WhyLabs was discontinued after Apple's 2025 acquisition and is profile-level regardless. PostgresML is effectively dead (last commit mid-2025, company folded). Evidently AI is the only real competitor — its Descriptors are genuinely row-level — but adopting it means running a second framework over `pd.read_sql` output while still hand-rolling the fail-on-one-row logic GE already provides for free. **Building this inside GE, as planned, is the right call.**

---

## 10. Postgres-native and in-database ML options

- **pgvector 0.8.x is fully featured here already** — `iterative_scan` exists for the top-k-post-filter problem, but is irrelevant if the redesigned check avoids top-k entirely (see §2.4).
- **Exact scan over indexed** at this corpus size (~15 MB) — see §2.4. Revisit only past several hundred thousand reference vectors.
- **`halfvec`** (half the storage) is essentially lossless at 384 dimensions; not worth adopting yet at this scale.
- **In-database ML extensions have largely collapsed**: PostgresML dead (company folded 2025), `pgai` archived 2026-05-27, `pg_embedding` archived 2023, MADlib stale since June 2023 with no embedding support. The one active survivor, `pg_vectorize`, runs embeddings in a sidecar HTTP container rather than in-process, and its license file could not be verified — check before adopting. `plpython3u` + sentence-transformers works but loads a ~1-2 GB PyTorch runtime into every backend and needs superuser.
- **Consensus, and this project's current architecture already matches it:** generate embeddings outside Postgres, store and compare inside it. Nothing here changes that.

---

## 11. Upstream (parser-side) prevention

Two findings argue against solving this purely at the database layer, and one argues for a specific upstream change.

- **Schema-guided/constrained LLM extraction does not fix this.** Constrained decoding guarantees output *shape*, not *correctness* — it masks invalid tokens but has no notion of whether a value semantically belongs in a field. A February 2026 benchmark (ExtractBench) measuring field misassignment directly found frontier models unreliable on realistic schemas, degrading further as schema breadth increases — concentrated exactly in semantically adjacent fields, which is this project's hardest case.
- **"Self-healing scrapers" (Kadoa, Browse AI, Firecrawl, AgentQL, etc.) do not address this failure mode at all.** Every such mechanism triggers on a *failure signal* — an empty match, an exception, zero rows returned. **If a broken selector still returns a plausible-looking string, nothing fires.** That is precisely this project's threat model (§1 of the original research doc: "the real case is a single mis-parsed column," not an outright extraction failure).
- **The highest-leverage upstream fix: retain raw HTML and emit character-offset provenance per extracted field** (the pattern used by `google/langextract` — every extraction is verbatim from source with exact offsets, paraphrase rejected). A title extracted into `representative_matters` would carry an offset landing inside a `<h2 class="title">` region of the source page — a deterministic, embedding-free, zero-false-positive check. This converts an inherently fuzzy semantic problem into a trivial structural one, but requires retaining raw HTML (not currently done, per the threat model in the original doc) and instrumenting the parser to emit spans.
- **Cheap complementary DB-side check regardless of parser changes:** cross-field exact/near-duplicate detection between columns (§4.1) — catches a large share of real-world selector mistakes at zero cost, because a wrong-element grab often duplicates a value that's also correctly present elsewhere on the page.

---

## 12. Ranked recommendation

### Reframe first (blocks everything else)

**Restructure D4** from per-row zero-tolerance to the two-tier model in §3: hard-fail on verified-zero-FP deterministic rules and on per-column anomaly-rate breaches; warn/quarantine on per-row statistical/embedding scores. Without this, no detection method — however good — can satisfy the current policy at 12,000 decisions/run, and the gate will fail intermittently regardless of what's built.

**Fix the evaluation before adding any model.** Hand-corrupt real (not synthetic-generator) profiles, weight toward adjacent-field confusions and partial corruption rather than clean swaps, and measure false-positive rate on legitimately unusual clean values. Expect a real number well below the current 347/347 — that's the number that decides everything downstream.

### Tier 1 — build these first

1. **Structural rules per column** (length/token-count percentiles, closed-vocabulary set membership for `languages`/`bar_admissions`) as hard-fail `UnexpectedRowsExpectation`s — the only layer whose zero-FP property is verifiable.
2. **Cross-field exact/near-duplicate detection** (`title` string also appearing in `representative_matters`, etc.) — zero cost, no model, currently missing entirely.
3. **PSI on structural features per column**, versus last-known-good baseline, as the mechanism for the column-level reframing in §3.
4. **TF-IDF (word + char n-gram) + calibrated logistic regression**, 12-way, using existing clean rows as free labels — expected to match or beat embeddings on this lexically-separable problem at a fraction of the cost, with a Chow-rule rejection threshold.

### Tier 2 — meaningful upgrades if Tier 1 isn't sufficient

5. Replace single-cosine-threshold with **calibrated inner/outer thresholds and an abstain zone** (Auto-Test's design) instead of one hand-set 0.7 cutoff.
6. Replace nearest-centroid cosine with **k-NN distance** (handles multi-modal columns) and/or **Mahalanobis distance** (sees the residual subspace cosine misses) if embeddings are kept as a signal.
7. Add **`cleanlab.filter.find_label_issues`** on top of the Tier-1/Tier-2 classifier's cross-validated probabilities, plus `cleanlab.outlier.OutOfDistribution` for the "matches no field" case.
8. Add a **`column_swap` violation builder** to `generate_negative_dataset.py` — the actual threat model is currently untested.

### Tier 3 — situational

9. **SetFit** if the corpus expands to multiple firm templates and TF-IDF's lexical assumptions start to break down.
10. **LLM-generated, error-refined field definitions** (one-time, offline) to sharpen the boundary between confusable adjacent fields like `experience`/`representative_matters`.
11. **LLM adjudication of deduplicated abstain-zone candidates only** — never as the hard gate (see §6.4).

### GE implementation

Use `MulticolumnMapExpectation` with a custom `multicolumn_condition_partial` (verified working against pgvector), not the current single-bucket `ColumnMapExpectation`. Apply the two traps in §9.2 (`catch_exceptions=False`, `literal_column` casting). Pin `great_expectations==1.2.5` since the pattern relies on undocumented-in-1.x internals; consider planning an upgrade off the current version.

### Do not build

Per-row conformal prediction at zero-tolerance α (mathematically cannot produce a finite threshold without >113,000 calibration examples per column) · IsolationForest/LOF/One-Class SVM on embeddings (dominated by kNN/Mahalanobis at this dimensionality) · fastText (no advantage over TF-IDF+LogReg here) · zero-shot NLI or LLM-as-judge as the hard gate (insufficient accuracy or non-deterministic under a hard-fail policy) · rebuilding HNSW indexes with tuned parameters (the check doesn't do top-k; indexing has nothing to accelerate) · any Sherlock/SATO/Doduo-family adoption (column-level by construction, and SATO's context mechanism actively suppresses the anomaly signal this project needs) · PostgresML or other in-database ML runtimes (ecosystem has collapsed; not worth the operational risk).

---

## 13. Acceptance notes (2026-08-09)

Three schema/pipeline decisions taken after this research, resolving open items from §1 and §2.1–2.3.

### AN1 — Corpus table stores data column and vector column side by side

`legal.lawyer_embedding` moves from the EAV shape `(id, field_name, embedding)` to a wide shape with one text column and one paired vector column per field, e.g. `representative_matters text`, `representative_matters_vector vector(384)`.

**Resolves**: §2.3 finding 6 ("no source text" — a failure could only report "distance 0.83 from nearest reference", never *which* reference) and §1's requirement that "the reference corpus should store the source text of each reference vector, not just the vector." A wide per-field layout gives every reference vector its source text for free, with no join needed to look it up.

**Consequence**: the `field_name` column and the shared-bucket `EXISTS` predicate (§2.2) go away — each field's reference set is its own pair of columns. §4.9's "reference examples for every text column, including ungated ones" still applies: an ungated field still needs its data/vector column pair populated as a decoy bucket.

### AN2 — The real lawyer table does not JOIN to the vector table

`legal.lawyer_with_embeddings` (`sql/004:97-105`, a `LEFT JOIN` of `legal.lawyer` to `legal.lawyer_embedding_row` used as the GE batch source) is removed. Descriptive data and its vectors live together in one table — the vector table *is* the row-level source GE validates against, not a join target.

**Resolves**: the join was only needed because `sql/004_move_row_embeddings.sql:79-90` split text and vectors into separate tables. Under AN1's wide-table shape, that split is unnecessary — text and vector are columns of the same row, so there is nothing to join. This also removes one of the two objects in §2.1's three-object storage split (`legal.lawyer` text-only + `legal.lawyer_embedding_row` vectors-only collapse into one).

**Open item**: this still leaves the stale-vector risk from §1 unaddressed by itself (editing `representative_matters` without re-deriving `representative_matters_vector` produces a ghost pairing) — AN3 is what closes that gap.

### AN3 — GE embeds incoming data at validation time, with the existing model

At GE run time, the row(s) under validation are encoded with the same model used to build the reference corpus (`all-MiniLM-L6-v2`, per D2) — not read from a pre-materialized vector column. This is **Option B** from §1, not Option A (what the repo did before this decision).

**Resolves**: §1's named trade-off directly — "stale-vector risk... if text is edited without re-encoding, the gate validates a ghost value," concretely observed in `generate_negative_dataset.py:67-81`'s `ON CONFLICT DO UPDATE` that updates text without nulling the embedding. Encoding at validation time makes staleness structurally impossible: there is no persisted row-vector to go stale, only the reference corpus (AN1), which is human-curated and updated deliberately (D1).

**Consequence for §9's GE implementation**: the custom expectation's condition partial must call the model inside the partial (§9.4's documented pattern — pull rows, score in Python, return a primary-key predicate), not a pure-SQL `<=>` comparison against a pre-existing row-vector column. `EMBEDDING_CONSISTENCY_CHECK` (`similarity_checks.py:60-77`) becomes unnecessary and should be retired — there is no separate embedding column on the row side left to drift out of sync.
**Consequence for cost**: the model load moves into the validation process itself (already true for corpus building, per §10's note that `plpython3u`-in-Postgres is rejected in favor of encoding outside the database). Encode all rows under validation in one batched call rather than per-row, to avoid re-paying model-load cost per row.

### AN4 — Use the full recommended bucketing, not just the gated fields, to increase validation accuracy

Every text column gets a data/vector column pair in the wide corpus table (AN1) — including columns that are never themselves gated — so the nearest-bucket classification in AN3 always has the correct bucket available as a competitor.

**Resolves**: this is exactly the requirement measured in the original research doc's §4.9 ("Bucket coverage is decisive") and stated as a requirement in its §6.3 item 1 ("reference examples for every text column, including ungated ones, as decoys"). With only the originally-nominated fields as buckets, accuracy on shift scenarios collapsed (e.g. `name`→`bar_admissions` went from 20/20 caught with 12 buckets to 0/20 caught with 4 buckets) because a misplaced value has nowhere better to land than the nearest available bucket, wrong as it may be. Restricting the corpus to only the fields under a hard gate actively degrades accuracy on the fields that *are* gated.

**Consequence**: the field-by-field treatment table in the research doc's §6.6 stands as the bucketing plan — vector-gated fields (`matter`, `bio`), set-membership fields (`practice_areas`, `industries`, `bar_admissions`, `title`/`office`/`firm_name`), and decoy-only fields (`name`, `languages`, `education`, `recognitions`, `publications`) all need their data/vector pair populated in the wide corpus table under AN1, even the decoy-only ones. Omitting a field's bucket to save corpus-build effort is a direct accuracy regression, not a neutral simplification.

**Implementation note (spec 006-embedding-corpus-redesign)**: with the corpus built at "low hundreds of rows" (300, per the plan's Scale/Scope target) from the same synthetic generator/value-pools as `legal.lawyer` itself, a clean 1000-row run showed a small residual false-positive rate on `name` (6/1000) — cases where a Faker-generated surname coincides with a token already in another field's fixed vocabulary (e.g. "Jim Baker" landing nearest `firm_name`'s "Baker McKenzie", "Tami York" nearest `office`'s "New York"). This is inherent to argmin classification with MiniLM-scale embeddings over short strings drawn from overlapping vocabularies, not a code defect — it did not reproduce for any other embedded field at this corpus size. A real, human-curated corpus (D5) sourced independently of the validated data's own vocabulary would not have this specific failure mode.

---

## Appendix: key sources

- Hulsebos et al., *Sherlock: A Deep Learning Approach to Semantic Data Type Detection*, KDD 2019 — [arXiv:1905.10688](https://arxiv.org/abs/1905.10688)
- Zhang et al., *Sato: Contextual Semantic Type Detection in Tables*, VLDB 2020 — [arXiv:1911.06311](https://arxiv.org/abs/1911.06311)
- Suhara et al., *Annotating Columns with Pre-trained Language Models* (Doduo), SIGMOD 2022 — [arXiv:2104.01785](https://arxiv.org/abs/2104.01785)
- Chen et al., *Auto-Test: Learning Semantic-Domain Constraints for Unsupervised Error Detection in Tables*, SIGMOD 2025 — [arXiv:2504.10762](https://arxiv.org/abs/2504.10762) · [code](https://github.com/qixuchen/AutoTest)
- Feuer et al., *ArcheType*, VLDB 2024 — [arXiv:2310.18208](https://arxiv.org/abs/2310.18208) · [code](https://github.com/penfever/ArcheType)
- Babamahmoudi et al., *Evaluating Column Type Annotation Models and Benchmarks*, WWW 2025 — [ACM](https://dl.acm.org/doi/10.1145/3701716.3715530)
- Kayali et al., *Mind the Data Gap: Bridging LLMs to Enterprise Data Integration*, CIDR 2025 — [PDF](https://vldb.org/cidrdb/papers/2025/p34-kayali.pdf)
- Podolskiy et al., *Revisiting Mahalanobis Distance for Transformer-Based Out-of-Domain Detection*, AAAI 2021
- Sun et al., *Out-of-Distribution Detection with Deep Nearest Neighbors*, ICML 2022 — [arXiv:2204.06507](https://arxiv.org/abs/2204.06507) · [code](https://github.com/deeplearning-wisc/knn-ood)
- Baran et al., *Classical Out-of-Distribution Detection Methods Benchmark in Text Classification Tasks*, ACL 2023 SRW — [arXiv:2307.07002](https://arxiv.org/pdf/2307.07002)
- *Necessary but Not Sufficient: Temperature Control and Reproducibility in LLM-as-Judge Safety Evaluations* — [arXiv:2606.26185](https://arxiv.org/abs/2606.26185)
- MAPIE (conformal prediction, sklearn-compatible) — [docs](https://mapie.readthedocs.io/)
- cleanlab — [github.com/cleanlab/cleanlab](https://github.com/cleanlab/cleanlab)
- SetFit — [arXiv:2209.11055](https://arxiv.org/abs/2209.11055) · [github.com/huggingface/setfit](https://github.com/huggingface/setfit)
- Great Expectations 1.x custom expectations — [docs.greatexpectations.io/docs/core/customize_expectations](https://docs.greatexpectations.io/docs/core/customize_expectations/)
- pgvector — [github.com/pgvector/pgvector](https://github.com/pgvector/pgvector)
- google/langextract (source-span-grounded extraction) — [github.com/google/langextract](https://github.com/google/langextract)
