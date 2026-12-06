"use strict";
const http = require("node:http");
const { openDb, seed } = require("./db");
const { HttpError, sendJson } = require("./util");
const plants = require("./routes/plants");
const account = require("./routes/account");
const orders = require("./routes/orders");
const admin = require("./routes/admin");
const files = require("./routes/files");

const ALLOWED_ORIGINS = new Set(["https://plantshop.example"]);

const routes = [
  ["GET", /^\/api\/plants$/, plants.listPlants],
  ["GET", /^\/api\/plants\/search$/, plants.searchPlants],
  ["GET", /^\/api\/plants\/(\d+)$/, plants.getPlant],
  ["POST", /^\/api\/signup$/, account.signup],
  ["POST", /^\/api\/login$/, account.login],
  ["POST", /^\/api\/logout$/, account.logout],
  ["POST", /^\/api\/orders$/, orders.createOrder],
  ["GET", /^\/api\/orders$/, orders.myOrders],
  ["GET", /^\/api\/orders\/(\d+)$/, orders.getOrder],
  ["GET", /^\/api\/invoices$/, files.downloadInvoice],
  ["PUT", /^\/api\/admin\/plants\/(\d+)\/stock$/, admin.updateStock],
  ["DELETE", /^\/api\/admin\/users\/(\d+)$/, admin.deleteUser],
  ["POST", /^\/api\/admin\/discount$/, admin.applyDiscount],
];

function corsHeaders(req) {
  const origin = req.headers.origin;
  if (origin && ALLOWED_ORIGINS.has(origin)) {
    return {
      "Access-Control-Allow-Origin": origin,
      "Access-Control-Allow-Credentials": "true",
      Vary: "Origin",
    };
  }
  return {};
}

function createApp(db) {
  return async (req, res) => {
    const url = new URL(req.url, "http://localhost");
    for (const [name, value] of Object.entries(corsHeaders(req))) res.setHeader(name, value);
    try {
      for (const [method, pattern, handler] of routes) {
        const match = req.method === method && pattern.exec(url.pathname);
        if (match) return await handler(db, req, res, url, ...match.slice(1));
      }
      throw new HttpError(404, "Not found");
    } catch (err) {
      if (err instanceof HttpError) return sendJson(res, err.status, { error: err.message });
      console.error(err);
      sendJson(res, 500, { error: "Something went wrong" });
    }
  };
}

function start(port = Number(process.env.PORT) || 3000) {
  const db = openDb(process.env.DB_FILE || "plantshop.db");
  seed(db);
  return http.createServer(createApp(db)).listen(port);
}

if (require.main === module) start();

module.exports = { createApp };
