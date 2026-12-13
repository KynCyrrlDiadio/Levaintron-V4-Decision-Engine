import https from "https";
import http from "http";

const API_BASE = "https://lambda.ribon.ca";

interface MagicLinkResponse {
  id: string;
  email: string;
  magic_link: boolean;
  permission: string;
  route: string;
}

interface OrderData {
  so: number;
  adj: number;
  so_adjusted: boolean;
  adj_adjusted: boolean;
  order: {
    adj: number;
    adjustable: number;
    baseOrder: number;
    cleared: boolean;
    commercialTactic: number;
    customerId: string;
    finalOrder: number;
    orderDate: string;
    productId: number;
    routeId: number;
    rushOrder: number;
    salesCenter: string;
    so: number;
    standingOrder: number;
  };
  total: number;
}

interface VisibleItem {
  id: string;
  name: string;
  sku: string;
  brand: string;
  product_info: string;
  customerNumber: string;
  routeNumber: string;
  volume: number;
  trayFactor: string;
  start_date: string;
  end_date: string;
  day_index: Record<string, Record<string, string>>;
  week_index: Record<string, number>;
  days: Record<string, Record<string, OrderData>>;
}

interface GetItemsResponse {
  visible_items: VisibleItem[];
}

export interface ParsedOrder {
  productId: string;
  productName: string;
  sku: string;
  brand: string;
  orderDate: string;
  dayOfYear: number;
  weekNumber: number;
  finalOrder: number;
  standingOrder: number;
  adjustment: number;
  total: number;
}

interface ProxyConfig {
  host: string;
  port: number;
  username?: string;
  password?: string;
}

function getProxyConfig(): ProxyConfig | null {
  const proxyUrl = process.env.PROXY_URL;
  if (!proxyUrl) return null;
  
  try {
    const url = new URL(proxyUrl);
    return {
      host: url.hostname,
      port: parseInt(url.port) || 80,
      username: url.username || undefined,
      password: url.password || undefined,
    };
  } catch {
    return null;
  }
}

function makeRequest(
  method: string,
  path: string,
  data?: string,
  cookies?: string[]
): Promise<{ body: any; cookies: string[] }> {
  return new Promise((resolve, reject) => {
    const targetUrl = new URL(path, API_BASE);
    const proxy = getProxyConfig();
    
    const headers: Record<string, string> = {
      "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
      "Accept": "application/json, text/plain, */*",
      "Origin": "https://orderhub.example.ca",
      "Referer": "https://orderhub.example.ca/",
      "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36",
      "Accept-Language": "en-US,en;q=0.7",
      "sec-ch-ua": '"Brave";v="143", "Chromium";v="143", "Not A(Brand";v="24"',
      "sec-ch-ua-mobile": "?0",
      "sec-ch-ua-platform": '"Linux"',
      "sec-fetch-dest": "empty",
      "sec-fetch-mode": "cors",
      "sec-fetch-site": "cross-site",
    };
    
    if (data) {
      headers["Content-Length"] = Buffer.byteLength(data).toString();
    }
    
    if (cookies && cookies.length > 0) {
      headers["Cookie"] = cookies.join("; ");
    }

    const options: https.RequestOptions = {
      hostname: targetUrl.hostname,
      port: 443,
      path: targetUrl.pathname + targetUrl.search,
      method: method,
      headers: headers,
    };

    const req = https.request(options, (res) => {
      const newCookies: string[] = [];
      const setCookies = res.headers["set-cookie"];
      if (setCookies) {
        setCookies.forEach(cookie => {
          newCookies.push(cookie.split(";")[0]);
        });
      }

      let body = "";
      res.on("data", (chunk) => (body += chunk));
      res.on("end", () => {
        try {
          const parsed = JSON.parse(body);
          resolve({ body: parsed, cookies: newCookies });
        } catch {
          resolve({ body: body, cookies: newCookies });
        }
      });
    });

    req.on("error", reject);
    
    if (data) {
      req.write(data);
    }
    req.end();
  });
}

class HubApiClient {
  private cookies: string[] = [];
  private authenticated = false;
  private routeId: string = "";

