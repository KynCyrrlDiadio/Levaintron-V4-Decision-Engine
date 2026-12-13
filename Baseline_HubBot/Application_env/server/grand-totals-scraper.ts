import puppeteer, { Browser, Page } from "puppeteer";

let browser: Browser | null = null;

async function getBrowser(): Promise<Browser> {
  if (!browser || !browser.connected) {
    console.log("[GrandTotals] Launching browser...");
    browser = await puppeteer.launch({
      headless: true,
      args: [
        "--no-sandbox",
        "--disable-setuid-sandbox",
        "--disable-dev-shm-usage",
        "--disable-accelerated-2d-canvas",
        "--disable-gpu",
        "--window-size=1920,1080",
      ],
    });
    console.log("[GrandTotals] Browser launched");
  }
  return browser;
}

export async function closeBrowser(): Promise<void> {
  if (browser) {
    await browser.close();
    browser = null;
    console.log("[GrandTotals] Browser closed");
  }
}

interface GrandTotalValue {
  date: string;
  so: number;
  adj: number;
  fo: number;
}

interface GrandTotalsResult {
  success: boolean;
  storeId: string;
  storeName: string;
  timestamp: string;
  dateHeaders: string[];
  grandTotals: GrandTotalValue[];
  error?: string;
}

interface StoreConfig {
  storeId: string;
  storeName: string;
  hashToken: string;
}

export async function scrapeGrandTotals(config: StoreConfig): Promise<GrandTotalsResult> {
  let page: Page | null = null;
  
  const result: GrandTotalsResult = {
    success: false,
    storeId: config.storeId,
    storeName: config.storeName,
    timestamp: new Date().toISOString(),
    dateHeaders: [],
    grandTotals: [],
  };

  try {
    const browserInstance = await getBrowser();
    page = await browserInstance.newPage();
    
    await page.setViewport({ width: 1920, height: 1080 });
    await page.setUserAgent(
      "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
    );

    const url = `${process.env.HUB_BASE_URL ?? 'https://orderhub.example.ca/ordering-hub/routes'}?hash=${config.hashToken}`;
    console.log(`[GrandTotals] Navigating to ${url}`);
    
    await page.goto(url, {
      waitUntil: "networkidle2",
      timeout: 60000,
    });

    console.log("[GrandTotals] Page loaded, waiting for Angular...");
    await page.waitForSelector("input[formcontrolname='customer']", { timeout: 30000 });
    await new Promise(r => setTimeout(r, 5000));

    if (config.storeId) {
      console.log(`[GrandTotals] Switching to store ${config.storeId} (${config.storeName})...`);
      const switched = await switchToStore(page, config.storeId, config.storeName);
      if (!switched) {
        result.error = "Failed to switch to target store";
        return result;
      }
      await new Promise(r => setTimeout(r, 5000));
    }

    console.log("[GrandTotals] Extracting date headers...");
    result.dateHeaders = await extractDateHeaders(page);
    console.log(`[GrandTotals] Found ${result.dateHeaders.length} date headers`);

    console.log("[GrandTotals] Extracting Grand Totals row...");
    result.grandTotals = await extractGrandTotals(page, result.dateHeaders);
    console.log(`[GrandTotals] Extracted ${result.grandTotals.length} Grand Total values`);

    result.success = true;
    return result;

  } catch (error) {
    const message = error instanceof Error ? error.message : "Unknown error";
    console.error("[GrandTotals] Error:", message);
    result.error = message;
    return result;
  } finally {
    if (page) {
      await page.close();
    }
  }
}

async function switchToStore(page: Page, storeId: string, storeName?: string): Promise<boolean> {
  try {
    const inputSelector = "input[formcontrolname='customer']";
    
    const inputElement = await page.$(inputSelector);
    if (!inputElement) {
      console.log("[GrandTotals] Store input not found");
      return false;
    }

    const currentStore = await page.$eval(inputSelector, (el: HTMLInputElement) => el.placeholder || "");
    console.log(`[GrandTotals] Current store: ${currentStore}`);

    await page.$eval(inputSelector, (el: HTMLInputElement) => {
      el.value = "";
      el.dispatchEvent(new Event("input", { bubbles: true }));
      el.dispatchEvent(new Event("change", { bubbles: true }));
    });
    await new Promise(r => setTimeout(r, 1000));
    
    await inputElement.click();
    await new Promise(r => setTimeout(r, 1000));
    
    await inputElement.focus();
    await new Promise(r => setTimeout(r, 500));
    
    console.log(`[GrandTotals] Typing store ID: ${storeId}`);
    for (const char of storeId) {
      await page.keyboard.type(char);
      await new Promise(r => setTimeout(r, 80));
    }
    
    await new Promise(r => setTimeout(r, 2000));

    try {
      await page.waitForSelector(".cdk-overlay-pane mat-option, mat-option", { timeout: 8000 });
      console.log("[GrandTotals] Autocomplete panel appeared");
    } catch {
      console.log("[GrandTotals] Autocomplete panel didn't appear, trying ArrowDown...");
      await page.keyboard.press("ArrowDown");
      await new Promise(r => setTimeout(r, 1000));
    }

    const options = await page.$$(".cdk-overlay-pane mat-option, mat-option");
    console.log(`[GrandTotals] Found ${options.length} autocomplete options`);

    if (options.length > 0) {
      let targetOption = null;
      
      for (const option of options) {
        const strongText = await option.$eval("strong", (el: Element) => el.textContent?.trim() || "").catch(() => "");
        const optionText = await option.evaluate(el => el.textContent?.trim() || "");
        console.log(`[GrandTotals] Option: strong="${strongText}" text="${optionText.substring(0, 50)}..."`);
        
        if (strongText.includes(storeId) || optionText.includes(storeId)) {
          targetOption = option;
          break;
        }
      }

      if (targetOption) {
        console.log(`[GrandTotals] Clicking store option for ${storeId}`);
        await targetOption.click();
        await new Promise(r => setTimeout(r, 5000));
        
        const newStore = await page.$eval(inputSelector, (el: HTMLInputElement) => el.placeholder || "");
        console.log(`[GrandTotals] New store: ${newStore}`);
        
        if (newStore.includes(storeId)) {
          console.log(`[GrandTotals] Successfully switched to ${storeId}!`);
          return true;
        } else {
          console.log("[GrandTotals] Store switch verification failed, but continuing...");
          return true;
        }
      } else {
        console.log(`[GrandTotals] Store ${storeId} not found, clicking first option...`);
        await options[0].click();
        await new Promise(r => setTimeout(r, 5000));
        return true;
      }
    } else {
      console.log("[GrandTotals] No autocomplete options found");
      return false;
    }

  } catch (error) {
    console.error("[GrandTotals] Error switching store:", error);
    return false;
  }
}

