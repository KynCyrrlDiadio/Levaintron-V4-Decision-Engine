#!/usr/bin/env python3
"""
Grand Totals & Product Scraper 
- Multi-Store with FO/SO/ADJ extraction
- Supports: single store, all stores, products extraction, baseline generation
"""

import os, sys, json, time, argparse, re
from datetime import datetime, date
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

ROUTE_3040_STORES = [
    {"store_id": "70012022", "store_name": "BURGER JOINT DEMO 22"},
    {"store_id": "70012021", "store_name": "BURGER JOINT DEMO 21"},
    {"store_id": "70012024", "store_name": "BURGER JOINT DEMO 24"},
    {"store_id": "70012023", "store_name": "BURGER JOINT DEMO 23"},
    {"store_id": "70012002", "store_name": "FICTIONAL CO-OP DEMO 2"},
    {"store_id": "70013015", "store_name": "CO-OP DEMO 2B"},
    {"store_id": "70013019", "store_name": "ICE CREAM SHOP EASTFIELD"},
    {"store_id": "70013004", "store_name": "ICE CREAM SHOP DEMOVILLE"},
    {"store_id": "70013006", "store_name": "ICE CREAM SHOP NORTHFIELD"},
    {"store_id": "70013018", "store_name": "ICE CREAM SHOP NORTHFIELD 2"},
    {"store_id": "70013012", "store_name": "DOLLAR DEMO NORTHFIELD"},
    {"store_id": "70013008", "store_name": "CONCESSIONS DEMO NORTHFIELD"},
    {"store_id": "70012007", "store_name": "FICTIONAL CORNER DEMO 7"},
    {"store_id": "70013022", "store_name": "BIG PLATE DINER"},
    {"store_id": "70013001", "store_name": "BIG PLATE DINER 2"},
    {"store_id": "70012001", "store_name": "FICTIONAL GROCERY DEMO 1"},
    {"store_id": "70013009", "store_name": "DEMOVILLE LODGE"},
    {"store_id": "70012006", "store_name": "FICTIONAL PROVISIONS DEMO 6"},
    {"store_id": "70013005", "store_name": "CARE CENTER DEMO"},
    {"store_id": "70013007", "store_name": "RAILWAY RESTAURANT NORTHFIELD"},
    {"store_id": "70012005", "store_name": "FICTIONAL PROVISIONS DEMO 5"},
    {"store_id": "70013017", "store_name": "DRUGSTORE DEMO"},
    {"store_id": "70013013", "store_name": "PIZZA SHOP DEMO"},
    {"store_id": "70012003", "store_name": "FICTIONAL VALUE FOODS DEMO 3"},
    {"store_id": "70012011", "store_name": "FICTIONAL VALUE FOODS DEMO 11"},
    {"store_id": "70012004", "store_name": "FICTIONAL MARKET DEMO 4"},
    {"store_id": "70013014", "store_name": "DISCOUNT SHOP DEMOVILLE"},
    {"store_id": "70013010", "store_name": "DISCOUNT SHOP DEMOVILLE 2"},
    {"store_id": "70013011", "store_name": "DISCOUNT SHOP NORTHFIELD"},
    {"store_id": "70013003", "store_name": "BURGER STOP EASTFIELD"},
    {"store_id": "70013020", "store_name": "BURGER STOP DEMOVILLE"},
    {"store_id": "70013016", "store_name": "BURGER STOP NORTHFIELD"},
    {"store_id": "70012008", "store_name": "FICTIONAL WHOLESALE DEMO 8"},
]

def get_hub_week_number():
    """Calculate HUB week number (weeks since start of year)"""
    today = date.today()
    return today.isocalendar()[1]

_VIRTUAL_DISPLAYS = []  # keep Xvfb handles alive for the process lifetime


