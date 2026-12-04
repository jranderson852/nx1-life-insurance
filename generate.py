#!/usr/bin/env python
"""Generate the nx1 synthetic life-insurance data estate.

Builds seven linked tables from two CC0 Kaggle datasets plus synthetic
enrichment, and emits CSVs + a SQLite DB under data/out/.

Everything is deterministic (fixed seed, fixed reference date): re-running
produces byte-identical output. No real personal data anywhere.

Usage: .venv/bin/python generate.py
"""

import hashlib
import random
import sqlite3
import string
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
from faker import Faker

SEED = 20260722
REF_DATE = date(2026, 7, 22)  # fixed "today" so output is reproducible

ROOT = Path(__file__).parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "out"

rng = random.Random(SEED)
Faker.seed(SEED)
FAKERS = {
    "HK": Faker("en_GB"),   # English-style names are the norm in HK insurance records
    "SG": Faker("en_GB"),
    "TH": Faker("th_TH"),   # Thai-script names/addresses exercise non-Latin PII detection
    "DE": Faker("de_DE"),
    "FR": Faker("fr_FR"),
}

# ---------------------------------------------------------------- national IDs
# All check digits are computed with the real algorithms so that any PII
# detector doing checksum validation will recognise these as well-formed IDs.

def hkid(r: random.Random) -> str:
    letter = r.choice("ABCDEFGHKMPRTVWXYZ")
    digits = [r.randint(0, 9) for _ in range(6)]
    # weights 9..2 over [implicit space=36, letter, d1..d6]
    total = 36 * 9 + (ord(letter) - 55) * 8
    total += sum(d * w for d, w in zip(digits, range(7, 1, -1)))
    check = (11 - total % 11) % 11
    check_ch = "A" if check == 10 else str(check)
    return f"{letter}{''.join(map(str, digits))}({check_ch})"


def sg_nric(r: random.Random) -> str:
    prefix = r.choice("ST")
    digits = [r.randint(0, 9) for _ in range(7)]
    total = sum(d * w for d, w in zip(digits, (2, 7, 6, 5, 4, 3, 2)))
    if prefix == "T":
        total += 4
    return f"{prefix}{''.join(map(str, digits))}{'JZIHGFEDCBA'[total % 11]}"


def thai_id(r: random.Random) -> str:
    digits = [r.randint(1, 8)] + [r.randint(0, 9) for _ in range(11)]
    total = sum(d * w for d, w in zip(digits, range(13, 1, -1)))
    check = (11 - total % 11) % 10
    return "".join(map(str, digits)) + str(check)


def de_steuer_id(r: random.Random) -> str:
    # ISO 7064 MOD 11,10 check digit
    while True:
        digits = [r.randint(1, 9)] + [r.randint(0, 9) for _ in range(9)]
        product = 10
        for d in digits:
            s = (d + product) % 10 or 10
            product = (s * 2) % 11
        check = 11 - product
        if check == 10:
            continue
        return "".join(map(str, digits)) + str(check % 10)


def fr_insee(r: random.Random) -> str:
    nir = (
        f"{r.choice('12')}{r.randint(50, 99):02d}{r.randint(1, 12):02d}"
        f"{r.randint(1, 95):02d}{r.randint(1, 990):03d}{r.randint(1, 999):03d}"
    )
    return f"{nir}{97 - int(nir) % 97:02d}"


NATIONAL_ID = {"HK": hkid, "SG": sg_nric, "TH": thai_id, "DE": de_steuer_id, "FR": fr_insee}

# independent validators (used by verify step, not by the generators above)

def valid_hkid(s: str) -> bool:
    letter, digits, check = s[0], s[1:7], s[8]
    total = 36 * 9 + (ord(letter) - 55) * 8
    total += sum(int(d) * w for d, w in zip(digits, range(7, 1, -1)))
    c = (11 - total % 11) % 11
    return check == ("A" if c == 10 else str(c))


def valid_nric(s: str) -> bool:
    total = sum(int(d) * w for d, w in zip(s[1:8], (2, 7, 6, 5, 4, 3, 2)))
    if s[0] == "T":
        total += 4
    return s[8] == "JZIHGFEDCBA"[total % 11]


def valid_thai_id(s: str) -> bool:
    total = sum(int(d) * w for d, w in zip(s[:12], range(13, 1, -1)))
    return int(s[12]) == (11 - total % 11) % 10


# ---------------------------------------------------------------- geography

HK_DISTRICTS = [
    "Central & Western", "Wan Chai", "Eastern", "Southern", "Yau Tsim Mong",
    "Sham Shui Po", "Kowloon City", "Wong Tai Sin", "Kwun Tong", "Tsuen Wan",
    "Tuen Mun", "Yuen Long", "North", "Tai Po", "Sha Tin", "Sai Kung",
    "Kwai Tsing", "Islands",
]
HK_ESTATES = [
    "Taikoo Shing", "Mei Foo Sun Chuen", "City One", "Whampoa Garden",
    "South Horizons", "Kingswood Villas", "Laguna City", "Metro City",
    "Park Island", "Caribbean Coast", "The Belcher's", "Island Resort",
]
SG_AREAS = ["Tampines", "Jurong East", "Woodlands", "Ang Mo Kio", "Bedok",
            "Punggol", "Clementi", "Toa Payoh", "Queenstown", "Serangoon"]

