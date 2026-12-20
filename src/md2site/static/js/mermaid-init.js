(function () {
  "use strict";

  var renderPass = 0;

  function isSafeHref(href) {
    if (!href || typeof href !== "string") {
      return false;
    }
    var trimmed = href.trim();
    if (!trimmed) {
      return false;
    }
    if (trimmed.charAt(0) === "#" || trimmed.charAt(0) === "." || trimmed.charAt(0) === "/") {
      return true;
    }
    var colon = trimmed.indexOf(":");
    if (colon === -1) {
      return true;
    }
    var slash = trimmed.indexOf("/");
    var qmark = trimmed.indexOf("?");
    if ((slash !== -1 && slash < colon) || (qmark !== -1 && qmark < colon)) {
      return true;
    }
    var scheme = trimmed.slice(0, colon).replace(/[\x00-\x20\x7f]+/g, "").toLowerCase();
    return scheme === "http" || scheme === "https" || scheme === "mailto";
  }

  function mapMermaidNode(svg, nodeId) {
    if (!svg || !nodeId) {
      return null;
    }
    var byData = svg.querySelectorAll("[data-id]");
    for (var i = 0; i < byData.length; i++) {
      if (byData[i].getAttribute("data-id") === nodeId) {
        return byData[i];
      }
    }
    var groups = svg.querySelectorAll("g.node, g.statediagram-state, g.classGroup, g[id]");
    var prefixes = ["flowchart-", "state-", "classId-", "entity-"];
    for (var j = 0; j < groups.length; j++) {
      var gid = groups[j].getAttribute("id") || "";
      if (gid === nodeId) {
        return groups[j];
      }
      for (var p = 0; p < prefixes.length; p++) {
        var pref = prefixes[p] + nodeId + "-";
        if (gid.indexOf(pref) === 0 && /^\d+$/.test(gid.slice(pref.length))) {
          return groups[j];
        }
      }
    }
    return null;
  }

  function navigateSafe(href, target) {
    if (!isSafeHref(href)) {
      return;
    }
    var a = document.createElement("a");
    a.setAttribute("href", href);
    if (target && target !== "_self") {
      a.setAttribute("target", target);
      if (target === "_blank") {
        a.setAttribute("rel", "noopener noreferrer");
      }
    }
    a.style.display = "none";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  }

  function setNodeTooltip(nodeEl, text) {
    if (!text) {
      return;
    }
    var existing = nodeEl.querySelector("title");
    if (!existing) {
      existing = document.createElementNS("http://www.w3.org/2000/svg", "title");
      nodeEl.insertBefore(existing, nodeEl.firstChild);
    }
    existing.textContent = text;
  }

  function attachDiagramLinks(pre, container) {
    var raw = pre.getAttribute("data-links");
    if (!raw) {
      return;
    }
    var links;
    try {
      links = JSON.parse(raw);
    } catch (e) {
      return;
    }
    var svg = container.querySelector("svg");
    if (!svg || !links || typeof links !== "object") {
      return;
    }
    var ids = Object.keys(links).sort();
    for (var i = 0; i < ids.length; i++) {
      (function (nid) {
        var entry = links[nid];
        if (!entry || !isSafeHref(entry.href)) {
          return;
        }
        var nodeEl = mapMermaidNode(svg, nid);
        if (!nodeEl) {
          return;
        }
        nodeEl.setAttribute("role", "link");
        nodeEl.setAttribute("tabindex", "0");
        nodeEl.setAttribute("data-md2site-link", "true");
        if (entry.title) {
          setNodeTooltip(nodeEl, entry.title);
          nodeEl.setAttribute("aria-label", entry.title);
        }
        var activate = function (ev) {
          ev.preventDefault();
          ev.stopPropagation();
          navigateSafe(entry.href, entry.target || "_self");
        };
        nodeEl.addEventListener("click", activate);
        nodeEl.addEventListener("keydown", function (ev) {
          if (ev.key === "Enter" || ev.key === " ") {
            activate(ev);
          }
        });
      })(ids[i]);
    }
  }

  function attachDiagramNotes(pre, container) {
    var notesId = pre.getAttribute("data-notes");
    if (!notesId) {
      return;
    }
    var dl = document.getElementById(notesId);
    var svg = container.querySelector("svg");
    if (!dl || !svg) {
      return;
    }

    var terms = [];
    var kids = dl.children;
    for (var i = 0; i < kids.length; i++) {
      if (kids[i].tagName === "DT") {
        var ddNodes = [];
        var j = i + 1;
        while (j < kids.length && kids[j].tagName === "DD") {
          ddNodes.push(kids[j]);
          j++;
        }
        terms.push({ label: (kids[i].textContent || "").trim(), dds: ddNodes });
      }
    }

    var panel = container.nextElementSibling;
    if (!panel || !panel.classList.contains("diagram-notes-panel")) {
      panel = document.createElement("div");
      panel.className = "diagram-notes-panel";
      panel.setAttribute("role", "region");
      panel.hidden = true;
      container.parentNode.insertBefore(panel, container.nextSibling);
    }

    var activeNode = null;
    function closePanel() {
      panel.hidden = true;
      panel.innerHTML = "";
      if (activeNode) {
        activeNode.setAttribute("aria-pressed", "false");
        activeNode = null;
      }
    }

    for (var t = 0; t < terms.length; t++) {
      (function (term) {
        var nodeEl = mapMermaidNode(svg, term.label);
        if (!nodeEl || !term.dds.length) {
          return;
        }
        nodeEl.setAttribute("role", "button");
        nodeEl.setAttribute("tabindex", "0");
        nodeEl.setAttribute("aria-pressed", "false");
        nodeEl.setAttribute("data-md2site-note", "true");
        var toggle = function (ev) {
          ev.preventDefault();
          ev.stopPropagation();
          if (activeNode === nodeEl && !panel.hidden) {
            closePanel();
            return;
          }
          if (activeNode) {
            activeNode.setAttribute("aria-pressed", "false");
          }
          panel.innerHTML = "";
          panel.setAttribute("aria-label", term.label);
          for (var d = 0; d < term.dds.length; d++) {
            var clone = term.dds[d].cloneNode(true);
            panel.appendChild(clone);
          }
          panel.hidden = false;
          nodeEl.setAttribute("aria-pressed", "true");
          activeNode = nodeEl;
        };
        nodeEl.addEventListener("click", toggle);
        nodeEl.addEventListener("keydown", function (ev) {
          if (ev.key === "Enter" || ev.key === " ") {
            toggle(ev);
          } else if (ev.key === "Escape") {
            closePanel();
          }
        });
      })(terms[t]);
    }
  }

  window.md2site = window.md2site || {};
  window.md2site.mermaidIsSafeHref = isSafeHref;
  window.md2site.mapMermaidNode = mapMermaidNode;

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
              attachDiagramLinks(pre, container);
              attachDiagramNotes(pre, container);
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
