"""Synthetic sample documents (invented facts, generated locally; nothing is downloaded).
Each has facts only that document contains, so a correct answer proves retrieval worked."""
from pathlib import Path

import pymupdf

SAMPLES: dict[str, list[str]] = {
    "harbor_annual_report.pdf": [
        ("Harbor Foods Annual Report 2025\n\nFinancial results. Harbor Foods reported revenue of 482 million euros "
        "in 2025, an increase of 12% compared with 430 million euros in 2024. Net profit was 51 million euros. "
        "The company employed 3,200 people at the end of the year. Chief Executive Maria Lindqvist described the "
        "result as the strongest in the company's history."),
        ("Strategy and risks. In 2026 Harbor Foods will expand into Poland and Portugal, opening two distribution "
        "centres in each country. The board identified supply chain disruption and currency fluctuation as the "
        "two main risks to the plan. A dividend of 0.80 euros per share was proposed."),
    ],
    "aurora_handbook.pdf": [
        ("Aurora Software Employee Handbook\n\nLeave. Every Aurora employee receives 25 days of paid annual leave "
        "in addition to public holidays. Unused leave of up to five days may be carried over to the next year."),
        ("Working arrangements. Employees may work remotely up to 3 days per week with manager agreement. New "
        "employees serve a probation period of 6 months. Expense claims must be submitted within 30 days of the "
        "purchase. Each employee has a learning budget of 1,500 euros per year."),
    ],
    "nimbus_manual.pdf": [
        ("Nimbus X2 Air Purifier - User Manual\n\nMaintenance. The HEPA filter must be replaced every 6 months, or "
        "sooner if the filter indicator turns red. The Nimbus X2 covers rooms up to 45 square metres. In sleep "
        "mode the purifier runs at 28 dB."),
        ("Troubleshooting and warranty. Error code E3 means the fan is blocked; switch the unit off and remove any "
        "obstruction. The Nimbus X2 connects to Wi-Fi on the 2.4 GHz band only; 5 GHz is not supported. The "
        "product carries a warranty of 24 months from the date of purchase."),
    ],
}

QUESTIONS = [
    {"q": "What was Harbor Foods' revenue in 2025 and how much did it grow compared with 2024?",
     "expect": ["482", "12%"], "doc": "harbor_annual_report.pdf"},
    {"q": "Which new countries is Harbor Foods expanding into in 2026?",
     "expect": ["Poland", "Portugal"], "doc": "harbor_annual_report.pdf"},
    {"q": "How many days of paid leave do Aurora employees get, and how many days per week may they work remotely?",
     "expect": ["25", "3"], "doc": "aurora_handbook.pdf"},
    {"q": "How often must the Nimbus X2 filter be replaced, and what does error code E3 mean?",
     "expect": ["6 months", "fan"], "doc": "nimbus_manual.pdf"},
    {"q": "What is the warranty period of the Nimbus X2 and which Wi-Fi band does it support?",
     "expect": ["24 months", "2.4"], "doc": "nimbus_manual.pdf"},
]


def write_samples(out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, pages in SAMPLES.items():
        doc = pymupdf.open()
        for text in pages:
            page = doc.new_page()
            if page.insert_textbox(pymupdf.Rect(60, 60, 535, 780), text, fontsize=12) < 0:
                raise ValueError(f"sample text overflows the page in {name}")
        path = out_dir / name
        doc.save(path)
        paths.append(path)
    return paths


if __name__ == "__main__":
    from app.config import ROOT
    for p in write_samples(ROOT / "backend" / "samples"):
        print(p)
