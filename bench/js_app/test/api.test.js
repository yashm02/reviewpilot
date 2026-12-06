"use strict";
const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const http = require("node:http");
const { openDb, seed } = require("../src/db");
const { createApp } = require("../src/server");

let server;
let base;

before(async () => {
  const db = openDb(":memory:");
  seed(db);
  server = http.createServer(createApp(db));
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  base = `http://127.0.0.1:${server.address().port}`;
});

after(() => server.close());

async function call(method, path, body, cookie) {
  const headers = { "Content-Type": "application/json" };
  if (cookie) headers.Cookie = cookie;
  const res = await fetch(base + path, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
  return { status: res.status, data: await res.json(), cookie: res.headers.get("set-cookie") };
}

async function signupAndLogin(email) {
  await call("POST", "/api/signup", { email, name: "Test", password: "correct horse" });
  const res = await call("POST", "/api/login", { email, password: "correct horse" });
  return res.cookie.split(";")[0];
}

test("lists plants page by page", async () => {
  const first = await call("GET", "/api/plants?page=1&size=2");
  const second = await call("GET", "/api/plants?page=2&size=2");
  assert.deepEqual(
    first.data.plants.map((p) => p.id),
    [1, 2],
  );
  assert.deepEqual(
    second.data.plants.map((p) => p.id),
    [3, 4],
  );
});

test("searches plants by name", async () => {
  const res = await call("GET", "/api/plants/search?q=palm");
  assert.equal(res.status, 200);
  assert.deepEqual(
    res.data.plants.map((p) => p.name),
    ["Areca Palm"],
  );
});

test("signup rejects short passwords", async () => {
  const res = await call("POST", "/api/signup", { email: "a@b.co", name: "A", password: "short" });
  assert.equal(res.status, 400);
});

test("login sets a protected session cookie", async () => {
  await call("POST", "/api/signup", { email: "c@d.co", name: "C", password: "long enough" });
  const res = await call("POST", "/api/login", { email: "c@d.co", password: "long enough" });
  assert.equal(res.status, 200);
  assert.match(res.cookie, /HttpOnly/);
  const wrong = await call("POST", "/api/login", { email: "c@d.co", password: "not the one" });
  assert.equal(wrong.status, 401);
});

test("ordering reduces stock and rejects bad quantities", async () => {
  const cookie = await signupAndLogin("buyer@example.com");
  const ok = await call("POST", "/api/orders", { plantId: 2, quantity: 2 }, cookie);
  assert.equal(ok.status, 201);
  assert.equal(ok.data.total_paise, 99800);
  const plant = await call("GET", "/api/plants/2");
  assert.equal(plant.data.stock, 8);
  const zero = await call("POST", "/api/orders", { plantId: 2, quantity: 0 }, cookie);
  assert.equal(zero.status, 400);
});

test("customers cannot change stock", async () => {
  const cookie = await signupAndLogin("customer@example.com");
  const res = await call("PUT", "/api/admin/plants/1/stock", { stock: 99 }, cookie);
  assert.equal(res.status, 403);
});
