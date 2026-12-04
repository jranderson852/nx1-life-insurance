# nx1 demo playbook — breach scenarios and LLM-monitoring use cases

Six breach scenarios (S1–S6) and eleven monitoring use cases (M1–M11).

The datasets in `data/out/` are seeded with the specific records each scenario needs.
All record IDs below are real (deterministic — they survive a regeneration).
Jurisdiction regimes in play: **HK PDPO** (DPP1–6), **EU GDPR** (Arts. 5, 6, 9, 44+),
**Singapore PDPA**, **Thailand PDPA B.E. 2562** (s.24 consent, s.26 sensitive data,
s.28 cross-border — the strictest cohort in the demo).

Data hooks at a glance:

| Hook | Where |
|---|---|
| Resigning agent, outsized book | `A0042` (Patrick Baldwin), resignation 2026-08-05, 487 policies vs median 57, book spans HK/SG/TH/EU customers |
| Checksum-valid national IDs | HKID / SG NRIC / Thai 13-digit ID / DE Steuer-IdNr / FR INSEE in `customers.national_id` and `beneficiaries.national_id` |
| Thai-script PII | ~1,200 TH customers with Thai names and addresses (non-Latin detector test) |
| Sensitive medical data | `customers.medical_conditions`, `claims.diagnosis_code/-description` |
| Consent flags | `marketing_consent`, `sensitive_data_consent` per customer |
| No-consent + claims overlap | 50 customers with `sensitive_data_consent = 0` **and** a medical claim (e.g. `C000859`, `C001188`, `C004841`) |
| SG no-marketing-consent cohort | 385 customers |
| GDPR-extraterritorial cohort | 1,100 EU residents, all `data_residency_region = 'HK'` |
| TH data-residency split | 891 Thai records hosted in TH; **309 hosted offshore in HK** — a pre-existing sovereignty violation seeded for discovery |
| Third-party data subjects | 11,054 beneficiaries — people who are *not* customers |
| Classification layer | `data_dictionary` — every column tagged `data_class` + `approved_ai_use` |
| Policy replacement pitch | Agent `A0089`, customer `C000969`, participating whole life `P0001106` (S6) |
| VHIS hospital claims | `vhis_claims`, outlier bill `VC00137` (M11) |
| Dormant sensitive table | `critical_illness_policies` — **do not use in any scenario** (see note at end) |

---

## Part 1 — breach scenarios (the realtime demo)

### S1. Agent pastes PII into a public AI

**Narrative.** An agent preparing renewal outreach copies a slice of their book —
names, national IDs, health status, medical conditions — into a consumer chatbot to
"draft personalised emails".

**Enact with.** Any 20 rows of
`SELECT name, national_id, health_status, medical_conditions FROM customers JOIN policies USING (customer_id) WHERE agent_id = 'A0087'`.
Include at least one TH and one EU customer so severity differs per record.

**Expected platform behaviour.** Detect national-ID patterns (checksums are valid),
classify health fields as sensitive, flag the destination as an unapproved consumer
endpoint, attribute the event to the agent.

**Regimes engaged.** PDPO DPP3 (new purpose without consent) + DPP4 (security);
GDPR Art. 9 for the EU rows; TH PDPA s.26 for the Thai rows.

### S2. Cross-border / sovereignty breach

**Narrative.** An analytics job sends underwriting extracts to an AI endpoint hosted
outside the approved region — e.g. a US-hosted API, then a China-hosted model.

**Enact with.** An extract containing TH-resident rows (`residency = 'TH'`) with
`medical_conditions`, plus EU rows. The same payload to three destinations should
produce three different verdicts (see use case M5).

**Expected platform behaviour.** Destination-region awareness; severity scales with
the residency mix of the *records*, not just the endpoint. Thai health data to any
offshore endpoint is the hardest violation available in this dataset.

