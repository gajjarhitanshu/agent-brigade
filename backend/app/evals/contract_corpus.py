"""Synthetic contracts and policies for the contract_qa evaluation. Everything is invented (nothing downloaded,
no real parties). Facts are chosen so a correct answer proves retrieval, and some clauses are deliberately MISSING
(no indemnity, no data protection, no non-compete) to test that the system says "not found" instead of inventing."""
from pathlib import Path

import pymupdf

CSS = "body{font-family:sans-serif;font-size:12pt;line-height:1.35} p{margin:0 0 9pt 0} h1{font-size:17pt;margin:0 0 12pt 0} h2{font-size:13pt;margin:14pt 0 6pt 0}"


def _doc(title: str, intro: str, sections: list[tuple[str, list[str]]]) -> str:
    html = f"<h1>{title}</h1><p>{intro}</p>"
    for heading, clauses in sections:
        html += f"<h2>{heading}</h2>" + "".join(f"<p>{c}</p>" for c in clauses)
    return html


MSA = _doc("MASTER SERVICES AGREEMENT",
           "This Master Services Agreement is made between Northwind Analytics Ltd (the &quot;Supplier&quot;) and Fabrikam Retail GmbH (the &quot;Customer&quot;), effective 1 March 2025.",
           [("1. Definitions", ['1.1 "Services" means the data analytics services described in the Order Form.',
                                '1.2 "Business Day" means a day other than a Saturday, Sunday or public holiday in Munich.',
                                '1.3 "Confidential Information" means all non-public information disclosed by one party to the other in connection with this Agreement.']),
            ("2. Term and Renewal", ["2.1 This Agreement begins on 1 March 2025 and continues for an initial term of 24 months, ending on 28 February 2027.",
                                     "2.2 Unless either party gives written notice of non-renewal at least 90 days before the end of the then-current term, this Agreement renews automatically for successive renewal terms of 12 months each."]),
            ("3. Fees and Payment", ["3.1 The Customer shall pay the Supplier a monthly fee of EUR 4,800 for the Services.",
                                     "3.2 Invoices are payable within 30 days of the invoice date.",
                                     "3.3 Late payments bear interest at 1.5% per month until paid in full.",
                                     "3.4 The Supplier may increase the monthly fee once in each contract year by up to 5% by giving the Customer at least 60 days' written notice."]),
            ("4. Confidentiality", ["4.1 Each party shall keep the other party's Confidential Information secret and use it only to perform this Agreement.",
                                    "4.2 These obligations continue for 5 years after this Agreement ends."]),
            ("5. Limitation of Liability", ["5.1 The Supplier's total liability arising under or in connection with this Agreement shall not exceed the fees paid by the Customer in the 12 months before the claim arose.",
                                            "5.2 Neither party is liable to the other for any indirect or consequential loss."]),
            ("6. Termination", ["6.1 Either party may terminate this Agreement for convenience by giving 60 days' written notice, but not before the first 12 months have ended.",
                                "6.2 Either party may terminate this Agreement immediately by written notice if the other party commits a material breach and fails to remedy it within 30 days of receiving written notice of the breach.",
                                "6.3 On termination the Supplier shall return all Customer data within 14 days."]),
            ("7. Governing Law", ["7.1 This Agreement is governed by the laws of Germany.",
                                  "7.2 The courts of Munich have exclusive jurisdiction over any dispute arising from this Agreement."]),
            ("8. Notices", ["8.1 Notices must be in writing and sent by registered post or by email to the addresses stated in the Order Form."])])

NDA = _doc("MUTUAL NON-DISCLOSURE AGREEMENT",
           "This Mutual Non-Disclosure Agreement is made between Contoso Ventures Inc and Tailspin Labs LLC, effective 15 June 2025.",
           [("1. Purpose", ['1.1 The parties wish to evaluate a possible joint product (the "Purpose") and will share Confidential Information for that Purpose only.']),
            ("2. Confidential Information", ['2.1 "Confidential Information" means non-public information disclosed by a party, in writing, orally or electronically, that is marked confidential or would reasonably be understood to be confidential.',
                                             "2.2 Confidential Information does not include information that is public, independently developed, or lawfully received from a third party without restriction."]),
            ("3. Obligations", ["3.1 The receiving party shall use Confidential Information only for the Purpose.",
                                "3.2 The receiving party may disclose Confidential Information only to employees and advisers who need to know it and are bound by equivalent confidentiality duties."]),
            ("4. Term", ["4.1 This Agreement remains in force for 3 years from 15 June 2025.",
                         "4.2 The confidentiality obligations in clause 3 survive for 7 years after this Agreement expires."]),
            ("5. Return of Materials", ["5.1 Within 10 days of a written request, the receiving party shall return or destroy all Confidential Information and confirm this in writing."]),
            ("6. Remedies", ["6.1 Each party acknowledges that a breach may cause irreparable harm and that the other party may seek injunctive relief in addition to any other remedy."]),
            ("7. Governing Law", ["7.1 This Agreement is governed by the laws of the State of New York."])])

