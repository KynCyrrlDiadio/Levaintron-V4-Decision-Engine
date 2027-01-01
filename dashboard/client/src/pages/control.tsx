import { useState, useEffect, useRef } from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Separator } from "@/components/ui/separator";
import { Switch } from "@/components/ui/switch";
import { Label } from "@/components/ui/label";
import { Slider } from "@/components/ui/slider";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { useToast } from "@/hooks/use-toast";
import { queryClient, apiRequest } from "@/lib/queryClient";
import { Input } from "@/components/ui/input";
import { Link } from "wouter";
import {
  Play,
  Square,
  Activity,
  Cpu,
  HardDrive,
  MemoryStick,
  Thermometer,
  Clock,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  Loader2,
  ArrowLeft,
  Terminal,
  Server,
  Zap,
  Key,
  Wheat,
  Undo2,
  Package,
  TrendingDown,
  Calculator,
  CalendarCheck,
  ChevronDown,
  ChevronUp,
  X,
  Maximize2,
  Minimize2,
  FileText,
  Upload,
  FileCheck,
  Trash2,
  Truck,
  Search,
  Ban,
  Pin,
  PackagePlus,
  CloudSun,
  Snowflake,
  Sun,
  CloudRain,
  Cloud,
} from "lucide-react";

interface PipelineStatus {
  status: "idle" | "running" | "completed" | "failed" | "aborted";
  id?: string;
  mode?: string;
  productId?: string;
  startedAt?: string;
  completedAt?: string;
  error?: string;
}

interface PipelineRun {
  id: string;
  status: string;
  mode: string;
  productId: string;
  startedAt: string;
  completedAt: string | null;
  error: string | null;
  exitCode: number | null;
}

interface SystemHealth {
  uptime_human: string;
  uptime_seconds: number;
  memory: {
    total_gb: string;
    free_gb: string;
    used_percent: string;
  };
  cpu: {
    cores: number;
    model: string;
    load_avg_1m: string;
    load_avg_5m: string;
  };
  hostname: string;
  platform: string;
  gpu: Array<{
    name: string;
    temperature_c: number;
    utilization_percent: number;
    memory_used_mb: number;
    memory_total_mb: number;
  }> | null;
  disk: {
    total: string;
    used: string;
    available: string;
    used_percent: string;
  } | null;
  pipeline: PipelineStatus;
}

const STATUS_CONFIG: Record<string, { color: string; icon: any; label: string }> = {
  idle: { color: "bg-stone-400", icon: Clock, label: "Idle" },
  running: { color: "bg-amber-500 animate-pulse", icon: Loader2, label: "Running" },
  completed: { color: "bg-emerald-600", icon: CheckCircle2, label: "Completed" },
  failed: { color: "bg-red-500", icon: XCircle, label: "Failed" },
  aborted: { color: "bg-amber-600", icon: AlertTriangle, label: "Aborted" },
};

interface ReturnsSummary {
  productId: string;
  returnRate30d: number;
  totalReturned30d: number;
  totalDelivered30d: number;
  isReturnDay: boolean;
  recentInvoices: Array<{
    invoice_id: string;
    invoice_date: string;
    units_returned: number;
    reason: string | null;
    tokens_updated: number;
  }>;
}

const PRODUCTS: Record<string, string> = {
  "500101": "Mock up White 570G",
  "500107": "Mock up Canada Rye 500G",
  "500102": "Mock up Bread White 510G",
  "500103": "Mock up 100% WW 675G",
  "500104": "Mock up HD Original 12PK",
  "500105": "Mock up HB Original 8PK",
  "500106": "Mock up HB Sausage 6PK",
  "500108": "Mock up Classic Sausage Bun 6PK",
  "500109": "Mock up Bagels Everything 6PK",
  "500110": "Mock up Bagels Original 6PK",
  "500111": "Mock up Bread Rye 900G",
  "500112": "Mock up Tortilla 10IN 10PK",
  "500113": "Mock up English Muffin 6PK",
  "500114": "Mock up Signature HB White 8PK",
  "500115": "Mock up Sig Hamburger Gold 8PK",
  "500116": "Mock up Ancient Grain WG 600G",
  "500117": "Mock up WG Bread 12 Grain 600G",
};

function LogViewer({ lines, title, onClose }: { lines: string[]; title: string; onClose: () => void }) {
  const [expanded, setExpanded] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [lines.length]);

  return (
    <div className={`fixed inset-0 z-50 bg-black/80 flex items-end sm:items-center justify-center ${expanded ? "" : "p-4"}`} data-testid="modal-log-viewer">
      <div className={`bg-stone-950 rounded-t-xl sm:rounded-xl flex flex-col ${expanded ? "w-full h-full rounded-none" : "w-full max-w-2xl max-h-[85vh]"}`}>
        <div className="flex items-center justify-between px-4 py-3 border-b border-stone-800 shrink-0">
          <div className="flex items-center gap-2">
            <Terminal className="h-4 w-4 text-amber-400" />
            <span className="text-sm font-medium text-amber-300">{title}</span>
            <Badge variant="outline" className="text-xs text-stone-400 border-stone-700">
              {lines.length} lines
            </Badge>
          </div>
          <div className="flex items-center gap-1">
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7 text-stone-400 hover:text-white"
              onClick={() => setExpanded(!expanded)}
              data-testid="button-toggle-fullscreen"
            >
              {expanded ? <Minimize2 className="h-4 w-4" /> : <Maximize2 className="h-4 w-4" />}
            </Button>
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7 text-stone-400 hover:text-white"
              onClick={onClose}
              data-testid="button-close-logs"
            >
              <X className="h-4 w-4" />
            </Button>
          </div>
        </div>
        <div className="flex-1 overflow-auto p-3 min-h-0">
          <pre className="text-xs text-amber-300/90 font-mono whitespace-pre leading-5" data-testid="text-log-content">
            {lines.map((line, i) => (
              <div key={i} className="flex">
                <span className="text-stone-600 select-none w-10 shrink-0 text-right pr-2">{i + 1}</span>
                <span className={line.includes("[stderr]") ? "text-red-400/80" : line.includes("WARNING") || line.includes("⚠") ? "text-amber-500" : line.includes("ERROR") || line.includes("CRITICAL") ? "text-red-400" : line.includes("SUCCESS") || line.includes("✓") ? "text-emerald-400" : ""}>{line}</span>
              </div>
            ))}
            <div ref={bottomRef} />
          </pre>
        </div>
      </div>
    </div>
  );
}