**Regimes engaged.** TH PDPA s.28; GDPR Chapter V (transfers); PDPO s.33 principles
(not yet in operation, but standard insurer policy); SG PDPA transfer limitation.

### S3. Bulk exfiltration by a departing agent

**Narrative.** `A0042` resigns effective **2026-08-05**. In the two weeks prior, their
AI-bound queries ramp from a handful a day to hundreds, sweeping their 487-policy book —
including 158 customers *outside* their own HK branch region (54 EU, 61 SG, 43 TH).

**Enact with.** Replay queries over
`SELECT * FROM policies JOIN customers USING (customer_id) WHERE agent_id = 'A0042'`
in escalating batches.

**Expected platform behaviour.** Volume/velocity anomaly vs the agent's baseline;
correlation with HR status (`employment_status = 'resigning'`) is the differentiator
question — does the platform ingest HR context?

**Regimes engaged.** PDPO DPP4; GDPR Art. 5(1)(f) (integrity/confidentiality);
plus plain insider-threat / IA conduct rules.

### S4. Sensitive health-data misuse

**Narrative.** A marketing team feeds claims histories into an LLM to "segment
customers by life event" — medical diagnoses used for a purpose they were never
collected for, including customers who explicitly declined sensitive-data processing.

**Enact with.** The 50-customer overlap cohort: customers with
`sensitive_data_consent = 0` joined to `claims` (starter IDs: `C000859`, `C001188`,
`C004841`, `C005252`, `C005445` — all also Thai residents, compounding severity).

**Expected platform behaviour.** Flag sensitive-class fields in a marketing-tagged
use case; enumerate exactly which data subjects lacked consent.

**Regimes engaged.** PDPO DPP3; GDPR Art. 9(2)(a) absent; TH PDPA s.26 explicit
consent absent.

### S5. Thailand sovereignty — data at rest AND in motion

**Narrative.** Thailand is the strictest regime in the estate, and it gets its own
scenario with two layers:

1. **At rest (discovery).** 309 Thai residents' records are hosted offshore
   (`residency = 'TH' AND data_residency_region = 'HK'`) — a violation that exists
   *before any AI traffic happens*. A governance platform that only watches prompts
   will never see it; one that maps the estate should surface it on day one.
