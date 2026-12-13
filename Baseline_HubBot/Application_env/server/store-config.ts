export interface StoreInfo {
  store_id: string;
  store_name: string;
}

export const ROUTE_3040_STORES: StoreInfo[] = [
  { store_id: "70012022", store_name: "BURGER JOINT DEMO 22" },
  { store_id: "70012021", store_name: "BURGER JOINT DEMO 21" },
  { store_id: "70012024", store_name: "BURGER JOINT DEMO 24" },
  { store_id: "70012023", store_name: "BURGER JOINT DEMO 23" },
  { store_id: "70012002", store_name: "FICTIONAL CO-OP DEMO 2" },
  { store_id: "70013015", store_name: "CO-OP DEMO 2B" },
  { store_id: "70013019", store_name: "ICE CREAM SHOP EASTFIELD" },
  { store_id: "70013004", store_name: "ICE CREAM SHOP DEMOVILLE" },
  { store_id: "70013006", store_name: "ICE CREAM SHOP NORTHFIELD" },
  { store_id: "70013018", store_name: "ICE CREAM SHOP NORTHFIELD 2" },
  { store_id: "70013012", store_name: "DOLLAR DEMO NORTHFIELD" },
  { store_id: "70013008", store_name: "CONCESSIONS DEMO NORTHFIELD" },
  { store_id: "70012007", store_name: "FICTIONAL CORNER DEMO 7" },
  { store_id: "70013022", store_name: "BIG PLATE DINER" },
  { store_id: "70013001", store_name: "BIG PLATE DINER 2" },
  { store_id: "70012001", store_name: "FICTIONAL GROCERY DEMO 1" },
  { store_id: "70013009", store_name: "DEMOVILLE LODGE" },
  { store_id: "70012006", store_name: "FICTIONAL PROVISIONS DEMO 6" },
  { store_id: "70013005", store_name: "CARE CENTER DEMO" },
  { store_id: "70013007", store_name: "RAILWAY RESTAURANT NORTHFIELD" },
  { store_id: "70012005", store_name: "FICTIONAL PROVISIONS DEMO 5" },
  { store_id: "70013017", store_name: "DRUGSTORE DEMO" },
  { store_id: "70013013", store_name: "PIZZA SHOP DEMO" },
  { store_id: "70012003", store_name: "FICTIONAL VALUE FOODS DEMO 3" },
  { store_id: "70012011", store_name: "FICTIONAL VALUE FOODS DEMO 11" },
  { store_id: "70012004", store_name: "FICTIONAL MARKET DEMO 4" },
  { store_id: "70013021", store_name: "GRILL RESTAURANT WESTFIELD" },
  { store_id: "70013014", store_name: "DISCOUNT SHOP DEMOVILLE" },
  { store_id: "70013010", store_name: "DISCOUNT SHOP DEMOVILLE 2" },
  { store_id: "70013011", store_name: "DISCOUNT SHOP NORTHFIELD" },
  { store_id: "70013003", store_name: "BURGER STOP EASTFIELD" },
  { store_id: "70013020", store_name: "BURGER STOP DEMOVILLE" },
  { store_id: "70013016", store_name: "BURGER STOP NORTHFIELD" },
  { store_id: "70012008", store_name: "FICTIONAL WHOLESALE DEMO 8" },
];

export function getStoreById(storeId: string): StoreInfo | undefined {
  return ROUTE_3040_STORES.find(s => s.store_id === storeId);
}

export function getStoreByName(name: string): StoreInfo | undefined {
  return ROUTE_3040_STORES.find(s => 
    s.store_name.toLowerCase().includes(name.toLowerCase())
  );
}
