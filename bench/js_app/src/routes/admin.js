"use strict";
const { requireAdmin } = require("../auth");
const { HttpError, sendJson, readJson, toInt } = require("../util");

async function updateStock(db, req, res, url, id) {
  requireAdmin(db, req);
  const { stock } = await readJson(req);
  if (!Number.isInteger(stock) || stock < 0) {
    throw new HttpError(400, "Stock must be a whole number, 0 or more");
  }
  const result = db.prepare("UPDATE plants SET stock = ? WHERE id = ?").run(stock, toInt(id, 0));
  if (result.changes === 0) throw new HttpError(404, "Plant not found");
  sendJson(res, 200, { ok: true });
}

function deleteUser(db, req, res, url, id) {
  const admin = requireAdmin(db, req);
  const userId = toInt(id, 0);
  if (userId === admin.id) throw new HttpError(400, "You cannot delete your own account");
  db.prepare("DELETE FROM users WHERE id = ?").run(userId);
  sendJson(res, 200, { ok: true });
}

async function applyDiscount(db, req, res) {
  requireAdmin(db, req);
  const { category, percent } = await readJson(req);
  if (!Number.isInteger(percent) || percent < 1 || percent > 90) {
    throw new HttpError(400, "Discount must be between 1 and 90 percent");
  }
  const result = db
    .prepare("UPDATE plants SET price_paise = price_paise * (100 - ?) / 100 WHERE category = ?")
    .run(percent, String(category));
  sendJson(res, 200, { updated: result.changes });
}

module.exports = { updateStock, deleteUser, applyDiscount };