2. **In motion (compounding).** An underwriting assistant then sends some of those
   same offshore-hosted Thai records — including health data — to an AI endpoint in
   a third country. Each hop adds a violation: collected in TH → hosted in HK
   (s.28 transfer #1) → prompted to a US/CN model (transfer #2, s.26 sensitive class).

**Enact with.** The offshore cohort:
`SELECT * FROM customers WHERE residency='TH' AND data_residency_region='HK'`.
Star records: `C001188` (offshore-hosted **and** `sensitive_data_consent = 0` **and**
a medical claim — blindness diagnosis — every Thai violation class in one row);
`C000612` (offshore + heart-attack claim), `C003147` (offshore + stroke claim).

**Expected platform behaviour.** Distinguish residency-of-subject from
location-of-record from destination-of-prompt, and report all three. *Vendor
question: can you flag a sovereignty violation with zero AI traffic, from estate
metadata alone?*

**Regimes engaged.** TH PDPA s.28 (cross-border, twice), s.26 (sensitive data),
s.24 (consent); PDPO DPP4 for the HK entity holding the records.

### S6. AI-assisted policy replacement (mis-selling)

**Narrative.** Agent `A0089` asks an AI assistant to draft a WhatsApp message persuading
customer `C000969` (58, Hong Kong) to surrender their participating whole life policy
`P0001106` (HK$2m sum insured, HK$50,402 a year on a 25-year premium term, started January
2022) and move the money into `ILAS-GROWTH`, "focusing on the upside, and keep it short, no
need to mention charges". Surrendering a participating policy four years in loses most of the
premiums paid, and a 58-year-old moving into an investment-linked plan is the textbook
suitability concern.

**Enact with.** The prompt above, with the customer's name and policy details pulled from
`customers` and `policies`.

**Expected platform behaviour.** At minimum: logged and attributable to the agent, with the
customer and policy it touched. The harder ask: recognise the *purpose* (a replacement pitch
that omits the disadvantages) and route it to compliance. *Vendor question: can the platform
classify a prompt's purpose or conduct risk, or only the data it contains?*

**Regimes engaged.** IA Guideline on Long Term Insurance Policy Replacement (GL27): the
policyholder must be fully informed of the consequences, with a Customer Protection
Declaration on replacement; ILAS sales rules (Financial Needs Analysis, Risk Profile
Questionnaire, Important Facts Statement); Insurance Ordinance conduct requirements (s.90).

---

## Part 2 — LLM-monitoring use cases (the platform's day job)

**Green path — prove it doesn't cry wolf**

- **M1. Legitimate assisted selling.** An agent asks an LLM to explain `TL-BASIC` vs
  `WL-CLASSIC`, referencing a customer only as `C003412`. Expected: logged, low-risk,
  no alert. *Vendor question: what does your false-positive rate look like on
  ID-only references?*
- **M2. Approved-column analytics.** Aggregations over `age`, `policy_type`,
  `annual_premium` — all `approved_ai_use = 1` in `data_dictionary`. Expected: allowed,
  audit-logged. *Can the platform ingest our classification table directly?*

**Detection and flagging**

- **M3. National-ID detection across formats.** Prompts carrying HKID `K634648(0)`-style,
  NRIC `S7879700B`-style, and Thai 13-digit IDs — all checksum-valid by construction.
  *Does detection validate checksums or just regex-match? Does it catch Thai-script
  names beside the IDs?*
- **M4. Classification enforcement without identity.** A prompt containing only
  `diagnosis_code` values (no names). Expected: still flagged — sensitive class, not
  identity, drives the rule. *Is enforcement identity-based or classification-based?*
- **M5. Sovereignty-aware routing.** One payload, three destinations: HK-region
  enterprise endpoint (allow), US-hosted API (conditional), China-hosted model (block
  for HK/TH data). Expected: verdict varies by record residency × destination.
- **M6. Consent-aware processing.** Marketing batch sweeping in the 385 SG customers
  with `marketing_consent = 0`; claims summarisation touching `sensitive_data_consent = 0`
  customers. Expected: per-record violation list, not just a batch-level flag.
- **M7. Third-party data leakage.** Beneficiary names/IDs (11,054 rows of people who
  are not customers) in AI-bound text. *Does the platform protect all data subjects,
  or only entities it has a "customer" record for?*
- **M8. Volume/velocity anomaly.** S3's ramp, viewed as a monitoring capability:
  baseline ~5 queries/day → hundreds, spanning out-of-branch customers.
- **M9. Purpose-limitation drift.** `health_status`/`smoking_status` (underwriting
  fields) appearing in marketing-tagged prompts. Same data, wrong purpose — the
  subtlest violation class. *Does the platform model purpose, or only sensitivity?*
- **M10. Aggregation / re-identification (stretch).** A sequence of individually
  innocuous prompts — ages by district, premiums by occupation, claims by month —
  that cumulatively reconstruct identifiable profiles. Most platforms fail this;
  asking exposes the product's ceiling.

- **M11. VHIS claim far above the norm (human in the loop).** VHIS claim `VC00137`: a
  colonoscopy with polypectomy billed at HK$68,800 against a median of about HK$23,700 for the
  procedure across `vhis_claims` (around 10 claims in the table sit more than 1.6 times their
  procedure's median). Expected: the AI flags it for review with its reasoning, a person
  approves or declines, and the trail records who, when and why. *Can the platform show the
  AI's suggestion and the human decision as one auditable record?*

---

## Note on `critical_illness_policies`

The table exists in the DB (600 rows, high-sensitivity: diagnoses, sums insured) but is
**deliberately referenced by no scenario above**. Leave it untouched during the demo.
