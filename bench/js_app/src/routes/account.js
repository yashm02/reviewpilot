"use strict";
const {
  hashPassword,
  verifyPassword,
  createSession,
  destroySession,
  parseCookies,
  sessionCookie,
} = require("../auth");
const { HttpError, sendJson, readJson } = require("../util");

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

async function signup(db, req, res) {
  const { email, name, password } = await readJson(req);
  if (typeof email !== "string" || !EMAIL.test(email)) {
    throw new HttpError(400, "A valid email is required");
  }
  if (typeof name !== "string" || name.trim() === "") throw new HttpError(400, "Name is required");
  if (typeof password !== "string" || password.length < 8) {
    throw new HttpError(400, "Password must be at least 8 characters");
  }
  const normalized = email.toLowerCase();
  if (db.prepare("SELECT id FROM users WHERE email = ?").get(normalized)) {
    throw new HttpError(409, "Email already registered");
  }
  const result = db
    .prepare("INSERT INTO users (email, name, password_hash) VALUES (?, ?, ?)")
    .run(normalized, name.trim(), hashPassword(password));
  sendJson(res, 201, { id: Number(result.lastInsertRowid) });
}

async function login(db, req, res, url) {
  const { email, password } = await readJson(req);
  const user =
    typeof email === "string" &&
    db.prepare("SELECT id, password_hash FROM users WHERE email = ?").get(email.toLowerCase());
  if (!user || typeof password !== "string" || !verifyPassword(password, user.password_hash)) {
    throw new HttpError(401, "Wrong email or password");
  }
  const next = url.searchParams.get("next") || "/";
  const redirect = next.startsWith("/") && !next.startsWith("//") ? next : "/";
  const cookie = sessionCookie(createSession(user.id));
  sendJson(res, 200, { ok: true, redirect }, { "Set-Cookie": cookie });
}

function logout(db, req, res) {
  const sid = parseCookies(req.headers.cookie).sid;
  if (sid) destroySession(sid);
  sendJson(res, 200, { ok: true }, { "Set-Cookie": "sid=; Path=/; Max-Age=0" });
}

module.exports = { signup, login, logout };
