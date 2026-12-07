(function () {
  "use strict";

  var loading = false;
  var waiters = [];
  var byId = null;

  function getRootPrefix() {
    var meta = document.querySelector('meta[name="md2site-root"]');
    return (meta && meta.getAttribute("content")) || "./";
  }

  function indexTree(nodes, map) {
    if (!nodes) {
      return;
    }
    for (var i = 0; i < nodes.length; i++) {
      var node = nodes[i];
      if (node.length >= 4 && node[0]) {
        map[node[0]] = node;
        indexTree(node[3], map);
      }
    }
  }

  function getIndexMap() {
    if (!byId && window.__MD2SITE_NAV__) {
      byId = {};
      indexTree(window.__MD2SITE_NAV__, byId);
    }
    return byId;
  }

  function ensureNavData(cb) {
    if (window.__MD2SITE_NAV__) {
      cb(window.__MD2SITE_NAV__);
      return;
    }
    waiters.push(cb);
    if (loading) {
      return;
    }
    loading = true;
    var script = document.createElement("script");
    script.src = getRootPrefix() + "assets/nav-data.js";
    script.onload = function () {
      var data = window.__MD2SITE_NAV__ || [];
      var list = waiters.slice();
      waiters.length = 0;
      for (var i = 0; i < list.length; i++) {
        list[i](data);
      }
    };
    script.onerror = function () {
      loading = false;
      var list = waiters.slice();
      waiters.length = 0;
      for (var i = 0; i < list.length; i++) {
        list[i]([]);
      }
    };
    document.head.appendChild(script);
  }

  function getCurrentRelHref(rootPrefix) {
    var cur = document.querySelector(".sidebar-nav .nav-link[aria-current='page']");
    if (!cur) {
      return null;
    }
    var href = cur.getAttribute("href") || "";
    if (rootPrefix && href.indexOf(rootPrefix) === 0) {
      return href.slice(rootPrefix.length);
    }
    return href;
  }

  function buildItem(node, rootPrefix, currentRelHref) {
    var li = document.createElement("li");
    li.className = "nav-item";
    var navId = node[0];
    var label = node[1];
    var relUrl = node[2];
    if (node.length >= 4 && node[3] === "sep") {
      li.className = "nav-item nav-sep";
      li.setAttribute("role", "separator");
      var hr = document.createElement("hr");
      hr.className = "nav-divider";
      li.appendChild(hr);
      return li;
    }
    if (node.length >= 4 && node[3] === "hdr") {
      li.className = "nav-item nav-header";
      var hdrSpan = document.createElement("span");
      hdrSpan.className = "nav-part-title";
      hdrSpan.textContent = label;
      li.appendChild(hdrSpan);
      return li;
    }
    var isDir = node.length >= 4 && Array.isArray(node[3]);
    var isCurrent = !!(relUrl && currentRelHref && relUrl === currentRelHref);
    var isUri = !!(relUrl && (/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(relUrl) || relUrl.indexOf("//") === 0));

    if (isDir) {
      var details = document.createElement("details");
      details.className = "nav-group";
      if (navId) {
        details.setAttribute("data-nav-id", navId);
      }
      var summary = document.createElement("summary");
      summary.className = "nav-summary";
      if (relUrl) {
        var dirLink = document.createElement("a");
        dirLink.className = "nav-link" + (isCurrent ? " is-current" : "");
        dirLink.href = isUri ? relUrl : rootPrefix + relUrl;
        dirLink.textContent = label;
        if (isCurrent) {
          dirLink.setAttribute("aria-current", "page");
        }
        summary.appendChild(dirLink);
      } else {
        var folderSpan = document.createElement("span");
        folderSpan.className = "nav-folder-label";
        folderSpan.textContent = label;
        summary.appendChild(folderSpan);
      }
      details.appendChild(summary);
      li.appendChild(details);
      return li;
    }

    if (relUrl) {
      var link = document.createElement("a");
      link.className = "nav-link" + (isCurrent ? " is-current" : "");
      link.href = isUri ? relUrl : rootPrefix + relUrl;
      link.textContent = label;
      if (isUri) {
        link.setAttribute("rel", "noopener");
      }
      if (isCurrent) {
        link.setAttribute("aria-current", "page");
      }
      li.appendChild(link);
    } else {
      var span = document.createElement("span");
      span.className = "nav-label";
      span.textContent = label;
      li.appendChild(span);
    }
    return li;
  }

  function buildList(children, rootPrefix, currentRelHref) {
    var ul = document.createElement("ul");
    ul.className = "nav-list";
    for (var i = 0; i < children.length; i++) {
      ul.appendChild(buildItem(children[i], rootPrefix, currentRelHref));
    }
    return ul;
  }

  function populateDetails(details, rootPrefix, currentRelHref) {
    if (details.querySelector(":scope > ul.nav-list")) {
      return;
    }
    var navId = details.getAttribute("data-nav-id");
    if (!navId) {
      return;
    }
    ensureNavData(function () {
      if (details.querySelector(":scope > ul.nav-list")) {
        return;
      }
      var map = getIndexMap();
      var node = map && map[navId];
      if (!node || !node[3] || !node[3].length) {
        return;
      }
      details.appendChild(buildList(node[3], rootPrefix, currentRelHref));
    });
  }

  function expandMore(moreLink, rootPrefix, currentRelHref) {
    var targetId = moreLink.getAttribute("data-nav-more");
    var listEl = moreLink.closest("ul.nav-list");
    if (!targetId || !listEl) {
      return;
    }
    ensureNavData(function (tree) {
      var children = null;
      if (targetId === "__root__") {
        children = tree;
      } else {
        var map = getIndexMap();
        var node = map && map[targetId];
        children = node ? node[3] : null;
      }
      if (!children || !children.length) {
        return;
      }

      // Preserve any already-expanded open details element (the active branch)
      var preservedById = {};
      var openGroups = listEl.querySelectorAll(":scope > li.nav-item > details.nav-group[open]");
      for (var i = 0; i < openGroups.length; i++) {
        var gid = openGroups[i].getAttribute("data-nav-id");
        if (gid) {
          preservedById[gid] = openGroups[i].parentElement;
        }
      }

      var frag = document.createDocumentFragment();
      for (var j = 0; j < children.length; j++) {
        var child = children[j];
        if (child.length >= 4 && child[0] && preservedById[child[0]]) {
          frag.appendChild(preservedById[child[0]]);
        } else {
          frag.appendChild(buildItem(child, rootPrefix, currentRelHref));
        }
      }
      listEl.innerHTML = "";
      listEl.appendChild(frag);
      var firstLink = listEl.querySelector("a.nav-link");
      if (firstLink) {
        firstLink.focus();
      }
    });
  }

  function initNavTree() {
    var nav = document.querySelector(".sidebar-nav");
    if (!nav) {
      return;
    }
    var rootPrefix = getRootPrefix();
    var currentRelHref = getCurrentRelHref(rootPrefix);

    nav.addEventListener(
      "toggle",
      function (event) {
        var target = event.target;
        if (
          target &&
          target.tagName === "DETAILS" &&
          target.open &&
          target.hasAttribute("data-nav-id")
        ) {
          populateDetails(target, rootPrefix, currentRelHref);
        }
      },
      true
    );

    nav.addEventListener("click", function (event) {
      var link = event.target && event.target.closest ? event.target.closest(".nav-more-link") : null;
      if (!link) {
        return;
      }
      event.preventDefault();
      expandMore(link, rootPrefix, currentRelHref);
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initNavTree);
  } else {
    initNavTree();
  }
})();