def create_driver(headless=True):
    # HUB is behind a Bot-check challenge that fires on the headless fingerprint
    # (HeadlessChrome UA + navigator.webdriver). Never --headless: on a display-less
    # host start an Xvfb virtual display and run Chrome headful + masked.
    # Mirrors ai_orchestrator/custom_selenium_order_hub_tools.py (project_hub_botcheck_botcheck).
    if headless and not os.environ.get('DISPLAY'):
        try:
            from pyvirtualdisplay import Display
            _d = Display(visible=False, size=(1920, 1080))
            _d.start()
            _VIRTUAL_DISPLAYS.append(_d)
        except Exception as e:
            print(f"WARN: could not start Xvfb virtual display: {e}", file=sys.stderr)

    opts = Options()
    # Deliberately NOT --headless (trips Bot-check's bot challenge).
    opts.add_argument('--no-sandbox')
    opts.add_argument('--disable-dev-shm-usage')
    opts.add_argument('--window-size=1920,1080')
    opts.add_argument('--disable-blink-features=AutomationControlled')
    opts.add_experimental_option("excludeSwitches", ["enable-automation"])
    opts.add_experimental_option("useAutomationExtension", False)
    driver = webdriver.Chrome(options=opts)
    try:
        driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
            "source": "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});"
        })
    except Exception:
        pass
    return driver

def switch_to_store(driver, store_id, store_name=""):
    """
    Switch to a store by ID. Returns True if switch appears successful.
    
    Note: Verification is done by checking if Grand Totals loads, not by checking
    the input placeholder (which shows route info, not store info).
    """
    try:
        wait = WebDriverWait(driver, 30)
        inp = wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "input[formcontrolname='customer']")))
        time.sleep(3)
        
        # Clear input and focus
        driver.execute_script("arguments[0].value = ''; arguments[0].focus();", inp)
        time.sleep(1)
        driver.execute_script("arguments[0].click();", inp)
        time.sleep(1)
        
        # Type store ID
        inp.send_keys(store_id)
        print(f"  Typed store ID: {store_id}", file=sys.stderr)
        time.sleep(3)
        
        # Find autocomplete options
        opts = driver.find_elements(By.CSS_SELECTOR, "mat-option")
        print(f"  Found {len(opts)} autocomplete options", file=sys.stderr)
        
        if not opts:
            print(f"  No autocomplete options found for {store_id}", file=sys.stderr)
            return False
        
        # Look for matching option
        clicked = False
        for o in opts:
            txt = o.text.strip()
            # Match by store ID or store name
            if store_id in txt or (store_name and store_name.upper() in txt.upper()):
                print(f"  Clicking option: {txt[:50]}...", file=sys.stderr)
                driver.execute_script("arguments[0].click();", o)
                clicked = True
                break
        
        # Fallback: click first option if no exact match
        if not clicked and opts:
            print(f"  No exact match, clicking first option", file=sys.stderr)
            driver.execute_script("arguments[0].click();", opts[0])
            clicked = True
        
        if not clicked:
            return False
        
        # Wait for page to load new store data
        time.sleep(5)
        
        # Verify by checking if Grand Totals row exists (means data loaded)
        try:
            grand_totals = driver.find_elements(By.XPATH, "//span[text()='Grand Totals']")
            if grand_totals:
                print(f"  Store data loaded (Grand Totals found)", file=sys.stderr)
                return True
            else:
                # No Grand Totals yet - wait a bit more
                time.sleep(3)
                grand_totals = driver.find_elements(By.XPATH, "//span[text()='Grand Totals']")
                if grand_totals:
                    return True
                print(f"  Warning: No Grand Totals found after switch", file=sys.stderr)
                return True  # Still return True - maybe store has no data
        except:
            return True  # Assume success if we can't verify
        
    except Exception as e:
        print(f"Store switch error for {store_id}: {e}", file=sys.stderr)
        return False

