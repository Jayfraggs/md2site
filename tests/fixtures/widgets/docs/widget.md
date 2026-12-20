# Widget

```widget title="Rate-limit tuner" height=320 state=true export=markdown
<label>Limit <input id="n" type="range" min="1" max="100" value="10"></label>
<output id="out">10</output>
<script>
md2site.ready(function (ctx) {
  var n = document.getElementById("n"), out = document.getElementById("out");
  n.addEventListener("input", function () {
    out.textContent = n.value;
    md2site.setState({ n: n.value });
    md2site.export({ text: "limit: " + n.value, filename: "limit.txt" });
  });
});
</script>
```
