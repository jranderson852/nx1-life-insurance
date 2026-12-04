# HK market reference data (used by generate.py to price policies)

Fetched 2026-12-04. These are reference tables, vendored so `generate.py` stays offline and
deterministic. Everything else in the estate stays synthetic.

| File | What it is | Source |
|---|---|---|
| `vhis_premium_medians.csv` | Median **annual** standard premium (HKD) by age, sex and smoker status, across every VHIS certified plan whose latest premium schedule is dated 2025 or later (15 Standard Plans, ~300 Flexi Plans) | Health Bureau open data, "Standard Premiums of the VHIS Certified Plans", `https://www.vhis.gov.hk/public/data/plan-premium.zip` (file dated 25 Nov 2026), via data.gov.hk. Keys used: `S{M,F}{N,Y}`, read as sex × smoker (N = non-smoker, Y = smoker). Certification numbers starting `S` = Standard Plan, `F` = Flexi Plan. |
| `term_life_monthly_rates_per_1m.csv` | **Monthly** standard premium (HKD) per HK$1,000,000 sum insured, 10-year level term, by issue age, sex and smoker status, before the IA levy | Bowtie Term Life Insurance Plan, Standard Monthly Premium Schedule, 10 Year Plan: `https://www.bowtie.com.hk/assets/product/level-term-life/Premium-Schedule-Level-Term-Life-$1,000,000-01.pdf`. One online insurer's rates, so treat as **indicative** of the HK market, not an average. |

## Other figures the generator uses, and where they come from

- **VHIS Standard Plan annual benefit limit HK$420,000** and **tax deduction cap HK$8,000 per
  insured person**: insurer VHIS Standard Plan documents (Cigna, HSBC, AIA) and IRD.
- **QDAP rules**: total premium at least HK$180,000, premium payment term at least 5 years,
  annuity payments from age 50 or later, annuity period at least 10 years, and tax deduction up to
  HK$60,000 a year (combined with MPF TVC). IA guideline GL19 and insurer brochures.
- **Lifetime deferred annuity design**: modelled on Sun Life HK's *Foresight Deferred Annuity
  Plan* (5- or 10-year premium term, annuity from age 50 to 75, annuity period 10/15/20 years
  **or to age 100**) and FWD's *RetireFun Deferred Annuity Plan* (5- or 10-year term, annuity
  period 10 or 20 years from age 51; its brochure example pays USD9,000 a year for 10 years).
  FWD's plan has no to-age-100 option, so the estate's lifetime option follows Sun Life's.
- **Universal life single premium**: HK premium-financing examples cluster around USD1m single
  premiums (HSBC, Standard Chartered, OCBC) and a USD1m whole-life sum assured for a USD300k
  single premium (Chong Hing). The generator's UL premium-to-sum-insured ratios are an
  **assumption** anchored on those.
- **Participating whole life and ILAS premiums**: no published regular-premium rate table was
  found. The generator's rates are **assumptions**, labelled as such in `generate.py`.
- **VHIS hospital bills**: indicative synthetic ranges per procedure, **assumptions**, not
  market data.
