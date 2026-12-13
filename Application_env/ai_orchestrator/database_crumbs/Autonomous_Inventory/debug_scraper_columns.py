#!/usr/bin/env python3
"""
Debug script to see what's inside orderhub.example day columns
"""

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
import time

chrome_options = Options()
chrome_options.add_argument('--no-sandbox')
chrome_options.add_argument('--disable-dev-shm-usage')

driver = webdriver.Chrome(options=chrome_options)
driver.get("https://orderhub.example.ca/ordering-hub/routes?hash=SESSION_HASH_REDACTED_FOR_DEMO")

# Wait for page to load
print("⏳ Waiting for page to load...")
time.sleep(8)

try:
    # Find day columns (same selector as scraper)
    day_columns = driver.find_elements(By.CSS_SELECTOR, ".div-content.day")
    
    print(f"\n✅ Found {len(day_columns)} day columns")
    print("="*70)
    
    # Show first 10 columns
    for i, col in enumerate(day_columns[:10]):
        print(f"\n📅 Column {i+1}:")
        print(f"   Text: {col.text[:100]}")  # First 100 chars
        print(f"   Classes: {col.get_attribute('class')}")
        print(f"   data-date: {col.get_attribute('data-date')}")
        print(f"   innerHTML (first 200 chars): {col.get_attribute('innerHTML')[:200]}")
        
except Exception as e:
    print(f"❌ Error: {e}")

driver.quit()
print("\n✅ Done!")
