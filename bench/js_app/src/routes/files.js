"use strict";
const fs = require("node:fs");
const path = require("node:path");
const { requireUser } = require("../auth");
const { HttpError } = require("../util");

const INVOICE_DIR = path.join(__dirname, "..", "..", "invoices");
const INVOICE_NAME = /^invoice-(\d+)\.pdf$/;

function downloadInvoice(db, req, res, url) {
  const user = requireUser(db, req);
  const name = url.searchParams.get("file") || "";
  const match = INVOICE_NAME.exec(name);
  if (!match) throw new HttpError(400, "Invalid invoice name");
  const order = db
    .prepare("SELECT id FROM orders WHERE id = ? AND user_id = ?")
    .get(Number(match[1]), user.id);
  if (!order) throw new HttpError(404, "Invoice not found");
  const file = path.join(INVOICE_DIR, name);
  if (!fs.existsSync(file)) throw new HttpError(404, "Invoice not found");
  res.writeHead(200, { "Content-Type": "application/pdf" });
  fs.createReadStream(file).pipe(res);
}

module.exports = { downloadInvoice };
