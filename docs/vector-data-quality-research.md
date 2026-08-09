# Vector Data Quality — Research, Measurements and Design Notes

**Date**: 2026-08-06
**Status**: Research notes. No code changed. Not yet a spec.
**Database state at time of measurement**: `legal.lawyer` = 1000 synthetic rows, `legal.lawyer_embedding` = 11,644 reference vectors across 12 field buckets, model `all-MiniLM-L6-v2` (384-dim).

All numbers in this document were measured against the live local database, not estimated.

---

## Contents

1. [Threat model](#1-threat-model)
2. [How the current system works](#2-how-the-current-system-works)
3. [Findings on the current design](#3-findings-on-the-current-design)
4. [Measurements](#4-measurements)
5. [Real lawyer profiles — what the data actually looks like](#5-real-lawyer-profiles--what-the-data-actually-looks-like)
6. [Proposed approach: field-assignment checking](#6-proposed-approach-field-assignment-checking)
7. [Decisions taken](#7-decisions-taken)
8. [Open questions and risks](#8-open-questions-and-risks)
9. [Ideas considered and parked](#9-ideas-considered-and-parked)
10. [Reproduction scripts](#10-reproduction-scripts)

---

## 1. Threat model

The important clarification that reframed the whole investigation:

> The data source is website parsers that can break at any time and deliver bad data that doesn't match the expected column at all. Or think about column shift in the incoming data. I'm OK to check if the field is expected according to the vectors corpus.

Refined further in discussion:

- **Garbage input is not a real case.** The parser only yields data when the page's HTML was generated, so 404 pages, consent walls and error text do not reach the database.
- **Whole-record column shift is not expected either.**
- **The real case is a single mis-parsed column** — for example a job title parsed into `representative_matters`.

So the question the quality gate must answer is **not** "is this value correct?" but:

> **Does the right data end up in the right column?**

This is a materially easier and better-defined question than semantic correctness, and it admits a much stronger answer.

### What this is not

- Not fact-checking a value against the real person.
- Not detecting duplicates (already covered by the near-duplicate check).
- Not repairing detected drift — report only.

---

## 2. How the current system works

### Vector creation — `src/generate_embeddings.py`

- One embedding per (row, column) for the 12 columns with `embed=True` in `src/config.py`.
- Array columns are joined into a single string before encoding: `", ".join(value)` (`generate_embeddings.py:37`).
- Idempotent: only rows whose embedding column is `NULL` are encoded.
- Stored in `legal.lawyer_embedding_row`, keyed by `lawyer_id`, one column per field (`sql/004_move_row_embeddings.sql`).
- `legal.lawyer_with_embeddings` is a view rejoining descriptive columns to their embeddings so GX can show the real text value on failure.

Model output is already unit-normalised (verified: ‖v‖² = 1.0000008), so cosine distance is the natural metric and no extra normalisation is needed.

### Reference corpus — `src/build_reference_embeddings.py`

Copies **every** non-null embedding out of the current `legal.lawyer` into `legal.lawyer_embedding`, tagged by `field_name`. No filtering, no dedup, no curation. Manual build step, never invoked automatically.

### The check — `gx/plugins/expectations/expect_column_embedding_to_match_reference_set.py`

A `ColumnMapExpectation`. For each row and each embedded column:

```sql
EXISTS (
  SELECT 1 FROM legal.lawyer_embedding
  WHERE field_name = :field
    AND embedding <=> row_embedding < 0.7
)
```

One global threshold `REFERENCE_DISTANCE_THRESHOLD = 0.7` for all 12 fields (`src/quality/reference_checks.py:43`).

### Other semantic checks — `src/quality/similarity_checks.py`

- `near_duplicate_names` — cosine similarity > 0.97 between rows in the same firm.
- `embedding_text_consistency` — text present without embedding, or vice versa.
- `practice_areas_outliers` — cosine distance > 0.9 from the table centroid.

---

## 3. Findings on the current design

### 3.1 The corpus is an unfiltered copy of the live table

`build_reference_embeddings.py` copies everything. Consequences:

| field | vectors | distinct | redundancy |
|---|---:|---:|---:|
| title | 1000 | **8** | 125× |
| office | 1000 | **17** | 59× |
| firm_name | 1000 | **33** | 30× |
| experience | 1000 | 105 | 10× |
| bar_admissions | 1000 | 193 | 5× |
| education | 1000 | 217 | 5× |
| languages | 1000 | 379 | 3× |
| publications | 644 | 564 | 1.1× |
| practice_areas | 1000 | 615 | 1.6× |
| recognitions | 1000 | 814 | 1.2× |
| representative_matters | 1000 | 964 | 1.0× |
| name | 1000 | 995 | 1.0× |

You pay 125× the distance computations for 8 distinct title prototypes. Any bad row in the source snapshot becomes a permanent legal anchor for all future rows.

> **Superseded by developer input**: the corpus will be curated and human-verified, so the poisoning risk is out of scope. Dedup remains valid purely as a cost reduction.

### 3.2 A single global 0.7 threshold does not fit 12 heterogeneous fields

Measured margins vary wildly:

- **`title`** — every wrong title passes. The gate is inert for this field.
- **`name`** — the pass/fail boundary falls in a 0.012 gap between a real impostor and a caught one. Coin flip.
- **`experience`** — 0.50 genuine vs 0.84–0.95 garbage. Huge unused headroom.

See [§4.2](#42-impostor-probes-against-the-corpus).

### 3.3 Multi-value dilution — affects 4 of 12 fields

Multi-valued fields are joined into one string before embedding, so one valid element launders the rest.

From `src/generate_synthetic_data.py`:

| field | structure |
|---|---|
| `practice_areas` | array, `rng.sample(PRACTICE_AREAS, k=1..3)`, joined `", "` |
| `bar_admissions` | 1–2 items joined `"; "` (line 59) |
| `representative_matters` | 1–3 items joined `"; "` (line 70) |
| `recognitions` | 1–3 items joined `"; "` (line 64) |
| `publications` | 0–2 items joined `"; "` (line 77) |
| `languages` | 1–3 items joined `", "` (line 84) |

Measured on `practice_areas` — see [§4.4](#44-multi-value-dilution).

**Curation does not fix this.** It is a property of the incoming row, not the corpus.

### 3.4 The model silently truncates real text

`all-MiniLM-L6-v2` has `max_seq_length = 256` word pieces. Sentence-transformers truncates without raising.

| text | chars | tokens | fraction embedded |
|---|---:|---:|---:|
| synthetic `experience` (1 sentence) | 150 | 26 | 100% |
| Abascal `experience` (real) | ~3,500 | 521 | **49%** |
| Alexander `experience` (real) | ~12,000 | 1,776 | **14%** |

Invisible on synthetic data because the generator emits one templated sentence. **Blocking for a real corpus.**

### 3.5 The centroid outlier check can never fire

`OUTLIER_DISTANCE_THRESHOLD = 0.9` (`similarity_checks.py:28`), but the maximum distance-from-centroid actually observed is **0.706**. Zero rows flagged.

Worse, the centroid is `avg()` over the same table being validated (`similarity_checks.py:97`), so a wholesale bad load drags the centroid with it and the check stays green. Recommend retiring it.

### 3.6 HNSW post-filter bug (latent, not currently triggered)

All 12 field buckets share one HNSW index on `legal.lawyer_embedding`. A query of the shape `ORDER BY embedding <=> $1 LIMIT k` combined with `WHERE field_name = 'x'` post-filters *after* the ANN traversal.

Reproduced: `min(embedding <=> $1) WHERE field_name='title'` returned **NULL** nondeterministically. The plan:

```
Limit  (actual rows=0)
  -> Index Scan using ix_lawyer_embedding_embedding_hnsw
       Order By: (embedding <=> '...')
       Filter: (... AND field_name = 'title')
       Rows Removed by Filter: 59
```

With `hnsw.ef_search = 40` the candidate list is exhausted before a single `title` row appears, so the query returns nothing.

**The current production `EXISTS` predicate is safe** — it plans as an exact bitmap scan + nested-loop semi join. But it is safe by accident. Any rewrite to top-k breaks silently.

Mitigations: per-`field_name` partial HNSW indexes, one table per field, or `hnsw.iterative_scan = relaxed_order` (pgvector 0.8+).

Corollary: because everything runs exact, **all 13 HNSW indexes are currently dead weight**, and a checkpoint run costs roughly 1000 rows × 1000 refs × 10 fields ≈ 10M exact distance computations.

### 3.7 The negative dataset only probes gibberish

`src/generate_negative_dataset.py:107-124` uses phrases like "Purple elephants ride bicycles across the moon at midnight". These validate that the gate catches noise. They never probe the realistic-corruption band where the gate actually fails.

---

## 4. Measurements

### 4.1 Nearest-reference distance for live rows

Sample of 100 rows per field, HNSW disabled for exactness:

| field | min | avg | max |
|---|---:|---:|---:|
| title | 0.000 | 0.000 | 0.000 |
| experience | 0.000 | 0.000 | 0.000 |
| representative_matters | 0.000 | 0.098 | 0.211 |
| name | 0.122 | 0.292 | 0.465 |

Zeros are an artefact: templated pools repeat, so the exact string already exists in the corpus. `name` is the only field where current rows are genuinely novel relative to the corpus.

### 4.2 Impostor probes against the corpus

Exact distances, threshold 0.7. "PASS" = the gate accepts the bad value.

**title** — gate is completely inert:

| value | distance | verdict |
|---|---:|---|
| Managing Director | 0.591 | **PASS** |
| Paralegal | 0.561 | **PASS** |
| Legal Intern | 0.616 | **PASS** |
| Chairman | 0.642 | **PASS** |
| Software Engineer | 0.652 | **PASS** |
| Barista | 0.666 | **PASS** |

**name** — razor-thin boundary:

| value | distance | verdict |
|---|---:|---|
| john.doe@example.com | 0.578 | **PASS** |
| Acme Corporation Ltd | 0.696 | **PASS** |
| 123 Main Street, Apt 4B | 0.708 | caught |
| "NULL" | 0.736 | caught |
| Wedding Planning Services | 0.780 | caught |

**firm_name**:

| value | distance | verdict |
|---|---:|---|
| Kirkland and Ellis | 0.197 | PASS (correct) |
| Joe's Pizza LLC | 0.772 | caught |
| Unknown | 0.778 | caught |
| Wedding Planning Services | 0.829 | caught |

**practice_areas** — thin margins:

| value | distance | verdict |
|---|---:|---|
| Corporate Law | 0.423 | PASS (correct) |
| Cryptocurrency Mining | 0.710 | caught by 0.010 |
| Plumbing Services | 0.721 | caught by 0.021 |
| Wedding Planning | 0.748 | caught |
| Dog Grooming | 0.849 | caught |

**experience** — good separation, except template mimicry:

| value | distance | verdict |
|---|---:|---|
| "Advises clients on plumbing installation and pipe repair disputes." | 0.501 | **PASS** |
| "Managed a restaurant kitchen for 10 years serving pasta." | 0.841 | caught |
| "I like turtles and long walks on the beach." | 0.866 | caught |
| "TODO fill in later" | 0.954 | caught |

The plumbing sentence is the key result: it wears the `EXPERIENCE_TEMPLATES` phrasing, and the embedding is dominated by that scaffolding rather than the subject. **The gate validates phrasing, not content.**

### 4.3 Support counts — the "1-of-N" question

"Support" = how many of the 1000 reference vectors sit within 0.7.

**Genuine rows** (60-row sample):

| field | min | p05 | median | max |
|---|---:|---:|---:|---:|
| name | 24 | 356 | 667 | 866 |
| practice_areas | 105 | 126 | 616 | 850 |
| experience | 955 | 981 | 1000 | 1000 |
| education | 676 | 814 | 969 | 1000 |
| recognitions | 456 | 568 | 904 | 1000 |
| representative_matters | 600 | 657 | 867 | 990 |
| publications | 191 | 238 | 443 | 602 |

**Impostors that passed:**

| value (as `name`) | nearest d | support |
|---|---:|---:|
| Acme Corporation Ltd | 0.696 | **2** |
| john.doe@example.com | 0.578 | **18** |

Genuine ≥ 24 supporters; impostors 0–18. This is the original "999 wrong, 1 right" concern, confirmed as real and observed.

> **Superseded**: with a human-verified corpus, matching one prototype is *correct* semantics — the matched prototype is known-good by definition. A k-of-N rule would actively harm, penalising legitimately rare-but-valid values (the rarest genuine `practice_areas` value had only 105 supporters, and after dedup that collapses). **k-of-N was proposed and then withdrawn.**

### 4.4 Multi-value dilution

`practice_areas` as a joined string:

| value | distance | support | verdict |
|---|---:|---:|---|
| Mergers & Acquisitions, Private Equity, Tax | 0.091 | 727 | PASS (correct) |
| Mergers & Acquisitions, Private Equity, Dog Grooming | 0.246 | 717 | **PASS** — 1 bad of 3 |
| Mergers & Acquisitions, Dog Grooming, Plumbing Services | 0.396 | 359 | **PASS** — 2 bad of 3 |
| Dog Grooming (alone) | 0.849 | 0 | caught |

### 4.5 Cross-field confusion matrix

Mean nearest-distance from a genuine source value to each bucket, 25 rows per field. `*` marks the argmin.

```
source \ bucket            name firm_n  title office practi experi repres educat bar_ad recogn public langua
name                      0.23*  0.63   0.73   0.71   0.81   0.86   0.83   0.75   0.69   0.78   0.84   0.72
firm_name                 0.60   0.00*  0.81   0.79   0.78   0.81   0.77   0.70   0.74   0.76   0.78   0.81
title                     0.62   0.77   0.00*  0.76   0.68   0.67   0.64   0.68   0.62   0.66   0.70   0.71
office                    0.59   0.76   0.79   0.00*  0.65   0.82   0.73   0.67   0.70   0.82   0.81   0.58
practice_areas            0.80   0.73   0.79   0.83   0.04*  0.35   0.45   0.63   0.75   0.38   0.29   0.84
experience                0.78   0.64   0.71   0.85   0.30   0.00*  0.40   0.65   0.59   0.38   0.36   0.86
representative_matters    0.79   0.73   0.72   0.83   0.45   0.46   0.10*  0.71   0.67   0.53   0.52   0.82
education                 0.63   0.63   0.69   0.62   0.59   0.61   0.66   0.00*  0.54   0.57   0.68   0.72
bar_admissions            0.67   0.65   0.62   0.69   0.62   0.61   0.63   0.60   0.00*  0.54   0.63   0.75
recognitions              0.72   0.68   0.74   0.84   0.50   0.52   0.56   0.66   0.65   0.05*  0.52   0.87
publications              0.81   0.72   0.79   0.89   0.26   0.35   0.50   0.67   0.73   0.38   0.01*  0.90
languages                 0.59   0.79   0.77   0.62   0.76   0.86   0.77   0.77   0.83   0.79   0.83   0.00*
```

argmin == correct field for **12/12**. Diagonal is contaminated (sampled rows are in the corpus) — see §4.6 for the honest version.

### 4.6 Held-out classification accuracy

30 records generated with an unseen seed, classified by nearest bucket across all 12 corpora:

| field | accuracy | mean d(correct) | mean d(runner-up) |
|---|---|---:|---:|
| name | 30/30 | 0.263 | 0.621 |
| firm_name | 30/30 | 0.000 | 0.551 |
| title | 30/30 | 0.000 | 0.584 |
| office | 30/30 | 0.000 | 0.550 |
| practice_areas | 30/30 | 0.034 | 0.277 |
| experience | 30/30 | 0.000 | 0.298 |
| representative_matters | 30/30 | 0.091 | 0.433 |
| education | 30/30 | 0.002 | 0.500 |
| bar_admissions | 30/30 | 0.003 | 0.501 |
| recognitions | 30/30 | 0.057 | 0.492 |
| publications | 17/17 | 0.011 | 0.324 |
| languages | 30/30 | 0.003 | 0.528 |
| **OVERALL** | **347/347 (100%)** | | |

**Caveat — read this before trusting the number.** Seven of twelve fields drew held-out values that were *identical strings* to corpus entries, because the generator draws from small template pools. Their 0.000 distances are meaningless. The honest evidence is the four fields where the held-out value was genuinely novel:

| field | d(correct) | d(runner-up) | margin |
|---|---:|---:|---:|
| name | 0.263 | 0.621 | 2.4× |
| practice_areas | 0.034 | 0.277 | 8.1× |
| representative_matters | 0.091 | 0.433 | 4.8× |
| recognitions | 0.057 | 0.492 | 8.6× |

Real data will be tighter, but the structure holds.

### 4.7 One-column shift detection

Every field's value moved into its neighbouring column, 15 records each:

```
name                   -> firm_name                15/15
firm_name              -> title                    15/15
title                  -> office                   15/15
office                 -> practice_areas           15/15
practice_areas         -> experience               15/15
experience             -> representative_matters   15/15
representative_matters -> education                15/15
education              -> bar_admissions           15/15
bar_admissions         -> recognitions             15/15
recognitions           -> publications             15/15
publications           -> languages                  7/7
languages              -> name                     15/15
TOTAL: 172/172 (100%)
```

### 4.8 Single mis-parsed column — the actual threat model

20 records per scenario. "d to stored column" is a representative sample value.

| scenario | assignment check | d to stored column | current 0.7 gate |
|---|---|---:|---|
| `title` → `representative_matters` | 20/20 | 0.59 | **accepts** |
| `education` → `experience` | 20/20 | 0.58 | **accepts** |
| `recognitions` → `publications` | 20/20 | 0.42 | **accepts** |
| `title` → `practice_areas` | 20/20 | 0.67 | **accepts** |
| `office` → `representative_matters` | 20/20 | 0.74 | catches |
| `name` → `title` | 20/20 | 0.71 | catches (barely) |
| `languages` → `education` | 20/20 | 0.78 | catches |
| `practice_areas` → `bar_admissions` | 20/20 | 0.81 | catches |
| `firm_name` → `office` | 20/20 | 0.84 | catches |

**Four of nine slip through the current gate. The assignment check caught all nine.**

### 4.9 Bucket coverage is decisive

Same shift scenarios, but restricting the corpus to only the four originally-nominated fields (`practice_areas`, `experience`, `representative_matters`, `bar_admissions`):

| scenario | 12 buckets | only 4 buckets |
|---|---|---|
| `name` → `bar_admissions` | 20/20 | **0/20** |
| `education` → `bar_admissions` | 20/20 | **4/20** |
| `languages` → `practice_areas` | 20/20 | **4/20** |
| `office` → `practice_areas` | 20/20 | **5/20** |
| `title` → `practice_areas` | 20/20 | 16/20 |
| `recognitions` → `representative_matters` | 20/20 | 17/20 |
| `publications` → `experience` | 16/16 | 15/16 |

**A classifier needs the correct answer available as a competitor.** With only four candidate buckets, a misplaced value has nowhere better to land, so argmin picks the wrong-but-only-available bucket. Reference examples are required for *every* text column, including ones never gated — they act as decoys. This is cheap: title has 8 distinct values, office 17, firm_name 33.

### 4.10 Out-of-distribution probes

Distance to the nearest of *all* buckets:

| junk value | nearest d | nearest bucket |
|---|---:|---|
| "Subscribe to our newsletter for the latest insights" | 0.600 | publications |
| "Page not found" | 0.657 | name |
| "N/A" | 0.677 | title |
| "Home About Us Careers Contact Search Menu" | 0.695 | experience |
| `<div class="profile-header"><span>` | 0.751 | name |
| "Loading..." | 0.764 | name |
| "404 Error" | 0.799 | name |
| cookie consent banner text | 0.816 | publications |

Versus genuinely novel legitimate values at 0.03–0.26. A single global threshold around 0.55 separates cleanly.

> **Out of scope per developer input**: the parser only yields data when HTML was generated, so this class of input does not reach the database. Retained here as evidence in case that assumption changes.

---

## 5. Real lawyer profiles — what the data actually looks like

Three profiles sampled from lw.com:

- https://www.lw.com/en/people/manny-abascal (Partner, Los Angeles, litigation)
- https://www.lw.com/en/people/hamad-al-hoshan (Partner, New York, project finance)
- https://www.lw.com/en/people/owen-alexander (Partner, Chicago, M&A)

### 5.1 Field inventory

| current schema field | on lw.com | real shape |
|---|---|---|
| `practice_areas` | ✅ **linked taxonomy** | 2–5 items from a controlled list |
| — | ✅ `industries` (**not in schema**) | 2–4 items, *separate* taxonomy facet |
| — | ✅ `bio`/overview (**not in schema**) | ~150 words, present on all three |
| `experience` | ✅ but as a **section of sub-lists** | 2,000–12,000 chars |
| `representative_matters` | ✅ **discrete list** | 8 (Abascal) to 40+ (Alexander) self-contained items |
| `bar_admissions` | ✅ | "California" / "Massachusetts; New York" / "Illinois" |
| `education` | ✅ structured | degree + school + year + honors |
| `recognitions` | ✅ | Chambers / Legal 500 quotes, rich free text |
| `languages` | ⚠️ present on 2 of 3 | |
| `publications` | ❌ absent on 2 of 3 | |
| `name`, `title`, `office`, `email`, `phone` | ✅ | single values |
| — | ✅ News & Insights, vCard, LinkedIn | not useful for quality checks |

### 5.2 Structural observations

**Sparsity is real and uneven.** Publications absent on 2 of 3. Professional activities on 1 of 3. Languages on 2 of 3. Corpus buckets will not be uniform — some will be 30 examples, not 100. Spec 004's SC-004 makes an empty bucket fail closed, so a thin bucket will flag legitimate rows.

**`experience` and `representative_matters` are not cleanly separable.** Al-Hoshan has no distinct representative-matters section; his experience *is* the deal list, subdivided by asset class (LNG / Midstream / Power / Other Infrastructure). The separation in the current schema is an artefact of the synthetic generator.

**`representative_matters` is the best vector candidate** — each matter is a self-contained deal description of the right length. 100 lawyers × ~15 matters ≈ **1,500 matter vectors**, a genuinely useful prototype set. Embedded as today's joined string you would instead get 100 truncated vectors.

**`bio`/overview is the best single-vector candidate you don't currently have** — ~150 words (fits in 256 tokens with headroom), present on every profile, semantically rich, genuinely free-form and not templated.

**`bar_admissions` is a tiny controlled vocabulary** — US states plus foreign qualifications, roughly 60 distinct values globally. A lookup table, not a semantic space. Weakest of the four originally-nominated vector fields.

### 5.3 The practice/industry taxonomy

Extracted as plain-text labels (not links). Union of the three profiles:

**Practices** (10 distinct)
```
Corporate Governance
Intellectual Property Litigation
Investment Funds
Litigation & Trial
Mergers & Acquisitions
Private Equity
Project Development & Finance
Public Company Representation
Saudi Arabia Practice
Securities and M&A Litigation
```

**Industries** (7 distinct)
```
Energy & Infrastructure
Energy Transition
Financial Institutions
Fintech
Healthcare & Life Sciences
REITs
Technology
```

Three properties that will affect a set-membership check:

1. **Inconsistent conjunctions.** `Securities and M&A Litigation` spells out "and" while `Litigation & Trial` and `Energy & Infrastructure` use `&`. Inside the firm's own taxonomy. Exact string matching needs normalisation (`&` ↔ `and`, whitespace collapse).
2. **Hierarchical and mixed-facet, not flat.** `Litigation & Trial` is an umbrella; `Intellectual Property Litigation` and `Securities and M&A Litigation` are children. `Saudi Arabia Practice` is *geographic*, not subject-matter.
3. **Two distinct facets.** Practices and Industries share no values across the three profiles and should be stored as separate facets rather than merged into one `practice_areas` list.

Scale estimate: 3 lawyers surfaced 10 practices; 100 will likely surface 60–120. The firm publishes canonical practice and industry index pages, so the taxonomy can be seeded authoritatively rather than inferred from bios.

### 5.4 Corpus sourcing notes

- Target ~100 profiles.
- **Decision: single firm (lw.com) initially**, extend to more firms later.
- Known consequence: a single-firm corpus encodes that firm's house style and section vocabulary; profiles from other firms may read as drift until the corpus is extended.
- Practical: check `lw.com/robots.txt`, rate-limit the crawl. 100 sequential hits from one IP risks being blocked mid-run, leaving a half-built corpus.

---

## 6. Proposed approach: field-assignment checking

### 6.1 The core idea

Replace the **absolute** question with a **relative** one:

| | question | needs per-field tuning? |
|---|---|---|
| current | Is X within 0.7 of something in bucket F? | yes — and no single value fits 12 fields |
| proposed | Is X closer to bucket F than to every other bucket? | **no** |

The relative form cancels out per-field distance scale differences, which is precisely what made a single 0.7 threshold unworkable.

### 6.2 The three tiers considered

**T1 — out-of-distribution.** `min distance over all buckets > τ_ood` (≈0.55, one global value). Catches error pages, cookie banners, nav menus, markup fragments.
→ **Dropped.** Parser only yields data when HTML was generated.

**T2 — field assignment.** `argmin bucket ≠ the column it is stored in`. No threshold at all.
→ **Kept. This is the feature.**

**T3 — row-level shift diagnosis.** If ≥3 fields in a record mis-assign in a coherent permutation, report one "column shift: +1 offset starting at education" instead of 12 cell failures.
→ **Dropped.** Whole-record shift is not an expected failure mode.

### 6.3 Requirements that follow from the evidence

1. **Reference examples for every text column**, including ungated ones, as decoys (§4.9).
2. **Per-item judging for multi-valued columns** — each element gets its own vector and its own verdict (§4.4).
3. **Long text split into individually meaningful units** before comparison — no silent truncation (§3.4).
4. **Corpus built deliberately, never regenerated from the records under inspection** (§4.10 last edge case).
5. **Per-column example counts recorded**; a column below a minimum is reported as *not checkable*, distinct from pass or fail (§5.2).
6. **Document which column pairs cannot be distinguished** — `experience` / `representative_matters` in particular.

### 6.4 Implementation consequences

- **The HNSW indexes finally become usable.** T2 wants the globally nearest vector across *all* buckets — no `field_name` filter, therefore no post-filter problem (§3.6). `ORDER BY embedding <=> $1 LIMIT 1` over `legal.lawyer_embedding` is exactly what HNSW is for.
- **Cost drops sharply** — one ANN lookup per (row, field) instead of a full scan of a bucket.
- Nearest-neighbour assignment is **not** biased by unequal bucket sizes, so the size disparity in §3.1 is harmless here. It would matter if the design ever moved to a centroid or k-NN vote.
- Still expressible as a `ColumnMapExpectation`, so the Data Docs rendering from spec 003 is preserved.

### 6.5 Suggested schema restructure

> **Superseded by D10–D12**: the `lawyer_embedding_row` / `lawyer_embedding` EAV split below predates the acceptance notes in `docs/vector-data-quality-alternatives.md` §13. The corpus is now a wide table (data column + paired `_vector` column per field, D10), the real lawyer table holds its own data without a join to a separate vector table (D11), and row-level vectors are no longer persisted at all — GE embeds incoming values at validation time with the existing model (D12). Retained here for the taxonomy/matter/bio field-treatment reasoning, which still holds.

Since the table structure is open (PoC, no strict schema):

- **`lawyer`** — descriptive scalars: name, title, office, email, phone, **bio**, education (parsed to degree/school/year), bar_admissions, languages
- **`lawyer_taxonomy(lawyer_id, facet, value)`** — `facet ∈ {practice_area, industry}`, validated by set membership against a scraped taxonomy table
- **`lawyer_matter(id, lawyer_id, ordinal, text)`** — one row per representative matter, **one embedding per row**
- **`lawyer_embedding_row`** — keeps `bio_embedding` only (the one long-ish field that fits in 256 tokens)
- **`lawyer_embedding`** — reference corpus gains a `matter` bucket (~1,500 vectors) and a `bio` bucket (~100)

Result: a real vector gate on `matter` and `bio`, exact set checks on the taxonomies and bar admissions, and no silent truncation anywhere.

### 6.6 Field-by-field verdict

| field | recommended treatment | rationale |
|---|---|---|
| `representative_matters` / `matter` | **per-item vector gate** | best candidate; ~1,500 real prototypes |
| `bio` (new) | **vector gate** | fits the model, always present, not templated |
| `experience` | fold into `matter`, or drop as separate field | truncation-blocked; not separable from matters on real data |
| `practice_areas` | **set membership** on a scraped taxonomy; vectors optional for novel values | controlled vocabulary |
| `industries` (new) | set membership, second facet | controlled vocabulary |
| `bar_admissions` | **set membership** | ~60 distinct values globally |
| `title`, `office`, `firm_name` | set membership (already partly in place) | closed lists in `config.py` |
| `name`, `languages`, `education`, `recognitions`, `publications` | **corpus bucket only** (decoy, ungated) | needed for §4.9; not worth their own findings |

Note on `name`: human names sit ~0.12–0.47 from each other almost uniformly, so a name vector carries very little signal for its own validation. It is valuable purely as a decoy bucket.

---

## 7. Decisions taken

| # | decision | rationale |
|---|---|---|
| D1 | Reference corpus will be **human-verified** by a developer | removes corpus-poisoning from scope; makes 1-of-N matching correct semantics |
| D2 | **Single embedding model**, never swapped | removes model-versioning/provenance from scope |
| D3 | **k-of-N voting: withdrawn** | correct for an untrusted corpus, harmful for a verified one — penalises rare-but-valid values |
| D4 | **Zero tolerance**: any single finding fails the run | strictest reading of Constitution Principle V |
| D5 | **Single firm** (lw.com) for the initial corpus, extend later | fastest path to a working PoC |
| D6 | **No out-of-distribution check** | parser only yields data when HTML was generated |
| D7 | **No record-level shift diagnosis** | whole-record shift is not an expected failure mode |
| D8 | Real-profile corpus work (**US2**) **deferred** | build and validate the mechanism against the existing generated corpus first |
| D9 | Table restructure is **permitted** | PoC without a strict schema |
| D10 | Reference corpus is a **wide table**: one data column + one paired `_vector` column per field (e.g. `representative_matters`, `representative_matters_vector`), not the `(id, field_name, embedding)` EAV shape | gives every reference vector its source text for free; see `docs/vector-data-quality-alternatives.md` §13 AN1 |
| D11 | The real lawyer table **does not JOIN to the vector table** — descriptive data and vectors live in the same table/row | removes `legal.lawyer_with_embeddings` as a join target; alternatives doc §13 AN2 |
| D12 | GE **embeds incoming data at validation time** with the existing model, rather than comparing pre-materialized row vectors | eliminates stale-vector risk (§1 of alternatives doc); alternatives doc §13 AN3 |
| D13 | Corpus bucketing follows the **§6.6 field-by-field verdict table for every text column**, including ungated/decoy-only fields, not just the fields under a hard gate | §4.9 measured accuracy collapse when the correct bucket isn't available as a competitor; alternatives doc §13 AN4 |

---

## 8. Open questions and risks

### 8.1 Zero tolerance vs. false-positive rate

D4 (any finding fails) and the observed false-positive ceiling are in tension. A 1,000-profile run across twelve columns is roughly **12,000 individual judgments**. The baseline measured 0 false positives in 347 judgments — genuinely clean, but 347 samples bound the rate only loosely (rule of three: up to ~0.9% at 95% confidence). At 12,000 judgments even 0.1% yields ~12 false findings, any one of which fails the gate.

Additionally, that 347 came from templated synthetic text; real profiles will be far more varied.

**Needs re-measurement against the real corpus.** If it bites, per-column tolerance is a cheaper fix than loosening the check itself.

### 8.2 Indistinguishable column pairs

`experience` and `representative_matters` hold the same kind of content on real profiles. A value swapped between them will not be detected. Must be documented rather than hidden. Argues for merging them.

### 8.3 Single-firm corpus bias

Until the corpus spans multiple firms, another firm's house style may read as drift.

### 8.4 Selector matching the wrong element on a valid page

A healthy parse can still grab a nav menu or a section heading. With no OOD check (D6), such a value is assigned to whichever column it least mismatches and reported only if that is not where it landed. **Accepted risk.**

### 8.5 Thin buckets

Sparse fields (publications, languages) will have small corpora. Need a minimum-count rule and a distinct "not checkable" state.

---

## 9. Ideas considered and parked

- **k-of-N support voting** — proposed, then withdrawn (D3). Would have caught the 2-supporter and 18-supporter impostors in §4.3, but is wrong for a verified corpus.
- **Per-field calibrated thresholds** at p99 of held-out genuine distance — largely obsoleted by the relative check (§6.1), which needs no thresholds. Would still be needed if an OOD tier is ever reinstated.
- **Corpus dedup / k-means prototypes** (~30–50 per field with per-cluster radii) — now a pure cost optimisation, not a correctness fix (§3.1). Worth doing: 125× redundancy on `title`.
- **Template-stripping before embedding** free-text fields, so the vector encodes content rather than scaffolding. Addresses the plumbing-sentence result in §4.2. Only relevant if synthetic data is kept.
- **Pairing the vector gate with a term-level check** on the domain slot (practice area, client name) for templated text. Embeddings alone cannot separate "patent disputes" from "plumbing disputes" inside identical phrasing.
- **Retiring the practice-areas centroid outlier check** (§3.5) — dead code that can never fire.
- **Rebuilding the negative dataset** around the realistic-corruption band rather than gibberish (§3.7).
- **Per-`field_name` partial HNSW indexes** — needed only if a filtered top-k query is ever introduced (§3.6).
- **Longer-context embedding model** as an alternative to chunking (§3.4). Rejected in favour of chunking because real data is already itemised, and D2 fixes the model.

---

## 10. Reproduction scripts

All measurements ran against the local Docker Postgres (`pg_quality_postgres`, port 5433) with `PYTHONPATH` set to the repo root.

> **Important**: always `SET enable_indexscan = off` before measuring distances with a `field_name` filter, or the HNSW post-filter bug (§3.6) will silently return NULL.

### 10.1 Corpus composition

```sql
SELECT field_name, count(*) AS vectors, count(DISTINCT embedding::text) AS distinct_vectors
FROM legal.lawyer_embedding GROUP BY 1 ORDER BY 1;
```

### 10.2 Probe an arbitrary value against a bucket

```python
from sentence_transformers import SentenceTransformer
from sqlalchemy import text
from src.db import get_engine

m = SentenceTransformer("all-MiniLM-L6-v2")
lit = lambda v: "[" + ",".join(f"{x:.8f}" for x in v) + "]"

with get_engine().connect() as c:
    c.execute(text("SET enable_indexscan=off"))
    d = c.execute(text(
        "SELECT min(embedding <=> CAST(:v AS vector)) "
        "FROM legal.lawyer_embedding WHERE field_name=:f"
    ), {"v": lit(m.encode(["Managing Director"])[0]), "f": "title"}).scalar()
    print(d)   # 0.591
```

### 10.3 Nearest-bucket classifier (the proposed check)

Loads the corpus into memory and classifies locally — avoids the HNSW issue entirely and is fast enough for experimentation.

```python
import numpy as np
from sentence_transformers import SentenceTransformer
from sqlalchemy import text
from src.db import get_engine

FIELDS = ["name", "firm_name", "title", "office", "practice_areas", "experience",
          "representative_matters", "education", "bar_admissions", "recognitions",
          "publications", "languages"]

m = SentenceTransformer("all-MiniLM-L6-v2")
corpus = {}
with get_engine().connect() as c:
    for f in FIELDS:
        rows = c.execute(text(
            "SELECT DISTINCT embedding::text FROM legal.lawyer_embedding WHERE field_name=:f"
        ), {"f": f}).fetchall()
        corpus[f] = np.array([[float(x) for x in r[0].strip("[]").split(",")] for r in rows])

def classify(value):
    """Return (best_field, distance, runner_up_field, runner_up_distance).

    Model output is unit-norm, so cosine distance = 1 - dot product.
    """
    v = m.encode([value], normalize_embeddings=True)[0]
    d = {f: float(1.0 - (V @ v).max()) for f, V in corpus.items()}
    order = sorted(d, key=d.get)
    return order[0], d[order[0]], order[1], d[order[1]]

# A drift finding is simply: classify(value)[0] != column_it_is_stored_in
print(classify("Partner"))          # -> ('title', 0.0, ...)
print(classify("Harvard Law School"))  # -> ('education', ...)
```

### 10.4 Held-out genuine values

Use the project's own generator with an unseen seed so the values are legitimate but absent from the corpus:

```python
import random
from faker import Faker
from src.generate_synthetic_data import build_record

faker = Faker(); faker.seed_instance(20260806); rng = random.Random(20260806)
records = [build_record(faker, rng, 500_000 + i) for i in range(30)]
```

### 10.5 Verify the model's truncation limit

```python
from sentence_transformers import SentenceTransformer
m = SentenceTransformer("all-MiniLM-L6-v2")
print(m.max_seq_length)                     # 256
print(len(m.tokenizer(long_text)["input_ids"]))  # compare against 256
```

---

## Appendix: source files referenced

| file | relevance |
|---|---|
| `src/config.py` | column definitions, `embed` flags, synthetic value pools |
| `src/generate_synthetic_data.py` | how each field is constructed; the `"; "` / `", "` joins |
| `src/generate_embeddings.py:37` | array join before encoding |
| `src/build_reference_embeddings.py:23-29` | unfiltered corpus copy |
| `src/quality/reference_checks.py:43` | `REFERENCE_DISTANCE_THRESHOLD = 0.7` |
| `src/quality/similarity_checks.py:22-28` | near-duplicate and outlier thresholds |
| `src/quality/similarity_checks.py:97` | centroid computed over the batch under inspection |
| `gx/plugins/expectations/expect_column_embedding_to_match_reference_set.py:51-56` | the `EXISTS` predicate to be replaced |
| `src/generate_negative_dataset.py:107-124` | gibberish-only impostor phrases |
| `sql/003_add_lawyer_embedding.sql` | reference corpus table + shared HNSW index |
| `sql/004_move_row_embeddings.sql` | per-row embedding table and reporting view |
