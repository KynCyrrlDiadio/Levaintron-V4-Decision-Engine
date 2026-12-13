import { eq, and, desc } from "drizzle-orm";
import { db } from "./db";
import {
  users,
  routeConfigs,
  orderBaselines,
  orderChanges,
  pollingLogs,
  type User,
  type InsertUser,
  type RouteConfig,
  type InsertRouteConfig,
  type OrderBaseline,
  type InsertOrderBaseline,
  type OrderChange,
  type InsertOrderChange,
  type PollingLog,
  type InsertPollingLog,
} from "@shared/schema";

export interface IStorage {
  getUser(id: string): Promise<User | undefined>;
  getUserByUsername(username: string): Promise<User | undefined>;
  createUser(user: InsertUser): Promise<User>;
  
  getRouteConfig(routeId: string): Promise<RouteConfig | undefined>;
  getAllRouteConfigs(): Promise<RouteConfig[]>;
  createRouteConfig(config: InsertRouteConfig): Promise<RouteConfig>;
  updateRouteConfigLastPolled(routeId: string): Promise<void>;
  
  getOrderBaseline(routeId: string, productId: string, orderDate: string): Promise<OrderBaseline | undefined>;
  getOrderBaselines(routeId: string): Promise<OrderBaseline[]>;
  upsertOrderBaseline(baseline: InsertOrderBaseline): Promise<OrderBaseline>;
  
  getOrderChanges(routeId: string, limit?: number): Promise<OrderChange[]>;
  getUnacknowledgedChanges(routeId: string): Promise<OrderChange[]>;
  createOrderChange(change: InsertOrderChange): Promise<OrderChange>;
  acknowledgeChange(changeId: string): Promise<void>;
  acknowledgeAllChanges(routeId: string): Promise<void>;
  
  createPollingLog(log: InsertPollingLog): Promise<PollingLog>;
  getPollingLogs(routeId: string, limit?: number): Promise<PollingLog[]>;
}

export class DatabaseStorage implements IStorage {
  async getUser(id: string): Promise<User | undefined> {
    const [user] = await db.select().from(users).where(eq(users.id, id));
    return user;
  }

  async getUserByUsername(username: string): Promise<User | undefined> {
    const [user] = await db.select().from(users).where(eq(users.username, username));
    return user;
  }

  async createUser(insertUser: InsertUser): Promise<User> {
    const [user] = await db.insert(users).values(insertUser).returning();
    return user;
  }

  async getRouteConfig(routeId: string): Promise<RouteConfig | undefined> {
    const [config] = await db.select().from(routeConfigs).where(eq(routeConfigs.routeId, routeId));
    return config;
  }

  async getAllRouteConfigs(): Promise<RouteConfig[]> {
    return db.select().from(routeConfigs);
  }

  async createRouteConfig(config: InsertRouteConfig): Promise<RouteConfig> {
    const [created] = await db.insert(routeConfigs).values(config).returning();
    return created;
  }

  async updateRouteConfigLastPolled(routeId: string): Promise<void> {
    await db
      .update(routeConfigs)
      .set({ lastPolledAt: new Date() })
      .where(eq(routeConfigs.routeId, routeId));
  }

  async getOrderBaseline(
    routeId: string,
    productId: string,
    orderDate: string
  ): Promise<OrderBaseline | undefined> {
    const [baseline] = await db
      .select()
      .from(orderBaselines)
      .where(
        and(
          eq(orderBaselines.routeId, routeId),
          eq(orderBaselines.productId, productId),
          eq(orderBaselines.orderDate, orderDate)
        )
      );
    return baseline;
  }

  async getOrderBaselines(routeId: string): Promise<OrderBaseline[]> {
    return db.select().from(orderBaselines).where(eq(orderBaselines.routeId, routeId));
  }

  async upsertOrderBaseline(baseline: InsertOrderBaseline): Promise<OrderBaseline> {
    const existing = await this.getOrderBaseline(
      baseline.routeId,
      baseline.productId,
      baseline.orderDate
    );

    if (existing) {
      const [updated] = await db
        .update(orderBaselines)
        .set({
          ...baseline,
          updatedAt: new Date(),
        })
        .where(eq(orderBaselines.id, existing.id))
        .returning();
      return updated;
    }

    const [created] = await db.insert(orderBaselines).values(baseline).returning();
    return created;
  }

  async getOrderChanges(routeId: string, limit = 100): Promise<OrderChange[]> {
    return db
      .select()
      .from(orderChanges)
      .where(eq(orderChanges.routeId, routeId))
      .orderBy(desc(orderChanges.detectedAt))
      .limit(limit);
  }

  async getUnacknowledgedChanges(routeId: string): Promise<OrderChange[]> {
    return db
      .select()
      .from(orderChanges)
      .where(
        and(
          eq(orderChanges.routeId, routeId),
          eq(orderChanges.acknowledged, false)
        )
      )
      .orderBy(desc(orderChanges.detectedAt));
  }

  async createOrderChange(change: InsertOrderChange): Promise<OrderChange> {
    const [created] = await db.insert(orderChanges).values(change).returning();
    return created;
  }

  async acknowledgeChange(changeId: string): Promise<void> {
    await db
      .update(orderChanges)
      .set({ acknowledged: true })
      .where(eq(orderChanges.id, changeId));
  }

  async acknowledgeAllChanges(routeId: string): Promise<void> {
    await db
      .update(orderChanges)
      .set({ acknowledged: true })
      .where(eq(orderChanges.routeId, routeId));
  }

  async createPollingLog(log: InsertPollingLog): Promise<PollingLog> {
    const [created] = await db.insert(pollingLogs).values(log).returning();
    return created;
  }

  async getPollingLogs(routeId: string, limit = 50): Promise<PollingLog[]> {
    return db
      .select()
      .from(pollingLogs)
      .where(eq(pollingLogs.routeId, routeId))
      .orderBy(desc(pollingLogs.createdAt))
      .limit(limit);
  }
}

export const storage = new DatabaseStorage();