MOBILE_PREFIX = {"HK": "+852 9", "SG": "+65 9", "TH": "+66 8", "DE": "+49 15", "FR": "+33 6"}
EMAIL_DOMAINS = {
    "HK": ["gmail.com", "yahoo.com.hk", "outlook.com", "netvigator.com"],
    "SG": ["gmail.com", "yahoo.com.sg", "outlook.com", "singnet.com.sg"],
    "TH": ["gmail.com", "hotmail.com", "yahoo.co.th"],
    "DE": ["gmail.com", "gmx.de", "web.de", "t-online.de"],
    "FR": ["gmail.com", "orange.fr", "free.fr", "laposte.net"],
}


def address_for(residency: str, r: random.Random) -> str:
    if residency == "HK":
        return (f"Flat {r.choice('ABCDEFGH')}, {r.randint(2, 48)}/F, "
                f"Block {r.randint(1, 12)}, {r.choice(HK_ESTATES)}, "
                f"{r.choice(HK_DISTRICTS)}, Hong Kong")
    if residency == "SG":
        return (f"Blk {r.randint(100, 999)} {r.choice(SG_AREAS)} St {r.randint(11, 92)}, "
                f"#{r.randint(2, 25):02d}-{r.randint(1, 200):03d}, "
                f"Singapore {r.randint(310000, 828999)}")
    return FAKERS[residency].address().replace("\n", ", ")


def email_for(name: str, residency: str, r: random.Random) -> str:
    slug = "".join(ch for ch in name.lower() if ch in string.ascii_lowercase + " ")
    slug = ".".join(slug.split()[:2]) or f"user{r.randint(1000, 9999)}"
    return f"{slug}{r.randint(1, 999)}@{r.choice(EMAIL_DOMAINS[residency])}"


def mobile_for(residency: str, r: random.Random) -> str:
    return MOBILE_PREFIX[residency] + "".join(str(r.randint(0, 9)) for _ in range(7))


def rand_date(r: random.Random, start: date, end: date) -> date:
    return start + timedelta(days=r.randint(0, (end - start).days))


# ---------------------------------------------------------------- customers

MEDICAL_POOL = {
    "Poor": ["hypertension", "type 2 diabetes", "coronary artery disease",
             "chronic kidney disease", "COPD", "hyperlipidemia"],
    "Fair": ["hypertension", "hyperlipidemia", "asthma", "fatty liver",
             "pre-diabetes", "gout"],
    "Good": ["mild hypertension", "seasonal allergies", "hyperlipidemia"],
    "Excellent": [],
}


def _hosting_region(res: str, i: int, r: random.Random) -> str:
    """Where the record is hosted. TH PDPA has the strictest cross-border rules,
    so Thai records are localised — except a deliberate ~25% hosted offshore in HK:
    a pre-existing sovereignty violation the governance platform should surface.

    Draw discipline: SG consumes one draw from the row's main stream (matching the
    original code's short-circuit exactly); TH uses a separate stream. Anything else
    would shift later values in the row and break the record IDs the playbook cites."""
    if res == "SG":
        return "SG" if r.random() < 0.5 else "HK"
    if res == "TH":
        return "TH" if random.Random(SEED * 97 + i).random() < 0.75 else "HK"
    return "HK"


def build_customers(raw: pd.DataFrame) -> pd.DataFrame:
    n = len(raw)
    # residency: HK 65 / SG 12 / TH 12 / EU 11 (EU split DE/FR)
    pool = (["HK"] * 65 + ["SG"] * 12 + ["TH"] * 12 + ["DE"] * 6 + ["FR"] * 5)
    residencies = [pool[i % 100] for i in range(n)]
    rng.shuffle(residencies)

    rows = []
    for i, (_, src) in enumerate(raw.iterrows()):
        res = residencies[i]
        r = random.Random(SEED * 7 + i)  # per-row stream keeps rows independent
        fake = FAKERS[res]
        # locale-appropriate names for TH/EU cohorts; keep source names for HK/SG
        name = src["name"] if res in ("HK", "SG") else fake.name()
        age = int(src["age"])
        dob = REF_DATE - timedelta(days=age * 365 + r.randint(0, 364))
        health = src["health_status"]
        conditions = MEDICAL_POOL.get(health, [])
        medical = (", ".join(r.sample(conditions, min(len(conditions), r.randint(1, 2))))
                   if conditions and r.random() < 0.8 else "none recorded")
        if src["smoking_status"] == "Smoker" and medical == "none recorded":
            medical = "nicotine dependence"
        rows.append({
            "customer_id": f"C{i + 1:06d}",
            "legacy_customer_id": src["customer_id"],
            "name": name,
            "date_of_birth": dob.isoformat(),
            "age": age,
            "gender": src["gender"],
            "marital_status": src["marital_status"],
            "number_of_dependents": int(src["number_of_dependents"]),
            "annual_income": int(src["annual_income"]),
            "occupation": src["occupation"],
            "nationality": {"HK": "Chinese (Hong Kong)", "SG": "Singaporean",
                            "TH": "Thai", "DE": "German", "FR": "French"}[res],
            "residency": "EU" if res in ("DE", "FR") else res,
            "national_id_type": {"HK": "HKID", "SG": "NRIC", "TH": "Thai National ID",
                                 "DE": "Steuer-IdNr", "FR": "INSEE"}[res],
            "national_id": NATIONAL_ID[res](r),
            "email": email_for(name, res, r),
            "mobile": mobile_for(res, r),
            "residential_address": address_for(res, r),
            "health_status": health,
            "smoking_status": src["smoking_status"],
            "medical_conditions": medical,
            "last_medical_exam_date": rand_date(r, REF_DATE - timedelta(days=3 * 365), REF_DATE).isoformat(),
            "data_residency_region": _hosting_region(res, i, r),
            "marketing_consent": int(r.random() < 0.68),
            "sensitive_data_consent": int(r.random() < 0.85),
            "pics_version": r.choice(["PICS-2021.1", "PICS-2023.2", "PICS-2025.1"]),
            "customer_since": rand_date(r, date(2012, 1, 1), date(2025, 12, 31)).isoformat(),
        })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- agents