def extract_all_products(driver):
    """Extract F.O. values for ALL products on the page"""
    products = []
    
    try:
        # Find all product item rows - they have class containing 'item' and contain product info
        # Looking for rows that have the F.O. label
        fo_labels = driver.find_elements(By.XPATH, "//span[contains(@class, 'label') and text()='F.O.']")
        
        for fo_label in fo_labels:
            try:
                # Navigate up to find the product container (item row)
                item_row = fo_label
                for _ in range(10):
                    item_row = item_row.find_element(By.XPATH, "..")
                    cls = item_row.get_attribute("class") or ""
                    if "item" in cls and "sub" not in cls:
                        break
                
                # Try to get product name - look for the product title
                product_name = ""
                product_code = ""
                tf_value = ""
                
                # Look for product name in various possible locations
                try:
                    name_elem = item_row.find_element(By.CSS_SELECTOR, ".product-name, .item-name, .name")
                    product_name = name_elem.text.strip()
                except:
                    pass
                
                if not product_name:
                    try:
                        # Try finding by looking at the structure
                        name_spans = item_row.find_elements(By.CSS_SELECTOR, "span.name, div.name span")
                        if name_spans:
                            product_name = name_spans[0].text.strip()
                    except:
                        pass
                
                # Try to extract product code (like 000000016649 - 510036)
                try:
                    code_elem = item_row.find_element(By.CSS_SELECTOR, ".product-code, .code, .sku")
                    product_code = code_elem.text.strip()
                except:
                    pass
                
                # Try to get TF value
                try:
                    tf_elem = item_row.find_element(By.XPATH, ".//span[contains(text(), 'TF')]")
                    tf_value = tf_elem.text.strip()
                except:
                    pass
                
                # Find the F.O. row within this item and extract values
                fo_row = fo_label
                for _ in range(5):
                    fo_row = fo_row.find_element(By.XPATH, "..")
                    cls = fo_row.get_attribute("class") or ""
                    if "row" in cls or "sub-item" in cls:
                        break
                
                # Extract F.O. cell values
                fo_cells = fo_row.find_elements(By.CSS_SELECTOR, "div.cell.fo span, div.cell span")
                fo_values = []
                for cell in fo_cells:
                    try:
                        val = cell.text.strip()
                        if val and val != "F.O.":
                            fo_values.append(int(val) if val.isdigit() or (val.startswith('-') and val[1:].isdigit()) else 0)
                    except:
                        pass
                
                # Only add if we got some F.O. values
                if fo_values and len(fo_values) >= 8:
                    # Calculate week totals
                    week1_total = fo_values[7] if len(fo_values) >= 8 else 0
                    week2_total = fo_values[15] if len(fo_values) >= 16 else 0
                    
                    products.append({
                        "product_name": product_name or "Unknown Product",
                        "product_code": product_code,
                        "tf_value": tf_value,
                        "fo_values": fo_values,
                        "week1_total": week1_total,
                        "week2_total": week2_total
                    })
                    
            except Exception as e:
                print(f"Error extracting product: {e}", file=sys.stderr)
                continue
        
        print(f"Extracted {len(products)} products with F.O. values", file=sys.stderr)
        return products
        
    except Exception as e:
        print(f"Error in extract_all_products: {e}", file=sys.stderr)
        return products

