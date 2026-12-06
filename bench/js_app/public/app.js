"use strict";

function formatPrice(paise) {
  return `₹${(paise / 100).toFixed(2)}`;
}

function renderPlants(list, plants) {
  list.replaceChildren();
  for (const plant of plants) {
    const item = document.createElement("li");
    item.textContent = `${plant.name}: ${formatPrice(plant.price_paise)}`;
    if (plant.stock === 0) item.classList.add("sold-out");
    list.append(item);
  }
}

async function load(query) {
  const url = query ? `/api/plants/search?q=${encodeURIComponent(query)}` : "/api/plants";
  const response = await fetch(url);
  if (!response.ok) return;
  const data = await response.json();
  renderPlants(document.getElementById("plants"), data.plants);
}

function greet() {
  const name = new URLSearchParams(window.location.search).get("name");
  if (name) document.getElementById("greeting").textContent = `Welcome back, ${name}!`;
}

greet();
load("");
document.getElementById("search").addEventListener("input", (event) => {
  const query = event.target.value.trim();
  if (query.length === 0 || query.length >= 2) load(query);
});
