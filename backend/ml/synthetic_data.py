"""Seeded synthetic Indian transaction dataset generator (v0.4.0).

Design & Evaluation Hygiene:
1. `MERCHANT_CATALOG` (25 merchants/category = 375 merchants) is split strictly
   by `merchant_key` into `train` (75%) and `val` (25%) for fitting the model,
   choosing hyperparameters (`ngram_range`, `alpha`), and fitting temperature `T`.
2. `FRESH_UNSEEN_CATALOG` (5 brand-new merchants/category = 75 merchants) was
   created specifically for the final v0.3.0 vs v0.4.0 comparison. It has ZERO
   overlap with BOTH v0.3.0 and v0.4.0 train/val catalogs and is NEVER used for
   training, calibration, or hyperparameter selection.
3. Realistic user notes/descriptions are mixed into templates alongside messy
   UPI/POS/IMPS/ACH bank strings.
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

# 25 distinct train/val merchants per category (375 total — up from 225 in v0.3.0).
MERCHANT_CATALOG: dict[str, list[tuple[str, list[str]]]] = {
    "food_dining": [
        ("swiggy", ["SWIGGY", "Swiggy Order", "swiggy@ybl"]),
        ("zomato", ["ZOMATO", "Zomato Media", "zomato@okaxis"]),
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
        ("burger_king", ["BURGER KING", "Burger King Meals", "bk@okhdfcbank"]),
        ("subway", ["SUBWAY INDIA", "Subway Sandwiches", "subway@ybl"]),
        ("pizza_hut", ["PIZZA HUT", "Pizza Hut Delivery", "pizzahut@okaxis"]),
        ("behrouz", ["BEHROUZ BIRYANI", "Rebel Foods Biryani", "behrouz@ybl"]),
        ("faasos", ["FAASOS WRAPS", "Faasos Kitchen", "faasos@paytm"]),
        ("eatfit", ["EATFIT MEALS", "EatFit Healthy Tiffin", "eatfit@okhdfcbank"]),
        ("ctr_dosa", ["CENTRAL TIFFIN ROOM", "Dosa Breakfast Cafe", "ctr@okicici"]),
        ("paradise_biryani", ["PARADISE BIRYANI", "Paradise Restaurant", "paradise@ybl"]),
        ("mcdonalds", ["MCDONALDS", "McDonald Burger Lunch", "mcd@okaxis"]),
        ("chaayos", ["CHAAYOS", "Chaayos Tea Snacks", "chaayos@paytm"]),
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
        ("milk_basket", ["MILKBASKET", "Daily Milk Grocery", "milkbasket@ybl"]),
        ("star_bazaar", ["STAR BAZAAR", "Trent Hypermarket", "starbazaar@okaxis"]),
        ("heritage_fresh", ["HERITAGE FRESH", "Heritage Dairy Mart", "heritage@paytm"]),
        ("bb_daily", ["BBDAILY", "Morning Milk Provisions", "bbdaily@okhdfcbank"]),
        ("amazon_fresh", ["AMAZON FRESH", "Fresh Pantry Grocery", "amzfresh@ybl"]),
        ("flipkart_grocery", ["FLIPKART SUPERMART", "Supermart Ration", "fksuper@okaxis"]),
        ("organic_mandya", ["ORGANIC MANDYA", "Organic Farm Grocery", "orgmandya@okicici"]),
        ("sharma_kirana", ["SHARMA KIRANA", "Sharma Ration Store", "sharmakirana@ybl"]),
        ("modern_bazaar", ["MODERN BAZAAR", "Modern Grocery Mart", "modbazaar@paytm"]),
        ("licious", ["LICIOUS FRESH", "Licious Meat Fish", "licious@okhdfcbank"]),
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
        ("bmtc_bus", ["BMTC BUS PASS", "City Bus Ticket", "bmtc@sbi"]),
        ("best_bus", ["BEST BUS MUMBAI", "Bus Fare Pass", "bestbus@ybl"]),
        ("air_india", ["AIR INDIA", "Air India Flight", "airindia@icici"]),
        ("akasa_air", ["AKASA AIR", "Flight Booking Akasa", "akasa@okhdfcbank"]),
        ("vistara", ["VISTARA AIR", "Vistara Flight Ticket", "vistara@okaxis"]),
        ("makemytrip", ["MAKEMYTRIP", "MMT Flight Bus Cab", "mmt@paytm"]),
        ("abhibus", ["ABHIBUS", "AbhiBus Sleeper Coach", "abhibus@ybl"]),
        ("shell_fuel", ["SHELL PETROL", "Shell Fuel Station", "shell@okicici"]),
        ("zoomcar", ["ZOOMCAR", "Self Drive Car Rental", "zoomcar@okhdfcbank"]),
        ("mumbai_metro", ["MUMBAI METRO", "Metro Token Pass", "mummetro@ybl"]),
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
        ("nestaway", ["NESTAWAY RENT", "NestAway Home Rent", "nestaway@okhdfcbank"]),
        ("oxford_caps", ["OXFORD CAPS HOSTEL", "Student Hostel Rent", "oxford@ybl"]),
        ("magicbricks_rent", ["MAGICBRICKS RENT", "House Rent Online", "mbrent@okaxis"]),
        ("paytm_rent", ["RENT PAYMENT", "Landlord Monthly Rent", "landlord@paytm"]),
        ("anand_owner", ["ANAND HOUSE OWNER", "1BHK Flat Rent", "anand.o@sbi"]),
        ("sunita_pg", ["SUNITA LADIES PG", "PG Hostel Monthly Rent", "sunitapg@ybl"]),
        ("prestige_maint", ["PRESTIGE SOCIETY", "Apartment Maint Fee", "prestige@okicici"]),
        ("sobha_maint", ["SOBHA ASSOCIATION", "Flat Maintenance Due", "sobha@icici"]),
        ("broker_deposit", ["SECURITY DEPOSIT", "Flat Lease Deposit", "deposit@okhdfcbank"]),
        ("kumar_residency", ["KUMAR RESIDENCY", "Room Lease Monthly", "kresidency@ybl"]),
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
        ("bharat_gas", ["BHARAT GAS", "Bharatgas LPG Cylinder", "bharatgas@sbi"]),
        ("mahanagar_gas", ["MAHANAGAR GAS", "Piped Gas Bill MGL", "mgl@okhdfcbank"]),
        ("igl_gas", ["IGL GAS BILL", "Indraprastha Gas", "igl@sbi"]),
        ("excitel", ["EXCITEL BROADBAND", "Excitel Wifi Bill", "excitel@ybl"]),
        ("you_broadband", ["YOU BROADBAND", "Wifi Internet Bill", "youbb@okaxis"]),
        ("tangedco", ["TANGEDCO EB", "Electricity EB Bill", "tangedco@sbi"]),
        ("bses_power", ["BSES RAJDHANI", "Power Utility Bill", "bses@okhdfcbank"]),
        ("dish_tv", ["DISH TV DTH", "DTH Cable Recharge", "dishtv@paytm"]),
        ("sun_direct", ["SUN DIRECT DTH", "TV Cable Bill", "sundirect@ybl"]),
        ("airtel_xstream", ["AIRTEL XSTREAM", "Broadband Fiber Bill", "xstream@okicici"]),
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
        ("pantaloons", ["PANTALOONS", "ABFRL Apparel Store", "pantaloons@ybl"]),
        ("shoppers_stop", ["SHOPPERS STOP", "Clothing Mall Store", "sstop@okhdfcbank"]),
        ("uniqlo", ["UNIQLO INDIA", "Uniqlo Clothing", "uniqlo@icici"]),
        ("zara", ["ZARA INDITEX", "Zara Apparel Store", "zara@okaxis"]),
        ("vijay_sales", ["VIJAY SALES", "Electronics Appliance", "vijaysales@paytm"]),
        ("pepperfry", ["PEPPERFRY", "Home Furniture Decor", "pepperfry@ybl"]),
        ("urban_ladder", ["URBAN LADDER", "Furniture Store", "urbanladder@okhdfcbank"]),
        ("puma_store", ["PUMA SPORTS", "Shoes Apparel Store", "puma@okicici"]),
        ("nike_retail", ["NIKE STORE", "Sports Shoes Retail", "nike@icici"]),
        ("bewakoof", ["BEWAKOOF BRANDS", "Casual Tshirts Online", "bewakoof@ybl"]),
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
        ("karaoke_lounge", ["KARAOKE LOUNGE", "Weekend Event Entry", "lounge@ybl"]),
        ("concert_pass", ["NH7 WEEKENDER", "Music Fest Pass", "festpass@paytm"]),
        ("xbox_store", ["XBOX GAMES", "Microsoft Gaming Pass", "xbox@icici"]),
        ("nintendo", ["NINTENDO ESHOP", "Video Game Store", "nintendo@ybl"]),
        ("timezone_arc", ["TIMEZONE ARCADE", "Arcade Fun Zone", "timezone@okhdfcbank"]),
        ("play_arena", ["PLAY ARENA", "Karting Bowling Ticket", "playarena@okaxis"]),
        ("sunburn", ["SUNBURN FEST", "Live Music Show Ticket", "sunburn@paytm"]),
        ("lollapalooza", ["LOLLAPALOOZA", "Festival Concert Pass", "lolla@ybl"]),
        ("carnival_cine", ["CARNIVAL CINEMAS", "Movie Ticket Booking", "carnival@okicici"]),
        ("miraj_cine", ["MIRAJ CINEMAS", "Cinema Hall Show", "miraj@ybl"]),
        ("water_kingdom", ["WATER KINGDOM", "Amusement Waterpark", "waterking@okhdfcbank"]),
        ("ipl_ticket", ["IPL STADIUM", "Cricket Match Ticket", "ipltkt@paytm"]),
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
        ("jiocinema", ["JIOCINEMA PREM", "Streaming Monthly Sub", "jiocinema@ybl"]),
        ("aha_video", ["AHA OTT PLAN", "Aha Subscription", "aha@okhdfcbank"]),
        ("sunnxt", ["SUNNXT OTT", "SunNXT Annual Sub", "sunnxt@okaxis"]),
        ("crunchyroll", ["CRUNCHYROLL", "Anime Streaming Plan", "crunchy@paytm"]),
        ("microsoft_365", ["MICROSOFT 365", "Office Cloud Sub", "ms365@icici"]),
        ("canva_pro", ["CANVA PRO", "Canva Monthly Sub", "canva@ybl"]),
        ("github_pro", ["GITHUB COPILOT", "Developer Tool Sub", "github@okhdfcbank"]),
        ("dropbox", ["DROPBOX PLUS", "Cloud Storage Renewal", "dropbox@okaxis"]),
        ("medium_mem", ["MEDIUM MEMBER", "Reading Subscription", "medium@ybl"]),
        ("apple_music", ["APPLE MUSIC", "Music Plan AutoPay", "applemusic@icici"]),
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
        ("narayana_hosp", ["NARAYANA HEALTH", "Hospital OPD Checkup", "narayana@sbi"]),
        ("aster_clinic", ["ASTER HOSPITAL", "Clinic Doctor Fee", "aster@okhdfcbank"]),
        ("metropolis", ["METROPOLIS LABS", "Blood Diagnostic Test", "metro@ybl"]),
        ("srl_diag", ["SRL DIAGNOSTICS", "Medical Lab Report", "srl@okaxis"]),
        ("aster_pharmacy", ["ASTER PHARMACY", "Medicine Prescription", "asterph@paytm"]),
        ("wellness_forever", ["WELLNESS FOREVER", "24hr Chemist Shop", "wellness@ybl"]),
        ("healthians", ["HEALTHIANS", "Full Body Health Check", "healthians@okicici"]),
        ("anytime_fitness", ["ANYTIME FITNESS", "Gym Workout Renewal", "anytime@okhdfcbank"]),
        ("fittr_coach", ["FITTR COACHING", "Fitness Nutrition Plan", "fittr@ybl"]),
        ("vision_eye", ["AGARWAL EYE HOSP", "Eye Clinic Checkup", "agarwaleye@sbi"]),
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
        ("edx_course", ["EDX LEARNING", "Online Course Cert", "edx@icici"]),
        ("datacamp", ["DATACAMP", "Data Science Course", "datacamp@ybl"]),
        ("leetcode", ["LEETCODE PREM", "Interview Prep Course", "leetcode@okhdfcbank"]),
        ("allen_career", ["ALLEN INSTITUTE", "Coaching Class Fee", "allen@sbi"]),
        ("aakash_inst", ["AAKASH INSTITUTE", "Test Prep Coaching", "aakash@okaxis"]),
        ("higginbothams", ["HIGGINBOTHAMS", "Academic Book Store", "higgin@ybl"]),
        ("cat_exam", ["IIM CAT FORM", "Entrance Exam Fee", "catfee@sbi"]),
        ("hostel_tuition", ["TUITION CLASS", "Coaching Tutor Fee", "tutor@paytm"]),
        ("pluralsight", ["PLURALSIGHT", "Tech Skills Learning", "pluralsight@icici"]),
        ("brilliant_org", ["BRILLIANT ORG", "Math Science Course", "brilliant@okaxis"]),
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
        ("mom_monthly", ["MOM ALLOWANCE", "Sent Home Mother", "mom@ybl"]),
        ("dad_support", ["DAD HOME EXP", "Sent Home Father", "dad@sbi"]),
        ("pooja_split", ["POOJA VERMA", "Dinner Bill Split", "pooja@okaxis"]),
        ("nikhil_trip", ["NIKHIL JOSHI", "Goa Trip Split", "nikhil@okhdfcbank"]),
        ("tanvi_gift", ["TANVI GUPTA", "Wedding Gift Friend", "tanvi@paytm"]),
        ("siddharth_p2p", ["SIDDHARTH K", "Shared Groceries Split", "sid.k@ybl"]),
        ("megha_p2p", ["MEGHA IYER", "Cab Share Friend", "megha@okicici"]),
        ("deepak_cousin", ["DEEPAK COUSIN", "Family Help Return", "deepak@ybl"]),
        ("aunt_gift", ["AUNTY HOME", "Festival Gift Family", "aunty@sbi"]),
        ("varun_friend", ["VARUN REDDY", "Party Split Friend", "varun@okaxis"]),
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
        ("axis_mf", ["AXIS MUTUAL FUND", "Axis ELSS SIP Auto", "axismf@okaxis"]),
        ("hdfc_mf", ["HDFC MUTUAL FUND", "HDFC Nifty Index SIP", "hdfcmf@okhdfcbank"]),
        ("icici_pru_mf", ["ICICI PRU MF", "Bluechip Fund SIP", "icicimf@icici"]),
        ("sbi_mf", ["SBI MUTUAL FUND", "Smallcap Fund SIP", "sbimf@sbi"]),
        ("paytm_money", ["PAYTM MONEY", "Mutual Fund SIP", "paytmmoney@paytm"]),
        ("fi_smart_dep", ["FI SMART DEPOSIT", "Goal Deposit Saving", "fidep@ybl"]),
        ("jupiter_pots", ["JUPITER POTS", "Recurring Saving Pot", "juppots@okhdfcbank"]),
        ("dhan_invest", ["DHAN BROKING", "Equity ETF Purchase", "dhan@icici"]),
        ("mirae_mf", ["MIRAE ASSET MF", "Midcap SIP Invest", "mirae@okaxis"]),
        ("icici_rd", ["ICICI RD SAVE", "Recurring Deposit Auto", "icicird@icici"]),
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
        ("cred_cc_self", ["CRED CARD BILL", "Self Credit Card Move", "credcc@icici"]),
        ("pnb_self", ["PNB OWN TRANSFER", "Self Move PNB Bank", "pnbself@sbi"]),
        ("canara_self", ["CANARA SELF TRF", "Internal Move Canara", "canself@sbi"]),
        ("idfc_self", ["IDFC OWN ACCT", "Self Savings Move", "idfcself@okaxis"]),
        ("federal_self", ["FEDERAL SELF", "Own Linked Account", "fedself@ybl"]),
        ("amazon_pay_load", ["AMAZON PAY LOAD", "Self Wallet Topup", "amzwallet@apl"]),
        ("phonepe_wallet", ["PHONEPE WALLET", "Own Wallet Transfer", "ppwallet@ybl"]),
        ("indus_self", ["INDUSIND SELF", "Internal Bank Move", "indusself@icici"]),
        ("rbl_cc_self", ["RBL CARD SETTLE", "Self Card Bill Move", "rblself@okhdfcbank"]),
        ("cash_atm_self", ["ATM SELF WITHDRAW", "Own Cash Transfer", "atmself@sbi"]),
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
        ("hcl_sal", ["HCLTECH PAYROLL", "HCL Monthly Salary", "hcl.pay@icici"]),
        ("accenture_sal", ["ACCENTURE SALARY", "Accenture Payroll Cr", "acc.hr@okhdfcbank"]),
        ("keka_payroll", ["KEKA PAYROLL", "Salary Credit Keka", "keka@icici"]),
        ("zoho_payroll", ["ZOHO PAYROLL", "Monthly Salary Credit", "zohopay@okaxis"]),
        ("deels_payout", ["DEEL PAYOUT", "Remote Contract Pay", "deel@icici"]),
        ("fiverr_pay", ["FIVERR EARNINGS", "Freelance Payout Cr", "fiverr@ybl"]),
        ("tax_refund_inc", ["ITD TAX REFUND", "Income Tax Refund Cr", "itdrefund@sbi"]),
        ("stipend_lab", ["RESEARCH STIPEND", "Lab Fellowship Credit", "fellow@sbi"]),
        ("rd_maturity", ["RD INTEREST CR", "Deposit Interest Paid", "rdint@okhdfcbank"]),
        ("reimb_credit", ["EXPENSE REIMB", "Employer Reimburse Cr", "reimb@icici"]),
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
        ("urban_company", ["URBAN COMPANY", "Home Cleaning Service", "uc@okhdfcbank"]),
        ("bluedart", ["BLUE DART", "Courier Shipping Fee", "bluedart@icici"]),
        ("delhivery", ["DELHIVERY PARCEL", "Shipping Postage Misc", "delhivery@ybl"]),
        ("lakme_salon", ["LAKME SALON", "Grooming Haircut Salon", "lakme@okaxis"]),
        ("tumbledry", ["TUMBLEDRY LAUNDRY", "Dry Cleaning Service", "tumble@paytm"]),
        ("milaap_ngo", ["MILAAP CHARITY", "Donation Fundraiser", "milaap@okhdfcbank"]),
        ("notary_stamp", ["NOTARY STAMP", "Affidavit Misc Fee", "notary@sbi"]),
        ("watch_repair", ["TITAN REPAIR", "Misc Repair Charge", "watchfix@ybl"]),
        ("supertails", ["SUPERTAILS PET", "Pet Food Misc Care", "supertails@okaxis"]),
        ("igp_flowers", ["IGP GIFTS", "Florist Gift Misc", "igp@paytm"]),
    ],
}

# Brand-new unseen evaluation set (ZERO overlap with v0.3.0 OR v0.4.0 train/val!).
# Used strictly ONCE to compare old v0.3.0 vs new v0.4.0 fairly.
FRESH_UNSEEN_CATALOG: dict[str, list[tuple[str, list[str]]]] = {
    "food_dining": [
        ("mtr_foods", ["MTR RESTAURANT", "MTR Tiffin Lunch", "mtr@ybl"]),
        ("haldiram_bistro", ["PRABHUJI SWEETS", "Prabhuji Snacks Cafe", "prabhuji@paytm"]),
        ("truffles_blr", ["TRUFFLES BURGER", "Truffles Dinner Cafe", "truffles@okaxis"]),
        ("wow_momo", ["WOW MOMO", "Wow Momo Fastfood", "wowmomo@okhdfcbank"]),
        ("saravana_bhavan", ["SARAVANA BHAVAN", "South Indian Meals", "saravana@icici"]),
    ],
    "groceries": [
        ("namdharis", ["NAMDHARIS FRESH", "Fresh Produce Groceries", "namdhari@ybl"]),
        ("kpn_farm", ["KPN FARM FRESH", "KPN Vegetables Market", "kpnfresh@okaxis"]),
        ("big_super", ["VIJAYA KIRANA", "Vijaya Provisions Store", "vijaya.k@paytm"]),
        ("spar_hyper", ["SPAR HYPERMARKET", "Spar Grocery Mart", "spar@okhdfcbank"]),
        ("deep_dairy", ["NANDINI DAIRY", "Milk Curd Dairy Booth", "nandini@sbi"]),
    ],
    "transport": [
        ("namma_yatri", ["NAMMA YATRI", "Auto Ride Booking", "nammayatri@ybl"]),
        ("goibibo_bus", ["GOIBIBO TRAVEL", "Flight Bus Ticket", "goibibo@okaxis"]),
        ("ixigo_rail", ["IXIGO TRAINS", "Train Ticket Booking", "ixigo@icici"]),
        ("hp_highway", ["ESSAR PETROL", "Highway Fuel Station", "essar@sbi"]),
        ("meru_cabs", ["MERU CABS", "Airport Taxi Cab", "merucab@paytm"]),
    ],
    "rent": [
        ("helloworld_pg", ["HELLOWORLD CO LIVING", "Hostel Room Rent", "helloworld@ybl"]),
        ("gokuldham_soc", ["GOKULDHAM SOCIETY", "Flat Maintenance Charge", "gokuldham@okaxis"]),
        ("patel_landlord", ["PATEL HOUSE OWNER", "Monthly Flat Rent", "patel.owner@sbi"]),
        ("coho_stays", ["COHO RESIDENCE", "PG Lease Monthly Rent", "coho@okhdfcbank"]),
        ("skyview_apt", ["SKYVIEW APARTMENTS", "Society Maint Bill", "skyview@paytm"]),
    ],
    "bills_recharge": [
        ("cesc_kolkata", ["CESC ELECTRICITY", "Monthly Power Bill", "cesc@sbi"]),
        ("torrent_power", ["TORRENT POWER", "Electric Utility Bill", "torrent@okaxis"]),
        ("tikona_wifi", ["TIKONA BROADBAND", "Wifi Internet Recharge", "tikona@ybl"]),
        ("spectra_bb", ["SPECTRA FIBER", "Home Fiber Bill", "spectra@okhdfcbank"]),
        ("airtel_dth", ["AIRTEL DTH", "Digital TV Recharge", "airteldth@paytm"]),
    ],
    "shopping": [
        ("tatacliq", ["TATA CLIQ", "TataCliq Online Store", "tatacliq@okhdfcbank"]),
        ("snitch_wear", ["SNITCH APPAREL", "Mens Fashion Clothing", "snitch@ybl"]),
        ("firstcry", ["FIRSTCRY STORE", "Kids Apparel Shopping", "firstcry@okaxis"]),
        ("tanishq", ["TANISHQ JEWELLERY", "Retail Store Purchase", "tanishq@icici"]),
        ("boat_audio", ["BOAT LIFESTYLE", "Headphones Electronics", "boat@paytm"]),
    ],
    "entertainment": [
        ("funtura_park", ["FUNTURA AMUSEMENT", "Weekend Gaming Ticket", "funtura@ybl"]),
        ("sathyam_cine", ["SATHYAM CINEMAS", "Movie Show Tickets", "sathyam@okaxis"]),
        ("prasad_imax", ["PRASAD IMAX", "IMAX Cinema Ticket", "prasad@okhdfcbank"]),
        ("skyjumper", ["SKYJUMPER PARK", "Trampoline Fun Entry", "skyjump@paytm"]),
        ("f1_arcade", ["VR ARCADE ZONE", "Gaming Lounge Ticket", "vrarcade@icici"]),
    ],
    "subscriptions": [
        ("altbalaji", ["ALTBALAJI OTT", "Streaming Plan Sub", "altb@paytm"]),
        ("lionsgate_play", ["LIONSGATE PLAY", "Monthly OTT Sub", "lionsgate@ybl"]),
        ("eros_now", ["EROS NOW", "Movie Streaming Plan", "erosnow@okaxis"]),
        ("figma_pro", ["FIGMA DESIGN", "Cloud Design Sub", "figma@icici"]),
        ("nordvpn", ["NORDVPN PLAN", "VPN Annual Renewal", "nordvpn@okhdfcbank"]),
    ],
    "health": [
        ("sakra_hosp", ["SAKRA HOSPITAL", "Hospital OPD Bill", "sakra@sbi"]),
        ("apollo_diag", ["APOLLO DIAGNOSTICS", "Blood Test Checkup", "apollodiag@ybl"]),
        ("kims_hosp", ["KIMS HOSPITAL", "Doctor Consult Fee", "kims@okaxis"]),
        ("frank_ross", ["FRANK ROSS CHEMIST", "Medicine Pharmacy Bill", "frankross@paytm"]),
        ("talwalkars_gym", ["TALWALKARS GYM", "Fitness Gym Pass", "talwalkar@okhdfcbank"]),
    ],
    "education": [
        ("great_learning", ["GREAT LEARNING", "Online Program Fee", "greatlearn@icici"]),
        ("simplilearn", ["SIMPLILEARN", "Certification Course Fee", "simplilearn@ybl"]),
        ("vedantu", ["VEDANTU CLASSES", "Live Tuition Fee", "vedantu@okaxis"]),
        ("testbook", ["TESTBOOK PASS", "Exam Prep Coaching", "testbook@paytm"]),
        ("oxford_books", ["OXFORD BOOKSTORE", "Reference Textbooks", "oxbooks@okhdfcbank"]),
    ],
    "family_friends": [
        ("bua_family", ["BUA HOME", "Sent Family Home", "bua@sbi"]),
        ("nana_family", ["NANA SUPPORT", "Gift for Grandpa", "nana@ybl"]),
        ("kunal_split", ["KUNAL SHARMA", "Dinner Split Friend", "kunal@okaxis"]),
        ("rashmi_p2p", ["RASHMI NAIR", "Trip Split Shared", "rashmi@paytm"]),
        ("gopal_brother", ["GOPAL BROTHER", "Family Help Return", "gopal@okhdfcbank"]),
    ],
    "investments_savings": [
        ("motilal_mf", ["MOTILAL OSWAL MF", "Index Fund SIP Auto", "motilal@okaxis"]),
        ("kotak_mf", ["KOTAK MUTUAL FUND", "Flexicap Fund SIP", "kotakmf@okhdfcbank"]),
        ("canara_robeco", ["CANARA ROBECO MF", "ELSS Mutual Fund SIP", "canrob@sbi"]),
        ("axis_fd", ["AXIS FIXED DEPOSIT", "FD Deposit Save", "axisfd@okaxis"]),
        ("post_office_rd", ["INDIA POST RD", "Postal Saving Deposit", "postrd@sbi"]),
    ],
    "transfers": [
        ("yesbank_self", ["YESBANK SELF TRF", "Own Account Move", "yesself@okaxis"]),
        ("union_self", ["UNION BANK SELF", "Self Bank Transfer", "unionself@sbi"]),
        ("bandhan_self", ["BANDHAN OWN ACCT", "Internal Account Move", "bandself@ybl"]),
        ("slice_self_cc", ["SLICE CARD SELF", "Credit Card Own Pay", "sliceself@icici"]),
        ("mobikwik_self", ["MOBIKWIK WALLET", "Self Wallet Load", "mkwallet@paytm"]),
    ],
    "income": [
        ("cognizant_sal", ["COGNIZANT SALARY", "CTS Monthly Payroll", "cts.sal@sbi"]),
        ("capgemini_sal", ["CAPGEMINI PAYROLL", "Salary Credit Monthly", "capg.hr@icici"]),
        ("toptal_pay", ["TOPTAL PAYOUT", "Freelance Contract Cr", "toptal@okaxis"]),
        ("aicte_stipend", ["AICTE STIPEND", "Scholarship Stipend Cr", "aicte@sbi"]),
        ("techm_sal", ["TECH MAHINDRA SAL", "Monthly Salary Credit", "techm@okhdfcbank"]),
    ],
    "other": [
        ("shree_dryclean", ["SHREE DRYCLEANERS", "Iron Laundry Shop", "shreedry@ybl"]),
        ("jawed_salon", ["JAWED HABIB", "Salon Haircut Grooming", "jawed@okaxis"]),
        ("fedex_parcel", ["FEDEX COURIER", "Parcel Shipping Fee", "fedex@icici"]),
        ("gpay_misc", ["KRISHNA TRADERS", "General Vendor Misc", "krishna.t@paytm"]),
        ("rto_challan", ["PARIVAHAN CHALLAN", "Govt Vehicle Fee", "parivahan@sbi"]),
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
    "{name} - {note}",
)
_CITIES: tuple[str, ...] = ("BLR", "MUM", "DEL", "HYD", "CHN", "PUN")

_CATEGORY_NOTES: dict[str, tuple[str, ...]] = {
    "food_dining": ("lunch with team", "dinner order", "evening coffee", "breakfast tiffin"),
    "groceries": ("weekly veggies", "milk and bread", "monthly ration", "kitchen items"),
    "transport": ("office cab", "metro topup", "weekend trip", "petrol refill"),
    "rent": ("monthly rent", "flat share", "pg room due", "society maint"),
    "bills_recharge": ("monthly bill", "wifi renewal", "mobile recharge", "power utility"),
    "shopping": ("clothes order", "shoes purchase", "home item", "sale shopping"),
    "entertainment": ("weekend movie", "concert pass", "game night", "show ticket"),
    "subscriptions": ("monthly autopay", "plan renewal", "cloud storage", "ott sub"),
    "health": ("medicine bill", "clinic visit", "lab checkup", "gym renewal"),
    "education": ("course fee", "semester book", "exam form", "coaching class"),
    "family_friends": ("sent home", "trip split", "birthday gift", "dinner split"),
    "investments_savings": ("monthly sip", "save goal", "fd deposit", "index fund"),
    "transfers": ("own account", "wallet load", "card bill move", "self transfer"),
    "income": ("salary credit", "monthly stipend", "client payout", "interest credit"),
    "other": ("misc charge", "service fee", "parcel post", "local shop"),
}


@dataclass(frozen=True, slots=True)
class SyntheticSample:
    text: str
    category_slug: str
    merchant_key: str


def _render_catalog(
    catalog: dict[str, list[tuple[str, list[str]]]],
    *,
    samples_per_merchant: int,
    seed: int,
) -> list[SyntheticSample]:
    rng = random.Random(seed)  # noqa: S311 — reproducible non-crypto dataset seed
    samples: list[SyntheticSample] = []

    for category_slug in CATEGORIES:
        notes = _CATEGORY_NOTES[category_slug]
        for merchant_key, variants in catalog[category_slug]:
            for _ in range(samples_per_merchant):
                name = rng.choice(variants)
                tmpl = rng.choice(_NOISE_TEMPLATES)
                num = str(rng.randint(1000, 999999))
                city = rng.choice(_CITIES)
                note = rng.choice(notes)
                raw = tmpl.format(name=name, num=num, city=city, note=note)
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


def generate_synthetic_corpus(
    *,
    samples_per_merchant: int = 10,
    seed: int = 42,
) -> list[SyntheticSample]:
    """Generate the expanded 375-merchant train/val corpus."""
    return _render_catalog(MERCHANT_CATALOG, samples_per_merchant=samples_per_merchant, seed=seed)


def generate_fresh_unseen_test_set(
    *,
    samples_per_merchant: int = 8,
    seed: int = 999,
) -> list[SyntheticSample]:
    """Generate the completely separate 75-merchant unseen benchmark set."""
    train_keys = {mk for items in MERCHANT_CATALOG.values() for mk, _ in items}
    fresh_keys = {mk for items in FRESH_UNSEEN_CATALOG.values() for mk, _ in items}
    assert not (train_keys & fresh_keys), "Leakage between train/val and fresh unseen catalog!"
    return _render_catalog(
        FRESH_UNSEEN_CATALOG, samples_per_merchant=samples_per_merchant, seed=seed
    )


def split_train_val_by_merchant(
    samples: list[SyntheticSample],
    *,
    seed: int = 42,
) -> tuple[list[SyntheticSample], list[SyntheticSample]]:
    """Stratified 2-way split by `merchant_key` (80% train / 20% val)."""
    y = [s.category_slug for s in samples]
    groups = [s.merchant_key for s in samples]
    indices = list(range(len(samples)))

    sgkf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=seed)
    train_idx, val_idx = next(sgkf.split(indices, y, groups))
    train = [samples[i] for i in train_idx]
    val = [samples[i] for i in val_idx]

    m_tr = {s.merchant_key for s in train}
    m_val = {s.merchant_key for s in val}
    assert not (m_tr & m_val), "Merchant leakage between train and val!"
    return train, val
