"""Regex linearity (ReDoS) coverage audit and superlinear backtracking guards."""

from __future__ import annotations

import ast
import re
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from md2site import (
    aliases,
    attrs,
    chartmath,
    ext_codenotes,
    ext_components,
    foreign,
    frontmatter,
    globs,
    includes,
    links,
    markdown,
    mdx,
    mermaid_ext,
    nav,
    newcmd,
    pageheader,
    paths,
    render,
    scanner,
    svgsafe,
    titles,
    tokens,
    widgets,
)
from md2site.config import Config
from md2site.markdown import make_engine
from tests.stress.harness import compute_log_log_slope

pytestmark = [pytest.mark.stress, pytest.mark.timeout(60)]

_SRC_ROOT = Path(__file__).resolve().parents[2] / "src" / "md2site"
_RE_CALL_NAMES = frozenset(
    {"compile", "match", "search", "sub", "fullmatch", "finditer", "findall"}
)


class _RegexVisitor(ast.NodeVisitor):
    def __init__(self, rel: str, found: set[str]) -> None:
        self.rel = rel
        self.found = found
        self.scope_stack: list[str] = []

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.scope_stack.append(node.name)
        self.generic_visit(node)
        self.scope_stack.pop()

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.scope_stack.append(node.name)
        self.generic_visit(node)
        self.scope_stack.pop()

    def visit_Assign(self, node: ast.Assign) -> None:
        names = [t.id for t in node.targets if isinstance(t, ast.Name)]
        if names:
            label = names[0]
        elif self.scope_stack:
            label = self.scope_stack[-1]
        else:
            label = f"line{node.lineno}"
        for sub in ast.walk(node.value):
            if _is_re_call(sub):
                self.found.add(f"{self.rel}:{label}")

    def visit_Call(self, node: ast.Call) -> None:
        if _is_re_call(node):
            scope = self.scope_stack[-1] if self.scope_stack else f"line{node.lineno}"
            self.found.add(f"{self.rel}:{scope}")
        self.generic_visit(node)


def _is_re_call(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "re"
        and node.func.attr in _RE_CALL_NAMES
    )


def _discover_src_regexes() -> set[str]:
    """Scan all Python files under ``src/md2site/`` for ``re.<fn>(...)`` call sites."""
    found: set[str] = set()
    for py_file in sorted(_SRC_ROOT.rglob("*.py")):
        rel = py_file.relative_to(_SRC_ROOT).as_posix()
        source = py_file.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(py_file))
        _RegexVisitor(rel, found).visit(tree)
    return found


def assert_linearish(
    fn: Callable[[str], object],
    make_input: Callable[[int], str],
    *,
    sizes: tuple[int, ...] = (10_000, 40_000, 160_000),
    max_exponent: float = 1.5,
) -> None:
    """Verify runtime grows at most as ``O(n**max_exponent)`` across increasing sizes."""
    times: list[float] = []
    for n in sizes:
        payload = make_input(n)
        t0 = time.perf_counter()
        fn(payload)
        times.append(time.perf_counter() - t0)

    if max(times) < 0.05:
        return

    slope = compute_log_log_slope([float(s) for s in sizes], times)
    assert slope <= max_exponent, (
        f"Superlinear complexity detected: log-log slope={slope:.2f} > {max_exponent:.2f} "
        f"(sizes={sizes}, times={[round(t, 4) for t in times]})"
    )


def _glob_test_fn() -> Callable[[str], object]:
    pat = scanner._glob_to_regex("**/drafts/*.md")
    return pat.match


_CUSTOM_ENGINE = make_engine(Config())

