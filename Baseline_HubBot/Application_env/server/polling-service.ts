import { storage } from "./storage";
import { getItems, parseOrders, getDateRange, verifyMagicLink, parseOrdersFromRawData, type ParsedOrder } from "./hub-api";

const ROUTE_ID = "7001";

interface PollingResult {
  success: boolean;
  itemsProcessed: number;
  changesDetected: number;
  changes: Array<{
    productId: string;
    productName: string;
    orderDate: string;
    field: string;
    oldValue: number;
    newValue: number;
  }>;
  error?: string;
  durationMs: number;
}

export async function pollOrders(): Promise<PollingResult> {
  const startTime = Date.now();
  const changes: PollingResult["changes"] = [];
  
  try {
    const hashToken = process.env.HUB_HASH_TOKEN;
    if (!hashToken) {
      throw new Error("HUB_HASH_TOKEN environment variable not set");
    }

    const authResult = await verifyMagicLink(hashToken);
    if (!authResult.route) {
      throw new Error("Failed to authenticate with Hub API");
    }

    const routeId = authResult.route;
    const { start, end } = getDateRange();
    
    console.log(`[Polling] Fetching orders for route ${routeId} from ${start} to ${end}`);
    
    const response = await getItems(routeId, start, end);
    const orders = parseOrders(response, routeId);
    
    console.log(`[Polling] Parsed ${orders.length} order entries`);

    for (const order of orders) {
      const existing = await storage.getOrderBaseline(
        routeId,
        order.productId,
        order.orderDate
      );

      if (existing) {
        const fieldsToCheck: Array<{ field: keyof ParsedOrder; dbField: keyof typeof existing }> = [
          { field: "finalOrder", dbField: "finalOrder" },
          { field: "standingOrder", dbField: "standingOrder" },
          { field: "adjustment", dbField: "adjustment" },
          { field: "total", dbField: "total" },
        ];

        for (const { field, dbField } of fieldsToCheck) {
          const oldValue = existing[dbField] as number;
          const newValue = order[field] as number;
          
          if (oldValue !== newValue) {
            changes.push({
              productId: order.productId,
              productName: order.productName,
              orderDate: order.orderDate,
              field: field,
              oldValue: oldValue,
              newValue: newValue,
            });

            await storage.createOrderChange({
              routeId,
              productId: order.productId,
              productName: order.productName,
              orderDate: order.orderDate,
              fieldChanged: field,
              oldValue: oldValue,
              newValue: newValue,
              acknowledged: false,
            });
          }
        }
      }

      await storage.upsertOrderBaseline({
        routeId,
        productId: order.productId,
        productName: order.productName,
        sku: order.sku,
        brand: order.brand,
        orderDate: order.orderDate,
        dayOfYear: order.dayOfYear,
        weekNumber: order.weekNumber,
        finalOrder: order.finalOrder,
        standingOrder: order.standingOrder,
        adjustment: order.adjustment,
        total: order.total,
        snapshotData: order,
      });
    }

    const durationMs = Date.now() - startTime;

    await storage.createPollingLog({
      routeId,
      status: "success",
      itemsProcessed: orders.length,
      changesDetected: changes.length,
      durationMs,
    });

    if (changes.length > 0) {
      console.log(`[Polling] Detected ${changes.length} changes:`);
      changes.forEach((c) => {
        console.log(`  - ${c.productName} (${c.orderDate}): ${c.field} ${c.oldValue} → ${c.newValue}`);
      });
    } else {
      console.log(`[Polling] No changes detected`);
    }

    return {
      success: true,
      itemsProcessed: orders.length,
      changesDetected: changes.length,
      changes,
      durationMs,
    };
  } catch (error) {
    const durationMs = Date.now() - startTime;
    const errorMessage = error instanceof Error ? error.message : "Unknown error";
    
    console.error(`[Polling] Error:`, errorMessage);

    await storage.createPollingLog({
      routeId: ROUTE_ID,
      status: "error",
      itemsProcessed: 0,
      changesDetected: 0,
      errorMessage,
      durationMs,
    });

    return {
      success: false,
      itemsProcessed: 0,
      changesDetected: 0,
      changes: [],
      error: errorMessage,
      durationMs,
    };
  }
}

