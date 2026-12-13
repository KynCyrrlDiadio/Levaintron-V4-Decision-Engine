#!/usr/bin/env python3
"""
Add Sales Predictions
Import year-over-year sales data from Market Demo
"""

from config import get_database
from datetime import datetime, timedelta
import csv


def add_predictions_interactive():
    """Add sales predictions from Market Demo historical data"""

    print("=" * 70)
    print("📈 SALES PREDICTIONS - YEAR-OVER-YEAR DATA")
    print("=" * 70)

    db = get_database()
    store_id = '70012004'  # Market Demo

    print("\nMarketDemo provides sales predictions based on last year's data.")
    print("For example: Nov 2, 2024 sold 8 units → predict Nov 2, 2025 = 8 units")

    print("\n" + "=" * 70)
    print("How would you like to import predictions?")
    print("=" * 70)
    print("1. Manual entry (enter dates and quantities)")
    print("2. CSV import (upload a CSV file)")
    print("3. Sample data (use example predictions for testing)")

    choice = input("\nSelect option (1/2/3): ").strip()

    if choice == '1':
        manual_entry(db, store_id)
    elif choice == '2':
        csv_import(db, store_id)
    elif choice == '3':
        sample_data(db, store_id)
    else:
        print("❌ Invalid choice")

    db.close()


def manual_entry(db, store_id):
    """Manual entry of predictions"""
    print("\n📝 Manual Prediction Entry")
    print("Enter 'done' when finished\n")

    # Get products
    db.cursor.execute('SELECT product_id, product_name FROM products')
    products = {row['product_id']: row['product_name'] for row in db.cursor.fetchall()}

    while True:
        product_id = input("\nProduct ID (or 'done'): ").strip()
        if product_id.lower() == 'done':
            break

        if product_id not in products:
            print(f"❌ Product {product_id} not found")
            continue

        print(f"Product: {products[product_id]}")

        historical_date = input("Historical date (YYYY-MM-DD, e.g., 2024-11-02): ").strip()
        predicted_date = input("Predicted date (YYYY-MM-DD, e.g., 2025-11-02): ").strip()
        quantity = int(input("Predicted sales quantity: ").strip())

        pred_id = db.record_sales_prediction(
            product_id=product_id,
            store_id=store_id,
            historical_date=historical_date,
            predicted_date=predicted_date,
            predicted_quantity=quantity
        )

        if pred_id:
            print(f"✅ Prediction saved: {quantity} units on {predicted_date}")


def csv_import(db, store_id):
    """Import from CSV file"""
    print("\n📄 CSV Import")
    print("\nExpected CSV format:")
    print("product_id,historical_date,predicted_date,quantity")
    print("500103,2024-11-02,2025-11-02,8")
    print("510077,2024-11-02,2025-11-02,12")

    csv_path = input("\nEnter CSV file path: ").strip()

    try:
        with open(csv_path, 'r') as f:
            reader = csv.DictReader(f)
            count = 0
            for row in reader:
                pred_id = db.record_sales_prediction(
                    product_id=row['product_id'],
                    store_id=store_id,
                    historical_date=row['historical_date'],
                    predicted_date=row['predicted_date'],
                    predicted_quantity=int(row['quantity'])
                )
                if pred_id:
                    count += 1

        print(f"\n✅ Imported {count} predictions from CSV")
    except Exception as e:
        print(f"❌ Error importing CSV: {e}")


def sample_data(db, store_id):
    """Create sample predictions for testing"""
    print("\n🧪 Creating sample predictions...")

    # Sample: 7 days of predictions starting from today
    base_date = datetime.now()

    predictions = [
        {'product_id': '500103', 'daily_sales': 8},  # Sandwich Bread
        {'product_id': '510077', 'daily_sales': 6},  # Bagels
        {'product_id': '500109', 'daily_sales': 5},  # English Muffins
    ]

    count = 0
    for days_ahead in range(7):  # Next 7 days
        predicted_date = (base_date + timedelta(days=days_ahead)).strftime('%Y-%m-%d')
        historical_date = (base_date.replace(year=base_date.year - 1) + timedelta(days=days_ahead)).strftime('%Y-%m-%d')

        for pred in predictions:
            pred_id = db.record_sales_prediction(
                product_id=pred['product_id'],
                store_id=store_id,
                historical_date=historical_date,
                predicted_date=predicted_date,
                predicted_quantity=pred['daily_sales']
            )
            if pred_id:
                count += 1

    print(f"\n✅ Created {count} sample predictions (7 days × 3 products)")
    print("\nSample predictions:")
    for pred in predictions:
        print(f"  {pred['product_id']}: {pred['daily_sales']} units/day")


if __name__ == "__main__":
    add_predictions_interactive()
