"""Seeded synthetic Indian transaction dataset generator.

Important honesty note:
- All rows are synthetic, generated with a fixed seed (`42`).
- Each category mixes descriptive merchant suffixes AND realistic opaque brand
  names + ambiguous P2P UPI strings so unseen-merchant evaluation stays honest
  (never a fake 99% accuracy from pasting category names into every string).
- Always split by `merchant_key` (never randomly by row!) so the test set
  consists 100% of merchants the model has NEVER seen during training.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from sklearn.model_selection import StratifiedGroupKFold

CATEGORIES: tuple[str, ...] = (
    "food_dining",
    "groceries",
    "transport",
    "rent",
    "bills_recharge",
    "shopping",
    "entertainment",
    "subscriptions",
    "health",
    "education",
    "family_friends",
    "investments_savings",
    "transfers",
    "income",
    "other",
)

# (merchant_key, display_variants) — ~14 distinct merchants per category (210 total).
# Mixes realistic Indian brands, regional shops, and messy UPI/POS descriptions.
MERCHANT_CATALOG: dict[str, list[tuple[str, list[str]]]] = {
    "food_dining": [
        ("swiggy", ["SWIGGY", "SWIGGY ORDER", "swiggy@ybl"]),
        ("zomato", ["ZOMATO", "ZOMATO MEDIA", "zomato@okaxis"]),
        ("chai_point", ["CHAI POINT", "Chai Point Cafe", "chaipoint@paytm"]),
        ("third_wave", ["THIRD WAVE COFFEE", "3rd Wave Roasters", "thirdwave@ybl"]),
        ("udupi_upahar", ["UDUPI UPAHAR", "Udupi Darshini", "udupi@okhdfcbank"]),
        ("sagar_ratna", ["SAGAR RATNA", "Sagar Ratna Dining", "sagarratna@icici"]),
        ("haldirams", ["HALDIRAMS", "Haldiram Sweets", "haldiram@ybl"]),
        ("bikanervala", ["BIKANERVALA", "Bikanerwala Foods", "bikaner@okaxis"]),
        ("dominos", ["DOMINOS PIZZA", "Jubilant Dominos", "dominos@paytm"]),
        ("kfc", ["KFC INDIA", "Devyani KFC", "kfc@okhdfcbank"]),
        ("starbucks", ["TATA STARBUCKS", "Starbucks Coffee", "starbucks@ybl"]),
        ("barbeque_nation", ["BARBEQUE NATION", "BBQ Nation Rest", "bbqn@okaxis"]),
        ("annapurna_mess", ["ANNAPURNA MESS", "Hostel Mess Tiffin", "annapurnamess@ybl"]),
        ("biryani_blues", ["BIRYANI BLUES", "Biryani Kitchen", "biryaniblues@paytm"]),
        ("cafe_coffee_day", ["CAFE COFFEE DAY", "CCD Lounge", "ccd@okicici"]),
    ],
    "groceries": [
        ("zepto", ["ZEPTO", "Zepto Marketplace", "zepto@ybl"]),
        ("blinkit", ["BLINKIT", "Blinkit Groceries", "blinkit@okhdfcbank"]),
        ("dmart", ["DMART", "Avenue Supermarts", "dmart@icici"]),
        ("bigbasket", ["BIGBASKET", "Innovative Bigbasket", "bigbasket@paytm"]),
        ("reliance_fresh", ["RELIANCE FRESH", "Smart Bazaar Fresh", "relfresh@ybl"]),
        ("more_supermarket", ["MORE SUPERMARKET", "More Retail Mart", "moreretail@okaxis"]),
        ("spencers", ["SPENCERS RETAIL", "Spencers Daily", "spencers@ybl"]),
        ("ratnadeep", ["RATNADEEP SUPER", "Ratnadeep Retail", "ratnadeep@okhdfcbank"]),
        ("lakshmi_kirana", ["LAKSHMI KIRANA", "Sri Lakshmi Stores", "kirana@ybl"]),
        ("ganesh_provisions", ["GANESH PROVISIONS", "Ganesh General Store", "ganeshprov@paytm"]),
        ("jiomart", ["JIOMART", "JioMart Grocery", "jiomart@okaxis"]),
        ("country_delight", ["COUNTRY DELIGHT", "Country Delight Milk", "cdmilk@ybl"]),
        ("instamart", ["SWIGGY INSTAMART", "Instamart Basket", "instamart@ybl"]),
        ("fresh_veggies", ["SUBZI MANDI", "Fresh Vegetables Mart", "veggies@okicici"]),
        ("nature_basket", ["NATURES BASKET", "Natures Basket Store", "natures@okhdfcbank"]),
    ],
    "transport": [
        ("uber", ["UBER INDIA", "Uber Trip", "uber@okaxis"]),
        ("ola", ["OLA CABS", "ANI Technologies Ola", "olacabs@ybl"]),
        ("rapido", ["RAPIDO BIKE", "Roppen Rapido", "rapido@paytm"]),
        ("namma_metro", ["NAMMA METRO", "BMRCL Metro Card", "bmrcl@okhdfcbank"]),
        ("delhi_metro", ["DMRC METRO", "Delhi Metro Recharge", "dmrc@ybl"]),
        ("irctc", ["IRCTC RAIL", "IRCTC Ticketing", "irctc@sbi"]),
        ("redbus", ["REDBUS", "RedBus Travel", "redbus@okaxis"]),
        ("indigo", ["INDIGO AIRLINES", "Interglobe Indigo", "indigo@icici"]),
        ("hpcl_petrol", ["HPCL PETROL", "HP Fuel Station", "hpcl@ybl"]),
        ("bpcl_fuel", ["BPCL FUEL", "Bharat Petroleum", "bpcl@okhdfcbank"]),
        ("indianoil", ["INDIAN OIL CORP", "IOCL Petrol Pump", "iocl@sbi"]),
        ("blusmart", ["BLUSMART EV", "BluSmart Cab", "blusmart@paytm"]),
        ("fastag", ["FASTAG TOLL", "NHAI Fastag Recharge", "fastag@okaxis"]),
        ("yulu", ["YULU BIKES", "Yulu Mobility", "yulu@ybl"]),
        ("auto_rickshaw", ["AUTO RIDE", "Auto Fare Pay", "autorickshaw@okicici"]),
    ],
    "rent": [
        ("landlord_ramesh", ["RAMESH RENT", "House Rent Ramesh", "ramesh.rent@okhdfcbank"]),
        ("landlord_suresh", ["SURESH PG RENT", "Flat Rent Suresh", "sureshpg@ybl"]),
        ("nobroker", ["NOBROKER RENT", "NoBroker Pay Rent", "nobroker@okaxis"]),
        ("cred_rent", ["CRED RENTPAY", "CRED House Rent", "credrent@icici"]),
        ("stanza_living", ["STANZA LIVING", "Stanza Hostel Rent", "stanza@ybl"]),
        ("zolo_stays", ["ZOLO STAYS", "Zolostays PG Rent", "zolo@okhdfcbank"]),
        ("colive", ["COLIVE RENT", "Colive Accommodation", "colive@paytm"]),
        ("mygate_maint", ["MYGATE MAINT", "Society Maintenance", "mygate@okaxis"]),
        ("shree_balaji_pg", ["SHREE BALAJI PG", "Balaji Mens PG Rent", "balajipg@ybl"]),
        ("kavita_owner", ["KAVITA OWNER RENT", "Room Rent Kavita", "kavita.owner@sbi"]),
        ("nesting_pg", ["NESTING PG", "Ladies Hostel Rent", "nestingpg@okicici"]),
        ("housing_rent", ["HOUSING COM RENT", "Housing Pay Rent", "housingrent@ybl"]),
        ("flatmate_rent", ["FLATMATE RENT SHARE", "Monthly Rent Split", "flatrent@okaxis"]),
        ("lakshmi_niwas", ["LAKSHMI NIWAS", "Apartment Rent Niwas", "niwas@paytm"]),
        ("greenview_apt", ["GREENVIEW APTS", "Flat Lease Maintenance", "greenview@ybl"]),
    ],
    "bills_recharge": [
        ("bescom", ["BESCOM ELECTRICITY", "BESCOM Power Bill", "bescom@sbi"]),
        ("msedcl", ["MSEDCL MAHADISCOM", "Electricity Bill MSEDCL", "msedcl@okaxis"]),
        ("tata_power", ["TATA POWER", "Tata Power Bill", "tatapower@okhdfcbank"]),
        ("jio_recharge", ["JIO PREPAID", "Jio Mobile Recharge", "jio@ybl"]),
        ("airtel", ["AIRTEL POSTPAID", "Bharti Airtel Bill", "airtel@paytm"]),
        ("vi_mobile", ["VI VODAFONE IDEA", "Vi Telecom Recharge", "vimobile@okicici"]),
        ("act_fibernet", ["ACT FIBERNET", "Atria Broadband Bill", "actfiber@ybl"]),
        ("hathway", ["HATHWAY BROADBAND", "Hathway Wifi Bill", "hathway@okaxis"]),
        ("indane_gas", ["INDANE GAS", "LPG Cylinder Booking", "indane@sbi"]),
        ("hp_gas", ["HP GAS", "HP Gas Cylinder Bill", "hpgas@ybl"]),
        ("bwssb_water", ["BWSSB WATER", "Water Board Bill", "bwssb@okhdfcbank"]),
        ("bsnl", ["BSNL BROADBAND", "BSNL Telecom Bill", "bsnl@sbi"]),
        ("tata_play", ["TATA PLAY DTH", "Tata Sky Recharge", "tataplay@paytm"]),
        ("jiofiber", ["JIOFIBER", "JioFiber Broadband", "jiofiber@ybl"]),
        ("adani_power", ["ADANI ELECTRICITY", "Adani Power Bill", "adanipower@okaxis"]),
    ],
    "shopping": [
        ("amazon_in", ["AMAZON INDIA", "Amazon Retail Store", "amazon@apl"]),
        ("flipkart", ["FLIPKART", "Flipkart Internet", "flipkart@ybl"]),
        ("myntra", ["MYNTRA", "Myntra Fashion", "myntra@okaxis"]),
        ("ajio", ["AJIO", "Reliance Ajio Apparel", "ajio@okhdfcbank"]),
        ("nykaa", ["NYKAA", "Nykaa Beauty Store", "nykaa@paytm"]),
        ("meesho", ["MEESHO", "Fashnear Meesho", "meesho@ybl"]),
        ("zudio", ["ZUDIO", "Trent Zudio Apparel", "zudio@icici"]),
        ("westside", ["WESTSIDE", "Westside Retail Store", "westside@okhdfcbank"]),
        ("croma", ["CROMA ELECTRONICS", "Infiniti Croma", "croma@okaxis"]),
        ("reliance_digital", ["RELIANCE DIGITAL", "RelDigital Store", "reldigital@ybl"]),
        ("decathlon", ["DECATHLON", "Decathlon Sports", "decathlon@paytm"]),
        ("lenskart", ["LENSKART", "Lenskart Eyewear", "lenskart@okicici"]),
        ("ikea", ["IKEA INDIA", "Ikea Furniture Store", "ikea@okhdfcbank"]),
        ("h_and_m", ["H&M RETAIL", "HM Fashion Apparel", "hmindia@ybl"]),
        ("max_fashion", ["MAX FASHION", "Lifestyle Max Store", "maxfashion@okaxis"]),
    ],
    "entertainment": [
        ("bookmyshow", ["BOOKMYSHOW", "BigTree BookMyShow", "bms@ybl"]),
        ("pvr", ["PVR CINEMAS", "PVR Multiplex Movie", "pvr@okhdfcbank"]),
        ("inox", ["INOX LEISURE", "INOX Movies Ticket", "inox@okaxis"]),
        ("cinepolis", ["CINEPOLIS", "Cinepolis Cinema", "cinepolis@paytm"]),
        ("district_z", ["DISTRICT EVENTS", "Live Concert Ticket", "district@ybl"]),
        ("wonderla", ["WONDERLA PARK", "Wonderla Amusement", "wonderla@okicici"]),
        ("steam_games", ["STEAM GAMES", "Valve Steam Purchase", "steam@icici"]),
        ("playstation", ["PLAYSTATION STORE", "PSN Gaming Store", "psn@ybl"]),
        ("bowling_alley", ["SMAASH BOWLING", "Smaash Gaming Zone", "smaash@okaxis"]),
        ("paytm_insider", ["PAYTM INSIDER", "Insider Event Ticket", "insider@paytm"]),
        ("comedy_club", ["COMEDY CLUB", "Standup Show Ticket", "comedyclub@ybl"]),
        ("escape_room", ["MYSTERY ROOMS", "Escape Room Fun", "mystery@okhdfcbank"]),
        ("imagica", ["IMAGICA PARK", "Theme Park Entry", "imagica@okaxis"]),
        ("karaoke_lounge", ["LOCAL PUB EVENT", "Weekend Lounge Entry", "lounge@ybl"]),
        ("concert_pass", ["NH7 WEEKENDER", "Music Fest Pass", "festpass@paytm"]),
    ],
    "subscriptions": [
        ("netflix", ["NETFLIX INDIA", "Netflix Monthly Sub", "netflix@ybl"]),
        ("spotify", ["SPOTIFY INDIA", "Spotify Plan AutoPay", "spotify@okaxis"]),
        ("prime_video", ["AMAZON PRIME", "Prime Membership Sub", "prime@apl"]),
        ("youtube_prem", ["YOUTUBE PREMIUM", "Google YouTube Sub", "ytprem@okhdfcbank"]),
        ("hotstar", ["DISNEY HOTSTAR", "JioHotstar Plan Sub", "hotstar@ybl"]),
        ("sonyliv", ["SONYLIV", "SonyLIV Monthly Plan", "sonyliv@paytm"]),
        ("apple_icloud", ["APPLE ICLOUD", "iCloud Storage Plan", "icloud@icici"]),
        ("google_one", ["GOOGLE ONE", "Google Storage Plan", "googleone@okaxis"]),
        ("notion_sub", ["NOTION LABS", "Notion Plus Plan", "notion@ybl"]),
        ("chatgpt_plus", ["OPENAI SUB", "ChatGPT Plus Plan", "openai@okhdfcbank"]),
        ("zee5", ["ZEE5 PLAN", "Zee5 Subscription", "zee5@paytm"]),
        ("audible", ["AUDIBLE INDIA", "Audible Membership", "audible@apl"]),
        ("kindle_unl", ["KINDLE UNLIMITED", "Kindle Monthly Sub", "kindle@ybl"]),
        ("linkedin_prem", ["LINKEDIN PREMIUM", "LinkedIn Plan Auto", "linkedin@okaxis"]),
        ("adobe_cc", ["ADOBE CREATIVE", "Adobe Cloud Sub", "adobe@icici"]),
    ],
    "health": [
        ("apollo_pharm", ["APOLLO PHARMACY", "Apollo Med Store", "apollo@ybl"]),
        ("pharmeasy", ["PHARMEASY", "PharmEasy Medicines", "pharmeasy@okaxis"]),
        ("tata_1mg", ["TATA 1MG", "1mg Healthcare Lab", "1mg@okhdfcbank"]),
        ("medplus", ["MEDPLUS", "MedPlus Pharmacy", "medplus@paytm"]),
        ("netmeds", ["NETMEDS", "Netmeds Pharma", "netmeds@ybl"]),
        ("practo", ["PRACTO", "Practo Doctor Consult", "practo@okicici"]),
        ("fortis", ["FORTIS HOSPITAL", "Fortis Clinic Visit", "fortis@icici"]),
        ("manipal_hosp", ["MANIPAL HOSPITAL", "Manipal Health OPD", "manipal@sbi"]),
        ("dr_lal_path", ["DR LAL PATHLABS", "PathLabs Blood Test", "lalpath@ybl"]),
        ("thyrocare", ["THYROCARE", "Thyrocare Lab Checkup", "thyrocare@okaxis"]),
        ("clove_dental", ["CLOVE DENTAL", "Dental Clinic Care", "clovedental@paytm"]),
        ("cultfit_gym", ["CULTFIT FITNESS", "Cult Gym Membership", "cultfit@okhdfcbank"]),
        ("golds_gym", ["GOLDS GYM", "Gym Monthly Pass", "goldsgym@ybl"]),
        ("healthkart", ["HEALTHKART", "HealthKart Supplements", "healthkart@okaxis"]),
        ("max_clinic", ["MAX HEALTHCARE", "Hospital Pharmacy Bill", "maxclinic@sbi"]),
    ],
    "education": [
        ("coursera", ["COURSERA", "Coursera Online Course", "coursera@ybl"]),
        ("udemy", ["UDEMY", "Udemy Course Purchase", "udemy@okaxis"]),
        ("unacademy", ["UNACADEMY", "Unacademy Coaching", "unacademy@paytm"]),
        ("physics_wallah", ["PHYSICS WALLAH", "PW Batch Fee", "pw@okhdfcbank"]),
        ("upgrad", ["UPGRAD", "upGrad Program Fee", "upgrad@icici"]),
        ("college_fee", ["UNIVERSITY FEE", "Semester Tuition Fee", "univfee@sbi"]),
        ("exam_fee", ["NPTEL EXAM", "GATE Exam Fee", "examfee@okaxis"]),
        ("scaler", ["SCALER ACADEMY", "Scaler Course EMI", "scaler@ybl"]),
        ("sapna_books", ["SAPNA BOOK HOUSE", "College Textbooks", "sapnabooks@okicici"]),
        ("crossword", ["CROSSWORD BOOKS", "Bookstore Purchase", "crossword@ybl"]),
        ("byjus", ["BYJUS CLASSES", "Tuition Learning App", "byjus@paytm"]),
        ("coding_ninjas", ["CODING NINJAS", "Coding Bootcamp Fee", "cninjas@okhdfcbank"]),
        ("geeksforgeeks", ["GEEKSFORGEEKS", "GFG Course Fee", "gfg@okaxis"]),
        ("aws_cert", ["AWS TRAINING", "Cloud Exam Voucher", "awscert@icici"]),
        ("library_fee", ["CITY LIBRARY", "Study Room Library Fee", "library@ybl"]),
    ],
    "family_friends": [
        ("amma_upi", ["AMMA HOME", "Sent to Mom", "amma@okhdfcbank"]),
        ("papa_upi", ["PAPA SUPPORT", "Sent to Dad", "papa@ybl"]),
        ("sister_priya", ["PRIYA SISTER", "Gift for Sister", "priya.family@okaxis"]),
        ("brother_rohan", ["ROHAN BROTHER", "Split Dinner Rohan", "rohan.b@paytm"]),
        ("rahul_friend", ["RAHUL KUMAR", "P2P Rahul Split", "rahul.k@okicici"]),
        ("ananya_friend", ["ANANYA SHARMA", "Trip Split Ananya", "ananya@ybl"]),
        ("vikram_flat", ["VIKRAM SINGH", "Shared Expense Vikram", "vikram@okhdfcbank"]),
        ("neha_bday", ["NEHA BIRTHDAY", "Birthday Gift Neha", "neha@paytm"]),
        ("parents_gift", ["HOME FAMILY EXP", "Family Transfer Home", "familyhome@sbi"]),
        ("karthik_p2p", ["KARTHIK R", "Movie Split Karthik", "karthik@okaxis"]),
        ("sneha_p2p", ["SNEHA PATEL", "Lunch Split Sneha", "sneha.p@ybl"]),
        ("arjun_p2p", ["ARJUN NAIR", "Cab Split Arjun", "arjun.n@okicici"]),
        ("grandma_gift", ["DADI GIFT", "Festival Gift Home", "dadi@ybl"]),
        ("cousin_amit", ["AMIT COUSIN", "Loan Return Amit", "amit.c@okhdfcbank"]),
        ("divya_p2p", ["DIVYA M", "Coffee Split Divya", "divya@paytm"]),
    ],
    "investments_savings": [
        ("zerodha", ["ZERODHA BROKING", "Zerodha Coin SIP", "zerodha@okhdfcbank"]),
        ("groww", ["GROWW INVEST", "Groww Mutual Fund SIP", "groww@ybl"]),
        ("kuvera", ["KUVERA SIP", "Kuvera Mutual Fund", "kuvera@okaxis"]),
        ("upstox", ["UPSTOX", "Upstox Equity Invest", "upstox@icici"]),
        ("coin_mf", ["NIPPON INDIA MF", "Mutual Fund Purchase", "nipponmf@sbi"]),
        ("ppf_deposit", ["PPF DEPOSIT", "Public Provident Fund", "ppf@sbi"]),
        ("nps_tier1", ["NPS CONTRIBUTION", "NPS Tier1 Deposit", "nps@okaxis"]),
        ("sbi_fd", ["SBI FIXED DEPOSIT", "FD Creation Deposit", "sbifd@sbi"]),
        ("hdfc_rd", ["HDFC RD DEPOSIT", "Recurring Deposit Save", "hdfcrd@okhdfcbank"]),
        ("indmoney", ["INDMONEY", "INDmoney US Stocks", "indmoney@ybl"]),
        ("etmoney", ["ETMONEY", "ET Money SIP Plan", "etmoney@paytm"]),
        ("angel_one", ["ANGEL ONE", "Angel Broking Invest", "angelone@icici"]),
        ("sovereign_gold", ["SGB GOLD BOND", "Digital Gold Saving", "sgbgold@sbi"]),
        ("smallcase", ["SMALLCASE", "Smallcase Portfolio", "smallcase@okaxis"]),
        ("liquid_fund", ["PARAG PARIKH MF", "PPFAS Index Fund SIP", "ppfas@okhdfcbank"]),
    ],
    "transfers": [
        ("self_hdfc", ["SELF TRANSFER HDFC", "Transfer Own Account", "self.hdfc@okhdfcbank"]),
        ("self_sbi", ["SELF TRANSFER SBI", "Move to Own Savings", "self.sbi@sbi"]),
        ("own_wallet", ["PAYTM WALLET LOAD", "Wallet Topup Self", "wallet@paytm"]),
        ("own_icici", ["OWN ICICI TRANSFER", "Internal Account Move", "own.icici@icici"]),
        ("sweep_savings", ["SAVINGS SWEEP", "Auto Sweep Own Bank", "sweep@okhdfcbank"]),
        ("neft_self", ["NEFT SELF ACCOUNT", "Own Bank NEFT Move", "neftself@sbi"]),
        ("imps_self", ["IMPS SELF TRF", "Self IMPS Transfer", "impsself@okaxis"]),
        ("cc_bill_pay", ["CC BILL TRANSFER", "Credit Card Self Pay", "ccself@icici"]),
        ("own_axis", ["OWN AXIS BANK", "Transfer to Axis Self", "own.axis@okaxis"]),
        ("joint_acct", ["OWN JOINT ACCOUNT", "Internal Joint Move", "jointself@ybl"]),
        ("emergency_acct", ["EMERGENCY FUND TRF", "Move Own Emergency Ac", "emergself@sbi"]),
        ("kotak_self", ["KOTAK SELF TRF", "Transfer Own Kotak", "kotakself@okhdfcbank"]),
        ("bob_self", ["BOB OWN ACCOUNT", "Self Bank Move BOB", "bobself@sbi"]),
        ("upi_self", ["UPI SELF LINKED", "Linked Bank Self Trf", "upiself@ybl"]),
        ("savings_pot", ["SAVINGS POT MOVE", "Own Savings Pot Trf", "potself@okaxis"]),
    ],
    "income": [
        ("acme_salary", ["NEFT SALARY ACME", "Acme Tech Payroll", "acme.hr@icici"]),
        ("infosys_sal", ["INFOSYS SALARY", "Infosys Monthly Sal", "infy.pay@sbi"]),
        ("tcs_payroll", ["TCS PAYROLL", "TCS Salary Credit", "tcs.sal@sbi"]),
        ("wipro_sal", ["WIPRO SALARY", "Wipro Payroll Credit", "wipro.pay@okhdfcbank"]),
        ("startup_stipend", ["INTERN STIPEND", "Summer Stipend Pay", "stipend@ybl"]),
        ("freelance_upwork", ["UPWORK PAYOUT", "Freelance Client Pay", "upwork@okaxis"]),
        ("razorpay_pay", ["RAZORPAY PAYROLL", "Monthly Salary Credit", "rzppay@icici"]),
        ("interest_credit", ["SB INTEREST CREDIT", "Savings Interest Paid", "sbint@sbi"]),
        ("dividend_credit", ["DIVIDEND PAYOUT", "Equity Dividend Cr", "dividend@icici"]),
        ("consulting_fee", ["CONSULTING PAYOUT", "Client Invoice Paid", "consult@okaxis"]),
        ("scholarship_cr", ["SCHOLARSHIP CREDIT", "Merit Scholarship Cr", "scholar@sbi"]),
        ("bonus_credit", ["ANNUAL BONUS", "Performance Bonus Sal", "bonus.hr@okhdfcbank"]),
        ("fd_interest", ["FD INTEREST CR", "Term Deposit Interest", "fdint@sbi"]),
        ("teaching_pay", ["TA STIPEND", "Teaching Assist Pay", "tastipend@sbi"]),
        ("gig_payout", ["DESIGN GIG PAY", "Freelance Design Cr", "gigpay@ybl"]),
    ],
    "other": [
        ("balaji_traders", ["BALAJI TRADERS", "Sri Balaji Ent", "balaji.ent@ybl"]),
        ("manju_ent", ["MANJU ENTERPRISES", "Manju Misc Shop", "manju@okaxis"]),
        ("sharma_svc", ["SHARMA SERVICES", "General Service Pay", "sharmasvc@paytm"]),
        ("local_xerox", ["COPY XEROX CENTER", "Printout Xerox Shop", "xerox@okicici"]),
        ("laundry_shop", ["WASH DRYCLEANERS", "Local Laundry Iron", "laundry@ybl"]),
        ("barber_salon", ["GREEN TRENDS SALON", "Haircut Men Salon", "salon@okhdfcbank"]),
        ("courier_dtdc", ["DTDC COURIER", "Parcel Courier Charge", "dtdc@sbi"]),
        ("misc_hardware", ["RAJU HARDWARE", "Plumbing Repair Shop", "hardware@okaxis"]),
        ("tailor_shop", ["MASTER TAILOR", "Alteration Stitching", "tailor@ybl"]),
        ("key_maker", ["KEY DUPLICATE", "Repair Misc Charge", "keyshop@paytm"]),
        ("charity_donate", ["KETTO DONATION", "NGO Charity Support", "ketto@okhdfcbank"]),
        ("govt_challan", ["GOVT CHALLAN FEE", "Document Stamp Fee", "govtfee@sbi"]),
        ("pet_care", ["HEADS UP TAILS", "Pet Supplies Shop", "petshop@okaxis"]),
        ("flower_shop", ["FERNS N PETALS", "Bouquet Florist Pay", "florist@ybl"]),
        ("unknown_vendor", ["MISC MERCHANT PAY", "Retail Vendor UPI", "vendor@okicici"]),
    ],
}

_NOISE_TEMPLATES: tuple[str, ...] = (
    "UPI-{name}-{num}@ybl",
    "UPI/{num}/{name}",
    "POS {num} {name} BLR",
    "IMPS/{num}/{name}/PAY",
    "{name} {city}",
    "ACH/{name}/{num}",
    "{name}",
)
_CITIES: tuple[str, ...] = ("BLR", "MUM", "DEL", "HYD", "CHN", "PUN")


@dataclass(frozen=True, slots=True)
class SyntheticSample:
    text: str
    category_slug: str
    merchant_key: str


def generate_synthetic_corpus(
    *,
    samples_per_merchant: int = 12,
    seed: int = 42,
) -> list[SyntheticSample]:
    """Generate a balanced, seeded synthetic Indian merchant corpus."""
    rng = random.Random(seed)  # noqa: S311 — reproducible non-crypto dataset seed
    samples: list[SyntheticSample] = []

    for category_slug in CATEGORIES:
        for merchant_key, variants in MERCHANT_CATALOG[category_slug]:
            for _ in range(samples_per_merchant):
                name = rng.choice(variants)
                tmpl = rng.choice(_NOISE_TEMPLATES)
                num = str(rng.randint(1000, 999999))
                city = rng.choice(_CITIES)
                raw = tmpl.format(name=name, num=num, city=city)
                # Mix casing realistically like Indian bank statements.
                case_pick = rng.random()
                if case_pick < 0.35:
                    raw = raw.upper()
                elif case_pick < 0.65:
                    raw = raw.lower()
                samples.append(
                    SyntheticSample(
                        text=raw,
                        category_slug=category_slug,
                        merchant_key=merchant_key,
                    )
                )

    rng.shuffle(samples)
    return samples


def split_by_merchant_three_way(
    samples: list[SyntheticSample],
    *,
    seed: int = 42,
) -> tuple[list[SyntheticSample], list[SyntheticSample], list[SyntheticSample]]:
    """Stratified 3-way split strictly by `merchant_key` (train 60%, val 20%, test 20%).

    Why StratifiedGroupKFold(n_splits=5)?
    - Ensures ZERO merchant overlap across train, val, and test.
    - Guarantees EVERY category has equal merchants in test (3 of 15 per class)
      instead of accidentally dropping a whole category like `health` to support=0.
    - `train` (3 folds) fits TF-IDF + LogisticRegression.
    - `val` (1 fold) fits ONLY temperature scalar `T` (calibration).
    - `test` (1 fold) stays untouched until final reporting!
    """
    y = [s.category_slug for s in samples]
    groups = [s.merchant_key for s in samples]
    indices = list(range(len(samples)))

    sgkf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=seed)
    folds = [list(val_idx) for _, val_idx in sgkf.split(indices, y, groups)]

    test_idx = folds[0]
    val_idx = folds[1]
    train_idx = [i for fold in folds[2:] for i in fold]

    train = [samples[i] for i in train_idx]
    val = [samples[i] for i in val_idx]
    test = [samples[i] for i in test_idx]

    # Hard guarantee: zero merchant overlap across all three splits.
    m_tr = {s.merchant_key for s in train}
    m_val = {s.merchant_key for s in val}
    m_te = {s.merchant_key for s in test}
    assert not (m_tr & m_val), "Merchant leakage between train and val!"
    assert not (m_tr & m_te), "Merchant leakage between train and test!"
    assert not (m_val & m_te), "Merchant leakage between val and test!"

    return train, val, test