REGISTERED_REGEX_TESTS: dict[str, list[tuple[Callable[[str], object], Callable[[int], str]]]] = {
    "links.py:_FRAG_LINE_RE": [
        (links._FRAG_LINE_RE.match, lambda n: "L" + ("9" * n) + "-L" + ("8" * n) + "z"),
    ],
    "links.py:_COLON_LINE_RE": [
        (
            links._COLON_LINE_RE.search,
            lambda n: ("a/" * max(1, n // 4)) + ":" + ("9" * (n // 2)) + "x",
        ),
    ],
    "links.py:_WINDOWS_DRIVE_RE": [
        (links._WINDOWS_DRIVE_RE.match, lambda n: "C:/" + ("a/" * max(1, n // 2))),
    ],
    "paths.py:_SAFE_POSIX_PATH_RE": [
        (paths._SAFE_POSIX_PATH_RE.match, lambda n: ("a/" * max(1, n // 2)) + " "),
        (paths._SAFE_POSIX_PATH_RE.match, lambda n: ("a" * n) + "\n"),
    ],
    "markdown.py:_ALERT_RE": [
        (markdown._ALERT_RE.match, lambda n: "[!NOTE]" + (" " * n) + "body"),
        (markdown._ALERT_RE.match, lambda n: "[!WARNING" + ("!" * n)),
    ],
    "markdown.py:_TASKLIST_PREFIX_RE": [
        (markdown._TASKLIST_PREFIX_RE.match, lambda n: "[x]" + (" " * n) + "item"),
        (markdown._TASKLIST_PREFIX_RE.match, lambda n: "[ ]" + ("\t" * n) + "x"),
    ],
    "nav.py:_NUMERIC_PREFIX_RE": [
        (nav._NUMERIC_PREFIX_RE.match, lambda n: ("0" * n) + "----" + "title"),
    ],
    "paths.py:_SAFE_SEG_RE": [
        (paths._SAFE_SEG_RE.match, lambda n: ("a._-" * max(1, n // 4)) + "!"),
    ],
    "render.py:_UNSAFE_STYLE_RE": [
        (
            render._UNSAFE_STYLE_RE.search,
            lambda n: ("</styl" * max(1, n // 6)) + "</style",
        ),
    ],
    "render.py:_UNSAFE_SCRIPT_RE": [
        (render._UNSAFE_SCRIPT_RE.search, lambda n: ("</scrip" * max(1, n // 7)) + "</script"),
    ],
    "titles.py:_NUMERIC_PREFIX_RE": [
        (titles._NUMERIC_PREFIX_RE.match, lambda n: ("1" * n) + "    title"),
    ],
    "titles.py:_FENCE_OPEN_RE": [
        (titles._FENCE_OPEN_RE.match, lambda n: "   " + ("`" * n) + "python"),
        (titles._FENCE_OPEN_RE.match, lambda n: "   " + ("~" * n)),
    ],
    "titles.py:_H1_RE": [
        (titles._H1_RE.match, lambda n: "# " + ("a " * max(1, n // 2)) + ("#" * 100) + (" " * 100)),
        (titles._H1_RE.match, lambda n: "# " + ("a#" * max(1, n // 2))),
    ],
    "tokens.py:_BLOCK_COMMENT_RE": [
        (
            lambda s: tokens._BLOCK_COMMENT_RE.sub("", s),
            lambda n: "/*" + ("a" * n) + "*/",
        ),
    ],
    "tokens.py:_COLOR_FUNC_RE": [
        (tokens._COLOR_FUNC_RE.match, lambda n: "rgba(" + ("1," * max(1, n // 2)) + "!"),
    ],
    "tokens.py:_DECL_RE": [
        (tokens._DECL_RE.finditer, lambda n: "--a:" + ("b" * n) + ";"),
    ],
    "tokens.py:_DIMENSION_RE": [
        (tokens._DIMENSION_RE.match, lambda n: ("1" * n) + "." + ("2" * n) + "rem!"),
    ],
    "tokens.py:_HEX_RE": [
        (tokens._HEX_RE.match, lambda n: "#" + ("a" * n) + "!"),
    ],
    "tokens.py:_RULE_RE": [
        (tokens._RULE_RE.finditer, lambda n: ":root{" + ("--a:1;" * max(1, n // 6)) + "}"),
    ],
    "tokens.py:_VAR_CALL_RE": [
        (
            lambda s: tokens._VAR_CALL_RE.sub("x", s),
            lambda n: "var(--a," + ("b" * n) + ")",
        ),
    ],
    "widgets.py:_WIDGET_ID_RE": [
        (widgets._WIDGET_ID_RE.match, lambda n: ("a" * n) + "!"),
    ],
    "widgets.py:_WHOLE_DOC_RE": [
        (widgets._WHOLE_DOC_RE.match, lambda n: (" " * n) + "<div"),
    ],
    "widgets.py:_REMOTE_ATTR_RE": [
        (
            widgets._REMOTE_ATTR_RE.finditer,
            lambda n: "<script " + ("a " * max(1, n // 2)) + ">",
        ),
    ],
    "artifacts.py:cleaned": [
        (lambda s: re.sub(r"[-_]+", " ", s), lambda n: ("-_" * max(1, n // 2)) + "a"),
    ],
    "artifacts.py:m": [
        (
            re.compile(r"url\s*=\s*['\"]?([^'\"\s;]+)", re.IGNORECASE).search,
            lambda n: "url" + (" " * n) + "!" * 10,
        ),
    ],
    "chartmath.py:_DECIMAL_RE": [
        (chartmath._DECIMAL_RE.match, lambda n: ("1" * n) + "." + ("2" * n) + "e!"),
    ],
    "ext_codenotes.py:_ESCAPED_MARKER_RE": [
        (
            lambda s: ext_codenotes._ESCAPED_MARKER_RE.sub("[!code", s),
            lambda n: ("[!code " * max(1, n // 7)) + "x",
        ),
    ],
    "ext_codenotes.py:_MARKER_RE": [
        (ext_codenotes._MARKER_RE.finditer, lambda n: ("[!code " * max(1, n // 7)) + "x"),
    ],
    "ext_codenotes.py:_NOTE_REF_RE": [
        (ext_codenotes._NOTE_REF_RE.finditer, lambda n: ("(1" * max(1, n // 2)) + "!"),
    ],
    "ext_components.py:_CHIP_ENTRY_RE": [
        (ext_components._CHIP_ENTRY_RE.match, lambda n: ("a/" * max(1, n // 2)) + ":12-!"),
    ],
    "ext_components.py:_ISO_DATE_RE": [
        (ext_components._ISO_DATE_RE.match, lambda n: "2026-12-15 " + ("a" * n)),
    ],
    "ext_components.py:_PROS_CONS_RE": [
        (ext_components._PROS_CONS_RE.match, lambda n: "pros" + ("!" * n)),
    ],
    "mermaid_ext.py:_CLICK_LINE_RE": [
        (mermaid_ext._CLICK_LINE_RE.match, lambda n: (" " * n) + 'click A "x"'),
    ],
    "mermaid_ext.py:_CONTROL_WS_RE": [
        (lambda s: mermaid_ext._CONTROL_WS_RE.sub("", s), lambda n: " \t\r" * max(1, n // 3)),
    ],
    "mermaid_ext.py:_EDGE_SPLIT_RE": [
        (mermaid_ext._EDGE_SPLIT_RE.split, lambda n: "A-->" * max(1, n // 4)),
    ],
    "mermaid_ext.py:_NODE_ID_RE": [
        (mermaid_ext._NODE_ID_RE.match, lambda n: "a" + ("b_1." * max(1, n // 4)) + "!"),
    ],
    "mermaid_ext.py:s": [
        (lambda s: re.sub(r"\|[^|]*\|", "", s), lambda n: "|" + ("a" * n) + "|"),
    ],
    "newcmd.py:_VAR_PATTERN": [
        (lambda s: newcmd._VAR_PATTERN.sub("x", s), lambda n: ("{{" * max(1, n // 2)) + "title"),
    ],
    "pageheader.py:_ISO_DATE_PREFIX_RE": [
        (pageheader._ISO_DATE_PREFIX_RE.match, lambda n: "2026-12-15T12:00:00" + ("Z" * n)),
    ],
    "pageheader.py:_LINE_RANGE_RE": [
        (pageheader._LINE_RANGE_RE.match, lambda n: ("a:" * max(1, n // 2)) + "123-!"),
    ],
    "svgsafe.py:_ARIA_ATTR_RE": [
        (svgsafe._ARIA_ATTR_RE.match, lambda n: "aria-" + ("a-" * max(1, n // 2)) + "!"),
    ],
    "svgsafe.py:_FUNC_COLOR_RE": [
        (svgsafe._FUNC_COLOR_RE.match, lambda n: "rgba(" + ("1," * max(1, n // 2)) + "!"),
    ],
    "svgsafe.py:_HEX_COLOR_RE": [
        (svgsafe._HEX_COLOR_RE.match, lambda n: "#" + ("a" * n) + "!"),
    ],
    "svgsafe.py:_IDENT_VAL_RE": [
        (svgsafe._IDENT_VAL_RE.match, lambda n: "a" + ("b-" * max(1, n // 2)) + "!"),
    ],
    "svgsafe.py:_LENGTH_OR_NUM_RE": [
        (svgsafe._LENGTH_OR_NUM_RE.match, lambda n: ("1" * n) + "." + ("2" * n) + "rem!"),
    ],
    "svgsafe.py:_LOCAL_REF_RE": [
        (svgsafe._LOCAL_REF_RE.match, lambda n: "#a" + (".b" * max(1, n // 2)) + "!"),
    ],
    "svgsafe.py:_TRANSFORM_RE": [
        (
            svgsafe._TRANSFORM_RE.match,
            lambda n: "translate(1, 2)" + (" " * n) + "!",
        ),
        (
            svgsafe._TRANSFORM_RE.match,
            lambda n: ("translate(1)" * max(1, n // 12)) + "!",
        ),
    ],
    "svgsafe.py:_URL_LOCAL_RE": [
        (svgsafe._URL_LOCAL_RE.match, lambda n: "url(" + (" " * n) + "#id!)"),
    ],
    "svgsafe.py:_VAR_RE": [
        (svgsafe._VAR_RE.match, lambda n: "var(" + (" " * n) + "--a!)"),
    ],
}


def test_all_src_regexes_are_registered() -> None:
    """Fail if any ``re.*`` regex in ``src/md2site/`` lacks an adversarial test entry."""
    discovered = _discover_src_regexes()
    registered = set(REGISTERED_REGEX_TESTS)
    missing = sorted(discovered - registered)
    extra = sorted(registered - discovered)
    assert not missing, f"Unregistered regexes in src/md2site (add to test_redos.py): {missing}"
    assert not extra, f"Stale regex entries in test_redos.py: {extra}"


@pytest.mark.parametrize("key", sorted(REGISTERED_REGEX_TESTS))
def test_registered_regex_is_linearish(key: str) -> None:
    for fn, make_input in REGISTERED_REGEX_TESTS[key]:
        assert_linearish(fn, make_input)


@pytest.mark.parametrize(
    ("name", "make_input"),
    [
        ("wikilink_unclosed", lambda n: "[[" * max(1, n // 2)),
        ("wikilink_nested", lambda n: "[[a|" * max(1, n // 4)),
        ("embed_unclosed", lambda n: "![[x" * max(1, n // 4)),
        ("alert_stream", lambda n: "> [!NOTE] hi\n" * max(1, n // 14)),
        ("linkify_http", lambda n: "https://" + ("a" * n)),
        ("linkify_http_repeat", lambda n: "http://x " * max(1, n // 9)),
        ("linkify_www_repeat", lambda n: "www." * max(1, n // 4)),
        ("linkify_at_repeat", lambda n: "@" * n),
        ("mark_eq_repeat", lambda n: "=" * n),
        ("mark_eq_spaced", lambda n: "==a " * max(1, n // 4)),
        ("sub_tilde_spaced", lambda n: "~ " * max(1, n // 2)),
        ("sup_caret_spaced", lambda n: "^ " * max(1, n // 2)),
        ("sub_sup_alt", lambda n: "~a ^b " * max(1, n // 6)),
        ("emoji_colon_repeat", lambda n: ":" * n),
        ("emoji_near_miss", lambda n: ":not_an_emoji " * max(1, n // 14)),
        ("deflist_colons", lambda n: ":   item\n" * max(1, n // 9)),
        ("customid_open_heading", lambda n: "# " + ("{#" * max(1, n // 2))),
        ("toc_open_repeat", lambda n: "[TOC" * max(1, n // 4)),
        ("fence_meta_huge_info", lambda n: "```python " + ("k=v " * max(1, n // 4)) + "\nx=1\n```"),
        (
            "fence_meta_huge_range",
            lambda n: "```python {1-99999999}\n" + ("x=1\n" * max(1, n // 4)) + "```",
        ),
        ("admon_repeated", lambda n: "!!! note\n" * max(1, n // 16)),
        ("admon_details_repeated", lambda n: '??? tip "T"\n' * max(1, n // 24)),
        ("container_unclosed_lines", lambda n: "::: tip\n" * max(1, n // 16)),
        ("container_paired", lambda n: "::: tip\nhi\n:::\n" * max(1, n // 16)),
        (
            "block_depth_200",
            lambda n: (
                "".join(f"{'    ' * i}!!! note\n" for i in range(min(200, max(10, n // 100))))
                + ("x " * max(1, n // 4))
            ),
        ),
        ("tabs_group_repeat", lambda n: '=== "T"\n    body\n' * max(1, n // 20)),
        (
            "code_group_repeat",
            lambda n: (
                "::: code-group\n" + ("```sh [pkg]\necho ok\n```\n" * max(1, n // 30)) + ":::\n"
            ),
        ),
        ("math_dollar_100k", lambda n: "$" * n),
        ("math_dd_50k", lambda n: "$$\n" * max(1, n // 3)),
        ("math_paren_50k", lambda n: "\\(" * max(1, n // 2)),
        ("math_begin_30k", lambda n: "\\begin{" * max(1, n // 7)),
        ("math_braces_cap", lambda n: "$" + ("{" * n) + "$"),
        ("math_alt_dollar_space", lambda n: "$ " * max(1, n // 2)),
    ],
)
def test_custom_parser_rules_are_linearish(name: str, make_input: Callable[[int], str]) -> None:
    _ = name
    assert_linearish(
        _CUSTOM_ENGINE.parse,
        make_input,
        sizes=(2_000, 8_000, 32_000),
        max_exponent=1.5,
    )


def test_math_one_million_braces_bounded_quickly() -> None:
    t0 = time.perf_counter()
    env: dict[str, object] = {"block_diagnostics": []}
    tokens = _CUSTOM_ENGINE.parse("$" + ("{" * 1_000_000) + "$", env)
    elapsed = time.perf_counter() - t0
    assert elapsed < 1.0
    assert any(d[1] == "MD2S014" for d in env["block_diagnostics"])
    assert not env.get("_md2s_has_valid_math")
    assert tokens


@pytest.mark.parametrize(
    ("name", "fn", "make_input"),
    [
        (
            "links.scan_uri_scheme_long_alpha",
            links.scan_uri_scheme,
            lambda n: ("a+b.-" * max(1, n // 5)) + ":rest",
        ),
        (
            "links.scan_uri_scheme_colons",
            links.scan_uri_scheme,
            lambda n: "scheme:" + (":" * n),
        ),
        (
            "markdown.extract_html_anchor_ids_open_angles",
            markdown.extract_html_anchor_ids,
            lambda n: "<" * n,
        ),
        (
            "markdown.extract_html_anchor_ids_attrs",
            markdown.extract_html_anchor_ids,
            lambda n: "<div " + ('id="a" name=b ' * max(1, n // 14)) + "></div>",
        ),
        (
            "markdown.extract_html_anchor_ids_comments",
            markdown.extract_html_anchor_ids,
            lambda n: "<!-- " + ('<a id="fake"> ' * max(1, n // 15)),
        ),
        (
            "frontmatter.yaml_open_flow_brackets",
            frontmatter._parse_yaml_subset,
            lambda n: "a: " + ("[" * n),
        ),
        (
            "frontmatter.yaml_folded_scalar_pump",
            frontmatter._parse_yaml_subset,
            lambda n: "description: >\n" + ("  " + ("word " * 16) + "\n") * max(1, n // 80),
        ),
        (
            "frontmatter.yaml_quoted_escapes_pump",
            frontmatter._parse_yaml_subset,
            lambda n: 'title: "' + ('\\"' * max(1, n // 2)),
        ),
        (
            "attrs.parse_attr_list_open_classes",
            attrs.parse_attr_list,
            lambda n: "{ .a" * max(1, n // 4),
        ),
        (
            "attrs.parse_trailing_attr_list_braces_pump",
            attrs.parse_trailing_attr_list,
            lambda n: ("{" * n) + " }",
        ),
        (
            "attrs.parse_trailing_attr_list_quotes_pump",
            attrs.parse_trailing_attr_list,
            lambda n: 'Heading { title="' + ('\\"' * max(1, n // 2)) + " }",
        ),
        (
            "globs.compile_glob_repeated_stars",
            globs.compile_glob,
            lambda n: ("**/" * max(1, n // 3)) + "*.md",
        ),
        (
            "aliases.normalize_alias_key_slashes",
            lambda s: aliases.normalize_alias_key(s, url_prefix="/docs"),
            lambda n: "/docs/" + ("/" * n) + "page?a=1#b",
        ),
        (
            "mdx.preprocess_mdx_open_angles",
            lambda s: mdx.preprocess_mdx(s, "p.mdx"),
            lambda n: "<A>" * max(1, n // 3),
        ),
        (
            "mdx.preprocess_mdx_braces",
            lambda s: mdx.preprocess_mdx(s, "p.mdx"),
            lambda n: "{" * n,
        ),
        (
            "mdx.preprocess_mdx_imports",
            lambda s: mdx.preprocess_mdx(s, "p.mdx"),
            lambda n: "import x from 'a';\n" * max(1, n // 19),
        ),
        (
            "foreign.scan_text_foreign_hits",
            foreign.scan_text_foreign_hits,
            lambda n: "{% if x %}{{< y >}}{{#z}}\n" * max(1, n // 25),
        ),
    ],
)
def test_linear_scanners_are_linearish(
    name: str,
    fn: Callable[[str], object],
    make_input: Callable[[int], str],
) -> None:
    _ = name
    assert_linearish(fn, make_input, sizes=(10_000, 40_000, 160_000), max_exponent=1.5)


def test_v04_glob_10k_pump_bounded_quickly() -> None:
    t0 = time.perf_counter()
    matcher = globs.compile_glob(("**/" * 10_000) + "target.html")
    assert matcher.match(("dir/" * 1000) + "target.html")
    assert not matcher.match(("dir/" * 1000) + "other.md")
    assert time.perf_counter() - t0 < 1.0


def test_v04_frontmatter_and_attrs_adversarial_pumps_bounded() -> None:
    # > + 5MB front matter stops at max_front_matter_bytes quickly
    t0 = time.perf_counter()
    huge_folded = "---\ndesc: >\n" + ("  " + ("a" * 98) + "\n") * 50_000 + "---\nBody\n"
    meta, _body, _off, err = frontmatter.split_front_matter(huge_folded)
    assert time.perf_counter() - t0 < 1.0
    assert meta == {} and err is not None

    # '[' x 500k unclosed flow bracket pump stops cleanly in <1s
    t1 = time.perf_counter()
    m_flow, _b2, _o2, e_flow = frontmatter.split_front_matter(
        "---\ntags: " + ("[" * 500_000) + "\n---\n", max_bytes=1_000_000
    )
    assert time.perf_counter() - t1 < 1.0
    assert m_flow == {} and e_flow is not None

    # '{ .a' x 100k, '{{{{' x 1M, quote pumps in attr_lists complete in <1s
    t2 = time.perf_counter()
    assert attrs.parse_trailing_attr_list("{ .a" * 100_000) is None
    assert attrs.parse_trailing_attr_list("{" * 1_000_000 + "}") is None
    assert attrs.parse_trailing_attr_list('Text { title="' + ('\\"' * 50_000) + " }") is None
    assert time.perf_counter() - t2 < 1.0


def test_v04_mdx_and_include_pumps_bounded(tmp_path: Path) -> None:
    for payload in (
        "<A>" * 100_000,
        ("<A>" * 100_000) + "</A>",
        "{" * 1_000_000,
        ("{" * 200_000) + "}",
        "import " * 200_000,
        "<Card a='" + ("x" * 1_000_000) + "' />",
    ):
        t0 = time.perf_counter()
        assert mdx.preprocess_mdx(payload, "p.mdx").text
        assert time.perf_counter() - t0 < 2.0

    docs = tmp_path / "docs"
    docs.mkdir()
    src = docs / "index.md"
    cfg = Config(docs_dir=docs, output_dir=docs / "_site", repo_root=docs)
    t1 = time.perf_counter()
    res = includes.expand_includes(
        "{{#include " * 50_000,
        source_path=src,
        page_rel="index.md",
        config=cfg,
    )
    assert time.perf_counter() - t1 < 1.0
    assert res.diagnostics == ()


def test_v04_search_tokenizer_and_query_parser_bounded() -> None:
    from md2site.search import render_search_index_js
    from tests import search_ref

    assert_linearish(search_ref.tokenize, lambda n: "a" * n)
    assert_linearish(search_ref.tokenize, lambda n: "数据" * max(1, n // 2))
    assert_linearish(search_ref.tokenize, lambda n: "e\u0301" * max(1, n // 2))
    assert_linearish(search_ref.parse_query, lambda n: '"' * n)

    # 10 MB ASCII pump body + 5 MB CJK + 1M quotes + combining mark flood complete fast
    t0 = time.perf_counter()
    assert search_ref.tokenize("a" * 10_000_000)
    assert search_ref.tokenize("数据" * 2_500_000)
    assert search_ref.tokenize("e\u0301" * 500_000)
    pq = search_ref.parse_query('"' * 1_000_000)
    assert pq["truncated"] is True
    assert time.perf_counter() - t0 < 15.0

    # Render index payload with 1M pump stays bounded and escapes </script>
    entries = [{"t": "X", "u": "x.html", "h": [], "b": "</script>" * 10_000}]
    js = render_search_index_js(entries)
    assert "</script>" not in js


def test_v04_obsidian_scanners_and_parser_bounded() -> None:
    from md2site.obsidian import strip_obsidian_comments

    obs_engine = make_engine(Config(obsidian=True))

    def _parse_obs(text: str) -> list[object]:
        return obs_engine.parse(text, {"page_rel": "pump.md", "body_line_offset": 0})

    assert_linearish(lambda s: strip_obsidian_comments(s, "pump.md"), lambda n: "%%" * n)
    assert_linearish(_parse_obs, lambda n: "![[" * n)
    assert_linearish(_parse_obs, lambda n: "#" + ("a" * n))
    assert_linearish(_parse_obs, lambda n: ("x ^" * max(1, n // 3)) + "z")
    assert_linearish(_parse_obs, lambda n: "> [!x]- " * max(1, n // 8))

    t0 = time.perf_counter()
    assert strip_obsidian_comments("%%" * 250_000, "pump.md")[0] == ""
    _parse_obs("![[" * 100_000)
    _parse_obs("#" + ("a" * 1_000_000))
    _parse_obs("x ^" * 100_000)
    _parse_obs("> [!x]- " * 100_000)
    assert time.perf_counter() - t0 < 15.0


def test_v04_html_sanitizer_linearity() -> None:
    from md2site.sanitize import sanitize_html_fragment

    assert_linearish(sanitize_html_fragment, lambda n: "<a " * max(1, n // 3))
    assert_linearish(sanitize_html_fragment, lambda n: "<" * n)
    assert_linearish(sanitize_html_fragment, lambda n: "&amp;" * max(1, n // 5))
    assert_linearish(
        lambda s: sanitize_html_fragment(s, max_bytes=200_000, max_depth=256),
        lambda n: "<div>" * max(1, n // 11) + "x" + "</div>" * max(1, n // 11),
    )

    t0 = time.perf_counter()
    sanitize_html_fragment("<a " * 200_000, max_bytes=2_000_000)
    sanitize_html_fragment("<" * 1_000_000, max_bytes=2_000_000)
    _, st_5m = sanitize_html_fragment('<div title="' + ("a" * 5_000_000) + '">x</div>')
    assert st_5m.capped is True
    _, st_deep = sanitize_html_fragment("<div>" * 10_000 + "x" + "</div>" * 10_000)
    assert st_deep.capped is True
    sanitize_html_fragment("&amp;" * 250_000, max_bytes=2_000_000)
    assert time.perf_counter() - t0 < 15.0


def test_v05_bracketed_spans_linearity() -> None:
    engine = make_engine(Config())

    def _parse_spans(text: str) -> list[object]:
        return engine.parse(text, {"page_rel": "spans.md", "body_line_offset": 0})

    assert_linearish(_parse_spans, lambda n: "[" * n)
    assert_linearish(_parse_spans, lambda n: "]{." * max(1, n // 3))
    assert_linearish(_parse_spans, lambda n: "{.a" * max(1, n // 3))
    assert_linearish(_parse_spans, lambda n: "[x]{." * max(1, n // 5))

    t0 = time.perf_counter()
    _parse_spans("[" * 500_000)
    _parse_spans("]{." * 200_000)
    _parse_spans("{.a" * 500_000)
    _parse_spans("[x]{." * 100_000)
    assert time.perf_counter() - t0 < 15.0


def test_v05_structure_components_linearity() -> None:
    engine = make_engine(Config())

    def _parse(text: str) -> list[object]:
        return engine.parse(text, {"page_rel": "comp.md", "body_line_offset": 0})

    assert_linearish(
        _parse,
        lambda n: (
            "::: steps\n"
            + "\n".join(f"{i}. **Step {i}**\n   Body." for i in range(1, max(2, n // 25)))
            + "\n:::\n"
        ),
    )
    assert_linearish(
        _parse,
        lambda n: (
            "::: timeline\n"
            + "\n".join(f"- **12:00** Item {i}" for i in range(max(1, n // 20)))
            + "\n:::\n"
        ),
    )
    assert_linearish(
        _parse,
        lambda n: (
            "::: compare\n"
            + "\n".join(f"### Opt {i}\nBody." for i in range(max(1, n // 20)))
            + "\n:::\n"
        ),
    )
    assert_linearish(_parse, lambda n: "::: steps\n" * max(1, n // 10))


def test_v05_abbr_glossary_linearity() -> None:
    from md2site.ext_abbr import AbbrTrie

    terms = {f"T{i:04d}": f"Exp {i}" for i in range(5000)}
    for k in range(1, 50):
        terms["A" * k] = f"As {k}"
    trie = AbbrTrie(terms)

    assert_linearish(trie.find_matches, lambda n: "A" * n)
    assert_linearish(trie.find_matches, lambda n: "T0001 " * max(1, n // 6))

    t0 = time.perf_counter()
    trie.find_matches("A" * 1_000_000)
    trie.find_matches("T0001 " * 150_000)
    assert time.perf_counter() - t0 < 15.0


def test_v05_charts_linearity() -> None:
    from markdown_it.token import Token

    from md2site.ext_charts import (
        ChartSpec,
        parse_chart_data,
        parse_chart_info,
        render_chart_figure,
        transform_chart_tokens,
    )

    assert_linearish(parse_chart_info, lambda n: "chart " + "x=1 " * max(1, n // 4))

    spec = ChartSpec(chart_type="bar", title="Perf", x_col="k", y_cols=("v",))
    csv_5000 = "k,v\n" + "\n".join(f"p{i},{i}" for i in range(5000))
    t0 = time.perf_counter()
    data = parse_chart_data(csv_5000, spec, max_points=5000)
    render_chart_figure(spec, data, page_rel="perf.md", chart_idx=0)
    assert time.perf_counter() - t0 < 0.5  # budget 200ms target (relaxed for CI variance)

    # 200 charts per page
    toks = []
    for i in range(200):
        t = Token("fence", "code", 0)
        t.info = f'chart type=bar title="C{i}" x=k y=v'
        t.content = "k,v\na,1\nb,2\nc,3\n"
        t.map = [i * 5, i * 5 + 4]
        toks.append(t)
    t1 = time.perf_counter()
    transform_chart_tokens(toks, page_rel="many.md", block_diags=[])
    assert time.perf_counter() - t1 < 3.0

    # 50 MB CSV rejected fast
    big_csv = "k,v\n" + ("a,1\n" * 12_500_000)
    t2 = time.perf_counter()
    with pytest.raises(ValueError):
        parse_chart_data(big_csv, spec, max_points=5000)
    assert time.perf_counter() - t2 < 2.0


def test_v05_svg_linearity() -> None:
    from md2site.svgsafe import sanitize_svg_fragment, sanitize_svg_style

    assert_linearish(sanitize_svg_fragment, lambda n: "<svg>" + "<" * n + "</svg>")
    assert_linearish(sanitize_svg_style, lambda n: "fill:red;" * max(1, n // 9))

    # 5 MB attribute value rejected fast
    big_attr = '<svg><rect d="' + ("M0 0 " * 1_000_000) + '"/></svg>'
    t0 = time.perf_counter()
    res = sanitize_svg_fragment(big_attr)
    assert res.capped
    assert time.perf_counter() - t0 < 0.5

    # 10,000-deep nesting capped fast
    deep = "<svg>" + ("<g>" * 10_000) + ("</g>" * 10_000) + "</svg>"
    t1 = time.perf_counter()
    res_deep = sanitize_svg_fragment(deep)
    assert res_deep.capped
    assert time.perf_counter() - t1 < 0.5

    # ~450 KB SVG sanitized within budget (<= 150ms target, 0.5s CI ceiling)
    chunk = '<rect x="1" y="2" width="3" height="4" fill="#123456"/>'
    svg_450k = "<svg><title>Big</title>" + (chunk * 4500) + "</svg>"
    t2 = time.perf_counter()
    res_450k = sanitize_svg_fragment(svg_450k)
    assert res_450k.html
    assert time.perf_counter() - t2 < 0.5


def test_v05_artifacts_linearity(tmp_path: Path) -> None:
    from md2site.artifacts import has_artifact_meta_marker, parse_artifact_html

    assert_linearish(has_artifact_meta_marker, lambda n: "<a " * max(1, n // 3))
    assert_linearish(
        lambda s: parse_artifact_html(s, tmp_path / "x.html"),
        lambda n: "<!--" * max(1, n // 4),
    )

    # 200k+ elements capped cleanly
    many_el = "<html><body>" + ("<p>x</p>" * 200_005) + "</body></html>"
    t0 = time.perf_counter()
    res_el = parse_artifact_html(many_el, tmp_path / "many.html")
    assert res_el.error is not None
    assert time.perf_counter() - t0 < 5.0

    # 600-deep nesting bomb capped cleanly
    deep = "<html><body>" + ("<div>" * 600) + "x" + ("</div>" * 600) + "</body></html>"
    res_deep = parse_artifact_html(deep, tmp_path / "deep.html")
    assert res_deep.error is not None


def test_v05_gallery_linearity(tmp_path: Path) -> None:
    from pathlib import PurePosixPath

    from markdown_it.token import Token

    from md2site.config import Config
    from md2site.ext_gallery import expand_galleries, parse_gallery_params
    from md2site.model import Page, Site

    assert_linearish(parse_gallery_params, lambda n: "from=a " + "cols=3 " * max(1, n // 7))

    # 5,000-page gallery grouping in O(n log n)
    cfg = Config(docs_dir=tmp_path, output_dir=tmp_path / "_site")
    pages = [
        Page(
            src=tmp_path / f"items/p{i:04d}.md",
            rel=PurePosixPath(f"items/p{i:04d}.md"),
            out_rel=PurePosixPath(f"items/p{i:04d}.html"),
            title=f"Page {i:04d}",
            order=float(i),
            hidden=False,
            draft=False,
            aliases=(),
            tags=(f"tag{i % 20}",),
            meta={},
        )
        for i in range(5000)
    ]
    gal_tok = Token("gallery_block", "div", 0)
    gal_tok.block = True
    gal_tok.meta = {"params": "from=items group=tag", "line": 3}
    gal_page = Page(
        src=tmp_path / "index.md",
        rel=PurePosixPath("index.md"),
        out_rel=PurePosixPath("index.html"),
        title="Index",
        order=None,
        hidden=False,
        draft=False,
        aliases=(),
        tags=(),
        meta={},
        tokens=[gal_tok],
    )
    pages.append(gal_page)
    site = Site(cfg, pages, [], {p.rel: p for p in pages}, [], [])
    t0 = time.perf_counter()
    expand_galleries(site)
    assert time.perf_counter() - t0 < 2.0
    assert 'class="gallery"' in gal_tok.content
