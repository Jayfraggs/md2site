/* md2site v0.5 components runtime — loaded only on pages that need it */
(function () {
  "use strict";

  var ns = (window.md2site = window.md2site || {});

  if (typeof ns.onReady !== "function") {
    ns.onReady = function (fn) {
      if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", fn);
      } else {
        fn();
      }
    };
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

  if (typeof ns.copyText !== "function") {
    ns.copyText = function (text, announceEl) {
      var finish = function (ok) {
        var msg = ok ? "Copied" : "Copy failed";
        var target = announceEl || document.getElementById("a11y-announcer");
        if (target) {
          target.textContent = msg;
        }
        return ok;
      };
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        return navigator.clipboard.writeText(text).then(
          function () {
            return finish(true);
          },
          function () {
            return finish(fallbackCopy(text));
          }
        );
      }
      return Promise.resolve(finish(fallbackCopy(text)));
    };
  }

  function getRootPrefix() {
    var meta = document.querySelector('meta[name="md2site-root"]');
    return meta ? meta.getAttribute("content") || "" : "";
  }

  function flashButtonLabel(btn, origLabel, ok) {
    btn.textContent = ok ? "Copied" : "Copy failed";
    if (btn._md2sTimer) {
      window.clearTimeout(btn._md2sTimer);
    }
    btn._md2sTimer = window.setTimeout(function () {
      btn.textContent = origLabel;
    }, 1800);
  }

  function initPromptCopy() {
    var btns = document.querySelectorAll(".copy-prompt");
    for (var i = 0; i < btns.length; i++) {
      (function (btn) {
        btn.hidden = false;
        var origLabel = btn.textContent || "Copy prompt";
        btn.addEventListener("click", function () {
          var panel = btn.closest(".prompt-panel");
          var pre = panel ? panel.querySelector(".prompt-text") : null;
          var text = pre ? pre.textContent || "" : "";
          ns.copyText(text).then(function (ok) {
            flashButtonLabel(btn, origLabel, ok);
          });
        });
      })(btns[i]);
    }
  }

  function loadMarkdownPayload(key, cb) {
    var store = (window.__MD2SITE_MD__ = window.__MD2SITE_MD__ || {});
    if (typeof store[key] === "string") {
      cb(true, store[key]);
      return;
    }
    var script = document.createElement("script");
    script.src = getRootPrefix() + "assets/md/" + key + ".js";
    script.onload = function () {
      var val = window.__MD2SITE_MD__ && window.__MD2SITE_MD__[key];
      cb(typeof val === "string", val || "");
    };
    script.onerror = function () {
      cb(false, "");
    };
    document.head.appendChild(script);
  }

  function initCopyMarkdown() {
    var btns = document.querySelectorAll(".copy-markdown");
    for (var i = 0; i < btns.length; i++) {
      (function (btn) {
        btn.hidden = false;
        var origLabel = btn.textContent || "Copy as Markdown";
        btn.addEventListener("click", function () {
          var key = btn.getAttribute("data-md-key") || "";
          if (!key) {
            flashButtonLabel(btn, origLabel, false);
            return;
          }
          loadMarkdownPayload(key, function (loaded, mdText) {
            if (!loaded) {
              var ann = document.getElementById("a11y-announcer");
              if (ann) {
                ann.textContent = "Copy failed";
              }
              flashButtonLabel(btn, origLabel, false);
              return;
            }
            ns.copyText(mdText).then(function (ok) {
              flashButtonLabel(btn, origLabel, ok);
            });
          });
        });
      })(btns[i]);
    }
  }

  function openStepForHash() {
    var hash = window.location.hash;
    if (!hash || hash.indexOf("#step-") !== 0) {
      return;
    }
    var target = document.getElementById(hash.slice(1));
    if (target && target.classList && target.classList.contains("step-details")) {
      target.open = true;
    }
  }

  function initStepsHelpers() {
    var steps = document.querySelectorAll("details.step-details");
    if (!steps.length) {
      return;
    }
    openStepForHash();
    window.addEventListener("hashchange", openStepForHash);
    window.addEventListener("beforeprint", function () {
      for (var i = 0; i < steps.length; i++) {
        steps[i]._wasOpen = steps[i].open;
        steps[i].open = true;
      }
    });
    window.addEventListener("afterprint", function () {
      for (var i = 0; i < steps.length; i++) {
        if (steps[i]._wasOpen === false) {
          steps[i].open = false;
        }
      }
    });
  }

  ns.onReady(function () {
    initPromptCopy();
    initCopyMarkdown();
    initStepsHelpers();
  });
})();