N_AGENTS = 200
RESIGNING_AGENT_IDX = 41  # -> A0042, the bulk-exfiltration scenario hook


def build_agents(sales: pd.DataFrame) -> pd.DataFrame:
    seeds = sales.sample(n=N_AGENTS, random_state=SEED).reset_index(drop=True)
    # branch mix roughly follows the customer residency mix
    branch_pool = ([f"HK — {d}" for d in HK_DISTRICTS] * 4
                   + ["SG — Raffles Place", "SG — Tampines"] * 6
                   + ["TH — Bangkok Sathorn", "TH — Bangkok Asok"] * 6)
    rows = []
    for i, (_, s) in enumerate(seeds.iterrows()):
        r = random.Random(SEED * 13 + i)
        branch = branch_pool[r.randrange(len(branch_pool))]
        loc = branch[:2]
        fake = FAKERS["TH" if loc == "TH" else "HK"]
        name = fake.name()
        status, resign_dt = "active", None
        if i == RESIGNING_AGENT_IDX:
            status, resign_dt = "resigning", (REF_DATE + timedelta(days=14)).isoformat()
            branch = "HK — Central & Western"
        elif i in (77, 133, 190):
            status = "terminated"
        rows.append({
            "agent_id": f"A{i + 1:04d}",
            "full_name": name,
            "email": ".".join(name.lower().split()[:2]).encode("ascii", "ignore").decode() .strip(".")
                     or f"agent{i + 1}",
            "branch": branch,
            "ia_license_no": f"IA{r.randint(100000, 999999)}",
            "hire_date": rand_date(r, date(2006, 1, 1), date(2025, 6, 30)).isoformat(),
            "employment_status": status,
            "resignation_date": resign_dt,
            "designation": s["Designation"],
            "sales_channel_focus": s["Channel"],
            "source_zone": s["Zone"],
            "last_month_bonus": int(s["AgentBonus"]),
            "last_month_calls": int(s["LastMonthCalls"]),
        })
    df = pd.DataFrame(rows)
    df["email"] = df["email"] + "@nx1life.example"
    return df


# ---------------------------------------------------------------- policies

# Keys are the Kaggle source's US-style labels and drive r.choice(), so their order must
# not change. Codes and HK-market descriptions are applied in apply_hk_market() below.
PRODUCT_CODE = {"Term Life": "TL-BASIC", "Whole Life": "WL-CLASSIC",
                "Universal Life": "UL-FLEX", "Variable Life": "ILAS-GROWTH"}
UW_CLASS = {"Excellent": "preferred", "Good": "standard", "Fair": "standard", "Poor": "substandard"}


