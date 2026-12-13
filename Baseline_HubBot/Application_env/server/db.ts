import { Pool } from "pg";
import { drizzle } from "drizzle-orm/node-postgres";
import * as schema from "@shared/schema";

if (!process.env.DEMO_DATABASE_URL) {
  throw new Error("DEMO_DATABASE_URL environment variable is not set");
}

export const pool = new Pool({
  connectionString: process.env.DEMO_DATABASE_URL,
});

export const db = drizzle(pool, { schema });
