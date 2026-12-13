import { spawn } from "child_process";
import path from "path";
import { getStoreById } from "./store-config";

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
  error?: string | null;
}

export async function scrapeGrandTotalsViaPython(
  hashToken: string,
  storeId: string,
  headless: boolean = true
): Promise<GrandTotalsResult> {
  const store = getStoreById(storeId);
  const storeName = store?.store_name || "Unknown Store";

  const scriptPath = path.join(__dirname, "python-scraper", "grand_totals_scraper.py");

  return new Promise((resolve) => {
    const args = [
      scriptPath,
      "--hash", hashToken,
      "--store-id", storeId,
      "--store-name", storeName,
    ];

    if (headless) {
      args.push("--headless");
    } else {
      args.push("--no-headless");
    }

    console.log(`[PythonBridge] Running: python3 ${args.join(" ")}`);

    const proc = spawn("python3", args, {
      timeout: 120000,
    });

    let stdout = "";
    let stderr = "";

    proc.stdout.on("data", (data) => {
      stdout += data.toString();
    });

    proc.stderr.on("data", (data) => {
      stderr += data.toString();
      console.log(`[PythonBridge] stderr: ${data.toString()}`);
    });

    proc.on("close", (code) => {
      console.log(`[PythonBridge] Process exited with code ${code}`);

      if (code === 0 && stdout) {
        try {
          const result = JSON.parse(stdout.trim());
          resolve(result);
        } catch (e) {
          resolve({
            success: false,
            storeId,
            storeName,
            timestamp: new Date().toISOString(),
            dateHeaders: [],
            grandTotals: [],
            error: `Failed to parse Python output: ${e}`,
          });
        }
      } else {
        resolve({
          success: false,
          storeId,
          storeName,
          timestamp: new Date().toISOString(),
          dateHeaders: [],
          grandTotals: [],
          error: stderr || `Python process exited with code ${code}`,
        });
      }
    });

    proc.on("error", (err) => {
      console.error(`[PythonBridge] Process error: ${err.message}`);
      resolve({
        success: false,
        storeId,
        storeName,
        timestamp: new Date().toISOString(),
        dateHeaders: [],
        grandTotals: [],
        error: `Failed to start Python process: ${err.message}`,
      });
    });
  });
}

export async function testPythonScraper(hashToken: string, storeId: string = "70012001"): Promise<GrandTotalsResult> {
  console.log(`[PythonBridge] Test scrape for store ${storeId}...`);
  return scrapeGrandTotalsViaPython(hashToken, storeId, true);
}
