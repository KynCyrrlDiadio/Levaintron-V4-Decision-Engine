import type { Express } from "express";
import { createServer, type Server } from "http";
import { storage } from "./storage";
import { pollOrders, startPolling, stopPolling, isPollingActive, processManualData } from "./polling-service";
import { verifyMagicLink, getItems, getDateRange, parseOrders, hasProxyConfigured, parseOrdersFromRawData } from "./hub-api";
import { ROUTE_3040_STORES, getStoreById } from "./store-config";

// Dynamic import for Puppeteer to avoid blocking startup
async function getPuppeteerFetcher() {
  const module = await import("./puppeteer-fetcher");
  return module;
}

async function getGrandTotalsScraper() {
  const module = await import("./grand-totals-scraper");
  return module;
}

export async function registerRoutes(
  httpServer: Server,
  app: Express
): Promise<Server> {
  
  // Simple health check - no external calls
  app.get("/api/health", (req, res) => {
    res.json({ ok: true, timestamp: Date.now() });
  });

  app.get("/api/status", async (req, res) => {
    try {
      const hashToken = process.env.HUB_HASH_TOKEN;
      const isConfigured = !!hashToken;
      const isPolling = isPollingActive();
      const hasProxy = hasProxyConfigured();
      
      // Skip Hub API verification - it hangs due to TLS fingerprinting without proxy
      // Use manual import instead of direct API calls
      res.json({
        configured: isConfigured,
        polling: isPolling,
        hasProxy: hasProxy,
        route: "7001",  // Default route
        email: null,
        permission: null,
        apiBlocked: true,  // Direct API blocked, use manual import
        message: "Use Manual Import to load order data",
      });
    } catch (error) {
      res.status(500).json({ error: "Failed to get status" });
    }
  });

  app.post("/api/import", async (req, res) => {
    console.log("[Import] Received import request");
    try {
      console.log("[Import] Body size:", JSON.stringify(req.body).length, "bytes");
      const { data } = req.body;
      if (!data || !data.visible_items) {
        console.log("[Import] Invalid format - data:", !!data, "visible_items:", data?.visible_items ? "present" : "missing");
        return res.status(400).json({ error: "Invalid data format. Expected { data: { visible_items: [...] } }" });
      }
      
      console.log("[Import] Processing", data.visible_items.length, "items");
      const result = await processManualData(data);
      res.json(result);
    } catch (error) {
      console.error("[Import] Error:", error);
      res.status(500).json({ error: "Failed to import data" });
    }
  });

  app.post("/api/polling/start", async (req, res) => {
    try {
      const intervalMinutes = req.body.intervalMinutes || 15;
      startPolling(intervalMinutes);
      res.json({ success: true, message: `Polling started with ${intervalMinutes} minute interval` });
    } catch (error) {
      res.status(500).json({ error: "Failed to start polling" });
    }
  });

  app.post("/api/polling/stop", async (req, res) => {
    try {
      stopPolling();
      res.json({ success: true, message: "Polling stopped" });
    } catch (error) {
      res.status(500).json({ error: "Failed to stop polling" });
    }
  });

  app.post("/api/polling/trigger", async (req, res) => {
    try {
      const result = await pollOrders();
      res.json(result);
    } catch (error) {
      res.status(500).json({ error: "Failed to trigger poll" });
    }
  });

  app.post("/api/polling/puppeteer", async (req, res) => {
    try {
      const hashToken = process.env.HUB_HASH_TOKEN;
      if (!hashToken) {
        return res.status(400).json({ error: "HUB_HASH_TOKEN not configured" });
      }

      console.log("[Puppeteer Poll] Starting browser-based fetch...");
      const { fetchOrdersWithPuppeteer } = await getPuppeteerFetcher();
      const fetchResult = await fetchOrdersWithPuppeteer(hashToken, "7001");
      
      if (!fetchResult.success || !fetchResult.data) {
        return res.json({
          success: false,
          error: fetchResult.error || "Failed to fetch data",
          itemsProcessed: 0,
          changesDetected: 0,
        });
      }

      const result = await processManualData(fetchResult.data);
      res.json(result);
    } catch (error) {
      console.error("Puppeteer poll error:", error);
      res.status(500).json({ error: "Failed to poll with browser" });
    }
  });

  app.get("/api/puppeteer/test", async (req, res) => {
    try {
      const { testPuppeteerConnection } = await getPuppeteerFetcher();
      const success = await testPuppeteerConnection();
      res.json({ success, message: success ? "Browser test successful" : "Browser test failed" });
    } catch (error) {
      res.status(500).json({ error: "Failed to test browser" });
    }
  });

  app.post("/api/scrape/grand-totals", async (req, res) => {
    try {
      const hashToken = process.env.HUB_HASH_TOKEN;
      if (!hashToken) {
        return res.status(400).json({ error: "HUB_HASH_TOKEN not configured" });
      }

      const storeId = req.body.storeId || "70012001";
      const storeName = req.body.storeName || "GROCERY DEMO EASTFIELD";

      console.log(`[GrandTotals] Scraping store ${storeId} (${storeName})...`);
      
      const { scrapeGrandTotals } = await getGrandTotalsScraper();
      const result = await scrapeGrandTotals({
        storeId,
        storeName,
        hashToken,
      });

      res.json(result);
    } catch (error) {
      console.error("[GrandTotals] Error:", error);
      res.status(500).json({ error: "Failed to scrape grand totals" });
    }
  });

  app.get("/api/scrape/grand-totals/test", async (req, res) => {
    console.log("[GrandTotals] *** TEST ENDPOINT HIT ***");
    try {
      const hashToken = process.env.HUB_HASH_TOKEN;
      console.log("[GrandTotals] Hash token exists:", !!hashToken);
      if (!hashToken) {
        return res.status(400).json({ error: "HUB_HASH_TOKEN not configured" });
      }

      const storeId = (req.query.storeId as string) || "70012001";
      
      console.log(`[GrandTotals] Test scrape for store ${storeId}...`);
      
      const { testGrandTotalsScraper } = await getGrandTotalsScraper();
      const result = await testGrandTotalsScraper(hashToken, storeId);

      res.json(result);
    } catch (error) {
      console.error("[GrandTotals] Test error:", error);
      res.status(500).json({ error: "Failed to test grand totals scraper" });
    }
  });

  app.get("/api/scrape/grand-totals/python-test", async (req, res) => {
    console.log("[PythonScraper] *** TEST ENDPOINT HIT ***");
    try {
      const hashToken = process.env.HUB_HASH_TOKEN;
      if (!hashToken) {
        return res.status(400).json({ error: "HUB_HASH_TOKEN not configured" });
      }

      const storeId = (req.query.storeId as string) || "70012001";
      
      console.log(`[PythonScraper] Test scrape for store ${storeId}...`);
      
      const { testPythonScraper } = await import("./python-scraper-bridge");
      const result = await testPythonScraper(hashToken, storeId);

      res.json(result);
    } catch (error) {
      console.error("[PythonScraper] Test error:", error);
      res.status(500).json({ error: "Failed to test Python scraper" });
    }
  });

  app.get("/api/stores", (req, res) => {
    res.json({
      count: ROUTE_3040_STORES.length,
      stores: ROUTE_3040_STORES,
    });
  });

  app.get("/api/stores/:storeId", (req, res) => {
    const store = getStoreById(req.params.storeId);
    if (!store) {
      return res.status(404).json({ error: "Store not found" });
    }
    res.json(store);
  });

  app.get("/api/changes", async (req, res) => {
    try {
      const routeId = (req.query.routeId as string) || "7001";
      const limit = parseInt(req.query.limit as string) || 100;
      const changes = await storage.getOrderChanges(routeId, limit);
      res.json(changes);
    } catch (error) {
      res.status(500).json({ error: "Failed to get changes" });
    }
  });

  app.get("/api/changes/unacknowledged", async (req, res) => {
    try {
      const routeId = (req.query.routeId as string) || "7001";
      const changes = await storage.getUnacknowledgedChanges(routeId);
      res.json(changes);
    } catch (error) {
      res.status(500).json({ error: "Failed to get unacknowledged changes" });
    }
  });

  app.post("/api/changes/:id/acknowledge", async (req, res) => {
    try {
      await storage.acknowledgeChange(req.params.id);
      res.json({ success: true });
    } catch (error) {
      res.status(500).json({ error: "Failed to acknowledge change" });
    }
  });

  app.post("/api/changes/acknowledge-all", async (req, res) => {
    try {
      const routeId = req.body.routeId || "7001";
      await storage.acknowledgeAllChanges(routeId);
      res.json({ success: true });
    } catch (error) {
      res.status(500).json({ error: "Failed to acknowledge all changes" });
    }
  });

  app.get("/api/baselines", async (req, res) => {
    try {
      const routeId = (req.query.routeId as string) || "7001";
      const baselines = await storage.getOrderBaselines(routeId);
      res.json(baselines);
    } catch (error) {
      res.status(500).json({ error: "Failed to get baselines" });
    }
  });

  app.get("/api/logs", async (req, res) => {
    try {
      const routeId = (req.query.routeId as string) || "7001";
      const limit = parseInt(req.query.limit as string) || 50;
      const logs = await storage.getPollingLogs(routeId, limit);
      res.json(logs);
    } catch (error) {
      res.status(500).json({ error: "Failed to get logs" });
    }
  });

  app.get("/api/orders/live", async (req, res) => {
    try {
      const hashToken = process.env.HUB_HASH_TOKEN;
      if (!hashToken) {
        return res.status(400).json({ error: "HUB_HASH_TOKEN not configured" });
      }

      const authResult = await verifyMagicLink(hashToken);
      const routeId = authResult.route;
      const { start, end } = getDateRange();
      
      const response = await getItems(routeId, start, end);
      const orders = parseOrders(response, routeId);
      
      res.json({
        routeId,
        dateRange: { start, end },
        orderCount: orders.length,
        orders,
      });
    } catch (error) {
      console.error("Failed to fetch live orders:", error);
      res.status(500).json({ error: "Failed to fetch live orders" });
    }
  });

  return httpServer;
}
