---
title: {{title}}
status: {{status}}
owner: {{owner}}
date: {{date}}
---

# {{title}}

::: tldr
Interactive page containing an experimental sandboxed widget.
Do use `md2site.setState()` / `md2site.export()` / `md2site.announce()`.
Don't call `localStorage`, `fetch`, `window.open`, or include `<!doctype>`.
:::

## Interactive Tool

```widget title="{{title}}" height=180 state=true export=markdown
<label for="val">Value: <input id="val" type="range" min="1" max="100" value="50"></label>
<output id="out" for="val">50</output>
<script>
md2site.ready(function (ctx) {
  var input = document.getElementById("val");
  var out = document.getElementById("out");
  function sync(v) {
    out.textContent = v;
    md2site.export({ text: "value: " + v + "\n", filename: "result.md", mime: "text/markdown" });
  }
  if (ctx.state && ctx.state.value) input.value = ctx.state.value;
  sync(input.value);
  input.addEventListener("input", function () {
    sync(input.value);
    md2site.setState({ value: input.value });
    md2site.announce("Value set to " + input.value);
  });
});
</script>
```
