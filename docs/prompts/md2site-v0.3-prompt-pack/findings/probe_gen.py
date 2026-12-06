# REFERENCE ONLY: seed script from the pre-pack probe of md2site 0.2.0 (paths are /tmp/stress/*). Port into tests/stress/ (Prompt 20).
import os, pathlib, random
R = pathlib.Path("/tmp/stress/cases"); 
import shutil; shutil.rmtree(R, ignore_errors=True); R.mkdir(parents=True)
def case(name, files):
    d = R/name; d.mkdir()
    for rel, txt in files.items():
        p = d/rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(txt, encoding="utf-8")
case("bq_depth3000", {"index.md": "# T\n\n" + "> "*3000 + "deep\n"})
case("list_depth1000", {"index.md": "# T\n\n" + "".join(" "*(2*i) + "- item\n" for i in range(1000))})
case("brackets200k", {"index.md": "# T\n\n" + "["*200000 + "\n"})
case("wikiopen50k", {"index.md": "# T\n\n" + "[["*50000 + "\n"})
case("embedopen30k", {"index.md": "# T\n\n" + "![[x"*30000 + "\n"})
case("emph50k", {"index.md": "# T\n\n" + "*a "*50000 + "\n"})
case("ticks100k", {"index.md": "# T\n\n" + "`"*100000 + "\n"})
case("dupheads20k", {"index.md": "# T\n\n" + "## Same\n\n"*20000})
case("oneline5mb", {"index.md": "# T\n\n" + ("word "*1_000_000) + "\n"})
case("fm_unclosed5mb", {"index.md": "---\n" + "key: value\n"*400000})
# 3000 files, one page with 10k links, half broken -> suggestion cost
files = {f"d{i%30}/page_{i}.md": f"# Page {i}\n\ntext\n" for i in range(3000)}
files["index.md"] = "# Home\n\n" + "".join(f"[a](d1/page_{i}.md) [b](d1/missing_{i}.md)\n" for i in range(5000))
case("links10k_tree3k", files)
# 300 pages same title, 10k ambiguous wikilinks
files = {f"s{i}/Note.md": "# Note\n" for i in range(300)}
files["index.md"] = "# Home\n\n" + "[[Note]] "*10000
case("wikilink_ambig", files)
for n in (1000, 2000, 4000, 8000):
    case(f"scale_{n}", {f"d{i%50}/p{i}.md": f"# P{i}\n\nSome text with [link](../d{(i+1)%50}/p{(i+1)%n}.md) and `code`.\n\n```python\nx={i}\n```\n" for i in range(n)})
print("generated")
