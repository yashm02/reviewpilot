"use strict";
const { requireUser } = require("../auth");
const { HttpError, sendJson, readJson, toInt } = require("../util");

const MAX_QUANTITY = 20;

async function createOrder(db, req, res) {
  const user = requireUser(db, req);
  const { plantId, quantity } = await readJson(req);
  if (!Number.isInteger(quantity) || quantity < 1 || quantity > MAX_QUANTITY) {
    throw new HttpError(400, `Quantity must be between 1 and ${MAX_QUANTITY}`);
  }
  const plant = db.prepare("SELECT id, price_paise, stock FROM plants WHERE id = ?").get(plantId);
  if (!plant) throw new HttpError(404, "Plant not found");
  if (plant.stock < quantity) throw new HttpError(409, "Not enough stock");
  const total = plant.price_paise * quantity;
  db.exec("BEGIN");
  try {
    db.prepare("UPDATE plants SET stock = stock - ? WHERE id = ?").run(quantity, plant.id);
    const result = db
      .prepare("INSERT INTO orders (user_id, plant_id, quantity, total_paise) VALUES (?, ?, ?, ?)")
      .run(user.id, plant.id, quantity, total);
    db.exec("COMMIT");
    sendJson(res, 201, { id: Number(result.lastInsertRowid), total_paise: total });
  } catch (err) {
    db.exec("ROLLBACK");
    throw err;
  }
}

function myOrders(db, req, res) {
  const user = requireUser(db, req);
  const orders = db
    .prepare(
      "SELECT id, plant_id, quantity, total_paise FROM orders WHERE user_id = ? ORDER BY id DESC",
    )
    .all(user.id);
  sendJson(res, 200, { orders });
}

function getOrder(db, req, res, url, id) {
  const user = requireUser(db, req);
  const order = db
    .prepare(
      "SELECT id, plant_id, quantity, total_paise FROM orders WHERE id = ? AND user_id = ?",
    )
    .get(toInt(id, 0), user.id);
  if (!order) throw new HttpError(404, "Order not found");
  sendJson(res, 200, order);
}

module.exports = { createOrder, myOrders, getOrder };
