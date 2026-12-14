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
            return finish(false);
          }
        );
      }
      return Promise.resolve(finish(false));
    };
  }
})();