let pollingInterval: NodeJS.Timeout | null = null;

export function startPolling(intervalMinutes: number = 15): void {
  if (pollingInterval) {
    console.log("[Polling] Already running, stopping existing interval");
    stopPolling();
  }

  console.log(`[Polling] Starting with ${intervalMinutes} minute interval`);
  
  pollOrders();
  
  pollingInterval = setInterval(() => {
    pollOrders();
  }, intervalMinutes * 60 * 1000);
}

export function stopPolling(): void {
  if (pollingInterval) {
    clearInterval(pollingInterval);
    pollingInterval = null;
    console.log("[Polling] Stopped");
  }
}

export function isPollingActive(): boolean {
  return pollingInterval !== null;
}

export async function processManualData(rawData: any): Promise<{
  success: boolean;
  itemsProcessed: number;
  changesDetected: number;
  changes: Array<{
    productId: string;
    productName: string;
    orderDate: string;
    field: string;
    oldValue: number;
    newValue: number;
  }>;
}> {
  const startTime = Date.now();
  const changes: Array<{
    productId: string;
    productName: string;
    orderDate: string;
    field: string;
    oldValue: number;
    newValue: number;
  }> = [];
  
  console.log("[Manual Import] Processing imported data...");
  
  const orders = parseOrdersFromRawData(rawData);
  console.log(`[Manual Import] Parsed ${orders.length} order entries`);
  
  const routeId = ROUTE_ID;
  
  for (const order of orders) {
    const existing = await storage.getOrderBaseline(
      routeId,
      order.productId,
      order.orderDate
    );

    if (existing) {
      const fieldsToCheck: Array<{ field: keyof ParsedOrder; dbField: keyof typeof existing }> = [
        { field: "finalOrder", dbField: "finalOrder" },
        { field: "standingOrder", dbField: "standingOrder" },
        { field: "adjustment", dbField: "adjustment" },
        { field: "total", dbField: "total" },
      ];

      for (const { field, dbField } of fieldsToCheck) {
        const oldValue = existing[dbField] as number;
        const newValue = order[field] as number;
        
        if (oldValue !== newValue) {
          changes.push({
            productId: order.productId,
            productName: order.productName,
            orderDate: order.orderDate,
            field: field,
            oldValue: oldValue,
            newValue: newValue,
          });

          await storage.createOrderChange({
            routeId,
            productId: order.productId,
            productName: order.productName,
            orderDate: order.orderDate,
            fieldChanged: field,
            oldValue: oldValue,
            newValue: newValue,
            acknowledged: false,
          });
        }
      }
    }

    await storage.upsertOrderBaseline({
      routeId,
      productId: order.productId,
      productName: order.productName,
      sku: order.sku,
      brand: order.brand,
      orderDate: order.orderDate,
      dayOfYear: order.dayOfYear,
      weekNumber: order.weekNumber,
      finalOrder: order.finalOrder,
      standingOrder: order.standingOrder,
      adjustment: order.adjustment,
      total: order.total,
      snapshotData: order,
    });
  }

  const durationMs = Date.now() - startTime;

  await storage.createPollingLog({
    routeId,
    status: "success",
    itemsProcessed: orders.length,
    changesDetected: changes.length,
    durationMs,
  });

  if (changes.length > 0) {
    console.log(`[Manual Import] Detected ${changes.length} changes:`);
    changes.forEach((c) => {
      console.log(`  - ${c.productName} (${c.orderDate}): ${c.field} ${c.oldValue} → ${c.newValue}`);
    });
  } else {
    console.log(`[Manual Import] No changes detected (or first import establishing baseline)`);
  }

  return {
    success: true,
    itemsProcessed: orders.length,
    changesDetected: changes.length,
    changes,
  };
}
