"use strict";
const { HttpError, sendJson, toInt } = require("../util");

const COLUMNS = "id, name, category, price_paise, stock";

function listPlants(db, req, res, url) {
  const page = Math.max(1, toInt(url.searchParams.get("page"), 1));
  const size = Math.min(50, Math.max(1, toInt(url.searchParams.get("size"), 20)));
  const offset = (page - 1) * size;
  const plants = db
    .prepare(`SELECT ${COLUMNS} FROM plants ORDER BY id LIMIT ? OFFSET ?`)
    .all(size, offset);
  sendJson(res, 200, { page, plants });
}

function searchPlants(db, req, res, url) {
  const q = (url.searchParams.get("q") || "").trim();
  if (q.length < 2) throw new HttpError(400, "Search needs at least 2 characters");
  const plants = db
    .prepare(`SELECT ${COLUMNS} FROM plants WHERE name LIKE ? ORDER BY name`)
    .all(`%${q}%`);
  sendJson(res, 200, { plants });
}

function getPlant(db, req, res, url, id) {
  const plant = db.prepare(`SELECT ${COLUMNS} FROM plants WHERE id = ?`).get(toInt(id, 0));
  if (!plant) throw new HttpError(404, "Plant not found");
  sendJson(res, 200, plant);
}

module.exports = { listPlants, searchPlants, getPlant };
