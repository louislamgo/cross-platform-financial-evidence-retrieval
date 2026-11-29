const form = document.querySelector("form");
const status = document.querySelector("#search-status");

form.addEventListener("submit", () => {
  status.textContent = "Searching…";
});

window.addEventListener("pageshow", () => {
  status.textContent = "";
});