  async authenticate(hash: string): Promise<MagicLinkResponse> {
    console.log("[HubAPI] Authenticating with magic link...");
    
    const result = await makeRequest(
      "POST",
      "/breadco/users/account/verify/magic-link",
      `hash=${encodeURIComponent(hash)}`,
      this.cookies
    );
    
    if (result.cookies.length > 0) {
      this.cookies = [...this.cookies, ...result.cookies];
    }
    
    if (result.body.route) {
      this.authenticated = true;
      this.routeId = result.body.route;
      console.log("[HubAPI] Authenticated successfully, route:", this.routeId);
    }
    
    return result.body;
  }

  async getItems(weekStart: string, weekEnd: string): Promise<GetItemsResponse> {
    if (!this.authenticated || !this.routeId) {
      throw new Error("Not authenticated. Call authenticate() first.");
    }

    const visibleDays = this.buildVisibleDays(new Date(weekStart), new Date(weekEnd));
    const formData = this.buildFormData(weekStart, weekEnd, visibleDays);

    console.log("[HubAPI] Fetching items for route", this.routeId);
    
    const result = await makeRequest(
      "POST",
      `/breadco/routes/${this.routeId}/getItems`,
      formData,
      this.cookies
    );
    
    if (result.cookies.length > 0) {
      this.cookies = [...this.cookies, ...result.cookies];
    }
    
    console.log("[HubAPI] Response type:", typeof result.body);
    console.log("[HubAPI] Response keys:", result.body ? Object.keys(result.body) : "null");
    
    if (!result.body || !result.body.visible_items) {
      console.log("[HubAPI] Unexpected response:", JSON.stringify(result.body).slice(0, 500));
      return { visible_items: [] };
    }
    
    console.log("[HubAPI] Got", result.body.visible_items.length, "visible items");
    return result.body;
  }

  private buildFormData(weekStart: string, weekEnd: string, visibleDays: Record<string, string>[]): string {
    const params: string[] = [
      "view=products",
      "selected_inclusive=",
      "selected_exclusive=",
      "sort=",
      "advanced_filters=false",
      `route=${this.routeId}`,
      "customer=",
      "product=",
      "autocomplete=",
      "week=1",
      `weeks${encodeURIComponent("[0]")}=1`,
      `weeks${encodeURIComponent("[1]")}=2`,
      `absolute_week${encodeURIComponent("[start_of]")}=${weekStart}`,
      `absolute_week${encodeURIComponent("[end_of]")}=${weekEnd}`,
      "weeks_details=",
      `selected_days${encodeURIComponent("[0]")}=0`,
      `selected_days${encodeURIComponent("[1]")}=1`,
      `selected_days${encodeURIComponent("[2]")}=2`,
      `selected_days${encodeURIComponent("[3]")}=3`,
      `selected_days${encodeURIComponent("[4]")}=4`,
      `selected_days${encodeURIComponent("[5]")}=5`,
      `selected_days${encodeURIComponent("[6]")}=6`,
      "admin_action=",
      "rollup=false",
      "start_day=",
      "bc_customer=undefined",
    ];

    visibleDays.forEach((day, index) => {
      Object.entries(day).forEach(([key, value]) => {
        const encodedKey = `visible_days${encodeURIComponent(`[${index}]`)}${encodeURIComponent(`[${key}]`)}`;
        params.push(`${encodedKey}=${encodeURIComponent(value)}`);
      });
    });

    return params.join("&");
  }

  private buildVisibleDays(startDate: Date, endDate: Date): Record<string, string>[] {
    const days: Record<string, string>[] = [];
    const current = new Date(startDate);
    let weekNumber = 1;
    let dayCount = 0;
    
    while (current <= endDate && dayCount < 14) {
      const dayOfWeek = current.getDay();
      
      if (dayOfWeek === 0 && dayCount > 0) {
        days.push({
          total: "true",
          class: "totals",
          visible: "true",
          label: `<span>Week</span><span>${weekNumber}</span> <span>Totals</span>`,
          week: String(weekNumber),
          adjusted_week: String(weekNumber),
        });
        weekNumber++;
      }
      
      const dayOfYear = this.getDayOfYear(current);
      const isToday = current.toDateString() === new Date().toDateString();
      
      days.push({
        full_date: this.formatDate(current),
        label: this.formatLabel(current),
        day: String(dayOfWeek),
        week: String(weekNumber),
        adjusted_week: String(weekNumber),
        week_index: String(weekNumber - 1),
        visible: "true",
        doty: String(dayOfYear),
        class: isToday ? "current" : "",
      });
      
      current.setDate(current.getDate() + 1);
      dayCount++;
    }
    
    days.push({
      total: "true",
      class: "totals",
      visible: "true",
      label: `<span>Week</span><span>${weekNumber}</span> <span>Totals</span>`,
      week: String(weekNumber),
      adjusted_week: String(weekNumber),
    });
    
    return days;
  }

