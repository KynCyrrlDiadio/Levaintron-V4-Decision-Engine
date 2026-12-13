import puppeteer, { Browser, Page } from "puppeteer";

let browser: Browser | null = null;

async function getBrowser(): Promise<Browser> {
  if (!browser || !browser.connected) {
    console.log("[Puppeteer] Launching browser...");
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
    console.log("[Puppeteer] Browser launched");
  }
  return browser;
}

export async function closeBrowser(): Promise<void> {
  if (browser) {
    await browser.close();
    browser = null;
    console.log("[Puppeteer] Browser closed");
  }
}

interface FetchResult {
  success: boolean;
  data?: any;
  error?: string;
}

export async function fetchOrdersWithPuppeteer(
  hashToken: string,
  routeId: string
): Promise<FetchResult> {
  let page: Page | null = null;
  
  try {
    const browserInstance = await getBrowser();
    page = await browserInstance.newPage();
    
    await page.setViewport({ width: 1920, height: 1080 });
    
    await page.setUserAgent(
      "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
    );

    let capturedData: any = null;
    
    page.on("response", async (response) => {
      const url = response.url();
      if (url.includes("/getItems")) {
        try {
          const json = await response.json();
          if (json.visible_items) {
            capturedData = json;
            console.log("[Puppeteer] Captured getItems response with", json.visible_items.length, "items");
          }
        } catch (e) {
          console.log("[Puppeteer] Failed to parse getItems response");
        }
      }
    });

    const portalUrl = `https://orderhub.example.ca/?hash=${hashToken}&route=${routeId}`;
    console.log("[Puppeteer] Navigating to Hub portal...");
    
    await page.goto(portalUrl, {
      waitUntil: "networkidle2",
      timeout: 60000,
    });

    console.log("[Puppeteer] Page loaded, waiting for data...");
    
    await new Promise((resolve) => setTimeout(resolve, 5000));

    if (capturedData) {
      return { success: true, data: capturedData };
    }

    await page.waitForSelector("table, .product-list, [class*='order'], [class*='product']", {
      timeout: 30000,
    }).catch(() => {
      console.log("[Puppeteer] Could not find expected elements, but continuing...");
    });

    await new Promise((resolve) => setTimeout(resolve, 3000));

    if (capturedData) {
      return { success: true, data: capturedData };
    }

    console.log("[Puppeteer] No data captured from network requests");
    return {
      success: false,
      error: "Could not capture order data from the page",
    };
  } catch (error) {
    const message = error instanceof Error ? error.message : "Unknown error";
    console.error("[Puppeteer] Error:", message);
    return { success: false, error: message };
  } finally {
    if (page) {
      await page.close();
    }
  }
}

export async function testPuppeteerConnection(): Promise<boolean> {
  try {
    const browserInstance = await getBrowser();
    const page = await browserInstance.newPage();
    await page.goto("https://orderhub.example.ca", { waitUntil: "domcontentloaded", timeout: 30000 });
    const title = await page.title();
    await page.close();
    console.log("[Puppeteer] Test successful, page title:", title);
    return true;
  } catch (error) {
    console.error("[Puppeteer] Test failed:", error);
    return false;
  }
}
