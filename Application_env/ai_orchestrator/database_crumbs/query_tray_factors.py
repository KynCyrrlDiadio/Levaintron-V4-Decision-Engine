import sqlite3

def query_database():
    conn = sqlite3.connect('tray_factors.db')
    cursor = conn.cursor()
    
    print("="*70)
    print("🔍 Tray Factor Database Query Tool")
    print("="*70)
    
    while True:
        print("\nOptions:")
        print("  1. Search by Product ID")
        print("  2. List all products with specific TF")
        print("  3. Show all products")
        print("  4. Search by product name")
        print("  5. Exit")
        
        choice = input("\nEnter choice (1-5): ").strip()
        
        if choice == '1':
            product_id = input("Enter Product ID: ").strip()
            cursor.execute('SELECT * FROM product_tray_factors WHERE product_id = ?', (product_id,))
            result = cursor.fetchone()
            if result:
                print(f"\n✅ Found:")
                print(f"  Product ID: {result[0]}")
                print(f"  Name: {result[1]}")
                print(f"  Tray Factor: {result[2]}")
                print(f"  → Order 2 trays = {result[2] * 2} units")
            else:
                print(f"❌ Product ID {product_id} not found")
        
        elif choice == '2':
            tf = input("Enter Tray Factor: ").strip()
            cursor.execute('SELECT product_id, product_name FROM product_tray_factors WHERE tray_factor = ?', (tf,))
            results = cursor.fetchall()
            print(f"\n✅ Found {len(results)} products with TF={tf}:")
            for pid, name in results[:20]:
                print(f"  {pid}: {name[:50]}")
        
        elif choice == '3':
            cursor.execute('SELECT * FROM product_tray_factors LIMIT 20')
            results = cursor.fetchall()
            print(f"\n📦 First 20 products:")
            for row in results:
                print(f"  {row[0]}: {row[1][:40]:<40} TF={row[2]}")
        
        elif choice == '4':
            search = input("Enter product name (partial): ").strip()
            cursor.execute('SELECT * FROM product_tray_factors WHERE product_name LIKE ?', (f'%{search}%',))
            results = cursor.fetchall()
            print(f"\n✅ Found {len(results)} matching products:")
            for row in results[:20]:
                print(f"  {row[0]}: {row[1][:40]:<40} TF={row[2]}")
        
        elif choice == '5':
            break
    
    conn.close()
    print("\n👋 Goodbye!")

if __name__ == "__main__":
    query_database()