  private getDayOfYear(date: Date): number {
    const start = new Date(date.getFullYear(), 0, 0);
    const diff = date.getTime() - start.getTime();
    return Math.floor(diff / (1000 * 60 * 60 * 24));
  }

  private formatDate(date: Date): string {
    return date.toISOString().split("T")[0];
  }

  private formatLabel(date: Date): string {
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    const days = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
    return `${months[date.getMonth()]}-${date.getDate()} ${days[date.getDay()]}`;
  }

  reset(): void {
    this.cookies = [];
    this.authenticated = false;
    this.routeId = "";
  }
  
  isAuthenticated(): boolean {
    return this.authenticated;
  }
  
  getRouteId(): string {
    return this.routeId;
  }
}

const apiClient = new HubApiClient();

export async function verifyMagicLink(hash: string): Promise<MagicLinkResponse> {
  return apiClient.authenticate(hash);
}

export async function getItems(
  routeId: string,
  weekStart: string,
  weekEnd: string
): Promise<GetItemsResponse> {
  const hash = process.env.HUB_HASH_TOKEN;
  if (!hash) {
    throw new Error("HUB_HASH_TOKEN not set");
  }
  
  if (!apiClient.isAuthenticated()) {
    await apiClient.authenticate(hash);
  }
  
  return apiClient.getItems(weekStart, weekEnd);
}

export function parseOrders(response: GetItemsResponse, routeId: string): ParsedOrder[] {
  const orders: ParsedOrder[] = [];
  
  if (!response.visible_items || !Array.isArray(response.visible_items)) {
    return orders;
  }
  
  for (const item of response.visible_items) {
    if (!item.days) continue;
    
    for (const [weekIndex, daysInWeek] of Object.entries(item.days)) {
      if (!daysInWeek || typeof daysInWeek !== "object") continue;
      
      for (const [dayKey, orderData] of Object.entries(daysInWeek as Record<string, OrderData>)) {
        if (!orderData?.order) continue;
        
        const weekNum = parseInt(weekIndex) + 1;
        const dayOfYear = parseInt(dayKey);
        
        orders.push({
          productId: item.id,
          productName: item.name,
          sku: item.sku || "",
          brand: item.brand || "",
          orderDate: orderData.order.orderDate,
          dayOfYear: dayOfYear,
          weekNumber: weekNum,
          finalOrder: orderData.order.finalOrder || 0,
          standingOrder: orderData.order.standingOrder || 0,
          adjustment: orderData.order.adj || 0,
          total: orderData.total || 0,
        });
      }
    }
  }
  
  return orders;
}

export function parseOrdersFromRawData(rawData: any): ParsedOrder[] {
  if (!rawData || !rawData.visible_items) {
    return [];
  }
  return parseOrders(rawData as GetItemsResponse, "7001");
}

export function getDateRange(): { start: string; end: string } {
  const today = new Date();
  const dayOfWeek = today.getDay();
  
  const startOfWeek = new Date(today);
  startOfWeek.setDate(today.getDate() - dayOfWeek);
  
  const endOfNextWeek = new Date(startOfWeek);
  endOfNextWeek.setDate(startOfWeek.getDate() + 13);
  
  return {
    start: startOfWeek.toISOString().split("T")[0],
    end: endOfNextWeek.toISOString().split("T")[0],
  };
}

export function resetApiClient(): void {
  apiClient.reset();
}

export function hasProxyConfigured(): boolean {
  return !!process.env.PROXY_URL;
}
