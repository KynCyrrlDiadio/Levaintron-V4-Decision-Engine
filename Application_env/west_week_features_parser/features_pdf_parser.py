#!/usr/bin/env python3
"""
Local Catalog Parser - Privacy-First PDF Parsing
Uses local Qwen (Ollama) to parse sensitive catalog PDFs
Saves sanitized data to JSON for Groq to use for ordering
"""

import pdfplumber
import ollama
import json
import re
import sys
from datetime import datetime
from pathlib import Path


def extract_pdf_data(pdf_path):
    """Extract raw data from PDF"""
    print(f"📄 Extracting data from: {pdf_path}")

    all_rows = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            tables = page.extract_tables()
            if tables:
                for table in tables:
                    all_rows.extend(table)

    print(f"✅ Extracted {len(all_rows)} rows from PDF")
    return all_rows


def batch_rows(rows, batch_size=15):
    """Split rows into batches for processing"""
    for i in range(0, len(rows), batch_size):
        yield rows[i:i + batch_size]


def parse_batch_with_qwen(batch, batch_num, total_batches):
    """Parse a batch of rows with local Qwen (private)"""
    print(f"\n🐌 Qwen processing batch {batch_num}/{total_batches}...")

    # Convert batch to text
    catalog_text = ""
    for row in batch:
        if len(row) >= 8:  # Has all columns
            catalog_text += f"{row}\n"

    prompt = f"""Extract product information from these catalog rows.

For each valid product row, extract:
- banner: Store chain name (first column)
- start_date: Start date in YYYY-MM-DD format
- end_date: End date in YYYY-MM-DD format  
- feature_name: Product description
- price: Pricing (keep original format)
- product_ids: All product IDs as array of strings

Skip header rows. Return ONLY valid JSON array.

Rows:
{catalog_text}

JSON:"""

    try:
        response = ollama.chat(
            model='qwen2.5:7b-instruct',
            messages=[{'role': 'user', 'content': prompt}],
            options={'temperature': 0.1, 'num_predict': 2048}
        )

        output = response['message']['content']

        # Clean and parse JSON
        cleaned = re.sub(r'```json\s*|\s*```', '', output).strip()
        products = json.loads(cleaned)

        print(f"   ✅ Extracted {len(products)} products from this batch")
        return products

    except Exception as e:
        print(f"   ❌ Error: {e}")
        return []


def count_product_ids(products):
    """Count total individual product IDs (SKUs) across all features"""
    total_skus = 0
    for product in products:
        product_ids = product.get('product_ids', [])
        total_skus += len(product_ids)
    return total_skus


def save_catalog_with_metadata(products, pdf_file, output_file):
    """Save catalog with metadata for tracking"""
    catalog_data = {
        'metadata': {
            'source_file': pdf_file,
            'parsed_date': datetime.now().isoformat(),
            'parser': 'local_qwen',
            'total_features': len(products),
            'total_skus': count_product_ids(products)
        },
        'products': products
    }

    with open(output_file, 'w') as f:
        json.dump(catalog_data, f, indent=2)

    return catalog_data


def main():
    """Main catalog parsing function"""
    print("=" * 70)
    print("🔒 LOCAL CATALOG PARSER - Privacy-First PDF Parsing")
    print("=" * 70)
    print("📌 All processing happens locally on your machine")
    print("🐌 Using Qwen (slow but private)")
    print()

    # Get PDF file
    if len(sys.argv) > 1:
        pdf_file = sys.argv[1]
    else:
        pdf_file = "trimmed_catalog.pdf"

    if not Path(pdf_file).exists():
        print(f"❌ Error: PDF file '{pdf_file}' not found")
        print(f"\nUsage: python3 parse_catalog_local.py <pdf_file>")
        return

    # Extract PDF
    rows = extract_pdf_data(pdf_file)

    # Remove header row and filter
    data_rows = [r for r in rows[1:] if r and len(r) >= 8]
    print(f"📊 Processing {len(data_rows)} data rows...")

    # Process in batches with Qwen
    all_products = []
    batches = list(batch_rows(data_rows, batch_size=15))

    print(f"\n🐌 Starting Qwen processing (this will take 5-10 minutes)...")
    print(f"⏳ Estimated time: {len(batches) * 60} seconds")

    for i, batch in enumerate(batches, 1):
        products = parse_batch_with_qwen(batch, i, len(batches))
        all_products.extend(products)

    # Count individual SKUs
    total_skus = count_product_ids(all_products)

    # Create output directory
    output_dir = Path("AI_Parsed_Features_Catalog")
    output_dir.mkdir(exist_ok=True)

    # Save results with metadata
    output_file = output_dir / f"catalog_parsed_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    catalog_data = save_catalog_with_metadata(all_products, pdf_file, str(output_file))

    print(f"\n{'=' * 70}")
    print(f"✅ PARSING COMPLETE!")
    print(f"{'=' * 70}")
    print(f"📦 Total features extracted: {len(all_products)}")
    print(f"🏷️  Total individual SKUs: {total_skus}")
    print(f"📊 Average SKUs per feature: {total_skus / len(all_products):.1f}")
    print(f"💾 Saved to: {output_file}")
    print(f"\n🔒 Your catalog data stayed LOCAL - never sent to cloud!")
    print(f"🚀 Next: Use Groq to read this file and make ordering decisions")
    print(f"{'=' * 70}")

    # Show samples
    print(f"\n📋 Sample products:")
    for i, product in enumerate(all_products[:3], 1):
        num_ids = len(product.get('product_ids', []))
        print(f"\n{i}. {product.get('feature_name', 'N/A')}")
        print(f"   Banner: {product.get('banner', 'N/A')}")
        print(f"   Price: {product.get('price', 'N/A')}")
        print(f"   Product IDs ({num_ids} SKUs): {product.get('product_ids', [])}")
        print(f"   Dates: {product.get('start_date')} to {product.get('end_date')}")

    print(f"\n💡 To use this catalog with Groq for ordering:")
    print(f"   export LLM_BACKEND=groq")
    print(f"   python3 qwen_chat.py")
    print(f"   Then ask: 'Load catalog {output_file} and order for all stores'")


if __name__ == "__main__":
    main()
