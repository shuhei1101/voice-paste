// PR 389 のモックの明暗の切り替え（レビューで明暗を見比べるためのモック専用の操作）。?scheme=light / dark を html の data-mantine-color-scheme と meta の color-scheme に入れ、無ければ OS の明暗に従う

const SCHEMES = ["auto", "light", "dark"];

const params = new URLSearchParams(location.search);
const asked = SCHEMES.includes(params.get("scheme")) ? params.get("scheme") : "auto";

const apply = (name) => {
  document.querySelector('meta[name="color-scheme"]').content = name === "auto" ? "light dark" : name;
  if (name === "auto") document.documentElement.removeAttribute("data-mantine-color-scheme");
  else document.documentElement.setAttribute("data-mantine-color-scheme", name);
  document.querySelectorAll(".mock-bar [data-scheme]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.scheme === name)));
  const url = new URL(location.href);
  url.searchParams.set("scheme", name);
  history.replaceState(null, "", url);
};

document.querySelectorAll(".mock-bar [data-scheme]").forEach((b) => b.addEventListener("click", () => apply(b.dataset.scheme)));
apply(asked);
