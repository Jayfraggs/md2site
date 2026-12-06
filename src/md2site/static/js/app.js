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
        isDark ? "Switch to light theme" : "Switch to dark theme"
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
          var codeEl = pre.querySelector("code");
          var source = codeEl || pre;
          var clone = source.cloneNode(true);
          var lns = clone.querySelectorAll(".code-ln");
          for (var k = 0; k < lns.length; k++) {
            if (lns[k].parentNode) {
              lns[k].parentNode.removeChild(lns[k]);
            }
          }
          var text = clone.textContent || "";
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

  function boot() {
    initThemeToggle();
    initCopyButtons();
    initScrollspy();
    initMobileDrawer();
    initAutoSourceLinks();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