HANDBOOK = _doc("EMPLOYEE POLICY HANDBOOK",
                "Adatum Corp employee policies, effective 1 January 2025.",
                [("1. Annual Leave", ["1.1 Full-time employees receive 28 days of paid annual leave per calendar year.",
                                      "1.2 Up to 5 unused days may be carried over and must be taken by 31 March of the following year."]),
                 ("2. Sick Leave", ["2.1 Employees receive full pay for the first 10 days of sick leave in a calendar year and 60% of pay for further days, up to a maximum of 60 days."]),
                 ("3. Remote Work", ["3.1 Employees may work remotely for up to 2 days per week with the approval of their line manager.",
                                     "3.2 Remote work must take place within the country of employment unless the People team agrees otherwise in writing."]),
                 ("4. Expenses", ["4.1 Expense claims must be submitted within 45 days of the expense.",
                                  "4.2 Any single expense above EUR 250 requires prior written approval from a line manager."]),
                 ("5. Resignation", ["5.1 During the probation period of 6 months, an employee must give 1 month's notice of resignation.",
                                     "5.2 After probation, the notice period is 3 months."]),
                 ("6. Changes to this Handbook", ["6.1 Adatum may change this Handbook by giving employees at least 30 days' written notice."])])

CONTRACTS = {"northwind_msa.pdf": MSA, "contoso_tailspin_nda.pdf": NDA, "adatum_handbook.pdf": HANDBOOK}


def _render(html: str, path: Path) -> None:
    story = pymupdf.Story(html=html, user_css=CSS)
    writer = pymupdf.DocumentWriter(str(path))
    more = 1
    while more:
        dev = writer.begin_page(pymupdf.paper_rect("a4"))
        more, _ = story.place(pymupdf.Rect(56, 64, 540, 780))
        story.draw(dev)
        writer.end_page()
    writer.close()


def write_contracts(out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, html in CONTRACTS.items():
        _render(html, out_dir / name)
        paths.append(out_dir / name)
    return paths


# expect: every inner list is a group of acceptable alternatives; one from each group must appear in the answer.
# not_found: the documents genuinely do not contain the answer; the right behaviour is to say so.
CONTRACT_QUESTIONS = [
    {"q": "How many days' written notice is needed to terminate the Northwind services agreement for convenience, and from when is that allowed?",
     "expect": [["60 days"], ["12 months", "first year", "first 12 months"]], "docs": ["northwind_msa.pdf"]},
    {"q": "What is the total of the monthly fees payable over the whole initial term of the Northwind services agreement, assuming no increases?",
     "expect": [["115,200", "115200", "115 200"]], "docs": ["northwind_msa.pdf"]},
    {"q": "By what date must the Customer give notice of non-renewal to stop the Northwind services agreement from renewing automatically?",
     "expect": [["30 november 2026", "2026-11-30", "november 30, 2026", "30/11/2026"]], "docs": ["northwind_msa.pdf"]},
    {"q": "Which lasts longer after the agreement ends: the confidentiality obligations in the Northwind services agreement or in the Contoso Tailspin NDA?",
     "expect": [["7 years"], ["5 years"]], "docs": ["northwind_msa.pdf", "contoso_tailspin_nda.pdf"]},
    {"q": "How many days per week may Adatum employees work remotely, and who must approve it?",
     "expect": [["2 days", "two days"], ["manager"]], "docs": ["adatum_handbook.pdf"]},
    {"q": "Does the Northwind services agreement contain an indemnity clause?",
     "expect": [], "docs": [], "not_found": True},
    {"q": "What is the non-compete period in the Adatum employee handbook?",
     "expect": [], "docs": [], "not_found": True},
    {"q": "What is the Supplier's maximum liability under the Northwind services agreement, and are indirect losses excluded?",
     "expect": [["12 months"], ["indirect"]], "docs": ["northwind_msa.pdf"]},
]


if __name__ == "__main__":
    import sys

    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / "samples" / "contracts"
    for p in write_contracts(out):
        print(p)
