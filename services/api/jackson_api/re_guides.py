"""ADR-192: Pennsylvania county source guides: where each county publishes sheriff sales,
tax sales, legal notices (foreclosure, lis pendens, estates), property and deed records
and court dockets, with the next click.

Every entry was found on an official county, court or state page (or palegalads.org, the
county legal journals' own notice site) in December 2026. They were found through search
results; the build sandbox couldn't open the county sites directly. Each guide therefore
says "confirm on the page", and anything not confirmed is left out rather than guessed.

Sale days, deposits and sites change. Akeem checks the linked page before acting.
Jackson never bids, registers or pays.
"""

CHECKED = "December 2026"
CONFIRM = ("Found on the official page in December 2026. Rules and dates change: confirm "
           "on the page before you act.")

GUIDES = [
    {"county": "Philadelphia",
     "sheriff": {"url": "https://phillysheriff.com/real-estate/conditions-of-sale-mortgage/",
                 "format": "Online, Bid4Assets",
                 "cadence": "Mortgage foreclosure sale the 1st Tuesday of each month, "
                            "10 a.m.; tax sales also monthly",
                 "deposit": "$10,000 (mortgage) or $1,500 (tax) plus a $35 fee, counted "
                            "toward the 10% down payment; balance about 15 days after",
                 "next": "Open the Sheriff's property listing "
                         "(phillysheriff.com/property-listing/) for the month's sale."},
     "tax": "https://phillysheriff.com/real-estate/conditions-of-sale-for-tax-sales/",
     "notices": {"name": "The Legal Intelligencer (sheriff-sale ads)", "url": None},
     "wills": "https://www.phila.gov/departments/register-of-wills/",
     "assessment": "https://property.phila.gov/",
     "dockets": "https://fjdefile.phila.gov/",
     "code": "https://opendataphilly.org/datasets/licenses-and-inspections-code-violations/",
     "free": "Property search and code violations are free. Docket search shows a $5 "
             "convenience fee at checkout."},
    {"county": "Allegheny",
     "sheriff": {"url": "https://sheriffalleghenycounty.com/real-estate/",
                 "format": "Virtual sale (livestream); register in advance",
                 "cadence": "1st Monday of each month, 9 a.m.",
                 "deposit": "10% of the bid, due the day after; balance by 10 a.m. the "
                            "following Monday",
                 "next": "Real Estate page, then the month's sale list PDF."},
     "tax": "https://www.pittsburghpa.gov/City-Government/Finance-Budget/Real-Estate",
     "tax_note": "No county Tax Claim Bureau. The Sheriff runs tax sheriff sales; the City "
                 "of Pittsburgh runs its own Treasurer's sales.",
     "notices": {"name": "Pittsburgh Legal Journal", "url": None},
     "wills": "https://www.alleghenycounty.us/Government/Court-Related/Wills-and-Orphans/"
              "Resources",
     "assessment": "https://realestate.alleghenycounty.us/search",
     "recorder": "https://www.alleghenycounty.us/Government/Records/Land-Records",
     "dockets": "https://dcr.alleghenycounty.us/",
     "code": "https://data.wprdc.org/dataset/pittsburgh-pli-violations-report",
     "free": "Property search is free by address; owner-name search and deeds are paid."},
    {"county": "Montgomery",
     "sheriff": {"url": "https://www.montgomerycountypa.gov/1374/Real-Estate-Sale-Dates",
                 "format": "Online, Bid4Assets", "cadence": "Usually the last Wednesday "
                 "of the month", "deposit": "$10,035 single deposit (incl. $35 fee)",
                 "next": "Sale Dates page, then the Sheriff Sale Report PDF, or the "
                         "county's Bid4Assets page."},
     "tax": "https://www.montgomerycountypa.gov/departments/tax-claim-bureau/tax-sales",
     "notices": {"name": "Montgomery County Law Reporter", "url": None},
     "wills": "https://www.montgomerycountypa.gov/departments/register-wills-clerk-orphans-"
              "court/probate",
     "assessment": "https://www.montgomerycountypa.gov/departments/board-assessment-appeals/"
                   "property-records-property-information",
     "recorder": "https://www.montgomerycountypa.gov/departments/recorder-deeds/public-"
                 "access-system",
     "dockets": "https://www.montgomerycountypa.gov/departments/prothonotary/civil-viewer"
                "case-search",
     "free": "Property records free (no owner search). Deeds paid. Docket entries paid."},
    {"county": "Bucks",
     "sheriff": {"url": "https://www.buckscounty.gov/1977/Sheriff-Sales-Listings",
                 "format": "In person, Administration Building, Doylestown",
                 "cadence": "2nd Friday of each month, 11 a.m.",
                 "deposit": "10% of the high bid at the sale (cash or certified check); "
                            "balance in 10 days",
                 "next": "Sheriff Sales Listings, then the dated list PDF."},
     "tax": "https://www.buckscounty.gov/1955/Upset-and-Judicial-Sales",
     "notices": {"name": "Bucks County Law Reporter", "url": None},
     "assessment": "https://www.buckscounty.gov/601/Property-Records",
     "dockets": "https://www.buckscounty.gov/1215/Docket-Lookup-Information",
     "free": "Deeds through LANDEX are paid."},
    {"county": "Delaware",
     "sheriff": {"url": "https://www.delcopa.gov/sheriff/real-estate",
                 "format": "In person, Government Center, Media",
                 "cadence": "3rd Friday of each month, 11 a.m.",
                 "deposit": "Hand money by certified or bank check at the sale (no cash); "
                            "balance in 10 days",
                 "next": "Sheriff, then Real Estate (Sheriff Sale), then the list PDF."},
     "tax": "https://delcopa.gov/treasurer/upsetsales",
     "notices": {"name": "Delaware County Legal Journal", "url": None},
     "wills": "https://www.delcopa.gov/row/online",
     "assessment": "https://www.delcopa.gov/publicaccess",
     "recorder": "https://www.delcopa.gov/recorder-deeds/public-access-sites",
     "dockets": "https://www.delcopa.gov/publicaccess",
     "free": "Estate search free (no images). Deed copies $0.50 a page."},
    {"county": "Chester",
     "sheriff": {"url": "https://www.chesco.org/faq.aspx?TID=56",
                 "format": "Online, Bid4Assets",
                 "cadence": "3rd Thursday, January to November, 11 a.m. (no December sale)",
                 "deposit": "$10,000 + $35, register 7 days before; 10% + 1.5% buyer's "
                            "premium on sale day; balance in 21 days",
                 "next": "The month's 'Sheriff Sales' PDF in the county Document Center."},
     "tax": "https://www.chesco.org/162/Tax-Claim-Bureau",
     "notices": {"name": "Chester County Law Reporter", "url": None},
     "wills": "https://www.chesco.org/168/Register-of-Wills-Orphans-Court",
     "recorder": "https://www.chesco.org/169/Recorder-of-Deeds",
     "dockets": "https://epin.chesco.org/EPIN/",
     "free": "Dockets online are fee-based; free at the Prothonotary office and libraries."},
    {"county": "Lancaster",
     "sheriff": {"url": "https://co.lancaster.pa.us/1292/REAL-ESTATE-UNIT",
                 "format": "Online, RealAuction (lancaster.pa.realforeclose.com)",
                 "cadence": "Last Wednesday, every other month",
                 "deposit": "10% of your estimated high bid by wire or ACH before the sale; "
                            "balance in 30 days; $250 per parcel",
                 "next": "Real Estate Unit page, then the year's sale schedule."},
     "tax": "https://lancastercountypa.gov/2694/Tax-Claim-Bureau",
     "notices": {"name": "Lancaster Law Review",
                 "url": "https://www.palegalads.org/legal-ads/lancaster-county"},
     "wills": "https://co.lancaster.pa.us/454/Public-Records",
     "free": "Deed search as guest is free (Public Records page)."},
    {"county": "Dauphin",
     "sheriff": {"url": "https://www.dauphincounty.gov/government/publicly-elected-"
                        "officials/sheriff/sheriff-real-estate-sales",
                 "format": "In person, Administration Building",
                 "cadence": "Quarterly Thursdays, 10 a.m., with continued sales between",
                 "deposit": "Full payment by 2 p.m. on sale day (not a 10% deposit)",
                 "next": "The sale listing at sheriffportal.dauphinc.org/salelisting."},
     "tax": "https://www.dauphincounty.gov/government/support-services/property-taxes/"
            "tax-claim/repository-sale",
     "notices": {"name": "Dauphin County Reporter", "url": None},
     "wills": "https://www.dauphincounty.gov/government/publicly-elected-officials/"
              "register-of-wills-clerk-of-orphans-court",
     "recorder": "https://deeds.dauphincounty.gov/AcclaimWeb"},
    {"county": "Berks",
     "sheriff": {"url": "https://www.berkspa.gov/departments/sheriff/real-estate-executions",
                 "format": "Online, RealAuction", "cadence": "Monthly, mostly Fridays, "
                 "10 a.m.", "deposit": "To RealAuction at least 7 days before; at least "
                 "10% down; balance in 10 days; $250 per parcel",
                 "next": "Real Estate Executions page, then the sale schedule."},
     "tax": "https://www.berkspa.gov/departments/tax-claim-bureau/tax-sale-information",
     "notices": {"name": "Berks County Law Journal", "url": None},
     "assessment": "https://propertyrecords.berkspa.gov/",
     "recorder": "https://www.berkspa.gov/departments/recorder-of-deeds"},
    {"county": "Lehigh",
     "sheriff": {"url": "https://www.lehighcounty.org/Departments/Sheriffs-Office/Sale-List",
                 "format": "In person, Courthouse", "cadence": "4th Friday of each month, "
                 "10 a.m.", "deposit": "10% by certified or cashier's check at once; "
                 "balance in 30 days", "next": "Sheriff's Office, then Sale List."},
     "notices": {"name": "Lehigh Law Journal",
                 "url": "https://www.palegalads.org/legal-ads/lehigh-county"},
     "assessment": "https://home.lehighcounty.org/ORA.UI/Public/PropertySearch",
     "recorder": "https://www.lehighcounty.org/Departments/Clerk-of-Judicial-Records/"
                 "Recorder-of-Deeds/Records-Search",
     "free": "Deed search free; viewing images paid."},
    {"county": "Northampton",
     "sheriff": {"url": "https://norcopa.gov/sheriff-department-sales",
                 "format": "In person, Council Chambers", "cadence": "Monthly, Friday of "
                 "the first full week, 10 a.m.", "deposit": "The greater of 10% or the "
                 "Sheriff's costs; balance in 21 days",
                 "next": "Sheriff's Department Sales, then the sales list link."},
     "tax": "https://www.norcopa.gov/judicial-upset-sale",
     "notices": {"name": "Northampton County Reporter",
                 "url": "https://www.palegalads.org/legal-ads/northampton-county"},
     "wills": "https://www.norcopa.gov/register-of-wills-and-orphans-court",
     "recorder": "https://norcopa.gov/recorder-of-deeds"},
    {"county": "York",
     "sheriff": {"url": "https://yorkcountypa.gov/999/See-the-Sheriffs-Sale-Listings",
                 "format": "Online, RealForeclose (york.pa.realforeclose.com)",
                 "cadence": "Monthly, 1st Monday",
                 "next": "See the Sheriff's Sale Listings, then each property's poster."},
     "notices": {"name": "York Legal Record", "url": None},
     "wills": "https://yorkcountypa.gov/932/Search-Estate-Records",
     "assessment": "https://assessmentpublic.yorkcountypa.gov/",
     "recorder": "https://yorkcountypa.gov/539/Recorder-of-Deeds",
     "free": "IQS guest deed search free; Landex paid."},
    {"county": "Cumberland",
     "sheriff": {"url": "https://sheriff.cumberlandcountypa.gov/Sheriff.SaleListing/"
                        "PropertySales",
                 "format": "In person, Courthouse", "cadence": "Quarterly (March, June, "
                 "September, December), 10 a.m., plus monthly continued sales",
                 "next": "Sale Listings, filter by date, then each case's handbill."},
     "tax": "https://www.cumberlandcountypa.gov/3282/Tax-Claims-Forms-and-Resources",
     "notices": {"name": "Cumberland Law Journal", "url": None},
     "wills": "https://www.cumberlandcountypa.gov/125/Register-of-Wills",
     "assessment": "https://www.cumberlandcountypa.gov/3429/Property-Assessment-Tools-"
                   "Services",
     "recorder": "https://www.cumberlandcountypa.gov/123/Recorder-of-Deeds",
     "dockets": "https://www.cumberlandcountypa.gov/2675/Public-Records-Documents"},
    {"county": "Luzerne",
     "sheriff": {"url": "https://www.luzernecounty.org/544/Sheriff-Sales",
                 "format": "In person, Courthouse", "cadence": "1st Friday, every other "
                 "month, 10:30 a.m.", "deposit": "10% by noon on sale day; balance in 10 "
                 "days", "next": "Sheriff Sales page, then the posters."},
     "notices": {"name": "Luzerne Legal Register",
                 "url": "https://www.palegalads.org/legal-ads/luzerne-county"},
     "wills": "https://www.luzernecounty.org/614/Register-of-Wills",
     "assessment": "https://www.luzernecounty.org/1331/GISMapping-Portals",
     "recorder": "https://www.luzernecounty.org/607/Recorder-of-Deeds"},
    {"county": "Lackawanna",
     "sheriff": {"url": "https://www.lackawannacounty.org/government/elected_officials/"
                        "sheriff/sheriff_sales.php",
                 "format": "In person, Courthouse, Scranton", "cadence": "About monthly, "
                 "10 a.m.", "deposit": "10% when bidding; balance by 2 p.m. the same day",
                 "next": "Sheriff Sales page, then the sale-date list."},
     "tax": "https://www.lackawannacounty.org/government/departments/tax_claim/",
     "notices": {"name": "Lackawanna Jurist",
                 "url": "https://www.palegalads.org/legal-ads/lackawanna-county"},
     "wills": "https://www.lackawannacounty.org/government/elected_officials/"
              "register_of_wills/index.php",
     "assessment": "https://lcao.lackawannacounty.org/",
     "recorder": "https://www.lackawannacounty.org/government/elected_officials/"
                 "recorder_of_deeds/index.php"},
    {"county": "Westmoreland",
     "sheriff": {"url": "https://www.westmorelandcountypa.gov/357/Sheriff-Sales",
                 "format": "In person, Greensburg", "cadence": "Monthly except December, "
                 "9 a.m.", "deposit": "10% at the sale; balance in 10 days; $250 fee",
                 "next": "Sheriff Sales page, then the schedule."},
     "tax": "https://www.westmorelandcountypa.gov/QuickLinks.aspx?CID=462",
     "notices": {"name": "Westmoreland Law Journal",
                 "url": "https://www.palegalads.org/legal-ads/westmoreland-county"},
     "assessment": "https://realproperty.westmorelandcountypa.gov/EGSWM/RPSearch.do",
     "recorder": "https://deeds.westmorelandcountypa.gov/paxworld/",
     "dockets": "https://prothonotary.westmorelandcountypa.gov/ijems/",
     "free": "Docket search free; images paid."},
    {"county": "Erie",
     "sheriff": {"url": "https://public.eriecountypa.gov/sheriffsalelisting/",
                 "format": "In person, Courthouse", "cadence": "Monthly except December, "
                 "Friday 10 a.m.", "next": "The Sheriff Sale Listing page."},
     "tax": "https://eriecountypa.gov/departments/tax-claim-and-revenue/tax-sales/",
     "notices": {"name": "Erie County Legal Journal",
                 "url": "https://www.palegalads.org/legal-ads/erie-county"},
     "assessment": "https://public.eriecountypa.gov/property-tax-records/property-records/"
                   "property-tax-search.aspx",
     "recorder": "https://eriecountypa.gov/departments/clerk-of-records/recorder-of-deeds-"
                 "land-records/"},
]

STATEWIDE = [
    {"what": "Every county's legal newspapers and legal journal (where foreclosure, lis "
             "pendens and estate notices run)",
     "url": "https://www.pa.gov/agencies/dos/resources/business-resources/geographical-"
            "listing-of-legal-publications1"},
    {"what": "County legal journals' notice search (free, by county)",
     "url": "https://www.palegalads.org/"},
    {"what": "Realty transfer tax (state 1%; local rates vary)",
     "url": "https://www.pa.gov/agencies/revenue/resources/tax-types-and-information/"
            "realty-transfer-tax"},
    {"what": "Act 52 of 2024: a license is needed to market or assign a contract "
             "(wholesaling), effective January 4, 2025",
     "url": "https://www.palegis.us/statutes/unconsolidated/law-information?sessYr=2024&"
            "sessInd=0&actNum=52"},
]
OTHER = ("Counties not listed yet: search '[county] County PA sheriff sale' and use only "
         "the county's own site (.gov, .org or the sheriff's site). Add it to the hub as "
         "you find it.")


def guides() -> dict:
    return {"counties": GUIDES, "statewide": STATEWIDE, "other": OTHER,
            "checked": CHECKED, "confirm": CONFIRM}
