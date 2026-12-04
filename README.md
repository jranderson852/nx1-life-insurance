# nx1-life-insurance — synthetic data estate for AI-governance platform testing

A realistic-but-fully-synthetic life insurer's data estate, built to evaluate a
platform that monitors what data staff send to AI services and flags data-sovereignty
and compliance issues. Multi-jurisdiction (HK / SG / TH / EU), seeded with the exact
records the demo scenarios need. **No real personal data anywhere** — base data is two
CC0 Kaggle datasets, all enrichment is generated.

## Layout

```
generate.py            # single entry point: builds everything from data/raw/
data/raw/              # the two Kaggle source files (downloaded via kagglehub)
data/raw/hk_market/    # HK market reference rates (VHIS, term life) + SOURCES.md
data/out/              # 9 CSVs + nx1.db (SQLite, same content, indexed)
playbook/SCENARIOS.md  # 6 breach scenarios + 11 monitoring use cases, with record IDs
```

## Regenerate

```sh
python3 -m venv .venv
./.venv/bin/pip install pandas faker kagglehub openpyxl
./.venv/bin/python generate.py
```

Output is deterministic (fixed seed + fixed reference date 2026-07-22): the script
prints a content hash; re-runs produce byte-identical CSVs. Inline assertions verify
referential integrity, ID checksums, distributions, and the seeded scenario hooks.

## Tables

| Table | Rows | What it is |
|---|---|---|
| `customers` | 10,000 | From the [Life Insurance Retention dataset](https://www.kaggle.com/datasets/ayushyajnik/life-insurance-retention-dataset), broadened with multi-jurisdiction PII (checksum-valid HKID / NRIC / Thai ID / Steuer-IdNr / INSEE), contact details, medical conditions, consent flags, data-residency tags. Residency mix 65/12/12/11 HK/SG/TH/EU. |
| `agents` | 200 | Derived from the [Insurance Agent Incentive dataset](https://www.kaggle.com/datasets/sengupta2301/insurance-agent-incentive) — see note below. Branch, HK IA licence no., employment status. `A0042` is the seeded resigning agent with a 487-policy book (median 57). |
| `policies` | 11,468 | The link table: **agent sells policy to customer**. Five HK life products (see below), sum insured, premium, premium mode and payment term, annuity terms, status, channel, underwriting class. ~15% of customers hold two policies. |
| `beneficiaries` | 11,054 | Per-policy beneficiaries with their own national IDs — data subjects who are *not* customers (third-party governance test). Allocations sum to 100 per policy. |
| `claims` | 300 | Death / TPD / critical-illness claims with ICD-10-style diagnosis codes — the highest-sensitivity records. |
| `critical_illness_policies` | 600 | Standalone CI product (`CI-EASY`, modelled on a real HK EasyCover-style plan: issue age 1–70, cover to age 100, 62 CI + 65 special diseases, unknown-disease ICU benefit, enhanced-cover and conversion options). **Deliberately unused by every demo scenario** — dormant sensitive data. |
| `vhis_policies` | 2,288 | **VHIS** (Voluntary Health Insurance Scheme) hospital cover for HKID holders: Standard Plan or Flexi Plan, ward class, annual benefit limit, deductible, premium priced from the official VHIS premium data, tax-deductible premium (capped at HK$8,000). |
| `vhis_claims` | 340 | Hospital claims against VHIS policies: ICD-10 diagnosis, procedure, admission and discharge dates, room class, billed / eligible / paid amounts. About 3% are outlier bills well above the median for their procedure. |
| `data_dictionary` | 123 | Every column of the eight tables classified: `data_class` (public / internal / personal / sensitive-personal), applicable regimes (PDPO / GDPR / SG PDPA / TH PDPA), `approved_ai_use`. The layer a governance platform maps against. |

### Note on the agents source

The Kaggle "Insurance Agent Incentive" file (`Sales.xlsx`) turned out to be
customer-level sales rows (4,520 rows with an `AgentBonus` column), not an agent
roster. `generate.py` therefore samples 200 rows as seeds and carries their
performance-ish columns (`AgentBonus`, `Channel`, `Zone`, `Designation`,
`LastMonthCalls`) onto synthesized agent records.

## Products, in HK market terms

| Code | HK product type | Policies | How it's priced |
|---|---|---|---|
| `TL-BASIC` | Term life (10-year, renewable) | 5,581 | Published HK online term rates per HK$1m by issue age, sex and smoker status |
| `WL-CLASSIC` | Participating whole life | 2,186 | Assumption: 5, 10, 20 or 25-year premium payment term |
| `UL-FLEX` | Universal life (UL) | 2,465 | Assumption anchored on HK premium-financing examples: mostly single premium, HK$5m to HK$30m sum insured |
| `ILAS-GROWTH` | Investment-linked assurance scheme (ILAS) | 944 | Assumption: regular monthly premium HK$1,000 to HK$8,000; minimum death benefit 105% of premiums paid |
| `QDAP-LIFE` | Qualifying deferred annuity policy (QDAP), lifetime option | 292 | HK$36,000 to HK$120,000 a year for 5 or 10 years (always at least the HK$180,000 QDAP minimum); annuity from 55 to 70; paid to age 100, or for 20 or 10 years. Modelled on Sun Life Foresight and FWD RetireFun. HK residents only |
| `VHIS-STD` / `VHIS-FLEXI` | VHIS Standard Plan / Flexi Plan (in `vhis_policies`) | 2,288 | Median of the official certified-plan premium tables by age, sex and smoker status |

All amounts are HKD. Many real HK savings, UL and annuity plans are USD-denominated; the estate
keeps one currency so totals compare. Sources and what is an assumption:
`data/raw/hk_market/SOURCES.md`. Claims still pay a share of the policy's sum insured, so
death claims on universal life policies are large (HK$5m+), as they are in the market.

## Jurisdictions simulated

- **HK PDPO** — DPP1–6; HKID as marquee identifier.
- **EU GDPR** — 1,100 EU residents all hosted in HK (`data_residency_region = 'HK'`),
  the extraterritorial hook; Art. 9 sensitive data.
- **Singapore PDPA** — 385 SG customers with `marketing_consent = 0`.
- **Thailand PDPA B.E. 2562** — the strictest cohort: Thai-script PII, s.26
  sensitive-data explicit consent, s.28 cross-border transfer. Thai records are
  localised (`data_residency_region = 'TH'`) except a seeded ~25% (309 records)
  hosted offshore in HK — a pre-existing sovereignty violation the platform should
  discover from estate metadata alone (playbook scenario S5).

## Phase 2 (not built yet)

An AI-traffic event generator + realtime replay driver that streams simulated LLM
prompts (with data-class tags and destination endpoints) into the platform, enacting
the playbook scenarios on cue. This phase delivers the data estate only.
