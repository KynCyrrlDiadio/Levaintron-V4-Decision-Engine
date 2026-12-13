#!/usr/bin/env python3
"""
Import October 30, 2025 Physical Counts
Data recovered from terminal output
"""

from config import get_database

# Data from your terminal output
oct30_counts = {
    '510020': ('MOCK UP HOUSE BREAD WHOLE WHEAT 570G', 6),
    '510082': ('MOCK UP SIGNATURE BREAD EVERYTHING 600G', 7),
    '500103': ('MOCK UP BREAD 100 PCT WW 675G', 37),
    '510022': ('MOCK UP BREAD CINNAMON RAISIN 680G', 8),
    '510024': ('MOCK UP BREAD HONEY OAT 600G', 4),
    '500101': ('MOCK UP BREAD WHITE 570G', 18),
    '510063': ('MOCK UP ENGLISH MUFFIN SOURDOUGH 6PK', 4),
    '510064': ('MOCK UP ENGLISH MUFFIN WW 6PK', 4),
    '500105': ('MOCK UP HB ORIGINAL 12PK', 9),
    '500104': ('MOCK UP HD ORIGINAL 12PK', 4),
    '510110': ('MOCK UP LOAF NFNS PROTEIN 600G', 4),
    '510028': ('MOCK UP SANDWICH BREAD WHITE 675G', 1),
    '510029': ('MOCK UP SANDWICH WHOLE WHEAT 675G', 5),
    '500115': ('MOCK UP SIG HAMBURGER GOLD 8PK', 5),
    '510061': ('MOCK UP SIG SAUSAGE GLD 6PK', 3),
    '510090': ('MOCK UP SIGNATURE BREAD GOLD 600G', 3),
    '500114': ('MOCK UP SIGNATURE HB WHITE 8PK', 8),
    '510023': ('MOCK UP SIGNATURE SAUSAGE WHITE 6PK', 3),
    '500203': ('MOCK UP TEXAS TOAST SANDWICH WW 676G', 4),
    '500202': ('MOCK UP TEXAS TOAST SW WHITE 675G', 5),
    '500117': ('MOCK UP WG BREAD 12 GRAIN 600G', 14),
    '500116': ('MOCK UP WG BREAD ANCIENT GRAIN 600G', 21),
    '510027': ('MOCK UP WG BREAD MULTIGRAIN 600G', 6),
    '500107': ('MOCK UP BREAD CANADA RYE 500G', 14),
    '500111': ('MOCK UP BREAD RYE 900G', 13),
    '510053': ('MOCK UP BREAD ORGANIC MG 680G', 7),
    '510032': ('MOCK UP BREAD SEEDED OAT 615G', 9),
    '510034': ('MOCK UP SMALL LOAF 430G', 1),
    '500302': ('MOCK UP BREAD CRANBERRY PUMPKIN 454G', 8),
    '510051': ('MOCK UP BREAD SUPERGRAIN CHIA 454G', 3),
    '500301': ('MOCK UP SOURDOUGH RYE MG 550G', 7),
    '510049': ('MOCK UP CHEESE CHILI 280G I12', 1),
    '510038': ('MOCK UP MILLE FEUILLES F6', 1),
    '510042': ('MOCK UP CREAM ROUNDS F6', 1),
    '510040': ('MOCK UP FLAKY PASTRY 3 FRUITS F6', 2),
    '500102': ('MOCK UP BREAD WHITE 510G', 1),
}


def main():
    print("=" * 70)
    print("📥 IMPORTING OCTOBER 30, 2025 PHYSICAL COUNTS")
    print("=" * 70)

    db = get_database()
    store_id = '70012004'  # Market Demo

    print(f"\nImporting {len(oct30_counts)} products...")

    total_units = 0
    success_count = 0

    for product_id, (product_name, quantity) in oct30_counts.items():
        count_id = db.insert_physical_count(
            product_id=product_id,
            store_id=store_id,
            quantity=quantity,
            count_date='2025-10-30',
            count_method='manual',
            notes='Recovered from terminal output - Oct 30, 2025'
        )

        if count_id:
            success_count += 1
            total_units += quantity
            if success_count <= 10 or success_count % 10 == 0:
                print(f"  ✅ [{success_count}/{len(oct30_counts)}] {product_name}: {quantity} units")

    print(f"\n{'=' * 70}")
    print(f"✅ IMPORT COMPLETE!")
    print(f"{'=' * 70}")
    print(f"Products imported: {success_count}/{len(oct30_counts)}")
    print(f"Total units: {total_units}")
    print(f"Date: October 30, 2025")
    print(f"Store: MARKET DEMO ({store_id})")
    print(f"\nRun: python3 view_inventory.py to see your inventory!")
    print("=" * 70)

    db.close()


if __name__ == "__main__":
    main()
