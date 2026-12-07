(function () {
  "use strict";

  function tokenize(text) {
    if (!text) {
      return [];
    }
    var matches = String(text).toLowerCase().match(/[\p{L}\p{N}_]+/gu);
    return matches ? matches : [];
  }

  function extractWordsWithOffsets(text) {
    var result = [];
    if (!text) {
      return result;
    }
    var re = /[\p{L}\p{N}_]+/gu;
    var match;
    while ((match = re.exec(text)) !== null) {
      result.push({
        word: match[0].toLowerCase(),
        index: match.index,
      });
    }
    return result;
  }

  function findPrefixMatch(words, token) {
    var best = null;
    for (var i = 0; i < words.length; i++) {
      var w = words[i].word;
      if (w.indexOf(token) === 0) {
        var exact = w === token;
        if (
          best === null ||
          (exact && !best.exact) ||
          (exact === best.exact && i === 0 && best.wordIndex > 0)
        ) {
          best = {
            exact: exact,
            wordIndex: i,
            charIndex: words[i].index,
          };
        }
      }
    }
    return best;
  }

  function searchEntries(entries, query) {
    var tokens = tokenize(query);
    if (!tokens.length || !entries || !entries.length) {
      return [];
    }

    var results = [];
    for (var i = 0; i < entries.length; i++) {
      var entry = entries[i];
      var titleWords = extractWordsWithOffsets(entry.t || "");
      var bodyText = entry.b || "";
      var bodyWords = extractWordsWithOffsets(bodyText);
      var headings = entry.h || [];
      var headingWordSets = [];
      for (var hIdx = 0; hIdx < headings.length; hIdx++) {
        headingWordSets.push({
          text: headings[hIdx][0] || "",
          id: headings[hIdx][1] || "",
          words: extractWordsWithOffsets(headings[hIdx][0] || ""),
        });
      }

      var allMatched = true;
      var score = 0;
      var titleScore = 0;
      var bestHeading = null;
      var bestHeadingScore = 0;
      var firstBodyChar = -1;

      for (var tIdx = 0; tIdx < tokens.length; tIdx++) {
        var tok = tokens[tIdx];
        var matchedAnywhere = false;

        var titleHit = findPrefixMatch(titleWords, tok);
        if (titleHit) {
          matchedAnywhere = true;
          var tPts = 100 + (titleHit.wordIndex === 0 ? 25 : 10) + (titleHit.exact ? 15 : 0);
          score += tPts;
          titleScore += tPts;
        }

        var tokBestHeading = null;
        var tokBestHeadingPts = 0;
        for (var j = 0; j < headingWordSets.length; j++) {
          var hHit = findPrefixMatch(headingWordSets[j].words, tok);
          if (hHit) {
            matchedAnywhere = true;
            var hPts = 30 + (hHit.wordIndex === 0 ? 10 : 5) + (hHit.exact ? 5 : 0);
            if (hPts > tokBestHeadingPts) {
              tokBestHeadingPts = hPts;
              tokBestHeading = headingWordSets[j];
            }
          }
        }
        if (tokBestHeading) {
          score += tokBestHeadingPts;
          if (tokBestHeadingPts > bestHeadingScore) {
            bestHeadingScore = tokBestHeadingPts;
            bestHeading = tokBestHeading;
          }
        }

        var bodyHit = findPrefixMatch(bodyWords, tok);
        if (bodyHit) {
          matchedAnywhere = true;
          score += 5 + (bodyHit.exact ? 3 : 0);
          if (firstBodyChar === -1 || bodyHit.charIndex < firstBodyChar) {
            firstBodyChar = bodyHit.charIndex;
          }
        }

        if (entry.k && entry.k.length) {
          var tagMatched = false;
          for (var kIdx = 0; kIdx < entry.k.length; kIdx++) {
            var kHit = findPrefixMatch(extractWordsWithOffsets(entry.k[kIdx]), tok);
            if (kHit) {
              tagMatched = true;
              score += 25 + (kHit.exact ? 10 : 0);
              break;
            }
          }
          if (tagMatched) {
            matchedAnywhere = true;
          }
        }

        if (!matchedAnywhere) {
          allMatched = false;
          break;
        }
      }

      if (!allMatched) {
        continue;
      }

      var url = entry.u || "";
      score += 2 / (1 + url.length / 20);
      var targetUrl = url;
      var headingLabel = null;
      if (bestHeading && bestHeading.id && titleScore === 0) {
        targetUrl = url + "#" + bestHeading.id;
        headingLabel = bestHeading.text;
      }

      results.push({
        entry: entry,
        url: targetUrl,
        headingLabel: headingLabel,
        bodyOffset: firstBodyChar,
        score: score,
        tokens: tokens,
      });
    }

    results.sort(function (a, b) {
      if (b.score !== a.score) {
        return b.score - a.score;
      }
      return a.entry.u < b.entry.u ? -1 : a.entry.u > b.entry.u ? 1 : 0;
    });

    return results.slice(0, 10);
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = {
      tokenize: tokenize,
      searchEntries: searchEntries,
    };
  }

  if (typeof document === "undefined") {
    return;
  }

  function getRootPrefix() {
    var meta = document.querySelector('meta[name="md2site-root"]');
    return (meta && meta.getAttribute("content")) || "./";
  }

  function buildHighlightedFragment(text, tokens) {
    var frag = document.createDocumentFragment();
    if (!text) {
      return frag;
    }
    var re = /[\p{L}\p{N}_]+/gu;
    var lastIdx = 0;
    var match;
    while ((match = re.exec(text)) !== null) {
      if (match.index > lastIdx) {
        frag.appendChild(document.createTextNode(text.slice(lastIdx, match.index)));
      }
      var rawWord = match[0];
      var lowerWord = rawWord.toLowerCase();
      var matchedLen = 0;
      for (var i = 0; i < tokens.length; i++) {
        if (lowerWord.indexOf(tokens[i]) === 0 && tokens[i].length > matchedLen) {
          matchedLen = tokens[i].length;
        }
      }
      if (matchedLen > 0) {
        var mark = document.createElement("mark");
        mark.textContent = rawWord.slice(0, matchedLen);
        frag.appendChild(mark);
        if (matchedLen < rawWord.length) {
          frag.appendChild(document.createTextNode(rawWord.slice(matchedLen)));
        }
      } else {
        frag.appendChild(document.createTextNode(rawWord));
      }
      lastIdx = re.lastIndex;
    }
    if (lastIdx < text.length) {
      frag.appendChild(document.createTextNode(text.slice(lastIdx)));
    }
    return frag;
  }

  function extractSnippet(body, offset) {
    if (!body) {
      return "";
    }
    var maxLen = 120;
    var start = offset > 40 ? offset - 40 : 0;
    if (start > 0) {
      var spaceIdx = body.indexOf(" ", start);
      if (spaceIdx !== -1 && spaceIdx - start < 15) {
        start = spaceIdx + 1;
      }
    }
    var end = start + maxLen;
    var slice = body.slice(start, end);
    if (start > 0) {
      slice = "\u2026" + slice;
    }
    if (end < body.length) {
      slice = slice + "\u2026";
    }
    return slice;
  }

  function initSearch() {
    var openBtn = document.getElementById("search-open");
    if (!openBtn || openBtn.getAttribute("data-search-enabled") !== "true") {
      return;
    }

    openBtn.disabled = false;
    openBtn.hidden = false;

    var rootPrefix = getRootPrefix();
    var isSharded = openBtn.getAttribute("data-search-sharded") === "true";
    var backdrop = null;
    var dialog = null;
    var input = null;
    var closeBtn = null;
    var statusEl = null;
    var listEl = null;
    var activeIndex = -1;
    var currentResults = [];
    var indexState = "idle"; // idle | loading | ready | error
    var lastFocused = null;
    var shardsStarted = false;
    var shardErrors = 0;

    function ensureModal() {
      if (backdrop) {
        return;
      }

      backdrop = document.createElement("div");
      backdrop.className = "search-backdrop";
      backdrop.hidden = true;

      dialog = document.createElement("div");
      dialog.className = "search-modal";
      dialog.setAttribute("role", "dialog");
      dialog.setAttribute("aria-modal", "true");
      dialog.setAttribute("aria-labelledby", "search-modal-title");

      var title = document.createElement("h2");
      title.id = "search-modal-title";
      title.className = "sr-only";
      title.textContent = "Search documentation";
      dialog.appendChild(title);

      var bar = document.createElement("div");
      bar.className = "search-input-row";

      var label = document.createElement("label");
      label.setAttribute("for", "search-input");
      label.className = "sr-only";
      label.textContent = "Search documentation";
      bar.appendChild(label);

      input = document.createElement("input");
      input.id = "search-input";
      input.type = "search";
      input.className = "search-input";
      input.placeholder = "Search documentation\u2026";
      input.setAttribute("role", "combobox");
      input.setAttribute("aria-expanded", "false");
      input.setAttribute("aria-controls", "search-results");
      input.setAttribute("aria-autocomplete", "list");
      bar.appendChild(input);

      closeBtn = document.createElement("button");
      closeBtn.type = "button";
      closeBtn.className = "search-close";
      closeBtn.setAttribute("aria-label", "Esc — close search");
      closeBtn.textContent = "Esc";
      bar.appendChild(closeBtn);

      dialog.appendChild(bar);

      statusEl = document.createElement("div");
      statusEl.id = "search-status";
      statusEl.className = "search-status";
      statusEl.setAttribute("aria-live", "polite");
      dialog.appendChild(statusEl);

      listEl = document.createElement("ul");
      listEl.id = "search-results";
      listEl.className = "search-results";
      listEl.setAttribute("role", "listbox");
      dialog.appendChild(listEl);

      backdrop.appendChild(dialog);
      document.body.appendChild(backdrop);

      backdrop.addEventListener("click", function (ev) {
        if (ev.target === backdrop) {
          closeModal();
        }
      });

      closeBtn.addEventListener("click", closeModal);

      input.addEventListener("input", function () {
        renderResults();
      });

      dialog.addEventListener("keydown", function (ev) {
        if (ev.key === "Escape") {
          ev.preventDefault();
          closeModal();
          return;
        }
        if (ev.key === "ArrowDown") {
          if (currentResults.length) {
            ev.preventDefault();
            setActive((activeIndex + 1) % currentResults.length);
          }
          return;
        }
        if (ev.key === "ArrowUp") {
          if (currentResults.length) {
            ev.preventDefault();
            setActive(
              activeIndex <= 0 ? currentResults.length - 1 : activeIndex - 1
            );
          }
          return;
        }
        if (ev.key === "Enter" && activeIndex >= 0 && currentResults[activeIndex]) {
          ev.preventDefault();
          window.location.href = rootPrefix + currentResults[activeIndex].url;
          return;
        }
        if (ev.key === "Tab") {
          var focusables = getFocusableElements();
          if (!focusables.length) {
            return;
          }
          var first = focusables[0];
          var last = focusables[focusables.length - 1];
          if (ev.shiftKey && document.activeElement === first) {
            ev.preventDefault();
            last.focus();
          } else if (!ev.shiftKey && document.activeElement === last) {
            ev.preventDefault();
            first.focus();
          }
        }
      });
    }

    function getFocusableElements() {
      if (!dialog) {
        return [];
      }
      var nodes = dialog.querySelectorAll(
        'input, button, a[href], [tabindex]:not([tabindex="-1"])'
      );
      var visible = [];
      for (var i = 0; i < nodes.length; i++) {
        if (!nodes[i].disabled && nodes[i].offsetParent !== null) {
          visible.push(nodes[i]);
        }
      }
      return visible;
    }

    function setActive(newIndex) {
      activeIndex = newIndex;
      var items = listEl.querySelectorAll('[role="option"]');
      for (var i = 0; i < items.length; i++) {
        var selected = i === activeIndex;
        items[i].classList.toggle("is-selected", selected);
        items[i].setAttribute("aria-selected", selected ? "true" : "false");
        if (selected) {
          input.setAttribute("aria-activedescendant", items[i].id);
          if (typeof items[i].scrollIntoView === "function") {
            items[i].scrollIntoView({ block: "nearest" });
          }
        }
      }
      if (activeIndex < 0) {
        input.removeAttribute("aria-activedescendant");
      }
    }

    function applyShard(idx, shardIdx) {
      var store = window.__MD2SITE_SHARDS__;
      var payload = store && store[shardIdx];
      if (!payload || !Array.isArray(payload.b)) {
        return;
      }
      var start = payload.s || 0;
      var bodies = payload.b;
      for (var k = 0; k < bodies.length; k++) {
        if (idx[start + k]) {
          idx[start + k].b = bodies[k];
        }
      }
      if (backdrop && !backdrop.hidden && input && input.value.trim()) {
        renderResults();
      }
    }

    function loadBodyShards(idx, totalShards) {
      if (shardsStarted || !totalShards) {
        return;
      }
      shardsStarted = true;
      function loadNext(shardIdx) {
        if (shardIdx >= totalShards) {
          return;
        }
        if (window.__MD2SITE_SHARDS__ && window.__MD2SITE_SHARDS__[shardIdx]) {
          applyShard(idx, shardIdx);
          loadNext(shardIdx + 1);
          return;
        }
        var s = document.createElement("script");
        s.src = rootPrefix + "assets/search-body-" + shardIdx + ".js";
        s.async = true;
        s.onload = function () {
          applyShard(idx, shardIdx);
          loadNext(shardIdx + 1);
        };
        s.onerror = function () {
          shardErrors += 1;
          if (s.parentNode) {
            s.parentNode.removeChild(s);
          }
          if (backdrop && !backdrop.hidden && statusEl) {
            renderResults();
          }
          loadNext(shardIdx + 1);
        };
        document.head.appendChild(s);
      }
      loadNext(0);
    }

    function initFromMeta(meta) {
      var entries = meta.entries;
      var idx = [];
      for (var i = 0; i < entries.length; i++) {
        var e = entries[i];
        idx.push({ t: e.t, u: e.u, h: e.h || [], k: e.k || [], b: "" });
      }
      window.__MD2SITE_INDEX__ = idx;
      for (var j = 0; j < (meta.shards || 0); j++) {
        if (window.__MD2SITE_SHARDS__ && window.__MD2SITE_SHARDS__[j]) {
          applyShard(idx, j);
        }
      }
      indexState = "ready";
      renderResults();
      loadBodyShards(idx, meta.shards || 0);
    }

    function loadIndexIfNeeded() {
      if (window.__MD2SITE_INDEX__) {
        indexState = "ready";
        renderResults();
        if (isSharded && window.__MD2SITE_META__) {
          loadBodyShards(window.__MD2SITE_INDEX__, window.__MD2SITE_META__.shards || 0);
        }
        return;
      }
      if (isSharded && window.__MD2SITE_META__ && Array.isArray(window.__MD2SITE_META__.entries)) {
        initFromMeta(window.__MD2SITE_META__);
        return;
      }
      if (indexState === "loading") {
        statusEl.textContent = "Loading\u2026";
        return;
      }
      indexState = "loading";
      statusEl.textContent = "Loading\u2026";

      var script = document.createElement("script");
      script.src = rootPrefix + (isSharded ? "assets/search-index-meta.js" : "assets/search-index.js");
      script.async = true;
      script.onload = function () {
        if (isSharded) {
          if (window.__MD2SITE_META__ && Array.isArray(window.__MD2SITE_META__.entries)) {
            initFromMeta(window.__MD2SITE_META__);
          } else {
            indexState = "error";
            statusEl.textContent = "Failed to load search index.";
          }
        } else if (Array.isArray(window.__MD2SITE_INDEX__)) {
          indexState = "ready";
          renderResults();
        } else {
          indexState = "error";
          statusEl.textContent = "Failed to load search index.";
        }
      };
      script.onerror = function () {
        indexState = "error";
        statusEl.textContent = "Failed to load search index.";
        if (script.parentNode) {
          script.parentNode.removeChild(script);
        }
      };
      document.head.appendChild(script);
    }

    function renderResults() {
      while (listEl.firstChild) {
        listEl.removeChild(listEl.firstChild);
      }
      currentResults = [];
      activeIndex = -1;
      input.removeAttribute("aria-activedescendant");

      if (indexState === "loading") {
        statusEl.textContent = "Loading\u2026";
        input.setAttribute("aria-expanded", "false");
        return;
      }
      if (indexState === "error") {
        statusEl.textContent = "Failed to load search index.";
        input.setAttribute("aria-expanded", "false");
        return;
      }

      var shardNote =
        shardErrors > 0
          ? " (failed to load " + shardErrors + " body shard" + (shardErrors === 1 ? "" : "s") + ")"
          : "";
      statusEl.setAttribute("data-shard-error", shardErrors > 0 ? "true" : "false");

      var query = input.value.trim();
      if (!query) {
        statusEl.textContent =
          (shardErrors > 0
            ? "Failed to load search body shard (" + shardErrors + "); searching titles and headings."
            : "Type to search pages and headings.");
        input.setAttribute("aria-expanded", "false");
        return;
      }

      var matches = searchEntries(window.__MD2SITE_INDEX__ || [], query);
      currentResults = matches;

      if (!matches.length) {
        statusEl.textContent = "No matching pages found" + shardNote + ".";
        input.setAttribute("aria-expanded", "false");
        return;
      }

      statusEl.textContent =
        matches.length + (matches.length === 1 ? " result" : " results") + shardNote;
      input.setAttribute("aria-expanded", "true");

      for (var i = 0; i < matches.length; i++) {
        var res = matches[i];
        var li = document.createElement("li");
        li.className = "search-result-item";
        li.setAttribute("role", "none");

        var link = document.createElement("a");
        link.id = "search-opt-" + i;
        link.className = "search-result-link";
        link.setAttribute("role", "option");
        link.setAttribute("aria-selected", "false");
        link.href = rootPrefix + res.url;

        var titleEl = document.createElement("div");
        titleEl.className = "search-result-title";
        titleEl.appendChild(
          buildHighlightedFragment(res.entry.t || res.entry.u, res.tokens)
        );
        link.appendChild(titleEl);

        var pathEl = document.createElement("div");
        pathEl.className = "search-result-path";
        var pathText = res.entry.u;
        if (res.headingLabel) {
          pathText += " \u203a " + res.headingLabel;
        }
        pathEl.textContent = pathText;
        link.appendChild(pathEl);

        if (res.entry.b) {
          var snippet = extractSnippet(res.entry.b, res.bodyOffset);
          if (snippet) {
            var snipEl = document.createElement("div");
            snipEl.className = "search-result-snippet";
            snipEl.appendChild(buildHighlightedFragment(snippet, res.tokens));
            link.appendChild(snipEl);
          }
        }

        if (res.entry.k && res.entry.k.length) {
          var tagsWrap = document.createElement("div");
          tagsWrap.className = "search-result-tags";
          var tagCap = Math.min(res.entry.k.length, 3);
          for (var tk = 0; tk < tagCap; tk++) {
            var pill = document.createElement("span");
            pill.className = "search-result-tag";
            pill.textContent = res.entry.k[tk];
            tagsWrap.appendChild(pill);
          }
          link.appendChild(tagsWrap);
        }

        li.appendChild(link);
        listEl.appendChild(li);
      }

      setActive(0);
    }

    function isEditableTarget(el) {
      if (!el) {
        return false;
      }
      if (el.isContentEditable) {
        return true;
      }
      var tag = (el.tagName || "").toUpperCase();
      return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
    }

    function openModal() {
      ensureModal();
      lastFocused = document.activeElement;
      backdrop.hidden = false;
      document.body.classList.add("search-open");
      if (indexState === "error") {
        indexState = "idle";
      }
      loadIndexIfNeeded();
      input.focus();
      input.select();
    }

    function closeModal() {
      if (!backdrop || backdrop.hidden) {
        return;
      }
      backdrop.hidden = true;
      document.body.classList.remove("search-open");
      if (lastFocused && typeof lastFocused.focus === "function") {
        lastFocused.focus();
      }
    }

    openBtn.addEventListener("click", openModal);

    document.addEventListener("keydown", function (ev) {
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") {
        ev.preventDefault();
        if (backdrop && !backdrop.hidden) {
          closeModal();
        } else {
          openModal();
        }
        return;
      }
      if (
        ev.key === "/" &&
        !ev.ctrlKey &&
        !ev.metaKey &&
        !ev.altKey &&
        (!backdrop || backdrop.hidden) &&
        !isEditableTarget(ev.target || document.activeElement)
      ) {
        ev.preventDefault();
        openModal();
      }
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initSearch);
  } else {
    initSearch();
  }
})();
