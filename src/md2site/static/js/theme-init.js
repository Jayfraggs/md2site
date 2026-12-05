(function () {
  "use strict";
  var STORAGE_KEY = "md2site-theme";
  var fallback = window.__MD2SITE_DEFAULT_THEME__ || "system";
  var mode = fallback;
  try {
    var stored = window.localStorage.getItem(STORAGE_KEY);
    if (stored === "light" || stored === "dark" || stored === "system") {
      mode = stored;
    }
  } catch (e) {}

  var effective = mode;
  if (mode === "system") {
    var prefersDark =
      window.matchMedia &&
      window.matchMedia("(prefers-color-scheme: dark)").matches;
    effective = prefersDark ? "dark" : "light";
  }

  var root = document.documentElement;
  root.dataset.theme = effective;
  root.dataset.themeMode = mode;
})();
