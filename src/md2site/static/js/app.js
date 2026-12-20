(function () {
  "use strict";

  var STORAGE_KEY = "md2site-theme";

  function resolveEffectiveTheme(mode) {
    if (mode === "light" || mode === "dark") {
      return mode;
    }
    var prefersDark =
      window.matchMedia &&
      window.matchMedia("(prefers-color-scheme: dark)").matches;
    return prefersDark ? "dark" : "light";
  }

  function dispatchThemeChange(theme) {
    document.dispatchEvent(
      new CustomEvent("md2site:themechange", { detail: { theme: theme } })
    );
  }

  function initThemeToggle() {
    var toggle = document.getElementById("theme-toggle");
    var root = document.documentElement;

    function syncButton(effective) {
      if (!toggle) {
        return;
      }
      var isDark = effective === "dark";
      toggle.setAttribute("aria-pressed", isDark ? "true" : "false");
      toggle.textContent = isDark ? "Dark" : "Light";
      toggle.setAttribute(
        "aria-label",
        isDark ? "Dark theme — switch to light" : "Light theme — switch to dark"
      );
    }

    function applyMode(mode, persist) {
      var effective = resolveEffectiveTheme(mode);
      root.dataset.theme = effective;
      root.dataset.themeMode = mode;
      if (persist) {
        try {
          window.localStorage.setItem(STORAGE_KEY, mode);
        } catch (e) {}
      }
      syncButton(effective);
      dispatchThemeChange(effective);
    }

    var initialEffective = root.dataset.theme || "light";
    syncButton(initialEffective);
    dispatchThemeChange(initialEffective);

    if (toggle) {
      toggle.addEventListener("click", function () {
        var current = root.dataset.theme || "light";
        var next = current === "dark" ? "light" : "dark";
        applyMode(next, true);
      });
    }

    if (window.matchMedia) {
      var mql = window.matchMedia("(prefers-color-scheme: dark)");
      var onSystemChange = function () {
        if ((root.dataset.themeMode || "system") === "system") {
          applyMode("system", false);
        }
      };
      if (typeof mql.addEventListener === "function") {
        mql.addEventListener("change", onSystemChange);
      } else if (typeof mql.addListener === "function") {
        mql.addListener(onSystemChange);
      }
    }
  }

  function announce(message) {
    var region = document.getElementById("a11y-announcer");
    if (region) {
      region.textContent = "";
      window.setTimeout(function () {
        region.textContent = message;
      }, 10);
    }
  }

  function fallbackCopy(text) {
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.top = "-9999px";
    ta.style.left = "-9999px";
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    var ok = false;
    try {
      ok = document.execCommand("copy");
    } catch (e) {
      ok = false;
    }
    document.body.removeChild(ta);
    return ok;
  }

  function copyText(text, onDone) {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      navigator.clipboard.writeText(text).then(
        function () {
          onDone(true);
        },
        function () {
          onDone(fallbackCopy(text));
        }
      );
      return;
    }
    onDone(fallbackCopy(text));
  }

  function extractCodeCopyText(block, pre) {
    if (block && block.getAttribute("data-notation") === "true") {
      var lines = pre.querySelectorAll(".code-line");
      var kept = [];
      for (var i = 0; i < lines.length; i++) {
        var ln = lines[i];
        if (ln.getAttribute("data-kind") === "remove") {
          continue;
        }
        var lc = ln.cloneNode(true);
        var strip = lc.querySelectorAll(".code-note-ref, .code-ln");
        for (var j = 0; j < strip.length; j++) {
          if (strip[j].parentNode) {
            strip[j].parentNode.removeChild(strip[j]);
          }
        }
        kept.push(lc.textContent || "");
      }
      var joined = kept.join("\n");
      var rawText = pre.textContent || "";
      if (kept.length > 0 && rawText.charAt(rawText.length - 1) === "\n") {
        joined += "\n";
      }
      return joined;
    }
    var codeEl = pre.querySelector("code");
    var source = codeEl || pre;
    var clone = source.cloneNode(true);
    var lns = clone.querySelectorAll(".code-ln");
    for (var k = 0; k < lns.length; k++) {
      if (lns[k].parentNode) {
        lns[k].parentNode.removeChild(lns[k]);
      }
    }
    return clone.textContent || "";
  }

  window.md2site = window.md2site || {};
  window.md2site.extractCodeCopyText = extractCodeCopyText;

  function initCopyButtons() {
    var blocks = document.querySelectorAll(".code-block");
    for (var i = 0; i < blocks.length; i++) {
      (function (block) {
        if (block.querySelector(".copy-btn")) {
          return;
        }
        var pre = block.querySelector("pre");
        if (!pre) {
          return;
        }
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "copy-btn";
        btn.textContent = "Copy";
        btn.setAttribute("aria-label", "Copy code to clipboard");

        var timerId = null;
        btn.addEventListener("click", function () {
          var text = extractCodeCopyText(block, pre);
          copyText(text, function (ok) {
            if (!ok) {
              btn.textContent = "Failed";
              announce("Copy failed");
            } else {
              btn.textContent = "Copied";
              btn.classList.add("is-copied");
              announce("Copied");
            }
            if (timerId !== null) {
              window.clearTimeout(timerId);
            }
            timerId = window.setTimeout(function () {
              btn.textContent = "Copy";
              btn.classList.remove("is-copied");
            }, 1800);
          });
        });

        block.appendChild(btn);
      })(blocks[i]);
    }
  }

  function initScrollspy() {
    var tocLinks = document.querySelectorAll(".toc-link");
    if (!tocLinks.length || typeof window.IntersectionObserver !== "function") {
      return;
    }

    var linkById = Object.create(null);
    var headings = [];
    for (var i = 0; i < tocLinks.length; i++) {
      var href = tocLinks[i].getAttribute("href") || "";
      if (href.charAt(0) === "#") {
        var id = href.slice(1);
        var heading = document.getElementById(id);
        if (heading) {
          linkById[id] = tocLinks[i];
          headings.push(heading);
        }
      }
    }
    if (!headings.length) {
      return;
    }

    function setActive(id) {
      for (var j = 0; j < tocLinks.length; j++) {
        tocLinks[j].classList.remove("is-active");
      }
      if (id && linkById[id]) {
        linkById[id].classList.add("is-active");
      }
    }

    var observer = new IntersectionObserver(
      function (entries) {
        for (var k = 0; k < entries.length; k++) {
          if (entries[k].isIntersecting) {
            setActive(entries[k].target.id);
            break;
          }
        }
      },
      { rootMargin: "-72px 0px -70% 0px", threshold: 0 }
    );

    for (var m = 0; m < headings.length; m++) {
      observer.observe(headings[m]);
    }
  }

  function initMobileDrawer() {
    var toggle = document.getElementById("nav-toggle");
    var sidebar = document.getElementById("site-sidebar");
    var backdrop = document.getElementById("sidebar-backdrop");
    if (!toggle || !sidebar) {
      return;
    }

    function setOpen(open) {
      sidebar.classList.toggle("is-open", open);
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
      if (backdrop) {
        backdrop.hidden = !open;
      }
      document.body.classList.toggle("drawer-open", open);
    }

    toggle.addEventListener("click", function () {
      var isOpen = sidebar.classList.contains("is-open");
      setOpen(!isOpen);
    });

    if (backdrop) {
      backdrop.addEventListener("click", function () {
        setOpen(false);
        toggle.focus();
      });
    }

    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && sidebar.classList.contains("is-open")) {
        setOpen(false);
        toggle.focus();
      }
    });

    sidebar.addEventListener("click", function (ev) {
      var target = ev.target;
      if (
        target &&
        target.closest &&
        target.closest("a.nav-link") &&
        sidebar.classList.contains("is-open")
      ) {
        setOpen(false);
      }
    });
  }

  function initAutoSourceLinks() {
    var proto = window.location.protocol;
    var host = window.location.hostname;
    if (
      proto === "file:" ||
      host === "localhost" ||
      host === "127.0.0.1" ||
      host === "[::1]" ||
      host === "::1"
    ) {
      return;
    }
    var links = document.querySelectorAll("a[data-remote]");
    for (var i = 0; i < links.length; i++) {
      var remoteUrl = links[i].getAttribute("data-remote");
      if (remoteUrl) {
        links[i].setAttribute("href", remoteUrl);
      }
    }
  }

  function initTabs() {
    var TAB_STORAGE_KEY = "md2site-tabs";
    var groups = document.querySelectorAll(".tabs");
    if (!groups.length) {
      return;
    }

    function readSavedLabel() {
      try {
        return localStorage.getItem(TAB_STORAGE_KEY);
      } catch (e) {
        return null;
      }
    }

    function writeSavedLabel(label) {
      try {
        localStorage.setItem(TAB_STORAGE_KEY, label);
      } catch (e) {}
    }

    function directChildrenByClass(parent, className) {
      var out = [];
      var children = parent.children;
      for (var i = 0; i < children.length; i++) {
        if (children[i].classList && children[i].classList.contains(className)) {
          out.push(children[i]);
        }
      }
      return out;
    }

    function getGroupParts(group) {
      var lists = directChildrenByClass(group, "tabs-list");
      var tabs = lists.length ? directChildrenByClass(lists[0], "tab") : [];
      var panels = directChildrenByClass(group, "tab-panel");
      return { tabs: tabs, panels: panels };
    }

    function activateGroup(group, targetIndex) {
      var parts = getGroupParts(group);
      var tabs = parts.tabs;
      var panels = parts.panels;
      if (!tabs.length || targetIndex < 0 || targetIndex >= tabs.length) {
        return null;
      }
      for (var i = 0; i < tabs.length; i++) {
        var active = i === targetIndex;
        tabs[i].setAttribute("aria-selected", active ? "true" : "false");
        tabs[i].setAttribute("tabindex", active ? "0" : "-1");
        if (panels[i]) {
          panels[i].hidden = !active;
        }
      }
      return tabs[targetIndex].textContent || "";
    }

    function syncMatchingGroups(label, sourceGroup) {
      if (!label) {
        return;
      }
      for (var g = 0; g < groups.length; g++) {
        var grp = groups[g];
        if (grp === sourceGroup) {
          continue;
        }
        var tabs = getGroupParts(grp).tabs;
        for (var t = 0; t < tabs.length; t++) {
          if ((tabs[t].textContent || "") === label) {
            activateGroup(grp, t);
            break;
          }
        }
      }
    }

    var savedLabel = readSavedLabel();

    for (var g = 0; g < groups.length; g++) {
      (function (group) {
        var tabs = getGroupParts(group).tabs;
        var initialIdx = 0;
        if (savedLabel) {
          for (var i = 0; i < tabs.length; i++) {
            if ((tabs[i].textContent || "") === savedLabel) {
              initialIdx = i;
              break;
            }
          }
        }
        activateGroup(group, initialIdx);
        group.setAttribute("data-ready", "true");

        for (var j = 0; j < tabs.length; j++) {
          (function (tab, idx) {
            tab.addEventListener("click", function () {
              var lbl = activateGroup(group, idx);
              if (lbl !== null) {
                writeSavedLabel(lbl);
                syncMatchingGroups(lbl, group);
              }
            });

            tab.addEventListener("keydown", function (ev) {
              var nextIdx = -1;
              if (ev.key === "ArrowRight") {
                nextIdx = (idx + 1) % tabs.length;
              } else if (ev.key === "ArrowLeft") {
                nextIdx = (idx - 1 + tabs.length) % tabs.length;
              } else if (ev.key === "Home") {
                nextIdx = 0;
              } else if (ev.key === "End") {
                nextIdx = tabs.length - 1;
              }
              if (nextIdx !== -1) {
                ev.preventDefault();
                var lbl = activateGroup(group, nextIdx);
                tabs[nextIdx].focus();
                if (lbl !== null) {
                  writeSavedLabel(lbl);
                  syncMatchingGroups(lbl, group);
                }
              }
            });
          })(tabs[j], j);
        }
      })(groups[g]);
    }
  }

  function initAnchorCopy() {
    var anchors = document.querySelectorAll(".doc-article a.anchor");
    for (var i = 0; i < anchors.length; i++) {
      (function (a) {
        a.addEventListener("click", function (ev) {
          if (ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey || ev.button !== 0) {
            return;
          }
          var href = a.getAttribute("href") || "";
          if (href.charAt(0) !== "#") {
            return;
          }
          var fullUrl = window.location.href.split("#")[0] + href;
          copyText(fullUrl, function (ok) {
            announce(ok ? "Link copied" : "Copy failed");
            if (ok) {
              a.classList.add("is-copied");
              window.setTimeout(function () {
                a.classList.remove("is-copied");
              }, 1400);
            }
          });
        });
      })(anchors[i]);
    }
  }

  function initLightbox() {
    var article = document.querySelector(".doc-article");
    if (!article || article.getAttribute("data-lightbox") === "false") {
      return;
    }
    var rawImgs = article.querySelectorAll("img");
    var imgs = [];
    for (var i = 0; i < rawImgs.length; i++) {
      var img = rawImgs[i];
      if (
        img.classList.contains("no-lightbox") ||
        img.closest(".no-lightbox") ||
        img.closest("a")
      ) {
        continue;
      }
      imgs.push(img);
    }
    if (!imgs.length) {
      return;
    }

    var dlg = null;
    var dlgImg = null;
    var dlgCap = null;
    var dlgClose = null;
    var lastTrigger = null;

    function ensureDialog() {
      if (dlg) {
        return;
      }
      dlg = document.createElement("dialog");
      dlg.className = "md2s-lightbox";
      dlg.setAttribute("aria-label", "Image preview");

      dlgClose = document.createElement("button");
      dlgClose.type = "button";
      dlgClose.className = "md2s-lightbox-close";
      dlgClose.textContent = "Close";
      dlgClose.setAttribute("aria-label", "Close image preview");
      dlgClose.addEventListener("click", closeDialog);

      dlgImg = document.createElement("img");
      dlgImg.className = "md2s-lightbox-img";
      dlgImg.alt = "";

      dlgCap = document.createElement("p");
      dlgCap.className = "md2s-lightbox-caption";
      dlgCap.hidden = true;

      dlg.appendChild(dlgClose);
      dlg.appendChild(dlgImg);
      dlg.appendChild(dlgCap);
      dlg.addEventListener("click", function (ev) {
        if (ev.target === dlg) {
          closeDialog();
        }
      });
      dlg.addEventListener("keydown", function (ev) {
        if (ev.key === "Tab" && dlgClose) {
          ev.preventDefault();
          dlgClose.focus();
        }
      });
      dlg.addEventListener("close", function () {
        if (lastTrigger && typeof lastTrigger.focus === "function") {
          lastTrigger.focus();
        }
        lastTrigger = null;
      });
      document.body.appendChild(dlg);
    }

    function openDialog(imgEl) {
      ensureDialog();
      lastTrigger = imgEl;
      dlgImg.src = imgEl.currentSrc || imgEl.src;
      dlgImg.alt = imgEl.alt || "";
      if (imgEl.alt) {
        dlgCap.textContent = imgEl.alt;
        dlgCap.hidden = false;
      } else {
        dlgCap.hidden = true;
      }
      if (typeof dlg.showModal === "function") {
        dlg.showModal();
      } else {
        dlg.setAttribute("open", "");
      }
      if (dlgClose) {
        dlgClose.focus();
      }
    }

    function closeDialog() {
      if (!dlg) {
        return;
      }
      if (typeof dlg.close === "function" && dlg.open) {
        dlg.close();
      } else {
        dlg.removeAttribute("open");
        if (lastTrigger && typeof lastTrigger.focus === "function") {
          lastTrigger.focus();
        }
        lastTrigger = null;
      }
    }

    for (var j = 0; j < imgs.length; j++) {
      (function (el) {
        el.classList.add("md2s-zoomable");
        if (!el.hasAttribute("tabindex")) {
          el.setAttribute("tabindex", "0");
        }
        el.addEventListener("click", function () {
          openDialog(el);
        });
        el.addEventListener("keydown", function (ev) {
          if (ev.key === "Enter" || ev.key === " ") {
            ev.preventDefault();
            openDialog(el);
          }
        });
      })(imgs[j]);
    }
  }

  function boot() {
    initThemeToggle();
    initCopyButtons();
    initScrollspy();
    initMobileDrawer();
    initAutoSourceLinks();
    initTabs();
    initAnchorCopy();
    initLightbox();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