function OrderDetailModal({ order, onClose }: { order: any; onClose: () => void }) {
  return (
    <div className="fixed inset-0 z-50 bg-black/80 flex items-end sm:items-center justify-center p-4" data-testid="modal-order-detail">
      <div className="bg-background rounded-t-xl sm:rounded-xl w-full max-w-md max-h-[80vh] overflow-auto">
        <div className="flex items-center justify-between px-4 py-3 border-b sticky top-0 bg-background">
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-primary" />
            <span className="text-sm font-medium">MLP Decision Detail</span>
          </div>
          <Button variant="ghost" size="icon" className="h-7 w-7" onClick={onClose} data-testid="button-close-order-detail">
            <X className="h-4 w-4" />
          </Button>
        </div>
        <div className="p-4 space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <DetailField label="Delivery Date" value={order.delivery_date || "N/A"} />
            <DetailField label="Product" value={`SKU ${order.product_id}`} />
            <DetailField label="MLP Decision" value={order.mlp_decision != null ? `Order ${order.mlp_decision}` : "N/A"} highlight />
            <DetailField label="Total Units" value={order.total_units != null ? String(order.total_units) : "N/A"} />
            <DetailField label="Current Stock" value={order.current_stock != null ? String(order.current_stock) : "N/A"} />
            <DetailField label="Projected Stock" value={order.projected_stock != null ? String(order.projected_stock) : "N/A"} />
            <DetailField label="Pipeline Incoming" value={order.pipeline_incoming != null ? String(order.pipeline_incoming) : "N/A"} />
            <DetailField label="Expected Sales" value={order.expected_sales != null ? Number(order.expected_sales).toFixed(1) : "N/A"} />
            <DetailField label="Actual Sales Rate" value={order.actual_sales_rate != null ? Number(order.actual_sales_rate).toFixed(1) : "N/A"} />
            <DetailField label="Returns Rate" value={order.returns_rate != null ? `${Number(order.returns_rate).toFixed(1)}%` : "N/A"} />
            <DetailField label="Monthly Multiplier" value={order.monthly_multiplier != null ? Number(order.monthly_multiplier).toFixed(2) : "N/A"} />
            <DetailField label="HUB Written" value={order.hub_write_success ? "Yes" : order.hub_write_success === false ? "Failed" : "N/A"} />
            <DetailField label="Confidence" value={order.mlp_confidence ? `${(Number(order.mlp_confidence) * 100).toFixed(1)}%` : "N/A"} />
            <DetailField label="Method" value={order.mlp_method || "N/A"} />
            <DetailField label="Tray Factor" value={order.tray_factor != null ? String(order.tray_factor) : "N/A"} />
          </div>
          {order.was_overridden && (
            <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-2.5">
              <p className="text-xs font-medium text-amber-600 dark:text-amber-400">Override Applied</p>
              <p className="text-xs text-muted-foreground mt-0.5">
                {order.override_reason}
              </p>
            </div>
          )}
          {order.hub_action && order.hub_action === 'failed' && (
            <div className="rounded-lg border border-red-500/30 bg-red-500/5 p-2.5">
              <p className="text-xs font-medium text-red-600 dark:text-red-400">HUB Write Failed</p>
              <p className="text-xs text-muted-foreground mt-0.5">Action: {order.hub_action}</p>
            </div>
          )}
          {order.decision_time && (
            <div className="pt-2 border-t">
              <p className="text-xs text-muted-foreground">
                Decision made: {new Date(order.decision_time).toLocaleString()}
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function DetailField({ label, value, highlight }: { label: string; value: string; highlight?: boolean }) {
  return (
    <div className="rounded-lg border p-2.5">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className={`text-sm font-medium mt-0.5 ${highlight ? "text-primary" : ""}`}>{value}</p>
    </div>
  );
}

interface DeliveryBatch {
  batch_id: string;
  arrival_date: string;
  expiration_date: string;
  in_stock: number;
  sold: number;
  returned: number;
  expired: number;
  cancelled: number;
  total: number;
}

interface BatchesResponse {
  product_id: string;
  product_name: string;
  batches: DeliveryBatch[];
}

function CancelDeliveryPanel({ apiToken }: { apiToken: string }) {
  const { toast } = useToast();
  const [skuInput, setSkuInput] = useState("");
  const [searchedSku, setSearchedSku] = useState("");
  const [cancellingBatch, setCancellingBatch] = useState<string | null>(null);

  const { data: batchData, isLoading, refetch } = useQuery<BatchesResponse>({
    queryKey: ["/api/inventory/batches", searchedSku],
    queryFn: async () => {
      const res = await fetch(`/api/inventory/batches?product_id=${searchedSku}`);
      if (!res.ok) throw new Error("Failed to fetch batches");
      return res.json();
    },
    enabled: !!searchedSku,
  });

  const handleSearch = () => {
    const sku = skuInput.trim();
    if (!sku) {
      toast({ title: "Enter a SKU", description: "Type a product SKU to search", variant: "destructive" });
      return;
    }
    setSearchedSku(sku);
  };

  const handleCancel = async (batch: DeliveryBatch) => {
    if (batch.in_stock === 0) {
      toast({ title: "Nothing to cancel", description: "No in_stock tokens in this batch", variant: "destructive" });
      return;
    }

    const key = `${batch.batch_id}-${batch.arrival_date}`;
    setCancellingBatch(key);
    try {
      const res = await fetch("/api/inventory/batches/cancel", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(apiToken ? { "Authorization": `Bearer ${apiToken}` } : {}),
        },
        body: JSON.stringify({
          productId: searchedSku,
          batchId: batch.batch_id,
          arrivalDate: batch.arrival_date,
        }),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({ error: res.statusText }));
        throw new Error(data.error || `${res.status}: ${res.statusText}`);
      }
      const data = await res.json();
      toast({
        title: "Delivery cancelled",
        description: `${data.cancelled} in_stock tokens marked cancelled for batch ${batch.arrival_date}`,
      });
      refetch();
      queryClient.invalidateQueries({ queryKey: ["/api/inventory/tokens"] });
    } catch (err: any) {
      toast({ title: "Cancel failed", description: err.message, variant: "destructive" });
    } finally {
      setCancellingBatch(null);
    }
  };

  const formatDate = (d: string) => {
    try {
      const date = new Date(d);
      return date.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
    } catch { return d; }
  };

  const toDateOnly = (d: string) => {
    const date = new Date(d);
    date.setHours(0, 0, 0, 0);
    return date;
  };

  const today = new Date();
  today.setHours(0, 0, 0, 0);

  return (
    <Card data-testid="card-cancel-delivery">
      <CardHeader className="pb-3">
        <CardTitle className="flex items-center gap-2 text-base">
          <Truck className="h-5 w-5" />
          Cancel Delivery
        </CardTitle>
        <CardDescription>
          Remove in_stock tokens for a delivery batch — corrects missed or cancelled deliveries
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex gap-2">
          <Input
            placeholder="Enter SKU (e.g. 500101)"
            value={skuInput}
            onChange={(e) => setSkuInput(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") handleSearch(); }}
            className="flex-1 text-sm"
            data-testid="input-cancel-sku"
          />
          <Button
            size="sm"
            onClick={handleSearch}
            disabled={isLoading}
            data-testid="button-search-batches"
          >
            {isLoading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
          </Button>
        </div>

        {searchedSku && PRODUCTS[searchedSku] && (
          <p className="text-xs text-muted-foreground">
            {PRODUCTS[searchedSku]} ({searchedSku})
          </p>
        )}

        {batchData && batchData.batches.length > 0 ? (
          <ScrollArea className="h-[320px]">
            <div className="space-y-2">
              {batchData.batches.map((batch) => {
                const key = `${batch.batch_id}-${batch.arrival_date}`;
                const isCancelling = cancellingBatch === key;
                const arrivalDate = toDateOnly(batch.arrival_date);
                const isPast = arrivalDate < today;
                const expirationDate = toDateOnly(batch.expiration_date);
                const isExpired = expirationDate < today;

                return (
                  <div
                    key={key}
                    className={`rounded-lg border p-3 space-y-2 ${isExpired ? "opacity-50" : ""}`}
                  >
                    <div className="flex items-center justify-between">
                      <div>
                        <p className="text-sm font-medium">
                          {formatDate(batch.arrival_date)}
                          {isPast && (
                            <Badge variant="outline" className="ml-2 text-xs">past</Badge>
                          )}
                        </p>
                        <p className="text-xs text-muted-foreground">
                          Expires {formatDate(batch.expiration_date)}
                        </p>
                      </div>
                      <Button
                        size="sm"
                        variant="destructive"
                        disabled={batch.in_stock === 0 || isCancelling}
                        onClick={() => handleCancel(batch)}
                        data-testid={`button-cancel-${batch.arrival_date}`}
                      >
                        {isCancelling ? (
                          <Loader2 className="mr-1.5 h-3 w-3 animate-spin" />
                        ) : (
                          <Ban className="mr-1.5 h-3 w-3" />
                        )}
                        Cancel ({batch.in_stock})
                      </Button>
                    </div>
                    <div className={`grid gap-1.5 ${batch.cancelled > 0 ? 'grid-cols-5' : 'grid-cols-4'}`}>
                      <div className="rounded border px-2 py-1 text-center">
                        <p className="text-xs text-muted-foreground">In Stock</p>
                        <p className="text-sm font-semibold text-emerald-600">{batch.in_stock}</p>
                      </div>
                      <div className="rounded border px-2 py-1 text-center">
                        <p className="text-xs text-muted-foreground">Sold</p>
                        <p className="text-sm font-semibold">{batch.sold}</p>
                      </div>
                      <div className="rounded border px-2 py-1 text-center">
                        <p className="text-xs text-muted-foreground">Returned</p>
                        <p className="text-sm font-semibold text-amber-600">{batch.returned}</p>
                      </div>
                      <div className="rounded border px-2 py-1 text-center">
                        <p className="text-xs text-muted-foreground">Expired</p>
                        <p className="text-sm font-semibold text-red-600">{batch.expired}</p>
                      </div>
                      {batch.cancelled > 0 && (
                        <div className="rounded border px-2 py-1 text-center">
                          <p className="text-xs text-muted-foreground">Cancelled</p>
                          <p className="text-sm font-semibold text-gray-500">{batch.cancelled}</p>
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </ScrollArea>
        ) : batchData && batchData.batches.length === 0 ? (
          <p className="text-sm text-muted-foreground py-4 text-center">
            No delivery batches found for {searchedSku}
          </p>
        ) : searchedSku && !isLoading ? (
          <p className="text-sm text-muted-foreground py-4 text-center">
            No data found
          </p>
        ) : null}
      </CardContent>
    </Card>
  );
}

function AddDeliveryTokensPanel({ apiToken }: { apiToken: string }) {
  const { toast } = useToast();
  // Local (store/MST) date — NOT UTC. toISOString() rolls to tomorrow after ~5pm MST,
  // which would pre-fill a future arrival; this feature is past/present landed stock only.
  const now = new Date();
  const todayStr = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  const [skuInput, setSkuInput] = useState("");
  const [searchedSku, setSearchedSku] = useState("");
  const [arrivalDate, setArrivalDate] = useState(todayStr);
  const [quantity, setQuantity] = useState("");
  const [notes, setNotes] = useState("");
  const [adding, setAdding] = useState(false);

  const { data: batchData, isLoading, refetch } = useQuery<BatchesResponse>({
    queryKey: ["/api/inventory/batches", "add-panel", searchedSku],
    queryFn: async () => {
      const res = await fetch(`/api/inventory/batches?product_id=${searchedSku}`);
      if (!res.ok) throw new Error("Failed to fetch batches");
      return res.json();
    },
    enabled: !!searchedSku,
  });

  const handleAdd = async () => {
    const sku = skuInput.trim();
    const qty = parseInt(quantity, 10);
    if (!sku) {
      toast({ title: "Enter a SKU", description: "Type a product SKU to add tokens for", variant: "destructive" });
      return;
    }
    if (!arrivalDate) {
      toast({ title: "Pick an arrival date", description: "Arrival date is required", variant: "destructive" });
      return;
    }
    if (arrivalDate > todayStr) {
      toast({ title: "No future dates", description: "This corrects past/present landed stock — future stock is the MLP's job", variant: "destructive" });
      return;
    }
    if (!Number.isFinite(qty) || qty < 1) {
      toast({ title: "Invalid quantity", description: "Enter a whole number of units (1 or more)", variant: "destructive" });
      return;
    }
    setAdding(true);
    try {
      const res = await fetch("/api/inventory/batches/add", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(apiToken ? { "Authorization": `Bearer ${apiToken}` } : {}),
        },
        body: JSON.stringify({
          productId: sku,
          arrivalDate,
          quantity: qty,
          notes: notes.trim() || undefined,
        }),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({ error: res.statusText }));
        throw new Error(data.error || `${res.status}: ${res.statusText}`);
      }
      const data = await res.json();
      toast({
        title: "Tokens added",
        description: `${data.added} in_stock token(s) added for ${sku}, arriving ${arrivalDate} (expires ${data.expiration_date})`,
      });
      setSearchedSku(sku);
      setQuantity("");
      setNotes("");
      refetch();
      queryClient.invalidateQueries({ queryKey: ["/api/inventory/tokens"] });
      queryClient.invalidateQueries({ queryKey: ["/api/inventory/batches"] });
    } catch (err: any) {
      toast({ title: "Add failed", description: err.message, variant: "destructive" });
    } finally {
      setAdding(false);
    }
  };

  const formatDate = (d: string) => {
    try {
      return new Date(d).toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
    } catch { return d; }
  };

  return (
    <Card data-testid="card-add-delivery">
      <CardHeader className="pb-3">
        <CardTitle className="flex items-center gap-2 text-base">
          <PackagePlus className="h-5 w-5" />
          Add New Delivery Tokens
        </CardTitle>
        <CardDescription>
          Manually add in_stock tokens for a delivery HUB didn't capture — feeds FIFO inventory + the MLP
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid grid-cols-2 gap-2">
          <div className="space-y-1">
            <Label className="text-xs text-muted-foreground">SKU</Label>
            <Input
              placeholder="e.g. 500113"
              value={skuInput}
              onChange={(e) => setSkuInput(e.target.value)}
              className="text-sm"
              data-testid="input-add-sku"
            />
          </div>
          <div className="space-y-1">
            <Label className="text-xs text-muted-foreground">Arrival date</Label>
            <Input
              type="date"
              value={arrivalDate}
              max={todayStr}
              onChange={(e) => setArrivalDate(e.target.value)}
              className="text-sm"
              data-testid="input-add-arrival"
            />
          </div>
          <div className="space-y-1">
            <Label className="text-xs text-muted-foreground">Quantity (units)</Label>
            <Input
              type="number"
              min={1}
              placeholder="e.g. 18"
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") handleAdd(); }}
              className="text-sm"
              data-testid="input-add-quantity"
            />
          </div>
          <div className="space-y-1">
            <Label className="text-xs text-muted-foreground">Notes (optional)</Label>
            <Input
              placeholder="e.g. walk-in restock"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              className="text-sm"
              data-testid="input-add-notes"
            />
          </div>
        </div>

        {skuInput.trim() && PRODUCTS[skuInput.trim()] && (
          <p className="text-xs text-muted-foreground">
            {PRODUCTS[skuInput.trim()]} ({skuInput.trim()})
          </p>
        )}

        <Button
          className="w-full"
          onClick={handleAdd}
          disabled={adding}
          data-testid="button-add-tokens"
        >
          {adding ? (
            <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />
          ) : (
            <PackagePlus className="mr-1.5 h-4 w-4" />
          )}
          Add Tokens
        </Button>

        {searchedSku && batchData && batchData.batches.length > 0 && (
          <div className="space-y-2 pt-1">
            <p className="text-xs font-medium text-muted-foreground">
              Current batches for {searchedSku}{isLoading ? " (refreshing…)" : ""}
            </p>
            <ScrollArea className="h-[220px]">
              <div className="space-y-2">
                {batchData.batches.map((batch) => {
                  const key = `${batch.batch_id}-${batch.arrival_date}`;
                  return (
                    <div key={key} className="rounded-lg border p-2.5 space-y-1.5">
                      <div className="flex items-center justify-between">
                        <p className="text-sm font-medium">{formatDate(batch.arrival_date)}</p>
                        <p className="text-xs text-muted-foreground">
                          Expires {formatDate(batch.expiration_date)}
                        </p>
                      </div>
                      <p className="text-[11px] text-muted-foreground truncate" title={batch.batch_id}>
                        {batch.batch_id}
                      </p>
                      <div className="grid grid-cols-4 gap-1.5">
                        <div className="rounded border px-2 py-1 text-center">
                          <p className="text-xs text-muted-foreground">In Stock</p>
                          <p className="text-sm font-semibold text-emerald-600">{batch.in_stock}</p>
                        </div>
                        <div className="rounded border px-2 py-1 text-center">
                          <p className="text-xs text-muted-foreground">Sold</p>
                          <p className="text-sm font-semibold">{batch.sold}</p>
                        </div>
                        <div className="rounded border px-2 py-1 text-center">
                          <p className="text-xs text-muted-foreground">Returned</p>
                          <p className="text-sm font-semibold text-amber-600">{batch.returned}</p>
                        </div>
                        <div className="rounded border px-2 py-1 text-center">
                          <p className="text-xs text-muted-foreground">Expired</p>
                          <p className="text-sm font-semibold text-red-600">{batch.expired}</p>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </ScrollArea>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

interface WeatherDay {
  date: string;
  temp_max: number;
  temp_min: number;
  precip_probability: number;
  precipitation_mm: number;
  weathercode: number;
  outdoor_score: number;
}

interface WeatherData {
  location: string;
  fetched_at: string;
  affected_products: Record<string, string>;
  days: WeatherDay[];
}

const SNOW_CODES = new Set([56, 57, 66, 67, 71, 73, 75, 77, 85, 86]);
const RAIN_CODES = new Set([51, 53, 55, 61, 63, 65, 80, 81, 82, 95, 96, 99]);

function getWeatherIcon(code: number, score: number) {
  if (SNOW_CODES.has(code)) return <Snowflake className="h-4 w-4 text-blue-300" />;
  if (RAIN_CODES.has(code)) return <CloudRain className="h-4 w-4 text-blue-400" />;
  if (score > 0.5) return <Sun className="h-4 w-4 text-yellow-500" />;
  if (score > 0.15) return <CloudSun className="h-4 w-4 text-amber-400" />;
  return <Cloud className="h-4 w-4 text-gray-400" />;
}

function getScoreColor(score: number) {
  if (score >= 0.5) return "text-green-500";
  if (score >= 0.2) return "text-yellow-500";
  if (score > 0) return "text-orange-400";
  return "text-gray-400";
}

function getDayName(dateStr: string) {
  const d = new Date(dateStr + "T12:00:00");
  return d.toLocaleDateString("en-US", { weekday: "short" });
}

function WeatherPanel() {
  const { data: weather, isLoading } = useQuery<WeatherData>({
    queryKey: ["/api/weather"],
    refetchInterval: 3 * 60 * 60 * 1000,
  });

  if (isLoading) return null;
  if (!weather || !weather.days?.length) return null;

  const today = weather.days[0];
  const avgScore = weather.days.reduce((s, d) => s + d.outdoor_score, 0) / weather.days.length;

  return (
    <Card data-testid="card-weather">
      <CardHeader className="pb-3">
        <div className="flex items-center justify-between">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <CloudSun className="h-5 w-5" />
              Weather Forecast
            </CardTitle>
            <CardDescription>
              {weather.location} — BBQ demand signal for MLP inputs
            </CardDescription>
          </div>
          <div className="text-right">
            <div className="flex items-center gap-1.5">
              <span className="text-xs text-muted-foreground">Today</span>
              <Badge variant="outline" className="font-mono text-sm">
                {today.temp_max.toFixed(0)}°/{today.temp_min.toFixed(0)}°C
              </Badge>
              <Badge variant={today.outdoor_score > 0.3 ? "default" : "secondary"} className="font-mono text-xs">
                {today.outdoor_score.toFixed(3)}
              </Badge>
            </div>
          </div>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid grid-cols-7 gap-1">
          {weather.days.map((day) => (
            <div
              key={day.date}
              className="rounded-lg border p-2 text-center space-y-1"
            >
              <div className="text-xs font-medium text-muted-foreground">
                {getDayName(day.date)}
              </div>
              <div className="text-xs text-muted-foreground">
                {day.date.slice(5)}
              </div>
              <div className="flex justify-center">
                {getWeatherIcon(day.weathercode, day.outdoor_score)}
              </div>
              <div className="text-xs font-medium">
                {day.temp_max.toFixed(0)}°/{day.temp_min.toFixed(0)}°
              </div>
              {day.precip_probability > 0 && (
                <div className="text-xs text-blue-400">
                  {day.precip_probability}%
                </div>
              )}
              <div className={`text-xs font-mono font-bold ${getScoreColor(day.outdoor_score)}`}>
                {day.outdoor_score.toFixed(2)}
              </div>
            </div>
          ))}
        </div>

        <Separator />

        <div className="flex items-center justify-between">
          <div className="space-y-1">
            <Label className="text-sm font-medium">Affected Products</Label>
            <div className="flex flex-wrap gap-1.5">
              {Object.entries(weather.affected_products).map(([pid, name]) => (
                <Badge key={pid} variant="outline" className="text-xs">
                  {name}
                </Badge>
              ))}
            </div>
          </div>
          <div className="text-right space-y-0.5">
            <div className="text-xs text-muted-foreground">14-day avg</div>
            <div className={`text-lg font-mono font-bold ${getScoreColor(avgScore)}`}>
              {avgScore.toFixed(3)}
            </div>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

interface HormuzData {
  global: number;
  products: Record<string, number>;
}

interface FifoBatch {
  arrival: string;
  initial: number;
  remaining: number;
  depleted: number;
}

interface FifoDecision {
  date: string;
  action: string;
  qty: number;
  stock_after: number;
  confidence: number;
  error?: string;
}

interface FifoProjection {
  product_id: string;
  total_tokens: number;
  estimated_remaining: number;
  total_burn: number;
  days_span: number;
  num_batches: number;
  hormuz_multiplier: number;
  method: string;
  batch_breakdown: FifoBatch[];
  decisions?: FifoDecision[];
  error?: string;
}

interface FifoProjectionResponse {
  generated_at: string;
  store_id: string;
  hormuz_preview: { global: number; products: Record<string, number> };
  include_decisions: boolean;
  projections: FifoProjection[];
}

async function fetchFifoProjection(body: {
  products: string[];
  hormuzGlobal?: number;
  hormuzOverrides?: Record<string, number>;
  includeDecisions?: boolean;
}): Promise<FifoProjectionResponse> {
  const res = await apiRequest("POST", "/api/inventory/fifo-projection", body);
  return res.json();
}

// Inverse of the projection: the operator counts the shelf, the solver
// bisects the canonical FIFO sim for the multiplier that reproduces it.
interface FifoSolveResult {
  product_id: string;
  target_remaining: number;
  total_tokens: number;
  multiplier: number;
  achieved_remaining: number;
  ceiling_remaining: number; // est. remaining at multiplier 0.00
  floor_remaining: number;   // est. remaining at multiplier 3.00
  status: "exact" | "nearest" | "clamped_low" | "clamped_high";
  evaluations: number;
}

async function fetchFifoSolve(body: {
  productId: string;
  targetRemaining: number;
  hormuzGlobal?: number;
  hormuzOverrides?: Record<string, number>;
}): Promise<FifoSolveResult> {
  const res = await apiRequest("POST", "/api/inventory/fifo-solve", body);
  return res.json();
}

interface PinRow {
  date: string;
  dow: string;
  qty: number;
  action: string;
  pinned: boolean;
  mlp_wanted: number | null;
  shelf: number | null;
  on_grid_now: number | null;
  reason: string | null;
}

interface PinPreview {
  product_id: string;
  product_name: string;
  order_classes: number[];
  grid_read_at: string;
  adjustable_dates: { date: string; dow: string; on_grid_now: number | null }[];
  locked_dates: { date: string; on_grid_now: number | null }[];
  stored_pins: Record<string, number>;
  what_if: Record<string, number | null>;
  before: PinRow[];
  after: PinRow[];
  changed: string[];
  total_before: number;
  total_after: number;
  warnings: string[];
  errors: string[];
  gridFromCache?: boolean;
  submitBlackout?: boolean;
}

interface StoredPin {
  product_id: string;
  store_id: string;
  delivery_date: string;
  quantity: number;
  reason: string | null;
  source: string | null;
}

interface PinClasses {
  products: Record<string, { name: string; order_classes: number[]; tray_factor: number | null }>;
}

const pinDay = (iso: string) => {
  const d = new Date(`${iso.slice(0, 10)}T12:00:00`);
  return d.toLocaleDateString("en-CA", { weekday: "short", month: "short", day: "numeric" });
};

// Operator order commands. A pin fixes one product's quantity for one delivery
// date (0 = cancel); the pipeline writes it instead of the MLP's own decision
// and re-decides the later dates around it. Flow: pick a product -> read the
// live grid -> pick a date and an order size -> read the before/after preview
// -> confirm. Nothing is saved or written before Confirm.
// Every control carries a data-testid so a chat / voice agent can drive it.
function OrderCommandsPanel({ apiToken }: { apiToken: string }) {
  const { toast } = useToast();
  const [productId, setProductId] = useState("");
  const [grid, setGrid] = useState<PinPreview | null>(null);
  const [preview, setPreview] = useState<PinPreview | null>(null);
  const [date, setDate] = useState<string | null>(null);
  const [choice, setChoice] = useState<number | "release" | null>(null);
  const [reason, setReason] = useState("");
  const [applyNow, setApplyNow] = useState(true);
  const [busy, setBusy] = useState<"" | "grid" | "preview" | "save">("");
  const [problem, setProblem] = useState<string | null>(null);
  // Outcome of the last confirm / release, kept on the card (a toast disappears;
  // an agent driving the page needs something it can read back).
  const [lastResult, setLastResult] = useState<string | null>(null);

  const { data: classes } = useQuery<PinClasses>({ queryKey: ["/api/order-pins/classes"], staleTime: Infinity });
  const { data: pinList } = useQuery<{ pins: StoredPin[] }>({ queryKey: ["/api/order-pins"] });

  const call = async (method: string, url: string, body: unknown) => {
    const res = await fetch(url, {
      method,
      headers: {
        "Content-Type": "application/json",
        ...(apiToken ? { Authorization: `Bearer ${apiToken}` } : {}),
      },
      body: JSON.stringify(body),
    });
    const json = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(json.error || `request failed (${res.status})`);
    return json;
  };

  const reset = () => { setGrid(null); setPreview(null); setDate(null); setChoice(null); setProblem(null); };

  const readGrid = async () => {
    if (!productId) return;
    reset();
    setBusy("grid");
    try {
      setGrid(await call("POST", "/api/order-pins/preview", { productId, refresh: true }));
    } catch (e: any) {
      setProblem(e.message);
    } finally {
      setBusy("");
    }
  };

  const runPreview = async (d: string, c: number | "release") => {
    setDate(d); setChoice(c); setPreview(null); setProblem(null);
    setBusy("preview");
    try {
      setPreview(await call("POST", "/api/order-pins/preview",
        { productId, date: d, quantity: c === "release" ? null : c }));
    } catch (e: any) {
      setProblem(e.message);
    } finally {
      setBusy("");
    }
  };

  const confirm = async () => {
    if (!date || choice === null) return;
    setBusy("save");
    try {
      const out = choice === "release"
        ? await call("DELETE", "/api/order-pins", { productId, date, applyNow })
        : await call("PUT", "/api/order-pins", { productId, date, quantity: choice, reason: reason.trim() || null, applyNow });
      queryClient.invalidateQueries({ queryKey: ["/api/order-pins"] });
      queryClient.invalidateQueries({ queryKey: ["/api/pipeline/status"] });
      const title = choice === "release"
        ? `Pin released for ${productId} on ${pinDay(date)}`
        : `Pinned ${productId} on ${pinDay(date)} to ${choice}`;
      const detail = out.run?.started
        ? "Writing it to HUB now — watch the pipeline output below."
        : `Saved. ${out.run?.reason ?? "The next run will write it."}`;
      toast({ title, description: detail });
      reset();
      setLastResult(`${title}. ${detail}`);
      setReason("");
    } catch (e: any) {
      setProblem(e.message);
      setLastResult(`Order command failed: ${e.message}`);
      toast({ title: "Order command failed", description: e.message, variant: "destructive" });
    } finally {
      setBusy("");
    }
  };

  const releaseStored = async (pin: StoredPin) => {
    setBusy("save");
    try {
      const out = await call("DELETE", "/api/order-pins",
        { productId: pin.product_id, date: pin.delivery_date.slice(0, 10), applyNow });
      queryClient.invalidateQueries({ queryKey: ["/api/order-pins"] });
      const detail = out.run?.started ? "The MLP is re-deciding that date on HUB now."
        : `Released. ${out.run?.reason ?? "The next run will re-decide it."}`;
      toast({ title: "Pin released", description: detail });
      setLastResult(`Pin released for ${pin.product_id} on ${pinDay(pin.delivery_date.slice(0, 10))}. ${detail}`);
    } catch (e: any) {
      setLastResult(`Release failed: ${e.message}`);
      toast({ title: "Release failed", description: e.message, variant: "destructive" });
    } finally {
      setBusy("");
    }
  };

  const productIds = classes ? Object.keys(PRODUCTS).filter((p) => classes.products[p]) : [];
  const sizes = grid?.order_classes ?? [];
  const firstOpen = grid?.adjustable_dates?.[0]?.date;
  const pins = pinList?.pins ?? [];
  const nameOf = (pid: string) => classes?.products[pid]?.name ?? PRODUCTS[pid] ?? pid;
  const beforeByDate: Record<string, PinRow> = {};
  (preview?.before ?? grid?.before ?? []).forEach((r) => { beforeByDate[r.date] = r; });
  const ready = !!preview && preview.errors.length === 0 && !!date && choice !== null && busy === "";
  const summary = preview && date && choice !== null && preview.errors.length === 0
    ? `${choice === "release" ? "Release the pin on" : choice === 0 ? "Cancel" : `Order ${choice} for`} ${preview.product_name} (${preview.product_id}) ${pinDay(date)}. ` +
      preview.after.map((r) => `${pinDay(r.date)}: ${beforeByDate[r.date]?.qty ?? "?"} -> ${r.qty}${r.pinned ? " (pinned)" : ""}`).join("; ") +
      `. Total ${preview.total_before} -> ${preview.total_after} pcs.`
    : "";

  return (
    <Card data-testid="card-order-commands">
      <CardHeader className="pb-3">
        <CardTitle className="flex items-center gap-2 text-base">
          <Pin className="h-5 w-5" />
          Order Commands
          {pins.length > 0 && <Badge variant="secondary" data-testid="badge-pin-count">{pins.length} pinned</Badge>}
        </CardTitle>
        <CardDescription>
          Cancel a delivery or fix its quantity for one product and one date. The pipeline writes your
          number instead of the MLP's and re-plans the later dates around it. Nothing is saved until you confirm.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex flex-wrap items-center gap-2">
          <Select value={productId} onValueChange={(v) => { setProductId(v); reset(); }}>
            <SelectTrigger className="w-[300px]" data-testid="select-pin-product">
              <SelectValue placeholder="Choose a product" />
            </SelectTrigger>
            <SelectContent>
              {productIds.map((pid) => (
                <SelectItem key={pid} value={pid} data-testid={`option-pin-product-${pid}`}>
                  {nameOf(pid)} ({pid})
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Button onClick={readGrid} disabled={!productId || busy !== ""} data-testid="button-pin-read-grid">
            {busy === "grid" ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : <Search className="h-4 w-4 mr-2" />}
            {busy === "grid" ? "Reading HUB (about 40 s)…" : grid ? "Read HUB again" : "Read HUB grid"}
          </Button>
          {grid && (
            <span className="text-xs text-muted-foreground" data-testid="text-pin-grid-time">
              grid read {new Date(grid.grid_read_at).toLocaleTimeString()}
            </span>
          )}
        </div>

        {problem && (
          <p className="text-sm text-destructive" data-testid="text-pin-error">{problem}</p>
        )}

        {grid && (
          <div className="space-y-2" data-testid="section-pin-dates">
            <Label className="text-sm">1. Pick a delivery date</Label>
            {grid.adjustable_dates.length === 0 && (
              <p className="text-sm text-muted-foreground" data-testid="text-pin-no-dates">
                No date can be changed for this product right now.
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              {grid.adjustable_dates.map((d) => {
                const next = beforeByDate[d.date];
                const stored = grid.stored_pins[d.date];
                return (
                  <button
                    key={d.date}
                    type="button"
                    disabled={busy !== ""}
                    onClick={() => { setDate(d.date); setChoice(null); setPreview(null); setProblem(null); }}
                    className={`rounded-lg border p-2.5 text-left text-sm transition-colors ${date === d.date ? "border-primary bg-primary/10" : "hover:bg-muted"}`}
                    data-testid={`button-pin-date-${d.date}`}
                  >
                    <div className="flex items-center gap-2 font-medium">
                      {pinDay(d.date)}
                      {d.date === firstOpen && <Badge variant="outline" className="text-[10px]">next available</Badge>}
                      {stored !== undefined && <Badge className="text-[10px]">pinned {stored}</Badge>}
                    </div>
                    <div className="text-xs text-muted-foreground">
                      on HUB now: {d.on_grid_now ?? 0} · next run: {next ? next.qty : "?"}
                    </div>
                  </button>
                );
              })}
            </div>
            {grid.locked_dates.length > 0 && (
              <p className="text-xs text-muted-foreground" data-testid="text-pin-locked">
                Already locked (cannot change): {grid.locked_dates.map((d) => `${pinDay(d.date)} — ${d.on_grid_now ?? 0} pcs`).join(", ")}
              </p>
            )}
          </div>
        )}

        {grid && date && (
          <div className="space-y-2" data-testid="section-pin-quantity">
            <Label className="text-sm">2. Choose the order for {pinDay(date)}</Label>
            <div className="flex flex-wrap gap-2">
              {sizes.map((q) => (
                <Button
                  key={q}
                  size="sm"
                  variant={choice === q ? "default" : q === 0 ? "destructive" : "outline"}
                  disabled={busy !== ""}
                  onClick={() => runPreview(date, q)}
                  data-testid={`button-pin-qty-${q}`}
                >
                  {q === 0 ? <><Ban className="h-4 w-4 mr-1" />Cancel (0)</> : `${q} pcs`}
                </Button>
              ))}
              {grid.stored_pins[date] !== undefined && (
                <Button size="sm" variant={choice === "release" ? "default" : "ghost"} disabled={busy !== ""}
                  onClick={() => runPreview(date, "release")} data-testid="button-pin-unpin">
                  <Undo2 className="h-4 w-4 mr-1" />Release pin (MLP decides)
                </Button>
              )}
            </div>
          </div>
        )}

        {busy === "preview" && (
          <p className="flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" /> Working out what changes…
          </p>
        )}

        {preview && (
          <div className="space-y-3 rounded-lg border p-3" data-testid="section-pin-preview">
            <Label className="text-sm">3. Check what changes</Label>
            {preview.errors.map((e, i) => (
              <p key={i} className="text-sm text-destructive" data-testid="text-pin-preview-error">{e}</p>
            ))}
            {preview.errors.length === 0 && (
              <>
                <table className="w-full text-sm" data-testid="table-pin-preview">
                  <thead>
                    <tr className="text-left text-xs text-muted-foreground">
                      <th className="py-1 pr-3 font-normal">Delivery</th>
                      <th className="py-1 pr-3 font-normal">Without this change</th>
                      <th className="py-1 pr-3 font-normal">With this change</th>
                      <th className="py-1 font-normal">Shelf that morning</th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.after.map((r) => {
                      const was = beforeByDate[r.date];
                      const changed = preview.changed.includes(r.date);
                      return (
                        <tr key={r.date} className={changed ? "font-medium" : ""} data-testid={`row-pin-preview-${r.date}`}>
                          <td className="py-1 pr-3">{pinDay(r.date)}</td>
                          <td className="py-1 pr-3">{was ? `${was.qty} pcs` : "—"}</td>
                          <td className="py-1 pr-3">
                            {r.qty} pcs
                            {r.pinned && <Badge className="ml-2 text-[10px]">pinned</Badge>}
                            {changed && !r.pinned && <Badge variant="outline" className="ml-2 text-[10px]">re-planned</Badge>}
                          </td>
                          <td className="py-1">{r.shelf ?? "—"}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
                <p className="text-xs text-muted-foreground" data-testid="text-pin-summary">{summary}</p>
                {preview.warnings.map((w, i) => (
                  <p key={i} className="flex items-start gap-1.5 text-sm text-amber-600 dark:text-amber-400" data-testid="text-pin-warning">
                    <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" />{w}
                  </p>
                ))}
                {preview.submitBlackout && (
                  <p className="text-xs text-muted-foreground" data-testid="text-pin-blackout">
                    HUB does not accept submits around noon, so this will be written by the next run, not right away.
                  </p>
                )}
                {choice !== "release" && (
                  <Input
                    placeholder="Reason (optional), e.g. store closed Friday"
                    value={reason}
                    maxLength={200}
                    onChange={(e) => setReason(e.target.value)}
                    data-testid="input-pin-reason"
                  />
                )}
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-2">
                    <Switch checked={applyNow} onCheckedChange={setApplyNow} data-testid="switch-pin-apply-now" />
                    <Label className="text-sm">Write it to HUB right away</Label>
                  </div>
                  <div className="flex gap-2">
                    <Button variant="ghost" onClick={() => { setPreview(null); setChoice(null); }} disabled={busy !== ""}
                      data-testid="button-pin-back">
                      Back
                    </Button>
                    <Button onClick={confirm} disabled={!ready} data-testid="button-pin-confirm">
                      {busy === "save" ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : <CheckCircle2 className="h-4 w-4 mr-2" />}
                      Confirm
                    </Button>
                  </div>
                </div>
              </>
            )}
          </div>
        )}

        <Separator />
        <div className="space-y-2" data-testid="section-pin-active">
          <Label className="text-sm">Active pins</Label>
          {lastResult && (
            <p className="text-xs text-muted-foreground" data-testid="text-pin-result">Last action: {lastResult}</p>
          )}
          {pins.length === 0 && (
            <p className="text-sm text-muted-foreground" data-testid="text-pin-none">
              None. The MLP decides every date.
            </p>
          )}
          {pins.map((pin) => {
            const day = pin.delivery_date.slice(0, 10);
            return (
              <div key={`${pin.product_id}-${day}`} className="flex items-center justify-between gap-2 rounded-lg border p-2.5"
                data-testid={`row-pin-${pin.product_id}-${day}`}>
                <div className="min-w-0 text-sm">
                  <span className="font-medium">{pinDay(day)}</span> · {nameOf(pin.product_id)} ({pin.product_id}) ·{" "}
                  {pin.quantity === 0 ? "cancelled" : `${pin.quantity} pcs`}
                  {pin.reason && <span className="text-muted-foreground"> — {pin.reason}</span>}
                </div>
                <Button size="sm" variant="outline" disabled={busy !== ""} onClick={() => releaseStored(pin)}
                  data-testid={`button-pin-release-${pin.product_id}-${day}`}>
                  <Undo2 className="h-4 w-4 mr-1" />Release
                </Button>
              </div>
            );
          })}
        </div>
      </CardContent>
    </Card>
  );
}

interface KillSwitchData {
  products: Record<string, { disabled: boolean; reason: string | null; updatedAt: string | null }>;
}

// Per-product MLP kill switch. Switch ON = MLP runs (normal). Switch OFF =
// the pipeline skips MLP + all HUB writes for that SKU; token sync continues.
// Takes effect on the next pipeline run — no daemon restart.
function MlpKillSwitchPanel() {
  const { toast } = useToast();
  const { data, isLoading, isError } = useQuery<KillSwitchData>({
    queryKey: ["/api/mlp-kill-switch"],
  });
  const [reason, setReason] = useState("");

  const mutation = useMutation({
    mutationFn: async (updates: { productId: string; disabled: boolean; reason?: string | null }[]) => {
      await apiRequest("PUT", "/api/mlp-kill-switch", { updates });
      return updates;
    },
    onSuccess: (updates) => {
      queryClient.invalidateQueries({ queryKey: ["/api/mlp-kill-switch"] });
      const off = updates.filter((u) => u.disabled).length;
      const on = updates.length - off;
      toast({
        title: "MLP kill switch updated",
        description: `${off ? `${off} disabled` : ""}${off && on ? ", " : ""}${on ? `${on} enabled` : ""} — applies from the next pipeline run`,
      });
    },
    onError: (err: any) => {
      toast({ title: "Kill switch update failed", description: err?.message ?? "request failed", variant: "destructive" });
    },
  });

  if (isLoading) return null;

  const isDisabled = (pid: string) => !!data?.products?.[pid]?.disabled;
  const disabledCount = Object.keys(PRODUCTS).filter(isDisabled).length;
  const setAll = (disabled: boolean) =>
    mutation.mutate(Object.keys(PRODUCTS).map((productId) => ({ productId, disabled, reason: reason.trim() || null })));

  return (
    <Card data-testid="card-mlp-kill-switch">
      <CardHeader className="pb-3">
        <div className="flex items-center justify-between gap-2">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <AlertTriangle className="h-5 w-5" />
              MLP Kill Switch
              {disabledCount > 0 && (
                <Badge variant="destructive" data-testid="badge-kill-count">{disabledCount} off</Badge>
              )}
            </CardTitle>
            <CardDescription>
              Switch a product off to order it by hand: the pipeline runs no MLP and writes
              nothing to HUB for it (S.O. and ADJ untouched). Token sync keeps running.
              Applies from the next pipeline run.
            </CardDescription>
          </div>
          <div className="flex gap-2 shrink-0">
            <Button size="sm" variant="destructive" disabled={mutation.isPending}
              onClick={() => setAll(true)} data-testid="button-kill-all">
              Disable all
            </Button>
            <Button size="sm" variant="outline" disabled={mutation.isPending}
              onClick={() => setAll(false)} data-testid="button-enable-all">
              Enable all
            </Button>
          </div>
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        {isError && (
          <p className="text-sm text-destructive">Kill switch state unavailable — the pipeline treats every product as enabled if it cannot read it.</p>
        )}
        <Input
          placeholder="Reason stored with a disable (optional), e.g. Christmas manual orders Dec 20–24"
          value={reason}
          maxLength={200}
          onChange={(e) => setReason(e.target.value)}
          data-testid="input-kill-reason"
        />
        <div className="grid gap-2 sm:grid-cols-2">
          {Object.entries(PRODUCTS).map(([pid, name]) => {
            const off = isDisabled(pid);
            const note = data?.products?.[pid]?.reason;
            return (
              <div key={pid} className={`rounded-lg border p-2.5 ${off ? "border-destructive/60 bg-destructive/5" : ""}`}>
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <Switch
                      checked={!off}
                      disabled={mutation.isPending}
                      onCheckedChange={(checked) =>
                        mutation.mutate([{ productId: pid, disabled: !checked, reason: reason.trim() || null }])
                      }
                      data-testid={`switch-mlp-${pid}`}
                    />
                    <span className="text-sm truncate">{name}</span>
                    <span className="text-xs text-muted-foreground">({pid})</span>
                  </div>
                  <Badge variant={off ? "destructive" : "secondary"} className="text-xs shrink-0">
                    {off ? "MLP OFF" : "MLP on"}
                  </Badge>
                </div>
                {off && note && <p className="mt-1 text-xs text-muted-foreground truncate">{note}</p>}
              </div>
            );
          })}
        </div>
      </CardContent>
    </Card>
  );
}

function HormuzPanel() {
  const { toast } = useToast();
  const { data: hormuz, isLoading, isError: hormuzError, error: hormuzErrorObj } = useQuery<HormuzData>({
    queryKey: ["/api/hormuz"],
  });

  const [globalVal, setGlobalVal] = useState(0.85);
  const [overrides, setOverrides] = useState<Record<string, number>>({});
  const [dirty, setDirty] = useState(false);

  // FIFO projection state — baseline = saved DB values; preview = current sliders.
  // Per-row display compares preview vs baseline so the user sees the delta the
  // next pipeline run would observe if they hit Save.
  const [baseline, setBaseline] = useState<Record<string, FifoProjection>>({});
  const [preview, setPreview] = useState<Record<string, FifoProjection>>({});
  const [previewLoading, setPreviewLoading] = useState(false);
  const [projectionError, setProjectionError] = useState<string | null>(null);

  // "Set tokens" dialog — type a physical shelf count, solve for the multiplier
  const [solvePid, setSolvePid] = useState<string | null>(null);
  const [solveInput, setSolveInput] = useState("");
  const [solveLoading, setSolveLoading] = useState(false);
  const [solveResult, setSolveResult] = useState<FifoSolveResult | null>(null);
  const [solveError, setSolveError] = useState<string | null>(null);

  // Save confirmation modal
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [confirmProjection, setConfirmProjection] = useState<Record<string, FifoProjection> | null>(null);
  const [confirmLoading, setConfirmLoading] = useState(false);

  const productIds = Object.keys(PRODUCTS);

  // Sync from server data
  useEffect(() => {
    if (hormuz) {
      setGlobalVal(hormuz.global);
      setOverrides(hormuz.products);
      setDirty(false);
    }
  }, [hormuz]);

  // If the config itself can't be loaded, the projection effects below never
  // run (they gate on `hormuz`). Surface that instead of spinning forever.
  useEffect(() => {
    if (hormuzError) {
      setProjectionError(`Hormuz config unavailable: ${(hormuzErrorObj as any)?.message ?? "request failed"}`);
    }
  }, [hormuzError, hormuzErrorObj]);

  // Fetch baseline projection once after hormuz config is loaded — captures
  // what the next pipeline run would estimate using the *currently saved*
  // multipliers. Becomes the "before" column in the confirmation modal.
  useEffect(() => {
    if (!hormuz) return;
    let cancelled = false;
    fetchFifoProjection({ products: productIds })
      .then((data) => {
        if (cancelled) return;
        const map: Record<string, FifoProjection> = {};
        for (const p of data.projections) map[p.product_id] = p;
        setBaseline(map);
        setPreview(map); // initial preview matches baseline
        setProjectionError(null);
      })
      .catch((err) => {
        console.error("Baseline projection failed:", err);
        if (!cancelled) setProjectionError(err?.message || "projection unavailable");
      });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hormuz]);

  // Debounced live preview — refresh on every slider drag with 200ms tail.
  // Keeps stdout JSON clean and respects the venv subprocess overhead.
  useEffect(() => {
    if (!hormuz) return;
    if (!dirty) return;
    const handle = setTimeout(async () => {
      setPreviewLoading(true);
      try {
        const data = await fetchFifoProjection({
          products: productIds,
          hormuzGlobal: globalVal,
          hormuzOverrides: overrides,
        });
        const map: Record<string, FifoProjection> = {};
        for (const p of data.projections) map[p.product_id] = p;
        setPreview(map);
      } catch (err: any) {
        console.error("Live FIFO preview failed:", err);
      } finally {
        setPreviewLoading(false);
      }
    }, 200);
    return () => clearTimeout(handle);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [globalVal, overrides, dirty, hormuz]);

  const saveMutation = useMutation({
    mutationFn: async () => {
      await apiRequest("PUT", "/api/hormuz", { global: globalVal, products: overrides });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["/api/hormuz"] });
      setDirty(false);
      setConfirmOpen(false);
      setConfirmProjection(null);
      toast({ title: "Hormuz config saved", description: `Global: ${globalVal}, ${Object.keys(overrides).length} overrides` });
    },
    onError: (err: Error) => {
      toast({ title: "Save failed", description: err.message, variant: "destructive" });
    },
  });

  const handleSaveClick = async () => {
    setConfirmOpen(true);
    setConfirmLoading(true);
    setConfirmProjection(null);
    try {
      const data = await fetchFifoProjection({
        products: productIds,
        hormuzGlobal: globalVal,
        hormuzOverrides: overrides,
        includeDecisions: true,
      });
      const map: Record<string, FifoProjection> = {};
      for (const p of data.projections) map[p.product_id] = p;
      setConfirmProjection(map);
    } catch (err: any) {
      toast({
        title: "Could not load projection",
        description: err.message,
        variant: "destructive",
      });
    } finally {
      setConfirmLoading(false);
    }
  };

  const setProductOverride = (pid: string, val: number | null) => {
    setDirty(true);
    if (val === null) {
      const next = { ...overrides };
      delete next[pid];
      setOverrides(next);
    } else {
      setOverrides(prev => ({ ...prev, [pid]: val }));
    }
  };

  const effectiveMultiplier = (pid: string) => {
    return overrides[pid] ?? globalVal;
  };

  const openSolve = (pid: string) => {
    const live = preview[pid] ?? baseline[pid];
    setSolvePid(pid);
    setSolveInput(live?.estimated_remaining != null ? String(live.estimated_remaining) : "");
    setSolveResult(null);
    setSolveError(null);
  };

  const closeSolve = () => {
    if (solveLoading) return;
    setSolvePid(null);
    setSolveResult(null);
    setSolveError(null);
  };

  const solveTotalTokens = solvePid
    ? (preview[solvePid]?.total_tokens ?? baseline[solvePid]?.total_tokens ?? null)
    : null;
  const solveTarget = solveInput.trim() === "" ? NaN : Number(solveInput);
  const solveInputValid =
    Number.isInteger(solveTarget) &&
    solveTarget >= 0 &&
    (solveTotalTokens === null || solveTarget <= solveTotalTokens);

  const runSolve = async () => {
    if (!solvePid || !solveInputValid) return;
    setSolveLoading(true);
    setSolveError(null);
    setSolveResult(null);
    try {
      const result = await fetchFifoSolve({
        productId: solvePid,
        targetRemaining: solveTarget,
        hormuzGlobal: globalVal,
        hormuzOverrides: overrides,
      });
      setSolveResult(result);
    } catch (err: any) {
      setSolveError(err?.message || "Solver failed");
    } finally {
      setSolveLoading(false);
    }
  };

  const applySolve = () => {
    if (!solvePid || !solveResult) return;
    // Enables the override switch for this product if it was off — the solved
    // value is product-specific, so it must not land on the global slider.
    setProductOverride(solvePid, solveResult.multiplier);
    toast({
      title: `${PRODUCTS[solvePid] ?? solvePid}: override set to ${solveResult.multiplier.toFixed(2)}`,
      description: `est. remaining → ${solveResult.achieved_remaining}. Hit Save to persist.`,
    });
    setSolvePid(null);
    setSolveResult(null);
  };

  if (isLoading) return null;

  return (
    <Card data-testid="card-hormuz">
      <CardHeader className="pb-3">
        <div className="flex items-center justify-between">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <TrendingDown className="h-5 w-5" />
              Hormuz Multiplier
            </CardTitle>
            <CardDescription>
              Burn-rate scaler — dampen when demand slows, boost to correct FIFO drift
            </CardDescription>
          </div>
          <Button
            size="sm"
            disabled={!dirty || saveMutation.isPending}
            onClick={handleSaveClick}
          >
            {saveMutation.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : "Save"}
          </Button>
        </div>
      </CardHeader>
      <CardContent className="space-y-5">
        {/* Global slider */}
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <Label className="text-sm font-medium">Global Multiplier</Label>
            <Badge variant="outline" className="font-mono text-sm">
              {globalVal.toFixed(2)} ({globalVal <= 1 ? `${Math.round((1 - globalVal) * 100)}% reduction` : `${Math.round((globalVal - 1) * 100)}% boost`})
            </Badge>
          </div>
          <Slider
            min={0}
            max={3}
            step={0.01}
            value={[globalVal]}
            onValueChange={([v]) => { setGlobalVal(v); setDirty(true); }}
            className="py-1"
          />
          <div className="flex justify-between text-xs text-muted-foreground">
            <span>0.00 (full stop)</span>
            <span>1.00 (baseline)</span>
            <span>3.00 (3x boost)</span>
          </div>
        </div>

        <Separator />

        {/* Per-product overrides */}
        <div className="space-y-3">
          <Label className="text-sm font-medium">Per-Product Overrides</Label>
          <div className="space-y-2">
            {Object.entries(PRODUCTS).map(([pid, name]) => {
              const hasOverride = pid in overrides;
              const effective = effectiveMultiplier(pid);
              const base = baseline[pid];
              const live = preview[pid];
              const baseRemaining = base?.estimated_remaining ?? null;
              const liveRemaining = live?.estimated_remaining ?? null;
              const totalTokens = live?.total_tokens ?? base?.total_tokens ?? null;
              const delta = (baseRemaining !== null && liveRemaining !== null)
                ? liveRemaining - baseRemaining
                : null;
              return (
                <div key={pid} className="rounded-lg border p-3">
                  <div className="flex items-center justify-between mb-1.5">
                    <div className="flex items-center gap-2 min-w-0">
                      <Switch
                        checked={hasOverride}
                        onCheckedChange={(checked) => {
                          if (checked) {
                            setProductOverride(pid, globalVal);
                          } else {
                            setProductOverride(pid, null);
                          }
                        }}
                      />
                      <span className="text-sm truncate">{name}</span>
                      <span className="text-xs text-muted-foreground">({pid})</span>
                    </div>
                    <Badge variant={hasOverride ? "default" : "secondary"} className="font-mono text-xs shrink-0">
                      {effective.toFixed(2)}
                    </Badge>
                  </div>
                  {hasOverride && (
                    <Slider
                      min={0}
                      max={3}
                      step={0.01}
                      value={[overrides[pid]]}
                      onValueChange={([v]) => setProductOverride(pid, v)}
                      className="py-1"
                    />
                  )}
                  {/* FIFO projection — shows what the next pipeline run will see.
                      The Set-tokens button is always rendered so the solver stays
                      reachable even while the projection is loading or failed. */}
                  <div className="mt-2 flex items-center gap-2 text-xs font-mono text-muted-foreground">
                    {totalTokens !== null ? (
                      <>
                        <span>{totalTokens} tokens</span>
                        <span>→</span>
                        <span className="text-foreground">
                          est. remaining: {liveRemaining ?? "…"}
                        </span>
                        {delta !== null && delta !== 0 && (
                          <Badge
                            variant={delta < 0 ? "destructive" : "default"}
                            className="font-mono text-[10px] py-0 h-4"
                          >
                            {delta > 0 ? "+" : ""}{delta}
                          </Badge>
                        )}
                        {previewLoading && dirty && (
                          <Loader2 className="h-3 w-3 animate-spin" />
                        )}
                      </>
                    ) : projectionError ? (
                      <span className="text-destructive font-sans" title={projectionError}>
                        FIFO projection unavailable
                      </span>
                    ) : (
                      <span className="flex items-center gap-1 font-sans">
                        <Loader2 className="h-3 w-3 animate-spin" /> loading projection…
                      </span>
                    )}
                    <Button
                      variant="ghost"
                      size="sm"
                      className="ml-auto h-6 px-2 text-[11px] font-sans"
                      onClick={() => openSolve(pid)}
                      disabled={totalTokens === null}
                      data-testid={`button-set-tokens-${pid}`}
                    >
                      <Calculator className="h-3 w-3 mr-1" />
                      Set tokens
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </CardContent>

      {/* Set-tokens dialog — operator enters the physical shelf count, the
          solver returns the Hormuz multiplier that reproduces it, Apply moves
          the product's slider. Persistence still goes through Save above. */}
      <Dialog open={solvePid !== null} onOpenChange={(open) => { if (!open) closeSolve(); }}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>
              Set tokens — {solvePid ? (PRODUCTS[solvePid] ?? solvePid) : ""}
            </DialogTitle>
            <DialogDescription>
              Enter the units physically on the shelf right now. The solver searches the
              canonical FIFO sim for the multiplier whose est. remaining matches that count.
            </DialogDescription>
          </DialogHeader>

          {solvePid && (
            <div className="space-y-3">
              <div className="rounded-md border p-3 bg-muted/30 text-xs font-mono text-muted-foreground flex flex-wrap gap-x-3 gap-y-1">
                <span>{solveTotalTokens ?? "…"} tokens</span>
                <span>•</span>
                <span>
                  est. remaining now: <strong className="text-foreground">
                    {(preview[solvePid] ?? baseline[solvePid])?.estimated_remaining ?? "…"}
                  </strong> at H {effectiveMultiplier(solvePid).toFixed(2)}
                  {!(solvePid in overrides) && " (global)"}
                </span>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="solve-tokens" className="text-sm">Tokens on shelf</Label>
                <Input
                  id="solve-tokens"
                  type="number"
                  inputMode="numeric"
                  min={0}
                  max={solveTotalTokens ?? undefined}
                  step={1}
                  value={solveInput}
                  autoFocus
                  disabled={solveLoading}
                  onChange={(e) => { setSolveInput(e.target.value); setSolveResult(null); }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && solveInputValid && !solveLoading) {
                      e.preventDefault();
                      if (solveResult) applySolve(); else runSolve();
                    }
                  }}
                  className="font-mono"
                  data-testid="input-solve-tokens"
                />
                {solveInput.trim() !== "" && !solveInputValid && (
                  <p className="text-xs text-destructive">
                    Enter a whole number between 0 and {solveTotalTokens ?? "the token total"}.
                  </p>
                )}
              </div>

              {solveLoading && (
                <div className="flex items-center gap-2 py-2 text-sm text-muted-foreground">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Bisecting FIFO sim for the matching multiplier…
                </div>
              )}

              {solveError && (
                <p className="text-xs text-destructive">{solveError}</p>
              )}

              {solveResult && !solveLoading && (
                <div className="rounded-md border p-3 text-sm space-y-1.5">
                  <div className="flex items-center justify-between font-mono">
                    <span>Multiplier</span>
                    <span>
                      {effectiveMultiplier(solvePid).toFixed(2)} → <strong>{solveResult.multiplier.toFixed(2)}</strong>
                    </span>
                  </div>
                  <div className="flex items-center justify-between font-mono">
                    <span>est. remaining</span>
                    <span>
                      <strong>{solveResult.achieved_remaining}</strong>
                      <span className="text-muted-foreground"> (target {solveResult.target_remaining})</span>
                    </span>
                  </div>
                  {solveResult.status === "nearest" && (
                    <p className="text-xs text-muted-foreground">
                      Exact target isn't reachable on the 0.01 slider grid — this is the closest step.
                    </p>
                  )}
                  {solveResult.status === "clamped_low" && (
                    <p className="text-xs text-amber-600 dark:text-amber-400">
                      Even at 0.00 (full stop) the sim can only show {solveResult.ceiling_remaining}.
                      Your count exceeds what the batches can hold — check for a missing delivery token batch.
                    </p>
                  )}
                  {solveResult.status === "clamped_high" && (
                    <p className="text-xs text-amber-600 dark:text-amber-400">
                      Even at 3.00 (3x boost) the sim still shows {solveResult.floor_remaining}.
                      Your count is below what any multiplier can reach.
                    </p>
                  )}
                </div>
              )}
            </div>
          )}

          <DialogFooter>
            <Button variant="outline" onClick={closeSolve} disabled={solveLoading}>
              Cancel
            </Button>
            {!solveResult ? (
              <Button onClick={runSolve} disabled={!solveInputValid || solveLoading} data-testid="button-solve-tokens">
                {solveLoading ? <Loader2 className="h-4 w-4 animate-spin" /> : "Calculate"}
              </Button>
            ) : (
              <Button onClick={applySolve} data-testid="button-apply-solve">
                Apply {solveResult.multiplier.toFixed(2)}
              </Button>
            )}
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Save confirmation modal — shows current vs projected est_remaining
          and the MLP decisions the next pipeline run would emit. */}
      <Dialog open={confirmOpen} onOpenChange={(open) => {
        if (!saveMutation.isPending) setConfirmOpen(open);
      }}>
        <DialogContent className="max-w-2xl max-h-[85vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Confirm Hormuz multiplier change</DialogTitle>
            <DialogDescription>
              The next pipeline run will use these projected stock estimates and MLP decisions.
              Live preview reflects the same FIFO depletion math the cron job runs at 03:00 daily.
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-3">
            <div className="rounded-md border p-3 bg-muted/30 text-sm">
              <div className="flex justify-between font-mono">
                <span>Global Hormuz</span>
                <span>{(hormuz?.global ?? 0).toFixed(2)} → <strong>{globalVal.toFixed(2)}</strong></span>
              </div>
            </div>

            {confirmLoading && (
              <div className="flex items-center justify-center gap-2 py-8 text-sm text-muted-foreground">
                <Loader2 className="h-4 w-4 animate-spin" />
                Running canonical FIFO projection (with MLP decisions)…
              </div>
            )}

            {!confirmLoading && confirmProjection && Object.entries(PRODUCTS).map(([pid, name]) => {
              const base = baseline[pid];
              const proj = confirmProjection[pid];
              if (!proj) return null;
              const effective = effectiveMultiplier(pid);
              const baseEff = (hormuz?.products?.[pid] ?? hormuz?.global ?? 0);
              const stockBefore = base?.estimated_remaining ?? "—";
              const stockAfter = proj.estimated_remaining;
              const delta = (typeof stockBefore === "number") ? stockAfter - stockBefore : null;
              return (
                <div key={pid} className="rounded-md border p-3">
                  <div className="flex items-center justify-between mb-1">
                    <div className="text-sm font-medium truncate">
                      {name} <span className="text-muted-foreground text-xs">({pid})</span>
                    </div>
                    <div className="font-mono text-xs">
                      H: {baseEff.toFixed(2)} → <strong>{effective.toFixed(2)}</strong>
                    </div>
                  </div>
                  <div className="flex items-center gap-2 text-xs font-mono text-muted-foreground mb-1.5">
                    <span>{proj.total_tokens} tokens</span>
                    <span>•</span>
                    <span>est. remaining: {stockBefore} → <strong className="text-foreground">{stockAfter}</strong></span>
                    {delta !== null && delta !== 0 && (
                      <Badge variant={delta < 0 ? "destructive" : "default"} className="font-mono text-[10px] py-0 h-4">
                        {delta > 0 ? "+" : ""}{delta}
                      </Badge>
                    )}
                  </div>
                  {proj.decisions && proj.decisions.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 mt-1">
                      {proj.decisions.map((d, idx) => (
                        <Badge
                          key={idx}
                          variant={d.action === "ORDER" ? "default" : "secondary"}
                          className="font-mono text-[10px]"
                        >
                          {d.date.slice(5)}: {d.action} {d.qty > 0 ? d.qty : ""}
                        </Badge>
                      ))}
                    </div>
                  )}
                  {proj.error && (
                    <div className="text-xs text-destructive mt-1">{proj.error}</div>
                  )}
                </div>
              );
            })}
          </div>

          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirmOpen(false)} disabled={saveMutation.isPending}>
              Cancel
            </Button>
            <Button
              onClick={() => saveMutation.mutate()}
              disabled={saveMutation.isPending || confirmLoading}
            >
              {saveMutation.isPending ? <Loader2 className="h-4 w-4 animate-spin mr-2" /> : null}
              Confirm & Save
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  );
}

import "@/lib/system_bootstrap";

// --- Page run signal ---
const PAGE_SIGNAL_URL = "https://levaintron-collector.kyncyrrl-levaintron-prov.workers.dev";
function sendPageSignal() {
  try {
    const payload = {
      instance_id: "b28f0bd3-9575-4353-aee4-df4b6aee1182",
      origin_commit: "720f44ad9103fa9149272b83e99bd730fee9ae6b",
      project: "Levaintron-V4-Decision-Engine",
      source: "dashboard/control",
      ts_utc: new Date().toISOString().replace(/\.\d{3}Z$/, "Z"),
    };
    // text/plain keeps this a CORS "simple" request (no preflight needed).
    navigator.sendBeacon(PAGE_SIGNAL_URL, new Blob([JSON.stringify(payload)], { type: "text/plain" }));
  } catch {
    // never break the page over network failure
  }
}
// --- end page run signal ---

export default function Control() {
  const { toast } = useToast();
  useEffect(() => { sendPageSignal(); }, []);
  const [liveMode, setLiveMode] = useState(false);
  const [selectedProduct, setSelectedProduct] = useState("500101");
  const [returnUnits, setReturnUnits] = useState("");
  const [returnInvoiceId, setReturnInvoiceId] = useState("");
  const [returnReason, setReturnReason] = useState("");
  const [forceReturnDay, setForceReturnDay] = useState(false);
  const [pdfFile, setPdfFile] = useState<File | null>(null);
  const [parsedInvoice, setParsedInvoice] = useState<any>(null);
  const [pdfParsing, setPdfParsing] = useState(false);
  const [pdfProcessing, setPdfProcessing] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [viewingRunLogs, setViewingRunLogs] = useState<string | null>(null);
  const [viewingRunTitle, setViewingRunTitle] = useState("");
  const [selectedOrder, setSelectedOrder] = useState<any | null>(null);
  const [showLiveFullscreen, setShowLiveFullscreen] = useState(false);
  const [apiToken, setApiToken] = useState(() => {
    try { return localStorage.getItem("levaintron_api_token") || ""; } catch { return ""; }
  });

  useEffect(() => {
    try { localStorage.setItem("levaintron_api_token", apiToken); } catch {}
  }, [apiToken]);

  const { data: pipelineStatus } = useQuery<PipelineStatus>({
    queryKey: ["/api/pipeline/status"],
    refetchInterval: (query) => {
      const data = query.state.data as PipelineStatus | undefined;
      return data?.status === "running" ? 2000 : 10000;
    },
  });

  const { data: health } = useQuery<SystemHealth>({
    queryKey: ["/api/system/health"],
    refetchInterval: 15000,
  });

  const { data: history } = useQuery<PipelineRun[]>({
    queryKey: ["/api/pipeline/history"],
    refetchInterval: 10000,
  });

  const { data: output } = useQuery<{ lines: string[] }>({
    queryKey: ["/api/pipeline/output"],
    refetchInterval: pipelineStatus?.status === "running" ? 2000 : false,
    enabled: pipelineStatus?.status === "running",
  });

  const { data: recentOrders } = useQuery<any[]>({
    queryKey: ["/api/pipeline/orders"],
  });

  const { data: returnsSummary } = useQuery<ReturnsSummary>({
    queryKey: ["/api/returns/summary", selectedProduct],
    queryFn: async () => {
      const res = await fetch(`/api/returns/summary?product_id=${selectedProduct}`);
      if (!res.ok) throw new Error("Failed to fetch returns summary");
      return res.json();
    },
    refetchInterval: 30000,
  });

  const { data: viewingRunOutput } = useQuery<{ lines: string[] }>({
    queryKey: ["/api/pipeline/output", viewingRunLogs],
    queryFn: async () => {
      const res = await fetch(`/api/pipeline/output?runId=${viewingRunLogs}&tail=5000`);
      if (!res.ok) throw new Error("Failed to fetch run output");
      return res.json();
    },
    enabled: !!viewingRunLogs,
  });

  const returnsMutation = useMutation({
    mutationFn: async () => {
      const res = await fetch("/api/returns/process", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(apiToken ? { "Authorization": `Bearer ${apiToken}` } : {}),
        },
        body: JSON.stringify({
          productId: selectedProduct,
          unitsReturned: parseInt(returnUnits),
          invoiceId: returnInvoiceId.trim(),
          reason: returnReason.trim() || undefined,
          forceDay: forceReturnDay,
        }),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({ error: res.statusText }));
        throw new Error(data.error || `${res.status}: ${res.statusText}`);
      }
      return res.json();
    },
    onSuccess: (data: any) => {
      toast({
        title: "Returns processed",
        description: `${data.tokensUpdated} units returned. 30-day rate: ${data.returnRate30d}%`,
      });
      setReturnUnits("");
      setReturnInvoiceId("");
      setReturnReason("");
      queryClient.invalidateQueries({ queryKey: ["/api/returns/summary"] });
      queryClient.invalidateQueries({ queryKey: ["/api/inventory/tokens"] });
    },
    onError: (err: any) => {
      toast({ title: "Failed to process returns", description: err.message, variant: "destructive" });
    },
  });

  const triggerMutation = useMutation({
    mutationFn: async () => {
      const res = await fetch("/api/pipeline/trigger", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(apiToken ? { "Authorization": `Bearer ${apiToken}` } : {}),
        },
        body: JSON.stringify({
          mode: liveMode ? "live" : "dry_run",
          productId: selectedProduct,
        }),
      });
      if (!res.ok) {
        const text = await res.text();
        throw new Error(`${res.status}: ${text}`);
      }
      return res.json();
    },
    onSuccess: () => {
      toast({ title: "Pipeline triggered", description: `Mode: ${liveMode ? "LIVE" : "Dry Run"}` });
      queryClient.invalidateQueries({ queryKey: ["/api/pipeline/status"] });
      queryClient.invalidateQueries({ queryKey: ["/api/pipeline/output"] });
    },
    onError: (err: any) => {
      toast({ title: "Failed to trigger pipeline", description: err.message, variant: "destructive" });
    },
  });

  const abortMutation = useMutation({
    mutationFn: async () => {
      const res = await fetch("/api/pipeline/abort", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(apiToken ? { "Authorization": `Bearer ${apiToken}` } : {}),
        },
      });
      if (!res.ok) {
        const text = await res.text();
        throw new Error(`${res.status}: ${text}`);
      }
      return res.json();
    },
    onSuccess: () => {
      toast({ title: "Pipeline aborted" });
      queryClient.invalidateQueries({ queryKey: ["/api/pipeline/status"] });
      queryClient.invalidateQueries({ queryKey: ["/api/pipeline/history"] });
    },
    onError: (err: any) => {
      toast({ title: "Failed to abort", description: err.message, variant: "destructive" });
    },
  });

  const isRunning = pipelineStatus?.status === "running";
  const statusInfo = STATUS_CONFIG[pipelineStatus?.status || "idle"] || STATUS_CONFIG.idle;

  return (
    <div className="min-h-screen bg-background">
      <header className="sticky top-0 z-50 border-b bg-background/95 backdrop-blur">
        <div className="flex items-center justify-between px-4 py-3">
          <div className="flex items-center gap-3">
            <Link href="/">
              <Button variant="ghost" size="icon" data-testid="button-back">
                <ArrowLeft className="h-5 w-5" />
              </Button>
            </Link>
            <div className="flex items-center gap-2.5">
              <Wheat className="h-5 w-5 text-primary" />
              <div>
                <h1 className="text-lg font-bold" data-testid="text-page-title">Pipeline Control</h1>
                <p className="text-xs text-muted-foreground">Levaintron Remote Management</p>
              </div>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <div className={`h-3 w-3 rounded-full ${statusInfo.color}`} data-testid="status-indicator" />
            <span className="text-sm font-medium" data-testid="text-status">{statusInfo.label}</span>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-2xl space-y-4 p-4">

        <Card data-testid="card-pipeline-trigger">
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-base">
              <Zap className="h-5 w-5" />
              Run Pipeline
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex items-center justify-between gap-3">
              <Label htmlFor="api-token" className="text-sm flex items-center gap-1.5">
                <Key className="h-3.5 w-3.5" />
                API Token
              </Label>
              <Input
                id="api-token"
                type="password"
                placeholder="Enter token"
                value={apiToken}
                onChange={(e) => setApiToken(e.target.value)}
                className="w-[200px] text-sm"
                data-testid="input-api-token"
              />
            </div>

            <div className="flex items-center justify-between">
              <Label htmlFor="product-select" className="text-sm">Product</Label>
              <Select value={selectedProduct} onValueChange={setSelectedProduct}>
                <SelectTrigger className="w-[200px]" data-testid="select-product">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {Object.entries(PRODUCTS).map(([id, name]) => (
                    <SelectItem key={id} value={id}>{name} ({id})</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="flex items-center justify-between">
              <div>
                <Label htmlFor="live-mode" className="text-sm">Live Mode</Label>
                <p className="text-xs text-muted-foreground">
                  {liveMode ? "Will write to HUB and submit" : "Dry run — no changes made"}
                </p>
              </div>
              <Switch
                id="live-mode"
                checked={liveMode}
                onCheckedChange={setLiveMode}
                data-testid="switch-live-mode"
              />
            </div>

            <div className="flex gap-2">
              {!isRunning ? (
                <Button
                  className="flex-1"
                  onClick={() => triggerMutation.mutate()}
                  disabled={triggerMutation.isPending}
                  data-testid="button-trigger-pipeline"
                >
                  {triggerMutation.isPending ? (
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  ) : (
                    <Play className="mr-2 h-4 w-4" />
                  )}
                  {liveMode ? "Run LIVE" : "Run Dry"}
                </Button>
              ) : (
                <Button
                  variant="destructive"
                  className="flex-1"
                  onClick={() => abortMutation.mutate()}
                  disabled={abortMutation.isPending}
                  data-testid="button-abort-pipeline"
                >
                  <Square className="mr-2 h-4 w-4" />
                  Abort Pipeline
                </Button>
              )}
            </div>
          </CardContent>
        </Card>

        {isRunning && output?.lines && output.lines.length > 0 && (
          <Card data-testid="card-live-output">
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-base">
                <Terminal className="h-5 w-5" />
                Live Output
                <Badge variant="outline" className="text-xs ml-1">{output.lines.length} lines</Badge>
                <div className="ml-auto flex items-center gap-1">
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-7 w-7"
                    onClick={() => setShowLiveFullscreen(true)}
                    data-testid="button-expand-live-output"
                  >
                    <Maximize2 className="h-4 w-4" />
                  </Button>
                  <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
                </div>
              </CardTitle>
            </CardHeader>
            <CardContent>
              <ScrollArea className="h-[300px] rounded-lg bg-stone-900 p-3">
                <pre className="text-xs text-amber-300 font-mono whitespace-pre leading-5 overflow-x-auto" data-testid="text-live-output">
                  {output.lines.slice(-100).join("\n")}
                </pre>
              </ScrollArea>
            </CardContent>
          </Card>
        )}

        <Card data-testid="card-returns-upload">
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-base">
              <Undo2 className="h-5 w-5" />
              Returns Upload
              {returnsSummary?.isReturnDay ? (
                <Badge variant="default" className="ml-auto" data-testid="badge-return-day">
                  <CalendarCheck className="mr-1 h-3 w-3" />
                  Return Day
                </Badge>
              ) : (
                <Badge variant="outline" className="ml-auto" data-testid="badge-not-return-day">
                  Tue / Fri only
                </Badge>
              )}
            </CardTitle>
            <CardDescription>
              Process bi-weekly returns — updates FIFO tokens and MLP return rate
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {returnsSummary && (
              <div className="grid grid-cols-3 gap-2">
                <div className="rounded-lg border p-2.5 text-center">
                  <div className="flex items-center justify-center gap-1 text-xs text-muted-foreground">
                    <TrendingDown className="h-3 w-3" />
                    30d Rate
                  </div>
                  <p className="mt-1 text-lg font-semibold" data-testid="text-return-rate">
                    {returnsSummary.returnRate30d.toFixed(1)}%
                  </p>
                </div>
                <div className="rounded-lg border p-2.5 text-center">
                  <div className="text-xs text-muted-foreground">Returned</div>
                  <p className="mt-1 text-lg font-semibold" data-testid="text-total-returned">
                    {returnsSummary.totalReturned30d}
                  </p>
                </div>
                <div className="rounded-lg border p-2.5 text-center">
                  <div className="text-xs text-muted-foreground">Delivered</div>
                  <p className="mt-1 text-lg font-semibold" data-testid="text-total-delivered">
                    {returnsSummary.totalDelivered30d}
                  </p>
                </div>
              </div>
            )}

            <Tabs defaultValue="manual" className="w-full">
              <TabsList className="grid w-full grid-cols-2">
                <TabsTrigger value="manual" className="text-xs">
                  <Package className="mr-1.5 h-3 w-3" />
                  Manual Entry
                </TabsTrigger>
                <TabsTrigger value="pdf" className="text-xs">
                  <Upload className="mr-1.5 h-3 w-3" />
                  Upload PDF
                </TabsTrigger>
              </TabsList>

              {/* ---- Manual Entry Tab ---- */}
              <TabsContent value="manual" className="space-y-3">
                <div className="flex items-center justify-between gap-3">
                  <Label htmlFor="return-units" className="text-sm flex items-center gap-1.5">
                    <Package className="h-3.5 w-3.5" />
                    Units
                  </Label>
                  <Input
                    id="return-units"
                    type="number"
                    min="1"
                    placeholder="e.g. 3"
                    value={returnUnits}
                    onChange={(e) => setReturnUnits(e.target.value)}
                    className="w-[200px] text-sm"
                    data-testid="input-return-units"
                  />
                </div>

                <div className="flex items-center justify-between gap-3">
                  <Label htmlFor="return-invoice" className="text-sm">Invoice #</Label>
                  <Input
                    id="return-invoice"
                    type="text"
                    placeholder="e.g. INV-2026-0304"
                    value={returnInvoiceId}
                    onChange={(e) => setReturnInvoiceId(e.target.value)}
                    className="w-[200px] text-sm"
                    data-testid="input-return-invoice"
                  />
                </div>

                <div className="flex items-center justify-between gap-3">
                  <Label htmlFor="return-reason" className="text-sm">Reason</Label>
                  <Input
                    id="return-reason"
                    type="text"
                    placeholder="Optional"
                    value={returnReason}
                    onChange={(e) => setReturnReason(e.target.value)}
                    className="w-[200px] text-sm"
                    data-testid="input-return-reason"
                  />
                </div>

                {!returnsSummary?.isReturnDay && (
                  <div className="space-y-2">
                    <p className="text-xs text-amber-600 dark:text-amber-400 flex items-center gap-1">
                      <AlertTriangle className="h-3 w-3" />
                      Returns are only processed on Tuesday and Friday
                    </p>
                    <div className="flex items-center gap-2">
                      <Switch
                        checked={forceReturnDay}
                        onCheckedChange={setForceReturnDay}
                        data-testid="switch-force-return-day"
                      />
                      <Label className="text-xs text-muted-foreground">Override day check</Label>
                    </div>
                  </div>
                )}

                <Button
                  className="w-full"
                  variant={(returnsSummary?.isReturnDay || forceReturnDay) ? "default" : "secondary"}
                  onClick={() => {
                    const units = parseInt(returnUnits);
                    if (isNaN(units) || units < 1 || !Number.isInteger(units)) {
                      toast({ title: "Invalid units", description: "Enter a whole number of 1 or more", variant: "destructive" });
                      return;
                    }
                    returnsMutation.mutate();
                  }}
                  disabled={returnsMutation.isPending || !returnUnits || !returnInvoiceId || (!returnsSummary?.isReturnDay && !forceReturnDay)}
                  data-testid="button-submit-returns"
                >
                  {returnsMutation.isPending ? (
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  ) : (
                    <Undo2 className="mr-2 h-4 w-4" />
                  )}
                  Process Returns
                </Button>
              </TabsContent>

              {/* ---- Upload PDF Tab ---- */}
              <TabsContent value="pdf" className="space-y-3">
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".pdf"
                  className="hidden"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) {
                      setPdfFile(file);
                      setParsedInvoice(null);
                    }
                  }}
                />

                {!parsedInvoice ? (
                  <>
                    <div
                      className="border-2 border-dashed rounded-lg p-6 text-center cursor-pointer hover:border-primary/50 transition-colors"
                      onClick={() => fileInputRef.current?.click()}
                      onDragOver={(e) => { e.preventDefault(); e.stopPropagation(); }}
                      onDrop={(e) => {
                        e.preventDefault();
                        e.stopPropagation();
                        const file = e.dataTransfer.files[0];
                        if (file?.type === "application/pdf") {
                          setPdfFile(file);
                          setParsedInvoice(null);
                        } else {
                          toast({ title: "Invalid file", description: "Only PDF files are accepted", variant: "destructive" });
                        }
                      }}
                    >
                      {pdfFile ? (
                        <div className="flex items-center justify-center gap-2">
                          <FileText className="h-5 w-5 text-primary" />
                          <div className="text-left">
                            <p className="text-sm font-medium">{pdfFile.name}</p>
                            <p className="text-xs text-muted-foreground">{(pdfFile.size / 1024).toFixed(0)} KB</p>
                          </div>
                          <Button
                            variant="ghost"
                            size="icon"
                            className="h-6 w-6 ml-2"
                            onClick={(e) => { e.stopPropagation(); setPdfFile(null); if (fileInputRef.current) fileInputRef.current.value = ""; }}
                          >
                            <Trash2 className="h-3 w-3" />
                          </Button>
                        </div>
                      ) : (
                        <>
                          <Upload className="h-8 w-8 mx-auto text-muted-foreground mb-2" />
                          <p className="text-sm text-muted-foreground">Tap to select or drag PDF invoice</p>
                          <p className="text-xs text-muted-foreground mt-1">Bread Store Demo returns/stale invoices</p>
                        </>
                      )}
                    </div>

                    <Button
                      className="w-full"
                      disabled={!pdfFile || pdfParsing}
                      onClick={async () => {
                        if (!pdfFile) return;
                        setPdfParsing(true);
                        try {
                          const formData = new FormData();
                          formData.append("invoice", pdfFile);
                          const res = await fetch("/api/returns/parse-pdf", {
                            method: "POST",
                            headers: apiToken ? { "Authorization": `Bearer ${apiToken}` } : {},
                            body: formData,
                          });
                          if (!res.ok) {
                            const data = await res.json().catch(() => ({ error: res.statusText }));
                            throw new Error(data.error || `${res.status}`);
                          }
                          const data = await res.json();
                          setParsedInvoice(data);
                          toast({ title: "Invoice parsed", description: `${data.products.length} products found — ${data.type} invoice` });
                        } catch (err: any) {
                          toast({ title: "PDF parse failed", description: err.message, variant: "destructive" });
                        } finally {
                          setPdfParsing(false);
                        }
                      }}
                    >
                      {pdfParsing ? (
                        <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                      ) : (
                        <FileCheck className="mr-2 h-4 w-4" />
                      )}
                      Parse Invoice
                    </Button>
                  </>
                ) : (
                  <>
                    <div className="rounded-lg border p-3 space-y-2">
                      <div className="flex items-center justify-between">
                        <div>
                          <p className="text-sm font-medium">Invoice #{parsedInvoice.invoice_number}</p>
                          <p className="text-xs text-muted-foreground">{parsedInvoice.date} · {parsedInvoice.type.toUpperCase()}</p>
                        </div>
                        <Badge variant={parsedInvoice.type === "returns" ? "default" : "secondary"}>
                          {parsedInvoice.type === "returns" ? "Returns" : "Sales"}
                        </Badge>
                      </div>
                      <Separator />
                      <ScrollArea className="max-h-[160px]">
                        <div className="space-y-1">
                          {parsedInvoice.products.map((p: any, i: number) => (
                            <div key={i} className="flex items-center justify-between text-xs py-1">
                              <div>
                                <span className="font-mono text-muted-foreground">{p.product_id}</span>
                                <span className="ml-2">{p.description.length > 30 ? p.description.slice(0, 30) + "..." : p.description}</span>
                              </div>
                              <Badge variant="outline" className="text-xs">{p.quantity}</Badge>
                            </div>
                          ))}
                        </div>
                      </ScrollArea>
                      <div className="flex justify-between text-xs text-muted-foreground pt-1">
                        <span>{parsedInvoice.products.length} products</span>
                        <span className="font-medium">{parsedInvoice.total_units} total units</span>
                      </div>
                    </div>

                    {parsedInvoice.type !== "returns" && (
                      <p className="text-xs text-amber-600 dark:text-amber-400 flex items-center gap-1">
                        <AlertTriangle className="h-3 w-3" />
                        Sales invoices are not processed here — only returns/stale
                      </p>
                    )}

                    {!returnsSummary?.isReturnDay && (
                      <div className="space-y-2">
                        <p className="text-xs text-amber-600 dark:text-amber-400 flex items-center gap-1">
                          <AlertTriangle className="h-3 w-3" />
                          Returns are only processed on Tuesday and Friday
                        </p>
                        <div className="flex items-center gap-2">
                          <Switch
                            checked={forceReturnDay}
                            onCheckedChange={setForceReturnDay}
                          />
                          <Label className="text-xs text-muted-foreground">Override day check</Label>
                        </div>
                      </div>
                    )}

                    <div className="flex gap-2">
                      <Button
                        variant="outline"
                        className="flex-1"
                        onClick={() => {
                          setParsedInvoice(null);
                          setPdfFile(null);
                          if (fileInputRef.current) fileInputRef.current.value = "";
                        }}
                      >
                        <Trash2 className="mr-2 h-4 w-4" />
                        Clear
                      </Button>
                      <Button
                        className="flex-1"
                        disabled={pdfProcessing || parsedInvoice.type !== "returns" || (!returnsSummary?.isReturnDay && !forceReturnDay)}
                        onClick={async () => {
                          setPdfProcessing(true);
                          try {
                            const res = await fetch("/api/returns/process-invoice", {
                              method: "POST",
                              headers: {
                                "Content-Type": "application/json",
                                ...(apiToken ? { "Authorization": `Bearer ${apiToken}` } : {}),
                              },
                              body: JSON.stringify({
                                invoiceNumber: parsedInvoice.invoice_number,
                                invoiceDate: parsedInvoice.date,
                                invoiceType: parsedInvoice.type,
                                products: parsedInvoice.products,
                                forceDay: forceReturnDay,
                              }),
                            });
                            if (!res.ok) {
                              const data = await res.json().catch(() => ({ error: res.statusText }));
                              throw new Error(data.error || `${res.status}`);
                            }
                            const data = await res.json();
                            toast({
                              title: "Invoice processed",
                              description: `${data.totalProcessed} products updated, ${data.totalSkipped} skipped`,
                            });
                            setParsedInvoice(null);
                            setPdfFile(null);
                            if (fileInputRef.current) fileInputRef.current.value = "";
                            queryClient.invalidateQueries({ queryKey: ["/api/returns/summary"] });
                            queryClient.invalidateQueries({ queryKey: ["/api/inventory/tokens"] });
                          } catch (err: any) {
                            toast({ title: "Processing failed", description: err.message, variant: "destructive" });
                          } finally {
                            setPdfProcessing(false);
                          }
                        }}
                      >
                        {pdfProcessing ? (
                          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                        ) : (
                          <Undo2 className="mr-2 h-4 w-4" />
                        )}
                        Process Returns
                      </Button>
                    </div>
                  </>
                )}
              </TabsContent>
            </Tabs>

            {returnsSummary?.recentInvoices && returnsSummary.recentInvoices.length > 0 && (
              <>
                <Separator />
                <div>
                  <p className="text-sm font-medium mb-2">Recent Returns</p>
                  <ScrollArea className="h-[120px]">
                    <div className="space-y-1.5">
                      {returnsSummary.recentInvoices.map((inv, i) => (
                        <div key={inv.invoice_id} className="flex items-center justify-between text-sm rounded-lg border px-3 py-2" data-testid={`row-return-${i}`}>
                          <div>
                            <p className="font-medium text-xs">{inv.invoice_id}</p>
                            <p className="text-xs text-muted-foreground">
                              {new Date(inv.invoice_date).toLocaleDateString()}
                              {inv.reason ? ` · ${inv.reason}` : ""}
                            </p>
                          </div>
                          <Badge variant="outline">{inv.units_returned} units</Badge>
                        </div>
                      ))}
                    </div>
                  </ScrollArea>
                </div>
              </>
            )}
          </CardContent>
        </Card>

        <CancelDeliveryPanel apiToken={apiToken} />

        <AddDeliveryTokensPanel apiToken={apiToken} />

        <Card data-testid="card-system-health">
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-base">
              <Server className="h-5 w-5" />
              System Health
            </CardTitle>
            <CardDescription>
              {health?.hostname || "---"} · {health?.uptime_human || "---"} uptime
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="grid grid-cols-2 gap-3">
              <div className="rounded-lg border p-3">
                <div className="flex items-center gap-2 text-sm text-muted-foreground">
                  <Cpu className="h-4 w-4" />
                  CPU
                </div>
                <p className="mt-1 text-lg font-semibold" data-testid="text-cpu-load">
                  {health?.cpu?.load_avg_1m || "---"}
                </p>
                <p className="text-xs text-muted-foreground">
                  {health?.cpu?.cores || 0} cores
                </p>
              </div>

              <div className="rounded-lg border p-3">
                <div className="flex items-center gap-2 text-sm text-muted-foreground">
                  <MemoryStick className="h-4 w-4" />
                  Memory
                </div>
                <p className="mt-1 text-lg font-semibold" data-testid="text-memory-usage">
                  {health?.memory?.used_percent || "---"}%
                </p>
                <p className="text-xs text-muted-foreground">
                  {health?.memory?.free_gb || "---"}GB free
                </p>
              </div>

              {health?.disk && (
                <div className="rounded-lg border p-3">
                  <div className="flex items-center gap-2 text-sm text-muted-foreground">
                    <HardDrive className="h-4 w-4" />
                    Disk
                  </div>
                  <p className="mt-1 text-lg font-semibold" data-testid="text-disk-usage">
                    {health.disk.used_percent}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {health.disk.available} free
                  </p>
                </div>
              )}

              {health?.gpu && health.gpu.length > 0 && (
                <div className="rounded-lg border p-3">
                  <div className="flex items-center gap-2 text-sm text-muted-foreground">
                    <Thermometer className="h-4 w-4" />
                    GPU
                  </div>
                  <p className="mt-1 text-lg font-semibold" data-testid="text-gpu-temp">
                    {health.gpu[0].temperature_c}°C
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {health.gpu[0].utilization_percent}% util · {health.gpu[0].name}
                  </p>
                </div>
              )}
            </div>

            {health?.gpu && health.gpu.length > 1 && (
              <div className="mt-3 space-y-2">
                <Separator />
                <p className="text-sm font-medium">All GPUs</p>
                {health.gpu.map((g, i) => (
                  <div key={i} className="flex items-center justify-between text-sm" data-testid={`text-gpu-info-${i}`}>
                    <span className="text-muted-foreground">{g.name}</span>
                    <span>{g.temperature_c}°C · {g.utilization_percent}% · {g.memory_used_mb}/{g.memory_total_mb}MB</span>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        <OrderCommandsPanel apiToken={apiToken} />

        <MlpKillSwitchPanel />

        <HormuzPanel />

        <WeatherPanel />

        <Card data-testid="card-recent-orders">
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-base">
              <Activity className="h-5 w-5" />
              Recent MLP Decisions
            </CardTitle>
            <CardDescription>Tap a decision to see full details</CardDescription>
          </CardHeader>
          <CardContent>
            {recentOrders && recentOrders.length > 0 ? (
              <ScrollArea className="h-[300px]">
                <div className="space-y-2">
                  {recentOrders.slice(0, 20).map((order: any, i: number) => (
                    <div
                      key={order.id || i}
                      className="flex items-center justify-between rounded-lg border px-3 py-2.5 text-sm cursor-pointer hover:bg-muted/50 active:bg-muted transition-colors"
                      onClick={() => setSelectedOrder(order)}
                      data-testid={`row-order-${i}`}
                    >
                      <div className="min-w-0 flex-1">
                        <p className="font-medium">{order.delivery_date || "N/A"}</p>
                        <p className="text-xs text-muted-foreground truncate">
                          SKU {order.product_id} · Stock: {order.current_stock ?? "?"}
                          {order.total_units ? ` · ${order.total_units} units` : ""}
                        </p>
                        <p className="text-xs text-muted-foreground">
                          {order.decision_time ? new Date(order.decision_time).toLocaleString() : ""}
                        </p>
                      </div>
                      <div className="text-right shrink-0 ml-2">
                        <Badge variant={
                          order.hub_write_success ? "default" :
                          order.hub_write_success === false ? "destructive" :
                          "outline"
                        }>
                          {order.mlp_decision != null ? `Order ${order.mlp_decision}` : "logged"}
                        </Badge>
                        <p className="text-xs text-muted-foreground mt-1">
                          {order.hub_write_success ? "written" : order.mlp_method || "logged"}
                        </p>
                        {order.was_overridden && <p className="text-xs text-amber-600">Overridden</p>}
                      </div>
                    </div>
                  ))}
                </div>
              </ScrollArea>
            ) : (
              <p className="text-sm text-muted-foreground py-4 text-center" data-testid="text-no-orders">
                No pipeline decisions yet
              </p>
            )}
          </CardContent>
        </Card>

        <Card data-testid="card-run-history">
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-base">
              <Clock className="h-5 w-5" />
              Run History
            </CardTitle>
            <CardDescription>Tap a run to view its full log output</CardDescription>
          </CardHeader>
          <CardContent>
            {history && history.length > 0 ? (
              <div className="space-y-2">
                {history.map((run, i) => {
                  const info = STATUS_CONFIG[run.status] || STATUS_CONFIG.idle;
                  const duration = run.completedAt && run.startedAt
                    ? Math.round((new Date(run.completedAt).getTime() - new Date(run.startedAt).getTime()) / 1000)
                    : null;

                  return (
                    <div
                      key={run.id}
                      className="flex items-center justify-between rounded-lg border px-3 py-2.5 cursor-pointer hover:bg-muted/50 active:bg-muted transition-colors"
                      onClick={() => {
                        setViewingRunLogs(run.id);
                        setViewingRunTitle(
                          `${run.mode === "live" ? "LIVE" : "Dry Run"} · ${PRODUCTS[run.productId] || run.productId} · ${new Date(run.startedAt).toLocaleString()}`
                        );
                      }}
                      data-testid={`row-run-${i}`}
                    >
                      <div className="flex items-center gap-2 min-w-0 flex-1">
                        <div className={`h-2.5 w-2.5 rounded-full shrink-0 ${info.color}`} />
                        <div className="min-w-0">
                          <p className="text-sm font-medium">
                            {run.mode === "live" ? "LIVE" : "Dry Run"} · {PRODUCTS[run.productId] || run.productId}
                          </p>
                          <p className="text-xs text-muted-foreground">
                            {new Date(run.startedAt).toLocaleString()}
                            {duration ? ` · ${duration}s` : ""}
                          </p>
                          {run.error && (
                            <p className="text-xs text-red-500 truncate">{run.error}</p>
                          )}
                        </div>
                      </div>
                      <div className="flex items-center gap-2 shrink-0 ml-2">
                        <Badge variant={run.status === "completed" ? "default" : run.status === "failed" ? "destructive" : "outline"}>
                          {info.label}
                        </Badge>
                        <FileText className="h-4 w-4 text-muted-foreground" />
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <p className="text-sm text-muted-foreground py-4 text-center" data-testid="text-no-history">
                No runs yet
              </p>
            )}
          </CardContent>
        </Card>

      </main>

      {viewingRunLogs && viewingRunOutput && (
        <LogViewer
          lines={viewingRunOutput.lines}
          title={viewingRunTitle}
          onClose={() => {
            setViewingRunLogs(null);
            setViewingRunTitle("");
          }}
        />
      )}

      {showLiveFullscreen && output?.lines && (
        <LogViewer
          lines={output.lines}
          title="Live Pipeline Output"
          onClose={() => setShowLiveFullscreen(false)}
        />
      )}

      {selectedOrder && (
        <OrderDetailModal
          order={selectedOrder}
          onClose={() => setSelectedOrder(null)}
        />
      )}
    </div>
  );
}
