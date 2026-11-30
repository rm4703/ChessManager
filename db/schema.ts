import { sqliteTable, text, integer } from "drizzle-orm/sqlite-core";
export const tournaments = sqliteTable("tournaments", {
  id: text("id").primaryKey(), version: integer("version").notNull(), data: text("data").notNull()
});