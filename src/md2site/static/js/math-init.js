(function () {
  "use strict";

  var BATCH_SIZE = 50;

  function renderMath() {
    if (typeof window.katex === "undefined") {
      return;
    }

    var nodes = document.querySelectorAll(".math:not([data-rendered])");
    if (!nodes.length) {
      return;
    }

    var macros =
      window.__MD2SITE_MATH_MACROS__ && typeof window.__MD2SITE_MATH_MACROS__ === "object"
        ? window.__MD2SITE_MATH_MACROS__
        : undefined;

    var raf =
      typeof window.requestAnimationFrame === "function"
        ? window.requestAnimationFrame.bind(window)
        : function (cb) {
            setTimeout(cb, 0);
          };

    var index = 0;

    function processBatch() {
      var limit = Math.min(index + BATCH_SIZE, nodes.length);
      for (; index < limit; index++) {
        var el = nodes[index];
        var source = el.textContent || "";
        var opts = {
          displayMode: el.classList.contains("math-display"),
          output: "mathml",
          throwOnError: false,
          trust: false,
          strict: "ignore",
          maxExpand: 1000,
          maxSize: 20,
        };
        if (macros) {
          opts.macros = macros;
        }
        try {
          window.katex.render(source, el, opts);
          el.setAttribute("data-rendered", "true");
          if (el.classList.contains("math-display") && el.scrollWidth > el.clientWidth) {
            el.setAttribute("tabindex", "0");
            el.setAttribute("role", "region");
            el.setAttribute("aria-label", "Scrollable mathematical expression");
          }
        } catch (err) {
          el.textContent = source;
          el.setAttribute("title", String(err && err.message ? err.message : err));
        }
      }
      if (index < nodes.length) {
        raf(processBatch);
      }
    }

    processBatch();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", renderMath);
  } else {
    renderMath();
  }
})();
