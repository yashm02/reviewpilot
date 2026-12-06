"use strict";
const crypto = require("node:crypto");
const { HttpError } = require("./util");

const sessions = new Map(); // session id -> user id

function hashPassword(password) {
  const salt = crypto.randomBytes(16).toString("hex");
  const hash = crypto.scryptSync(password, salt, 64).toString("hex");
  return `${salt}:${hash}`;
}

function verifyPassword(password, stored) {
  const [salt, hash] = stored.split(":");
  const candidate = crypto.scryptSync(password, salt, 64);
  return crypto.timingSafeEqual(candidate, Buffer.from(hash, "hex"));
}

function createSession(userId) {
  const id = crypto.randomBytes(32).toString("hex");
  sessions.set(id, userId);
  return id;
}

function destroySession(id) {
  sessions.delete(id);
}

function parseCookies(header = "") {
  const cookies = {};
  for (const part of header.split(";")) {
    const [key, ...rest] = part.trim().split("=");
    if (key) cookies[key] = decodeURIComponent(rest.join("="));
  }
  return cookies;
}

function sessionCookie(id) {
  return `sid=${id}; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=86400`;
}

function currentUser(db, req) {
  const sid = parseCookies(req.headers.cookie).sid;
  const userId = sid && sessions.get(sid);
  if (!userId) return null;
  return db.prepare("SELECT id, email, name, is_admin FROM users WHERE id = ?").get(userId) ?? null;
}

function requireUser(db, req) {
  const user = currentUser(db, req);
  if (!user) throw new HttpError(401, "Please log in");
  return user;
}

function requireAdmin(db, req) {
  const user = requireUser(db, req);
  if (!user.is_admin) throw new HttpError(403, "Admins only");
  return user;
}

module.exports = {
  hashPassword,
  verifyPassword,
  createSession,
  destroySession,
  parseCookies,
  sessionCookie,
  requireUser,
  requireAdmin,
};
