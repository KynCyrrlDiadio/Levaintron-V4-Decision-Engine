import re
import sqlite3
import os

def parse_tray_factor_files(file_paths):
    """Parse tray factor data from text files"""
    
    products = []
    
    for file_path in file_paths:
        print(f"\n📄 Processing: {os.path.basename(file_path)}")
        
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            lines = f.readlines()
        
        i = 0
        file_count = 0
        
        while i < len(lines):
            line = lines[i].strip()
            
            # Look for product name line (non-empty, not starting with numbers)
            if line and not line[0].isdigit() and 'Product' not in line and 'Totals' not in line:
                product_name = line
                
                # Next line should be UPC - PRODUCT_ID (we only want PRODUCT_ID)
                if i + 1 < len(lines):
                    next_line = lines[i + 1].strip()
                    
                    # Match pattern: extract product ID after the dash
                    match = re.search(r'-\s*(\d+)', next_line)
                    
                    if match:
                        product_id = match.group(1)
                        
                        # Look ahead for TF line (within next 10 lines)
                        tray_factor = None
                        for j in range(i + 2, min(i + 12, len(lines))):
                            tf_line = lines[j].strip()
                            
                            # Match "TF" followed by a number
                            tf_match = re.search(r'^TF\s+(\d+)', tf_line)
                            if tf_match:
                                tray_factor = int(tf_match.group(1))
                                break
                            elif tf_line.startswith('TF') and len(tf_line) <= 3:
                                # TF with no number - skip
                                tray_factor = None
                                break
                        
                        if tray_factor:
                            products.append({
                                'product_id': product_id,
                                'product_name': product_name,
                                'tray_factor': tray_factor
                            })
                            file_count += 1
            
            i += 1
        
        print(f"   ✅ Found {file_count} products with tray factors")
    
    return products

def create_and_populate_database(products):
    """Create database and import all products"""
    
    # Create database
    conn = sqlite3.connect('tray_factors.db')
    cursor = conn.cursor()
    
    # Create table (simplified - just ID and TF)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS product_tray_factors (
            product_id TEXT PRIMARY KEY,
            product_name TEXT NOT NULL,
            tray_factor INTEGER NOT NULL,
            default_order_qty INTEGER DEFAULT 1,
            last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    print("\n📊 Importing to database...")
    
    # Import products
    imported = 0
    skipped = 0
    
    for product in products:
        try:
            cursor.execute('''
                INSERT OR REPLACE INTO product_tray_factors 
                (product_id, product_name, tray_factor)
                VALUES (?, ?, ?)
            ''', (
                product['product_id'],
                product['product_name'],
                product['tray_factor']
            ))
            imported += 1
        except Exception as e:
            print(f"   ⚠️  Skipped {product['product_id']}: {e}")
            skipped += 1
    
    conn.commit()
    
    print(f"\n✅ Imported: {imported} products")
    if skipped > 0:
        print(f"⚠️  Skipped: {skipped} products")
    
    return conn

def show_summary(conn):
    """Show database summary"""
    cursor = conn.cursor()
    
    # Total count
    cursor.execute('SELECT COUNT(*) FROM product_tray_factors')
    total = cursor.fetchone()[0]
    
    # Tray factor distribution
    cursor.execute('''
        SELECT tray_factor, COUNT(*) 
        FROM product_tray_factors 
        GROUP BY tray_factor 
        ORDER BY tray_factor
    ''')
    
    print("\n" + "="*70)
    print(f"📦 DATABASE SUMMARY")
    print("="*70)
    print(f"Total Products: {total}")
    print("\n📊 Tray Factor Distribution:")
    print("-" * 40)
    
    for tf, count in cursor.fetchall():
        bar = "█" * min(50, count // 2)
        print(f"  TF {tf:3d}: {count:4d} products {bar}")
    
    # Sample products
    cursor.execute('''
        SELECT product_id, product_name, tray_factor 
        FROM product_tray_factors 
        ORDER BY product_id 
        LIMIT 10
    ''')
    
    print("\n📋 Sample Products:")
    print("-" * 70)
    for pid, name, tf in cursor.fetchall():
        name_short = name[:45] + "..." if len(name) > 45 else name
        print(f"  {pid}: {name_short:<48} TF={tf}")

def main():
    print("="*70)
    print("🔄 Tray Factor Data Import")
    print("="*70)
    
    # Find all tray factor files
    file_paths = [
        "attached_assets/Pasted-MOCK UP-BREAD-CANADA-RYE-500G-000000001114-500107-4wk-Rtn-8-5-TF-10-S-O-ADJ-F-O-PR-0-0-1761483232643_1761483232644.txt",
        "attached_assets/Pasted-MOCK UP-BREAD-ORG-RED WHEAT-510G-000000040962-510080-4wk-Rtn-TF-12-S-O-ADJ-F-O-0-0-0--1761483280148_1761483280148.txt",
        "attached_assets/Pasted-MOCK UP-CLASSIC-HB-8PK-000000003520-500106-4wk-Rtn-100-0-TF-6-S-O-ADJ-F-O-PR-0-0-0-6-0-6--1761483307453_1761483307453.txt",
        "attached_assets/Pasted-MOCK UP-CARAMEL BAR-SALTED-CARAMEL-F12-000000031288-510076-4wk-Rtn-TF-S-O-ADJ-F-O-0-0-0-0-0-1761483346547_1761483346548.txt",
        "attached_assets/Pasted-MOCK UP-TORT-BURRITO-WHITE-12IN-6PK-000000009191-500311-4wk-Rtn-7-1-TF-10-S-O-ADJ-F-O-PR-0--1761483375347_1761483375347.txt",
        "attached_assets/Pasted-MOCK UP-MINI MUFFINS-MM-CHOC-CHIP-F5-000000061367-510056-4wk-Rtn-200-0-TF-12-S-O-ADJ-F-O-PR--1761483432563_1761483432564.txt"
    ]
    
    # Parse all files
    products = parse_tray_factor_files(file_paths)
    
    print(f"\n{'='*70}")
    print(f"📊 Total products parsed: {len(products)}")
    print(f"{'='*70}")
    
    # Create database and import
    conn = create_and_populate_database(products)
    
    # Show summary
    show_summary(conn)
    
    conn.close()
    
    print("\n" + "="*70)
    print("✅ Database created: tray_factors.db")
    print("="*70)

if __name__ == "__main__":
    main()