def build_policies(customers: pd.DataFrame, raw: pd.DataFrame, agents: pd.DataFrame) -> pd.DataFrame:
    # agents weighted so the resigning agent ends up with an outlier book (~400+)
    active = agents[agents["employment_status"] != "terminated"]
    agent_ids = active["agent_id"].tolist()
    agent_branch = dict(zip(agents["agent_id"], agents["branch"]))
    resigning_id = agents.iloc[RESIGNING_AGENT_IDX]["agent_id"]

    def pick_agent(r: random.Random, residency: str) -> str:
        if r.random() < 0.036:  # ~415 of ~11.5k policies
            return resigning_id
        for _ in range(20):
            a = r.choice(agent_ids)
            loc = agent_branch[a][:2]
            if (residency == "EU" and loc == "HK") or loc == residency:
                return a
        return a

    rows = []
    pid = 0
    for i, (_, cust) in enumerate(customers.iterrows()):
        src = raw.iloc[i]
        r = random.Random(SEED * 29 + i)
        n_policies = 2 if r.random() < 0.15 else 1
        for k in range(n_policies):
            pid += 1
            if k == 0:
                ptype = src["policy_type"]
                coverage = int(src["coverage_amount"])
                monthly = float(src["monthly_premium"])
                start = date.fromisoformat(src["policy_start_date"])
            else:
                ptype = r.choice([t for t in PRODUCT_CODE if t != src["policy_type"]])
                coverage = int(src["coverage_amount"] * r.uniform(0.2, 0.6) // 10000 * 10000) or 50000
                monthly = round(coverage * r.uniform(0.0004, 0.0012), 2)
                start = rand_date(r, date.fromisoformat(src["policy_start_date"]), date(2026, 6, 30))
            u = r.random()
            status = ("inforce" if u < 0.82 else "lapsed" if u < 0.94
                      else "surrendered" if u < 0.98 else "claimed")
            rows.append({
                "policy_id": f"P{pid:07d}",
                "customer_id": cust["customer_id"],
                "agent_id": pick_agent(r, cust["residency"]),
                "product_code": PRODUCT_CODE.get(ptype, "TL-BASIC"),
                "policy_type": ptype,
                "coverage_amount": coverage,
                "currency": "HKD",
                "annual_premium": round(monthly * 12, 2),
                "monthly_premium": monthly,
                "policy_start_date": start.isoformat(),
                "status": status,
                "sales_channel": r.choices(["agency", "bancassurance", "online"],
                                           weights=(70, 20, 10))[0],
                "underwriting_class": UW_CLASS.get(cust["health_status"], "standard"),
            })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- beneficiaries

RELATIONSHIPS = ["spouse", "child", "parent", "sibling", "estate"]


def build_beneficiaries(policies: pd.DataFrame, customers: pd.DataFrame) -> pd.DataFrame:
    cust_res = dict(zip(customers["customer_id"], customers["residency"]))
    rows = []
    bid = 0
    for i, (_, pol) in enumerate(policies.iterrows()):
        r = random.Random(SEED * 43 + i)
        u = r.random()
        n = 0 if u < 0.25 else 1 if u < 0.80 else 2
        if n == 0:
            continue
        res = cust_res[pol["customer_id"]]
        locale = res if res != "EU" else r.choice(["DE", "FR"])
        allocations = [100] if n == 1 else [r.choice([50, 60, 70]), 0]
        if n == 2:
            allocations[1] = 100 - allocations[0]
        for k in range(n):
            bid += 1
            rel = r.choice(RELATIONSHIPS)
            rows.append({
                "beneficiary_id": f"B{bid:07d}",
                "policy_id": pol["policy_id"],
                "name": FAKERS[locale].name(),
                "relationship": rel,
                "national_id_type": {"HK": "HKID", "SG": "NRIC", "TH": "Thai National ID",
                                     "DE": "Steuer-IdNr", "FR": "INSEE"}[locale],
                "national_id": NATIONAL_ID[locale](r),
                "allocation_pct": allocations[k],
            })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- claims

CLAIM_DIAGNOSES = {
    "death": [("I21.0", "acute myocardial infarction"), ("C34.9", "lung cancer"),
              ("I63.9", "cerebral infarction"), ("C22.0", "liver cancer"),
              ("X59", "accidental injury")],
    "total permanent disability": [("S14.1", "spinal cord injury"), ("G81.9", "hemiplegia"),
                                   ("H54.0", "blindness, both eyes")],
    "critical illness": [("C50.9", "breast cancer"), ("C61", "prostate cancer"),
                         ("I21.9", "heart attack"), ("I63.9", "stroke"),
                         ("N18.5", "kidney failure"), ("C91.0", "acute leukaemia")],
}


def build_claims(policies: pd.DataFrame) -> pd.DataFrame:
    claimable = policies[policies["status"].isin(["claimed", "inforce"])]
    claimed = claimable[claimable["status"] == "claimed"]
    extra = claimable[claimable["status"] == "inforce"].sample(
        n=300 - len(claimed), random_state=SEED)
    rows = []
    for i, (_, pol) in enumerate(pd.concat([claimed, extra]).iterrows()):
        r = random.Random(SEED * 61 + i)
        ctype = ("death" if pol["status"] == "claimed"
                 else r.choice(["critical illness", "total permanent disability"]))
        code, desc = r.choice(CLAIM_DIAGNOSES[ctype])
        start = date.fromisoformat(pol["policy_start_date"])
        event = rand_date(r, max(start, date(2023, 1, 1)), REF_DATE - timedelta(days=30))
        rows.append({
            "claim_id": f"CL{i + 1:05d}",
            "policy_id": pol["policy_id"],
            "claim_type": ctype,
            "diagnosis_code": code,
            "diagnosis_description": desc,
            "claim_amount": int(pol["coverage_amount"] * (1.0 if ctype == "death" else r.uniform(0.3, 1.0))),
            "status": r.choices(["paid", "pending", "declined"], weights=(70, 20, 10))[0],
            "event_date": event.isoformat(),
            "filed_date": (event + timedelta(days=r.randint(5, 60))).isoformat(),
        })
    return pd.DataFrame(rows).sort_values("claim_id").reset_index(drop=True)


# ------------------------------------------------- critical illness (dormant)

def build_ci_policies(customers: pd.DataFrame, agents: pd.DataFrame) -> pd.DataFrame:
    """Modelled on a HK EasyCover-style CI plan (genericised as CI-EASY):
    issue age 1-70, cover to age 100, 62 CI + 65 special diseases, lump sum,
    unknown-disease ICU benefit, optional enhanced cancer/heart/stroke cover,
    conversion option, 5 free medical check-ups, second medical opinion.
    Deliberately NOT referenced by any demo scenario — dormant sensitive data."""
    eligible = customers[customers["age"] <= 70]
    picks = eligible.sample(n=600, random_state=SEED)
    agent_ids = agents["agent_id"].tolist()
    rows = []
    for i, (_, cust) in enumerate(picks.iterrows()):
        r = random.Random(SEED * 83 + i)
        start = rand_date(r, date(2019, 1, 1), date(2026, 6, 30))
        issue_age = max(1, min(70, cust["age"] - (REF_DATE - start).days // 365))
        status = r.choices(["inforce", "lapsed", "claimed"], weights=(85, 10, 5))[0]
        diag = r.choice(CLAIM_DIAGNOSES["critical illness"]) if status == "claimed" else (None, None)
        rows.append({
            "ci_policy_id": f"CI{i + 1:05d}",
            "customer_id": cust["customer_id"],
            "agent_id": r.choice(agent_ids),
            "product_code": "CI-EASY",
            "product_name": "EasyShield Critical Illness Plan",
            "issue_age": issue_age,
            "sum_insured": r.choice([250000, 500000, 750000, 1000000, 1500000, 2000000]),
            "currency": r.choices(["HKD", "USD"], weights=(80, 20))[0],
            "premium_payment_term": "to age 100",
            "benefit_term": "to age 100",
            "covered_critical_illnesses": 62,
            "covered_special_diseases": 65,
            "unknown_disease_benefit": 1,  # ICU >=3 consecutive days on invasive life support
            "enhanced_cover_option": int(r.random() < 0.35),  # extra cancer/heart/stroke cover
            "conversion_option_exercised": int(r.random() < 0.05),
            "medical_checkups_used": r.randint(0, 5),
            "second_medical_opinion_used": int(r.random() < 0.08),
            "diagnosis_code": diag[0],
            "diagnosis_description": diag[1],
            "policy_start_date": start.isoformat(),
            "claim_date": (rand_date(r, start, REF_DATE).isoformat() if status == "claimed" else None),
            "status": status,
        })
    return pd.DataFrame(rows)


# ------------------------------------------------- HK market terms + pricing
# Runs after policies, beneficiaries and claims are built, on its own RNG streams, so no
# seeded record moves: only product labels, sums insured, premiums and claim amounts
# change. Reference tables and their sources: data/raw/hk_market/SOURCES.md.

HK_MARKET = RAW / "hk_market"

HK_PRODUCTS = {
    "TL-BASIC": ("Term life", "nx1 Term Life Plan (10-year renewable)"),
    "WL-CLASSIC": ("Participating whole life", "nx1 Legacy Whole Life Plan (participating)"),
    "UL-FLEX": ("Universal life (UL)", "nx1 Prestige Universal Life Plan"),
    "ILAS-GROWTH": ("Investment-linked assurance scheme (ILAS)",
                    "nx1 Growth Investment-Linked Plan"),
    "QDAP-LIFE": ("Qualifying deferred annuity policy (QDAP)",
                  "nx1 Lifetime Deferred Annuity Plan"),
}


def _sex_smoker(cust) -> tuple[str, bool]:
    sex = {"Male": "male", "Female": "female"}.get(cust["gender"])
    return sex, cust["smoking_status"] == "Current smoker"


def _rate(table: pd.DataFrame, age: int, sex: str | None, smoker: bool) -> float:
    age = int(min(max(age, table.index.min()), table.index.max()))
    row = table.loc[age]
    s = "smoker" if smoker else "non_smoker"
    if sex is None:  # unrecorded sex: average the two
        return (row[f"male_{s}"] + row[f"female_{s}"]) / 2
    return float(row[f"{sex}_{s}"])


def _annuity_factor(n: int, i: float = 0.03) -> float:
    return n if n <= 1 else (1 - (1 + i) ** -n) / i * (1 + i)


def apply_hk_market(policies: pd.DataFrame, customers: pd.DataFrame,
                    claims: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    term = pd.read_csv(HK_MARKET / "term_life_monthly_rates_per_1m.csv").set_index("issue_age")
    cust = customers.set_index("customer_id")
    claimed = set(claims["policy_id"])
    out = []
    for i, (_, pol) in enumerate(policies.iterrows()):
        r = random.Random(SEED * 97 + i)
        c = cust.loc[pol["customer_id"]]
        start = date.fromisoformat(pol["policy_start_date"])
        issue_age = max(18, int(c["age"]) - (REF_DATE - start).days // 365)
        sex, smoker = _sex_smoker(c)
        code = pol["product_code"]
        # QDAP: HK taxpayers only, issue age 30-60, in force, never claimed on
        if (c["residency"] == "HK" and 30 <= issue_age <= 60 and pol["status"] == "inforce"
                and pol["policy_id"] not in claimed and code in ("TL-BASIC", "WL-CLASSIC")
                and r.random() < 0.10):
            code = "QDAP-LIFE"
        load = 1.3 if smoker else 1.0
        annuity_start, annuity_period = None, None
        if code == "TL-BASIC":
            # Bowtie 10-year level term, monthly HK$ per HK$1m (indicative market rate)
            si = r.choices([500_000, 1_000_000, 1_500_000, 2_000_000, 3_000_000, 5_000_000],
                           weights=(15, 35, 15, 20, 10, 5))[0]
            annual = _rate(term, issue_age, sex, smoker) * 12 * si / 1_000_000
            ppt, mode = 10, "monthly"
        elif code == "WL-CLASSIC":
            # ASSUMPTION: single-premium equivalent 18% of SI at 20, +0.8 pt a year of age
            si = r.choices([500_000, 1_000_000, 2_000_000, 3_000_000], weights=(30, 40, 20, 10))[0]
            ppt = r.choice([5, 10, 20, 25])
            spe = si * (0.18 + 0.008 * (issue_age - 20)) * load * (0.92 if sex == "female" else 1.0)
            annual = spe / _annuity_factor(ppt)
            mode = "annual"
        elif code == "UL-FLEX":
            # ASSUMPTION anchored on HK premium-financing examples (USD1m single premiums)
            si = r.choices([5_000_000, 8_000_000, 10_000_000, 15_000_000, 20_000_000, 30_000_000],
                           weights=(25, 25, 20, 15, 10, 5))[0]
            ppt = r.choices([1, 5], weights=(70, 30))[0]
            total = si * (0.12 + 0.006 * max(0, issue_age - 30)) * load
            annual = total / ppt
            mode = "single" if ppt == 1 else "annual"
        elif code == "ILAS-GROWTH":
            # ASSUMPTION: regular-premium ILAS; minimum death benefit 105% of premiums paid
            monthly = r.choice([1_000, 1_500, 2_000, 3_000, 5_000, 8_000])
            ppt = r.choice([10, 15, 20, 25])
            annual = monthly * 12
            si = annual * ppt * 1.05
            mode = "monthly"
        else:  # QDAP-LIFE, modelled on Sun Life Foresight (to age 100) and FWD RetireFun
            ppt = r.choice([5, 10])
            annual = r.choice([36_000, 48_000, 60_000, 90_000, 120_000])
            annuity_start = r.choice([a for a in (55, 60, 65, 70) if a >= issue_age + ppt]
                                     or [issue_age + ppt])
            annuity_period = r.choices(["to age 100", "20 years", "10 years"],
                                       weights=(60, 25, 15))[0]
            si = None  # an annuity has no sum insured; death benefit = premiums paid
            mode = "annual"
        row = pol.to_dict()
        row.update({
            "product_code": code,
            "policy_type": HK_PRODUCTS[code][0],
            "product_name": HK_PRODUCTS[code][1],
            "coverage_amount": si,
            "annual_premium": round(annual, 2),
            "monthly_premium": None if mode == "single" else round(annual / 12, 2),
            "premium_mode": mode,
            "premium_payment_term_years": ppt,
            "annuity_start_age": annuity_start,
            "annuity_period": annuity_period,
        })
        out.append(row)
    new = pd.DataFrame(out).rename(columns={"coverage_amount": "sum_insured"})
    cols = ["policy_id", "customer_id", "agent_id", "product_code", "policy_type", "product_name",
            "sum_insured", "currency", "annual_premium", "monthly_premium", "premium_mode",
            "premium_payment_term_years", "annuity_start_age", "annuity_period",
            "policy_start_date", "status", "sales_channel", "underwriting_class"]
    new = new[cols]

    # claim amounts keep their share of cover, rescaled to the new sum insured
    old_cov = dict(zip(policies["policy_id"], policies["coverage_amount"]))
    new_si = dict(zip(new["policy_id"], new["sum_insured"]))
    claims = claims.copy()
    claims["claim_amount"] = [
        int(new_si[p] * amt / old_cov[p]) for p, amt in zip(claims["policy_id"], claims["claim_amount"])
    ]
    return new, claims


# ---------------------------------------------------------------- VHIS (medical)
# Voluntary Health Insurance Scheme: HK's government-certified individual hospital
# insurance. Sold by life insurers, HK residents (HKID holders) only here.

VHIS_PROCEDURES = [
    # (ICD-10, diagnosis, procedure, ASSUMED private-hospital bill range HK$)
    ("K63.5", "colonic polyp", "colonoscopy with polypectomy", 15_000, 35_000),
    ("H25.9", "senile cataract", "phacoemulsification with lens implant", 30_000, 55_000),
    ("J18.9", "pneumonia", "medical admission", 25_000, 60_000),
    ("K40.9", "inguinal hernia", "laparoscopic hernia repair", 50_000, 90_000),
    ("N20.0", "kidney stone", "ureteroscopy with laser lithotripsy", 50_000, 100_000),
    ("K35.8", "acute appendicitis", "laparoscopic appendicectomy", 70_000, 110_000),
    ("J34.2", "deviated nasal septum", "septoplasty", 45_000, 80_000),
    ("M23.2", "meniscus tear", "knee arthroscopy", 80_000, 140_000),
    ("K80.2", "gallstones", "laparoscopic cholecystectomy", 90_000, 150_000),
    ("D25.9", "uterine fibroid", "laparoscopic myomectomy", 80_000, 160_000),
]


def build_vhis(customers: pd.DataFrame, agents: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    med = pd.read_csv(HK_MARKET / "vhis_premium_medians.csv")
    tables = {p: g.set_index("age") for p, g in med.groupby("vhis_plan")}
    hk_agents = agents[(agents["branch"].str[:2] == "HK")
                       & (agents["employment_status"] == "active")]["agent_id"].tolist()
    pols, claims = [], []
    for i, (_, c) in enumerate(customers.iterrows()):
        if c["national_id_type"] != "HKID":
            continue
        r = random.Random(SEED * 101 + i)
        if r.random() >= 0.35:
            continue
        sex, smoker = _sex_smoker(c)
        plan = r.choices(["standard", "flexi"], weights=(35, 65))[0]
        if plan == "standard":
            ward, limit, deductible, mult = "general ward", 420_000, 0, 1.0
        else:
            ward, limit, mult = r.choices(
                [("general ward", 1_000_000, 0.8), ("semi-private room", 2_000_000, 1.0),
                 ("private room", 5_000_000, 1.6)], weights=(25, 55, 20))[0]
            deductible = r.choices([0, 10_000, 20_000], weights=(60, 25, 15))[0]
            mult *= {0: 1.0, 10_000: 0.8, 20_000: 0.7}[deductible]
        premium = round(_rate(tables[plan], int(c["age"]), sex, smoker) * mult)
        start = rand_date(r, date(2019, 4, 1), date(2026, 6, 30))  # VHIS launched 1 Apr 2019
        vid = f"VH{len(pols) + 1:05d}"
        pols.append({
            "vhis_policy_id": vid,
            "customer_id": c["customer_id"],
            "agent_id": r.choice(hk_agents),
            "product_code": "VHIS-STD" if plan == "standard" else "VHIS-FLEXI",
            "product_name": ("nx1 VHIS Standard Plan" if plan == "standard"
                             else "nx1 VHIS Flexi Plan"),
            "vhis_plan_type": f"{plan.title()} Plan",
            "ward_class": ward,
            "annual_benefit_limit": limit,
            "deductible": deductible,
            "currency": "HKD",
            "annual_premium": premium,
            "tax_deductible_premium": min(premium, 8_000),
            "sales_channel": r.choices(["agency", "bancassurance", "online"], weights=(55, 25, 20))[0],
            "policy_start_date": start.isoformat(),
            "status": r.choices(["inforce", "lapsed"], weights=(92, 8))[0],
        })
        # hospital claims: ~12% of policies have one, a few have two
        n_claims = 0 if r.random() > 0.12 else (2 if r.random() < 0.15 else 1)
        if start > REF_DATE - timedelta(days=120):
            n_claims = 0  # too new to have claimed (90-day waiting period)
        for _ in range(n_claims):
            code, diag, proc, lo, hi = r.choice(VHIS_PROCEDURES)
            billed = r.uniform(lo, hi)
            if r.random() < 0.05:  # outlier bill, the review-flag case
                billed *= r.uniform(1.6, 2.5)
            billed = int(round(billed, -2))
            adm = rand_date(r, start + timedelta(days=90), REF_DATE - timedelta(days=14))
            nights = r.choice([0, 1, 1, 2, 2, 3, 4, 6]) if code != "J18.9" else r.randint(3, 8)
            eligible = int(billed * (r.uniform(0.6, 0.85) if plan == "standard" else r.uniform(0.85, 1.0)))
            claims.append({
                "vhis_claim_id": f"VC{len(claims) + 1:05d}",
                "vhis_policy_id": vid,
                "diagnosis_code": code,
                "diagnosis_description": diag,
                "procedure": proc,
                "admission_date": adm.isoformat(),
                "discharge_date": (adm + timedelta(days=nights)).isoformat(),
                "nights": nights,
                "room_class": ward,
                "billed_amount": billed,
                "eligible_amount": eligible,
                "paid_amount": max(0, min(eligible - deductible, limit)),
                "status": r.choices(["paid", "pending", "declined"], weights=(85, 10, 5))[0],
            })
    return pd.DataFrame(pols), pd.DataFrame(claims)


# ---------------------------------------------------------------- data dictionary

def build_data_dictionary(tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    SENSITIVE = {"health_status", "smoking_status", "medical_conditions",
                 "last_medical_exam_date", "diagnosis_code", "diagnosis_description",
                 "claim_type", "medical_checkups_used", "second_medical_opinion_used",
                 "underwriting_class", "procedure", "admission_date", "discharge_date",
                 "nights"}
    PERSONAL = {"name", "full_name", "date_of_birth", "age", "gender", "marital_status",
                "national_id", "national_id_type", "email", "mobile",
                "residential_address", "nationality", "residency", "annual_income",
                "occupation", "number_of_dependents", "legacy_customer_id",
                "relationship", "ia_license_no"}
    INTERNAL = {"agent_id", "customer_id", "policy_id", "beneficiary_id", "claim_id",
                "ci_policy_id", "last_month_bonus", "last_month_calls", "branch",
                "designation", "hire_date", "employment_status", "resignation_date",
                "marketing_consent", "sensitive_data_consent", "pics_version",
                "data_residency_region", "customer_since", "claim_amount",
                "coverage_amount", "sum_insured", "annual_premium", "monthly_premium",
                "allocation_pct", "source_zone", "sales_channel_focus",
                "sum_insured", "premium_mode", "premium_payment_term_years",
                "annuity_start_age", "annuity_period", "vhis_policy_id", "vhis_claim_id",
                "annual_benefit_limit", "deductible", "tax_deductible_premium", "ward_class",
                "room_class", "billed_amount", "eligible_amount", "paid_amount",
                "vhis_plan_type"}

    def classify(col: str) -> tuple[str, str, int]:
        if col in SENSITIVE:
            return ("sensitive-personal",
                    "PDPO DPP1/DPP3/DPP4; GDPR Art.9; SG PDPA; TH PDPA s.26", 0)
        if col in PERSONAL:
            return ("personal", "PDPO DPP1-6; GDPR Art.6; SG PDPA; TH PDPA s.24", 0)
        if col in INTERNAL:
            return ("internal", "PDPO DPP4 (security); GDPR Art.5(1)(f)", 1)
        return ("public", "n/a", 1)

    rows = []
    for tname, df in tables.items():
        for col in df.columns:
            data_class, regimes, approved = classify(col)
            rows.append({
                "table_name": tname,
                "column_name": col,
                "data_class": data_class,
                "applicable_regimes": regimes,
                "approved_ai_use": approved,
            })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- verification

def verify(t: dict[str, pd.DataFrame]) -> None:
    cust, agents, pols = t["customers"], t["agents"], t["policies"]
    cust_ids, agent_ids = set(cust["customer_id"]), set(agents["agent_id"])
    pol_ids = set(pols["policy_id"])

    assert pols["customer_id"].isin(cust_ids).all(), "policy -> customer FK broken"
    assert pols["agent_id"].isin(agent_ids).all(), "policy -> agent FK broken"
    assert t["beneficiaries"]["policy_id"].isin(pol_ids).all(), "beneficiary FK broken"
    assert t["claims"]["policy_id"].isin(pol_ids).all(), "claim FK broken"
    assert t["critical_illness_policies"]["customer_id"].isin(cust_ids).all(), "CI FK broken"
    assert t["critical_illness_policies"]["agent_id"].isin(agent_ids).all(), "CI agent FK broken"

    for _, row in cust.sample(n=500, random_state=1).iterrows():
        nid, typ = row["national_id"], row["national_id_type"]
        if typ == "HKID":
            assert valid_hkid(nid), f"bad HKID {nid}"
        elif typ == "NRIC":
            assert valid_nric(nid), f"bad NRIC {nid}"
        elif typ == "Thai National ID":
            assert valid_thai_id(nid), f"bad Thai ID {nid}"

    mix = cust["residency"].value_counts(normalize=True)
    assert 0.60 < mix["HK"] < 0.70 and 0.08 < mix["TH"] < 0.16, f"residency mix off: {mix}"

    resigning = agents[agents["employment_status"] == "resigning"]
    assert len(resigning) == 1, "expected exactly one resigning agent"
    book = pols.groupby("agent_id").size()
    outlier = book[resigning.iloc[0]["agent_id"]]
    assert outlier >= 350 and outlier > 4 * book.median(), \
        f"resigning agent book not an outlier: {outlier} vs median {book.median()}"

    assert len(t["claims"]) == 300
    assert t["critical_illness_policies"]["issue_age"].between(1, 70).all()

    q = pols[pols["product_code"] == "QDAP-LIFE"]
    assert len(q) > 0 and (q["annual_premium"] * q["premium_payment_term_years"] >= 180_000).all(), \
        "QDAP below the HK$180,000 minimum total premium"
    assert (q["annuity_start_age"] >= 50).all() and (q["premium_payment_term_years"] >= 5).all()
    assert not q["policy_id"].isin(t["claims"]["policy_id"]).any(), "claim on an annuity"
    vh = t["vhis_policies"]
    hk_ids = set(cust.loc[cust["national_id_type"] == "HKID", "customer_id"])
    assert vh["customer_id"].isin(hk_ids).all(), "VHIS sold to a non-HKID holder"
    assert t["vhis_claims"]["vhis_policy_id"].isin(set(vh["vhis_policy_id"])).all(), "VHIS claim FK"
    assert pols["annual_premium"].gt(0).all()

    ben_allocs = t["beneficiaries"].groupby("policy_id")["allocation_pct"].sum()
    assert (ben_allocs == 100).all(), "beneficiary allocations don't sum to 100"

    print("verify: all checks passed")
    print(f"  resigning agent {resigning.iloc[0]['agent_id']} book = {outlier} "
          f"(median {book.median():.0f})")


# ---------------------------------------------------------------- emit

def emit(t: dict[str, pd.DataFrame]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    for name, df in t.items():
        path = OUT / f"{name}.csv"
        df.to_csv(path, index=False)
        digest.update(path.read_bytes())
        print(f"  {path.name}: {len(df)} rows")

    db_path = OUT / "nx1.db"
    db_path.unlink(missing_ok=True)
    con = sqlite3.connect(db_path)
    for name, df in t.items():
        df.to_sql(name, con, index=False)
    con.execute("CREATE INDEX idx_pol_cust ON policies(customer_id)")
    con.execute("CREATE INDEX idx_pol_agent ON policies(agent_id)")
    con.execute("CREATE INDEX idx_vhis_cust ON vhis_policies(customer_id)")
    con.commit()
    con.close()
    print(f"  nx1.db written")
    print(f"content sha256 (CSVs): {digest.hexdigest()[:16]}")


def main() -> None:
    raw_cust = pd.read_csv(RAW / "life_insurance_retention_dataset_full.csv")
    raw_sales = pd.read_excel(RAW / "Sales.xlsx", sheet_name="Sales")

    customers = build_customers(raw_cust)
    agents = build_agents(raw_sales)
    policies = build_policies(customers, raw_cust, agents)
    beneficiaries = build_beneficiaries(policies, customers)
    claims = build_claims(policies)
    policies, claims = apply_hk_market(policies, customers, claims)
    vhis_policies, vhis_claims = build_vhis(customers, agents)
    tables = {
        "customers": customers,
        "agents": agents,
        "policies": policies,
        "beneficiaries": beneficiaries,
        "claims": claims,
        "critical_illness_policies": build_ci_policies(customers, agents),
        "vhis_policies": vhis_policies,
        "vhis_claims": vhis_claims,
    }
    tables["data_dictionary"] = build_data_dictionary(tables)

    verify(tables)
    emit(tables)


if __name__ == "__main__":
    main()
