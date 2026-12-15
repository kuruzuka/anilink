/*
 * AniLink front-end helpers.
 * The real validation and computation always happen in Python on the server;
 * this file only improves the experience in the browser.
 */

// Shared chart style
if (window.Chart) {
  Chart.defaults.font.family = 'Inter, ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif';
  Chart.defaults.font.size = 11;
  Chart.defaults.color = "#a1a1aa";
  Chart.defaults.plugins.tooltip.backgroundColor = "#18181b";
  Chart.defaults.plugins.tooltip.padding = 10;
  Chart.defaults.plugins.tooltip.cornerRadius = 8;
  Chart.defaults.plugins.tooltip.displayColors = false;
}

window.AniLink = {
  brand: "#1d7a4c",
  peso(value) {
    return "₱" + Number(value).toLocaleString("en-PH", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  },
  shortPeso(value) {
    if (value >= 1000000) return "₱" + (value / 1000000).toFixed(1).replace(/\.0$/, "") + "M";
    if (value >= 1000) return "₱" + (value / 1000).toFixed(0) + "k";
    return "₱" + value;
  },
  readJSON(id) {
    const el = document.getElementById(id);
    return el ? JSON.parse(el.textContent) : null;
  },
};

// Live value preview on the harvest form (Alpine.js component)
window.harvestForm = (prices, initial) => ({
  crop: initial.crop || "",
  grade: initial.grade || "",
  weight: initial.weight || "",
  get price() {
    if (initial.original_price && this.crop === initial.original_crop && this.grade === initial.original_grade) {
      return Number(initial.original_price);
    }
    const crop = prices[this.crop] || {};
    return crop[this.grade] ?? null;
  },
  get usesOriginalPrice() {
    return Boolean(initial.original_price) && this.crop === initial.original_crop && this.grade === initial.original_grade;
  },
  get weightNumber() {
    const w = parseFloat(this.weight);
    return Number.isFinite(w) ? w : null;
  },
  get weightProblem() {
    const w = this.weightNumber;
    if (w === null) return "";
    if (w <= 0) return "Weight must be greater than 0 kg.";
    if (w > 5000) return "Weight cannot be more than 5,000 kg per batch.";
    return "";
  },
  get value() {
    const w = this.weightNumber;
    if (this.price === null || w === null || this.weightProblem) return null;
    return Math.round(w * this.price * 100) / 100;
  },
});

// Clicking anywhere on a table row opens the row's main link.
document.addEventListener("click", (event) => {
  const row = event.target.closest("tr[data-href]");
  if (!row || event.target.closest("a, button, input, select, label, form")) return;
  const link = row.querySelector("a[href]");
  if (link) link.click();
});
