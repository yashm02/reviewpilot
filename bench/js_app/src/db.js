"use strict";
const { DatabaseSync } = require("node:sqlite");

function openDb(file = ":memory:") {
  const db = new DatabaseSync(file);
  db.exec(`
    CREATE TABLE IF NOT EXISTS users (
      id INTEGER PRIMARY KEY,
      email TEXT UNIQUE NOT NULL,
      name TEXT NOT NULL,
      password_hash TEXT NOT NULL,
      is_admin INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS plants (
      id INTEGER PRIMARY KEY,
      name TEXT NOT NULL,
      category TEXT NOT NULL,
      price_paise INTEGER NOT NULL,
      stock INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS orders (
      id INTEGER PRIMARY KEY,
      user_id INTEGER NOT NULL REFERENCES users(id),
      plant_id INTEGER NOT NULL REFERENCES plants(id),
      quantity INTEGER NOT NULL,
      total_paise INTEGER NOT NULL
    );
  `);
  return db;
}

function seed(db) {
  const count = db.prepare("SELECT COUNT(*) AS n FROM plants").get().n;
  if (count > 0) return;
  const insert = db.prepare(
    "INSERT INTO plants (name, category, price_paise, stock) VALUES (?, ?, ?, ?)",
  );
  insert.run("Money Plant", "indoor", 29900, 20);
  insert.run("Snake Plant", "indoor", 49900, 10);
  insert.run("Tulsi", "outdoor", 14900, 30);
  insert.run("Areca Palm", "indoor", 89900, 5);
  insert.run("Rose", "outdoor", 19900, 0);
}

module.exports = { openDb, seed };