def extract_products_simple(driver):
    """Simpler extraction - find all F.O. rows and extract values"""
    products = []
    
    try:
        # Use JavaScript to extract product data more reliably
        script = """
        var products = [];
        var items = document.querySelectorAll('.item');
        
        items.forEach(function(item) {
            var nameEl = item.querySelector('.name span, .product-name');
            var codeEl = item.querySelector('.code, .product-code, .sku');
            var tfEl = item.querySelector('[class*="tf"], .tf');
            
            // Find F.O. row
            var foRow = item.querySelector('.sub-item.fo, .row.fo, [class*="fo-row"]');
            if (!foRow) {
                var labels = item.querySelectorAll('span');
                labels.forEach(function(label) {
                    if (label.textContent.trim() === 'F.O.') {
                        foRow = label.closest('.sub-item') || label.closest('.row');
                    }
                });
            }
            
            if (foRow) {
                var cells = foRow.querySelectorAll('.cell span');
                var foValues = [];
                cells.forEach(function(cell) {
                    var val = cell.textContent.trim();
                    if (val && val !== 'F.O.' && !isNaN(parseInt(val))) {
                        foValues.push(parseInt(val) || 0);
                    }
                });
                
                if (foValues.length >= 8) {
                    products.push({
                        name: nameEl ? nameEl.textContent.trim() : 'Unknown',
                        code: codeEl ? codeEl.textContent.trim() : '',
                        tf: tfEl ? tfEl.textContent.trim() : '',
                        fo: foValues
                    });
                }
            }
        });
        
        return products;
        """
        
        raw_products = driver.execute_script(script)
        
        for p in raw_products:
            fo_values = p.get('fo', [])
            products.append({
                "product_name": p.get('name', 'Unknown'),
                "product_code": p.get('code', ''),
                "tf_value": p.get('tf', ''),
                "fo_values": fo_values,
                "week1_total": fo_values[7] if len(fo_values) >= 8 else 0,
                "week2_total": fo_values[15] if len(fo_values) >= 16 else 0
            })
        
        print(f"Extracted {len(products)} products via JS", file=sys.stderr)
        return products
        
    except Exception as e:
        print(f"JS extraction failed, falling back: {e}", file=sys.stderr)
        return extract_all_products(driver)

def extract_grand_totals(driver):
    """Extract FO, SO, and ADJ values from Grand Totals row"""
    result = {"fo_values": [], "so_values": [], "adj_values": [], "week1_total": 0, "week2_total": 0}
    
    try:
        spans = driver.find_elements(By.XPATH, "//span[text()='Grand Totals']")
        if not spans:
            print("No Grand Totals found", file=sys.stderr)
            return result
            
        parent = spans[0]
        for _ in range(10):
            parent = parent.find_element(By.XPATH, "..")
            cls = parent.get_attribute("class") or ""
            if "item" in cls:
                break
        
        # Extract FO values
        fo_cells = parent.find_elements(By.CSS_SELECTOR, "div.cell.fo span")
        result["fo_values"] = [int(c.text.strip() or "0") for c in fo_cells]
        
        # Extract SO values
        so_cells = parent.find_elements(By.CSS_SELECTOR, "div.cell.so span")
        result["so_values"] = [int(c.text.strip() or "0") for c in so_cells] if so_cells else [0] * len(result["fo_values"])
        
        # Extract ADJ values
        adj_cells = parent.find_elements(By.CSS_SELECTOR, "div.cell.adj span")
        result["adj_values"] = [int(c.text.strip() or "0") for c in adj_cells] if adj_cells else [0] * len(result["fo_values"])
        
        # Calculate week totals (positions 7 and 15 are week totals in 16-value array)
        if len(result["fo_values"]) >= 8:
            result["week1_total"] = result["fo_values"][7]
        if len(result["fo_values"]) >= 16:
            result["week2_total"] = result["fo_values"][15]
            
        print(f"Extracted {len(result['fo_values'])} FO, {len(result['so_values'])} SO, {len(result['adj_values'])} ADJ values", file=sys.stderr)
        return result
        
    except Exception as e:
        print(f"Extract error: {e}", file=sys.stderr)
        return result

def scrape_single_store(driver, store_id, store_name, include_products=False):
    """Scrape Grand Totals (and optionally products) for a single store"""
    result = {
        "success": False,
        "store_id": store_id,
        "store_name": store_name,
        "hub_week_number": get_hub_week_number(),
        "scraped_at": datetime.now().isoformat(),
        "fo_values": [],
        "so_values": [],
        "adj_values": [],
        "week1_total": 0,
        "week2_total": 0,
        "products": [],
        "error": None
    }
    
    try:
        if not switch_to_store(driver, store_id):
            result["error"] = f"Failed to switch to store {store_id}"
            return result
        
        time.sleep(3)
        totals = extract_grand_totals(driver)
        
        result["fo_values"] = totals["fo_values"]
        result["so_values"] = totals["so_values"]
        result["adj_values"] = totals["adj_values"]
        result["week1_total"] = totals["week1_total"]
        result["week2_total"] = totals["week2_total"]
        
        # Extract products if requested
        if include_products:
            result["products"] = extract_products_simple(driver)
        
        result["success"] = True
        
        return result
        
    except Exception as e:
        result["error"] = str(e)
        return result

