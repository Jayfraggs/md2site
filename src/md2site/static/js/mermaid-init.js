(function () {
  "use strict";

  var renderPass = 0;

  function renderMermaidDiagrams() {
    if (typeof window.mermaid === "undefined") {
      return;
    }

    var blocks = document.querySelectorAll("pre.mermaid[data-src]");
    if (!blocks.length) {
      return;
    }

    renderPass += 1;
    var currentPass = renderPass;
    var isDark = document.documentElement.dataset.theme === "dark";

    window.mermaid.initialize({
      startOnLoad: false,
      securityLevel: "strict",
      theme: isDark ? "dark" : "default",
    });

    for (var i = 0; i < blocks.length; i++) {
      (function (pre, idx) {
        var source = pre.getAttribute("data-src") || pre.textContent || "";
        var parent = pre.parentNode;
        if (!parent) {
          return;
        }

        var container = pre.nextElementSibling;
        if (!container || !container.classList.contains("mermaid-rendered")) {
          container = document.createElement("div");
          container.className = "mermaid-rendered";
          parent.insertBefore(container, pre.nextSibling);
        }

        var existingErr = container.nextElementSibling;
        if (existingErr && existingErr.classList.contains("mermaid-error")) {
          parent.removeChild(existingErr);
        }

        var diagramId = "md2site-mermaid-" + currentPass + "-" + idx;
        try {
          var resultPromise = window.mermaid.render(diagramId, source);
          Promise.resolve(resultPromise).then(
            function (result) {
              if (currentPass !== renderPass) {
                return;
              }
              container.innerHTML = result && result.svg ? result.svg : "";
              container.hidden = false;
              pre.hidden = true;
            },
            function (err) {
              if (currentPass !== renderPass) {
                return;
              }
              container.innerHTML = "";
              container.hidden = true;
              pre.hidden = false;
              var note = document.createElement("p");
              note.className = "mermaid-error";
              note.textContent = "Diagram failed to render";
              note.setAttribute("title", String(err && err.message ? err.message : err));
              parent.insertBefore(note, container.nextSibling);
            }
          );
        } catch (err) {
          container.innerHTML = "";
          container.hidden = true;
          pre.hidden = false;
          var note = document.createElement("p");
          note.className = "mermaid-error";
          note.textContent = "Diagram failed to render";
          note.setAttribute("title", String(err && err.message ? err.message : err));
          parent.insertBefore(note, container.nextSibling);
        }
      })(blocks[i], i);
    }
  }

  document.addEventListener("md2site:themechange", renderMermaidDiagrams);

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", renderMermaidDiagrams);
  } else {
    renderMermaidDiagrams();
  }
})();
