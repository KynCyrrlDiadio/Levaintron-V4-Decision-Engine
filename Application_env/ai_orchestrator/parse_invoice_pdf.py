#!/usr/bin/env python3
"""
PDF Invoice Parser — called by Express server for dashboard uploads.

Takes a PDF path as argument, parses Bread Store Demo invoice via pdfplumber,
outputs JSON to stdout for the Node.js caller.

Supports both Sales and Returns/Stale invoices.

Usage:
    python parse_invoice_pdf.py /path/to/invoice.pdf
"""

import sys
import json
import re
from datetime import datetime

try:
    import pdfplumber
except ImportError:
    print(json.dumps({"success": False, "error": "pdfplumber not installed. Run: pip install pdfplumber"}))
    sys.exit(1)

MLP_PRODUCTS = {
    '500101': 'Mock up White 570G',
    '500107': 'Mock up Canada Rye 500G',
    '500102': 'Mock up Bread White 510G',
    '500103': 'Mock up Bread 100 PCT WW 675G',
    '500104': 'Mock up HD Original 12PK',
    '500109': 'Mock up Bagels Everything 6PK',
    '500111': 'Mock up Bread Rye 900G',
    '500112': 'Mock up Tortilla Original 10IN 10PK',
    '500113': 'Mock up English Muffin Extra Crisp 6PK',
}


def parse_bread_store_demo_invoice(pdf_path: str) -> dict:
    """Parse Bread Store Demo invoice PDF (supports multi-page)."""

    with pdfplumber.open(pdf_path) as pdf:
        full_text = ""
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                full_text += page_text + "\n"
        page_count = len(pdf.pages)

    # Parse invoice metadata
    invoice_match = re.search(r'INVOICE #:\s+(\d+)', full_text)
    date_match = re.search(r'Date and Time of Visit:\s+(\d{2}/\d{2}/\d{4})', full_text)

    invoice_number = invoice_match.group(1) if invoice_match else 'Unknown'
    date_str = date_match.group(1) if date_match else None

    if date_str:
        date_obj = datetime.strptime(date_str, '%m/%d/%Y')
        invoice_date = date_obj.strftime('%Y-%m-%d')
    else:
        invoice_date = datetime.now().strftime('%Y-%m-%d')

    # Detect invoice type
    invoice_type = 'returns' if 'Stale' in full_text else 'sales'

    # Parse products: 6-digit ID, quantity, description
    product_pattern = r'(\d{6})\s+(\d+)\s+([A-Z].*?)(?=\d{12}|\s+\$)'
    matches = re.findall(product_pattern, full_text)

    products = []
    mlp_products_found = []
    non_mlp_products = []
    for match in matches:
        product_id = match[0]
        product = {
            'product_id': product_id,
            'quantity': int(match[1]),
            'description': match[2].strip(),
            'mlp_tracked': product_id in MLP_PRODUCTS,
        }
        products.append(product)
        if product_id in MLP_PRODUCTS:
            mlp_products_found.append(product_id)
        else:
            non_mlp_products.append(product_id)

    return {
        'success': True,
        'invoice_number': invoice_number,
        'date': invoice_date,
        'type': invoice_type,
        'products': products,
        'total_units': sum(p['quantity'] for p in products),
        'pages_parsed': page_count,
        'mlp_products_found': mlp_products_found,
        'non_mlp_products': non_mlp_products,
        'mlp_product_count': len(mlp_products_found),
    }


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(json.dumps({"success": False, "error": "Usage: parse_invoice_pdf.py <pdf_path>"}))
        sys.exit(1)

    pdf_path = sys.argv[1]

    try:
        result = parse_bread_store_demo_invoice(pdf_path)
        print(json.dumps(result))
    except Exception as e:
        print(json.dumps({"success": False, "error": str(e)}))
        sys.exit(1)