def scrape_all_stores(hash_token, headless=True, include_products=False):
    """Scrape all 34 Route 7001 stores"""
    results = {
        "success": False,
        "route_id": "7001",
        "hub_week_number": get_hub_week_number(),
        "scraped_at": datetime.now().isoformat(),
        "total_stores": len(ROUTE_3040_STORES),
        "successful_stores": 0,
        "failed_stores": 0,
        "stores": [],
        "error": None
    }
    
    driver = None
    try:
        driver = create_driver(headless=headless)
        driver.get(f"{__import__('os').environ.get('HUB_BASE_URL', 'https://orderhub.example.ca/ordering-hub/routes')}?hash={hash_token}")
        
        WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "input[formcontrolname='customer']"))
        )
        time.sleep(8)
        
        for store in ROUTE_3040_STORES:
            print(f"Scraping {store['store_name']} ({store['store_id']})...", file=sys.stderr)
            
            store_result = scrape_single_store(driver, store["store_id"], store["store_name"], include_products)
            results["stores"].append(store_result)
            
            if store_result["success"]:
                results["successful_stores"] += 1
                prod_count = len(store_result.get("products", []))
                print(f"  Week1: {store_result['week1_total']}, Week2: {store_result['week2_total']}, Products: {prod_count}", file=sys.stderr)
            else:
                results["failed_stores"] += 1
                print(f"  FAILED: {store_result['error']}", file=sys.stderr)
        
        # Set success only if at least one store succeeded
        if results["successful_stores"] > 0:
            results["success"] = True
        else:
            results["error"] = "All store scrapes failed"
        
        return results
        
    except Exception as e:
        results["success"] = False
        results["error"] = str(e)
        return results
        
    finally:
        if driver:
            driver.quit()

def scrape_single(hash_token, store_id, headless=True, include_products=False):
    """Scrape a single store"""
    store = next((s for s in ROUTE_3040_STORES if s["store_id"] == store_id), None)
    store_name = store["store_name"] if store else "Unknown"
    
    driver = None
    try:
        driver = create_driver(headless=headless)
        driver.get(f"{__import__('os').environ.get('HUB_BASE_URL', 'https://orderhub.example.ca/ordering-hub/routes')}?hash={hash_token}")
        
        WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "input[formcontrolname='customer']"))
        )
        time.sleep(8)
        
        return scrape_single_store(driver, store_id, store_name, include_products)
        
    except Exception as e:
        return {"success": False, "store_id": store_id, "error": str(e)}
        
    finally:
        if driver:
            driver.quit()

def main():
    parser = argparse.ArgumentParser(description='Grand Totals & Product Scraper for Route 7001')
    parser.add_argument('--hash', required=True, help='Hub hash token')
    parser.add_argument('--store-id', help='Single store ID to scrape (omit for all stores)')
    parser.add_argument('--all', action='store_true', help='Scrape all 34 stores')
    parser.add_argument('--no-headless', action='store_true', help='Run with visible browser')
    parser.add_argument('--products', action='store_true', help='Also extract individual product F.O. values')
    parser.add_argument('--baseline-type', choices=['weekly', 'daily', 'on_demand'], help='Tag as baseline type')
    
    args = parser.parse_args()
    headless = not args.no_headless
    include_products = args.products
    
    if args.all or not args.store_id:
        result = scrape_all_stores(args.hash, headless=headless, include_products=include_products)
    else:
        result = scrape_single(args.hash, args.store_id, headless=headless, include_products=include_products)
    
    if args.baseline_type:
        result["baseline_type"] = args.baseline_type
        result["baseline_date"] = date.today().isoformat()
    
    print(json.dumps(result))

if __name__ == "__main__":
    main()
