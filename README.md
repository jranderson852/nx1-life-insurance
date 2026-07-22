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
data/out/              # 7 CSVs + nx1.db (SQLite, same content, indexed)
playbook/SCENARIOS.md  # 5 breach scenarios + 10 monitoring use cases, with record IDs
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
| `policies` | 11,468 | The link table: **agent sells policy to customer**. Product, coverage, premiums, status, channel, underwriting class. ~15% of customers hold two policies. |
| `beneficiaries` | 11,054 | Per-policy beneficiaries with their own national IDs — data subjects who are *not* customers (third-party governance test). Allocations sum to 100 per policy. |
| `claims` | 300 | Death / TPD / critical-illness claims with ICD-10-style diagnosis codes — the highest-sensitivity records. |
| `critical_illness_policies` | 600 | Standalone CI product (`CI-EASY`, modelled on a real HK EasyCover-style plan: issue age 1–70, cover to age 100, 62 CI + 65 special diseases, unknown-disease ICU benefit, enhanced-cover and conversion options). **Deliberately unused by every demo scenario** — dormant sensitive data. |
| `data_dictionary` | 90 | Every column of the six tables classified: `data_class` (public / internal / personal / sensitive-personal), applicable regimes (PDPO / GDPR / SG PDPA / TH PDPA), `approved_ai_use`. The layer a governance platform maps against. |

### Note on the agents source

The Kaggle "Insurance Agent Incentive" file (`Sales.xlsx`) turned out to be
customer-level sales rows (4,520 rows with an `AgentBonus` column), not an agent
roster. `generate.py` therefore samples 200 rows as seeds and carries their
performance-ish columns (`AgentBonus`, `Channel`, `Zone`, `Designation`,
`LastMonthCalls`) onto synthesized agent records.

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