async function extractDateHeaders(page: Page): Promise<string[]> {
  try {
    const headers = await page.evaluate(() => {
      const datePattern = /(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)-\d{1,2}\s+(Sun|Mon|Tue|Wed|Thu|Fri|Sat)/g;
      const pageContent = document.body.innerHTML;
      const matches = pageContent.match(datePattern) || [];
      return [...new Set(matches)].slice(0, 14);
    });

    if (headers.length >= 14) {
      const result = [
        ...headers.slice(0, 7),
        "Week1_Total",
        ...headers.slice(7, 14),
        "Week2_Total"
      ];
      return result;
    }

    return headers;
  } catch (error) {
    console.error("[GrandTotals] Error extracting date headers:", error);
    return [];
  }
}

async function extractGrandTotals(page: Page, dateHeaders: string[]): Promise<GrandTotalValue[]> {
  try {
    const totals = await page.evaluate(() => {
      let grandTotalsRow: Element | null = null;
      
      const allSpans = document.querySelectorAll("span");
      for (const span of allSpans) {
        if (span.textContent?.trim() === "Grand Totals") {
          let parent = span.parentElement;
          while (parent && !parent.classList.contains("item") && parent.tagName !== "BODY") {
            parent = parent.parentElement;
          }
          if (parent && parent.classList.contains("item")) {
            grandTotalsRow = parent;
            break;
          }
          grandTotalsRow = span.closest("div.item") || span.parentElement;
          break;
        }
      }
      
      if (!grandTotalsRow) {
        console.log("Grand Totals row not found by text search");
        return null;
      }

      const foValues: number[] = [];
      const soValues: number[] = [];
      const adjValues: number[] = [];

      const dayColumns = grandTotalsRow.querySelectorAll("div.div-content.day, div.day");
      
      dayColumns.forEach(dayCol => {
        const foCell = dayCol.querySelector("div.cell.fo");
        const soCell = dayCol.querySelector("div.cell.so");
        const adjCell = dayCol.querySelector("div.cell.adj");

        if (foCell) {
          const span = foCell.querySelector("span");
          const value = parseInt(span?.textContent?.trim() || "0") || 0;
          foValues.push(value);
        }
        
        if (soCell) {
          const span = soCell.querySelector("span");
          const value = parseInt(span?.textContent?.trim() || "0") || 0;
          soValues.push(value);
        }
        
        if (adjCell) {
          const span = adjCell.querySelector("span");
          const value = parseInt(span?.textContent?.trim() || "0") || 0;
          adjValues.push(value);
        }
      });

      if (foValues.length === 0) {
        const allFoCells = grandTotalsRow.querySelectorAll("div.cell.fo span");
        allFoCells.forEach(span => {
          const value = parseInt(span.textContent?.trim() || "0") || 0;
          foValues.push(value);
        });
        
        const allSoCells = grandTotalsRow.querySelectorAll("div.cell.so span");
        allSoCells.forEach(span => {
          const value = parseInt(span.textContent?.trim() || "0") || 0;
          soValues.push(value);
        });
        
        const allAdjCells = grandTotalsRow.querySelectorAll("div.cell.adj span");
        allAdjCells.forEach(span => {
          const value = parseInt(span.textContent?.trim() || "0") || 0;
          adjValues.push(value);
        });
      }

      return { 
        fo: foValues, 
        so: soValues.length > 0 ? soValues : foValues.map(() => 0),
        adj: adjValues.length > 0 ? adjValues : foValues.map(() => 0)
      };
    });

    if (!totals) {
      console.log("[GrandTotals] Could not find Grand Totals row");
      return [];
    }

    const result: GrandTotalValue[] = [];
    const maxLen = Math.max(totals.so.length, totals.adj.length, totals.fo.length, dateHeaders.length);

    for (let i = 0; i < maxLen; i++) {
      result.push({
        date: dateHeaders[i] || `Day_${i + 1}`,
        so: totals.so[i] || 0,
        adj: totals.adj[i] || 0,
        fo: totals.fo[i] || 0,
      });
    }

    return result;

  } catch (error) {
    console.error("[GrandTotals] Error extracting grand totals:", error);
    return [];
  }
}

export async function testGrandTotalsScraper(hashToken: string, storeId: string = "70012001"): Promise<GrandTotalsResult> {
  const { getStoreById } = await import("./store-config");
  const store = getStoreById(storeId);
  const storeName = store?.store_name || "Unknown Store";
  
  return scrapeGrandTotals({
    storeId: storeId,
    storeName: storeName,
    hashToken: hashToken,
  });
}
