/*
 * Bread Store Demo — fictional seed data for the mock ordering hub.
 *
 * NOTHING in this file corresponds to a real store, SKU, supplier, or sales
 * figure. It exists purely so the demo grid looks plausible on camera. Swap
 * these values freely; the scraper only cares about the DOM shape, not the
 * numbers.
 */

const DEMO = {
  // The fictional distribution brand shown on the confirmation dialog.
  brand: 'Bread Store Demo Distribution',

  // Route shown in the controls row (fictional — do not use the real route number).
  route: 'Bread_dev',

  // Fictional stores. `id` is what the scraper types into the customer picker.
  stores: [
    { id: '70012001', name: 'Fictional Grocery Store Demo #1' },
    { id: '70012002', name: 'Fictional Co-op Store Demo #2' },
    { id: '70012003', name: 'Fictional Value Foods Demo #3' },
    { id: '70012004', name: 'Fictional Market Demo #4' },
    { id: '70012005', name: 'Fictional Provisions Demo #5' },
  ],

  // Fictional bread SKUs (mirrors the real system's shape: id, name, UPC,
  // per-store standing order, per-product tray factor + 4-week return rate).
  // `tf` renders as "TF N" and `rtnPct` as "N%" so the scraper's regexes
  // read the FILTERED product's values, like on the real portal.
  // `leadDays` = order lead time: a delivery day is only editable once it's
  // MORE than leadDays out (lead 3 on a Friday → next Tuesday is the first
  // editable cell, like the real portal). Longer-lead products lock earlier.
  // `so` = standing order, PER STORE: either a plain number (same for every
  // store) or a map { default, [storeId]: n }. On-grid S.O. edits stage
  // per-date overrides on top of these defaults.
  products: [
    // The 17 MLP-managed products of the demo store. Tray factor and lead time
    // match the pipeline's own product config; rtnPct is each product's
    // lifetime return rate in the demo database.
    { id: '500101', name: "Mock up White 570G", upc: '000000500101', so: 0, tf: 10, rtnPct: 3.9, leadDays: 3, featured: true },
    { id: '500107', name: "Mock up Canada Rye 500G", upc: '000000500107', so: 0, tf: 9, rtnPct: 2.3, leadDays: 7, featured: true },
    { id: '500102', name: "Mock up Bread White 510G", upc: '000000500102', so: 0, tf: 9, rtnPct: 9.0, leadDays: 3, featured: false },
    { id: '500103', name: "Mock up Bread 100 PCT WW 675G", upc: '000000500103', so: 0, tf: 10, rtnPct: 7.6, leadDays: 3, featured: false },
    { id: '500104', name: "Mock up HD Original 12PK", upc: '000000500104', so: 0, tf: 8, rtnPct: 18.4, leadDays: 3, featured: false },
    { id: '500105', name: "Mock up HD Whole Wheat 12PK", upc: '000000500105', so: 0, tf: 7, rtnPct: 29.4, leadDays: 3, featured: false },
    { id: '500106', name: "Mock up Sausage Original 6PK", upc: '000000500106', so: 0, tf: 6, rtnPct: 5.7, leadDays: 3, featured: false },
    { id: '500108', name: "Mock up Sausage Sesame 6PK", upc: '000000500108', so: 0, tf: 9, rtnPct: 4.4, leadDays: 3, featured: false },
    { id: '500109', name: "Mock up Bagels Everything 6PK", upc: '000000500109', so: 0, tf: 12, rtnPct: 2.2, leadDays: 3, featured: true },
    { id: '500110', name: "Mock up Bagels Original 6PK", upc: '000000500110', so: 0, tf: 12, rtnPct: 2.0, leadDays: 3, featured: false },
    { id: '500111', name: "Mock up Canada Rye 900G", upc: '000000500111', so: 0, tf: 5, rtnPct: 1.6, leadDays: 7, featured: false },
    { id: '500112', name: "Mock up Tortilla Original 10IN 10PK", upc: '000000500112', so: 0, tf: 12, rtnPct: 0.2, leadDays: 3, featured: false },
    { id: '500113', name: "Mock up English Muffin Extra Crisp 6PK", upc: '000000500113', so: 0, tf: 18, rtnPct: 7.1, leadDays: 3, featured: false },
    { id: '500114', name: "Mock up Signature HB White 8PK", upc: '000000500114', so: 0, tf: 6, rtnPct: 10.3, leadDays: 3, featured: false },
    { id: '500115', name: "Mock up Sig Hamburger Gold 8PK", upc: '000000500115', so: 0, tf: 6, rtnPct: 1.3, leadDays: 3, featured: false },
    { id: '500116', name: "Mock up Ancient Grain WG 600G", upc: '000000500116', so: 0, tf: 10, rtnPct: 1.8, leadDays: 3, featured: false },
    { id: '500117', name: "Mock up WG Bread 12 Grain 600G", upc: '000000500117', so: 0, tf: 10, rtnPct: 6.5, leadDays: 3, featured: false },
  ],

  // Route number shown on the Customers view (what the tools select).
  routeNumber: '7001',

  // Every customer on the route, in grid order (Customers view). The five
  // `stores` above are the ones offered by the Routes-view store picker.
  customers: [
    { id: '70012022', name: "BURGER JOINT DEMO 22", company: "DEMO FOOD SERVICES LTD" },
    { id: '70012021', name: "BURGER JOINT DEMO 21", company: "DEMO FOOD SERVICES LTD" },
    { id: '70012024', name: "BURGER JOINT DEMO 24", company: "DEMO FOOD SERVICES LTD" },
    { id: '70012023', name: "BURGER JOINT DEMO 23", company: "DEMO FOOD SERVICES LTD" },
    { id: '70012002', name: "FICTIONAL CO-OP DEMO 2", company: "DEMO RETAIL GROUP" },
    { id: '70013015', name: "CO-OP DEMO 2B", company: "DEMO HOLDINGS LTD" },
    { id: '70013019', name: "ICE CREAM SHOP EASTFIELD", company: "DEMO HOLDINGS LTD" },
    { id: '70013004', name: "ICE CREAM SHOP DEMOVILLE", company: "DEMO HOLDINGS LTD" },
    { id: '70013006', name: "ICE CREAM SHOP NORTHFIELD", company: "DEMO HOLDINGS LTD" },
    { id: '70013018', name: "ICE CREAM SHOP NORTHFIELD 2", company: "DEMO HOLDINGS LTD" },
    { id: '70013012', name: "DOLLAR DEMO NORTHFIELD", company: "DEMO HOLDINGS LTD" },
    { id: '70013008', name: "CONCESSIONS DEMO NORTHFIELD", company: "DEMO HOLDINGS LTD" },
    { id: '70012007', name: "FICTIONAL CORNER DEMO 7", company: "DEMO RETAIL GROUP" },
    { id: '70013022', name: "BIG PLATE DINER", company: "DEMO HOLDINGS LTD" },
    { id: '70013001', name: "BIG PLATE DINER 2", company: "DEMO HOLDINGS LTD" },
    { id: '70012001', name: "FICTIONAL GROCERY DEMO 1", company: "DEMO RETAIL GROUP" },
    { id: '70013009', name: "DEMOVILLE LODGE", company: "DEMO HOLDINGS LTD" },
    { id: '70012006', name: "FICTIONAL PROVISIONS DEMO 6", company: "DEMO RETAIL GROUP" },
    { id: '70013005', name: "CARE CENTER DEMO", company: "DEMO HOLDINGS LTD" },
    { id: '70013007', name: "RAILWAY RESTAURANT NORTHFIELD", company: "DEMO HOLDINGS LTD" },
    { id: '70012005', name: "FICTIONAL PROVISIONS DEMO 5", company: "DEMO RETAIL GROUP" },
    { id: '70013017', name: "DRUGSTORE DEMO", company: "DEMO HOLDINGS LTD" },
    { id: '70013013', name: "PIZZA SHOP DEMO", company: "DEMO HOLDINGS LTD" },
    { id: '70012003', name: "FICTIONAL VALUE FOODS DEMO 3", company: "DEMO RETAIL GROUP" },
    { id: '70012011', name: "FICTIONAL VALUE FOODS DEMO 11", company: "DEMO RETAIL GROUP" },
    { id: '70012004', name: "FICTIONAL MARKET DEMO 4", company: "DEMO RETAIL GROUP" },
    { id: '70013014', name: "DISCOUNT SHOP DEMOVILLE", company: "DEMO HOLDINGS LTD" },
    { id: '70013010', name: "DISCOUNT SHOP DEMOVILLE 2", company: "DEMO HOLDINGS LTD" },
    { id: '70013011', name: "DISCOUNT SHOP NORTHFIELD", company: "DEMO HOLDINGS LTD" },
    { id: '70013003', name: "BURGER STOP EASTFIELD", company: "DEMO FOOD SERVICES LTD" },
    { id: '70013020', name: "BURGER STOP DEMOVILLE", company: "DEMO FOOD SERVICES LTD" },
    { id: '70013016', name: "BURGER STOP NORTHFIELD", company: "DEMO FOOD SERVICES LTD" },
    { id: '70012008', name: "FICTIONAL WHOLESALE DEMO 8", company: "DEMO RETAIL GROUP" },
    { id: '70012009', name: "FICTIONAL DOLLAR DEMO 9", company: "DEMO RETAIL GROUP" },
    { id: '70012010', name: "FICTIONAL DOLLAR DEMO 10", company: "DEMO RETAIL GROUP" },
  ],

  // Products that are ordered route-wide on the Customers view only: the
  // tray-balanced items, the biweekly roster and the every-third-week items.
  // Restaurant customers carry a small standing order of the tray-balanced
  // products — the loose pieces the tray balancer rounds up to full trays.
  extraProducts: [
    { id: '500201', name: "Mock up 7 inch original tortillas", upc: '000000500201', so: {"default": 0, "70012021": 12, "70012022": 12, "70012023": 4, "70012024": 6}, tf: 24, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500202', name: "Mock up Texas toast white", upc: '000000500202', so: {"default": 0, "70012021": 3, "70012023": 2}, tf: 9, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500203', name: "Mock up Texas toast whole wheat", upc: '000000500203', so: {"default": 0, "70012022": 3, "70012024": 2}, tf: 9, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500301', name: "MOCK UP SOURDOUGH RYE MG 550G", upc: '000000500301', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500302', name: "MOCK UP BREAD CRANBERRY PUMPKIN 454G", upc: '000000500302', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500303', name: "MOCK UP BREAD SAN FRANCISCO STYLE SDOU 550G", upc: '000000500303', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500304', name: "MOCK UP BREAD SOURDOUGH 600G", upc: '000000500304', so: 0, tf: 8, rtnPct: 0.0, leadDays: 7, featured: false },
    { id: '500305', name: "MOCK UP BAGELS WHOLE WHEAT 6PK", upc: '000000500305', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500306', name: "MOCK UP BAGEL PROTEIN EVERYTHING 5PK", upc: '000000500306', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500307', name: "MOCK UP SIG PULL APARTS WHITE 12PK", upc: '000000500307', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500308', name: "MOCK UP SIG PULL APARTS SWEET HAW 12PK", upc: '000000500308', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500309', name: "MOCK UP LOAF PROTEIN WHITE 600G", upc: '000000500309', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500310', name: "MOCK UP TORTILLA WW 10IN 10PK", upc: '000000500310', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500311', name: "MOCK UP TORT BURRITO WHITE 12IN 6PK", upc: '000000500311', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500312', name: "MOCK UP TORTILLA SUNDRD TOM 10IN 6PK", upc: '000000500312', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500313', name: "MOCK UP TORT WH 5 5IN 10PK", upc: '000000500313', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500314', name: "MOCK UP TORT YELLOW CORN 7IN 8PK", upc: '000000500314', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500315', name: "MOCK UP TORTILLA CHEESE 10IN 6PK", upc: '000000500315', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500316', name: "MOCK UP TORT ANCIENT GRAIN 10IN 8PK", upc: '000000500316', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500317', name: "MOCK UP TORTILLAS SPINACH 10IN 6PK", upc: '000000500317', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500318', name: "MOCK UP TORTILLA WHOLE WHEAT 7IN 10PK", upc: '000000500318', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500319', name: "MOCK UP TORTILLA PROTEIN 8 5IN 6PK", upc: '000000500319', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500320', name: "MOCK UP TORTILLA WHITE 10IN 6PK", upc: '000000500320', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500321', name: "MOCK UP TORTILLA KETO 7IN 6PK", upc: '000000500321', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500322', name: "MOCK UP BAGEL WHOLE WHEAT 6PK", upc: '000000500322', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500323', name: "MOCK UP HOT CHILI 260G I14", upc: '000000500323', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500324', name: "MOCK UP NACHO 260G I14", upc: '000000500324', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500325', name: "MOCK UP STICKS CHEESE 90G I25", upc: '000000500325', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500326', name: "MOCK UP STICKS HOT CHILI 90G I25", upc: '000000500326', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500327', name: "MOCK UP STICKS HOT CHILI 240G I12", upc: '000000500327', so: 0, tf: 8, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500401', name: "MOCK UP SNACK CHOCO LAYERS F6", upc: '000000500401', so: 0, tf: 6, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500402', name: "MOCK UP SNACK BROWNIES F8", upc: '000000500402', so: 0, tf: 6, rtnPct: 0.0, leadDays: 3, featured: false },
    { id: '500403', name: "MOCK UP SNACK CHEESE CHILI SMORES F6", upc: '000000500403', so: 0, tf: 6, rtnPct: 0.0, leadDays: 3, featured: false },
  ],
  // Delivery weekdays (0=Mon … 6=Sun). Future columns on these days are
  // adjustable (beyond lead time); everything else renders locked.
  // Mon/Tue/Thu/Fri/Sat — only Wednesday and Sunday are no-delivery days.
  deliveryDays: [0, 1, 3, 4, 5],

  // Sun→Sat weeks rendered (current week first), each followed by a
  // "Week N Totals" column like the real portal.
  weeksToShow: 2,

  // Daily order-capture hour (24h local). At this time the backend auto-commits
  // every pending cell — mirroring the real portal's noon order-capture bot.
  // Keep in sync with MOCK_HUB_CAPTURE_HOUR if you override it on serve.py.
  captureHour: 12,

  // Store/week switch latency (ms). The real hub tears the grid down and
  // refetches on every switch; the mock replicates that rebuild — old DOM
  // nodes really are destroyed (Selenium refs go stale) and the new grid
  // paints after this delay. Keep it realistic but snappy.
  reloadMs: 700,
};
