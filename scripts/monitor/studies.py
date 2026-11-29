"""Exact identifiers and supplementary discovery terms for the three measurement cases."""

PRIMARY = "2026/0265(COD)"
CONTROL = "2021/0106(COD)"
CUSTOMS = "2023/0156(COD)"
STUDIES = {
    CUSTOMS: (
        "52023PC0258",
        ["2023/0156(COD)", "COM(2023) 258"],
        [
            "Working Party on Customs Union",
            "Coreper 2 - Permanent",
            "Coreper II",
            "Economic and Financial Affairs Council",
        ],
    ),
    PRIMARY: (
        "52026PC0590",
        ["Public Procurement Act", "public contracts and concessions"],
        [
            "public procurement",
            "public procurment",
            "Coreper I",
            "Coreper 1 - Permanent",
            "Coreper 2 - Permanent",
            "Competitiveness Council (Internal market",
        ],
    ),
    CONTROL: ("52021PC0206", ["Artificial Intelligence Act"], []),
}
