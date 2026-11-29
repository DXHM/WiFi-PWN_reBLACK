"""Mini Jekyll renderer for the Wi-PWN web UI.

Renders the html/ sources for two languages (English + Simplified Chinese),
gzip-compresses the result and rewrites the generated arrays inside
arduino/Wi-PWN/data.h so the firmware can serve both languages.
"""
import gzip
import io
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
HTML = os.path.join(ROOT, "web_server", "html")
DATA_H = os.path.join(ROOT, "arduino", "Wi-PWN", "data.h")
DATA_H_SRC = DATA_H

PAGES = ["index", "users", "attack", "detector", "control", "settings", "info", "setup", "404"]
JS_FILES = ["scan", "users", "attack", "detector", "control", "settings", "info", "functions"]

LANGS = {
    "en": {"site_lang": "english", "yml": "english.yml"},
    "zh": {"site_lang": "chinese", "yml": "chinese.yml"},
}

TOKEN_RE = re.compile(r"({{.*?}}|{%\s*.*?\s*%})", re.S)


# ---------------------------------------------------------------- yaml (flat)
def load_yaml(path):
    """Small indentation based YAML reader for the translation files."""
    lines = open(path, encoding="utf-8").read().splitlines()

    def strip_value(v):
        v = v.strip()
        if v[:1] in "'\"":
            q = v[0]
            end = v.find(q, 1)
            return v[1:end] if end > 0 else v.strip(q)
        # unquoted value may still carry a trailing comment
        idx = v.find(" #")
        return (v[:idx] if idx > 0 else v).strip()

    def parse_block(start, indent):
        data, i = {}, start
        while i < len(lines):
            line = lines[i]
            stripped = line.lstrip(" ")
            if not stripped or stripped.startswith("#"):
                i += 1
                continue
            ind = len(line) - len(stripped)
            if ind < indent:
                break
            if ind > indent:          # continuation of a previous scalar
                i += 1
                continue
            if ":" not in stripped:
                i += 1
                continue
            key, rest = stripped.split(":", 1)
            key = key.strip()
            if rest.strip() == "":
                child_indent = indent + 2
                if i + 1 < len(lines):
                    nxt = lines[i + 1]
                    if nxt.strip():
                        child_indent = len(nxt) - len(nxt.lstrip(" "))
                if child_indent > indent:
                    data[key], i = parse_block(i + 1, child_indent)
                else:
                    data[key] = ""
                    i += 1
            else:
                data[key] = strip_value(rest)
                i += 1
        return data, i

    data, _ = parse_block(0, 0)
    return data


def lookup(table, dotted):
    cur = table
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


# ---------------------------------------------------------------- expressions
def split_top(s, sep):
    parts, buf, quote, depth = [], "", None, 0
    for ch in s:
        if quote:
            buf += ch
            if ch == quote:
                quote = None
            continue
        if ch in "'\"":
            quote = ch
            buf += ch
        elif ch in "([":
            depth += 1
            buf += ch
        elif ch in ")]":
            depth -= 1
            buf += ch
        elif ch == sep and depth == 0:
            parts.append(buf)
            buf = ""
        else:
            buf += ch
    parts.append(buf)
    return parts


def resolve_path(expr, ctx):
    expr = expr.strip()
    if (expr.startswith("'") and expr.endswith("'")) or (expr.startswith('"') and expr.endswith('"')):
        return expr[1:-1]
    if expr in ("true", "false"):
        return expr == "true"
    if expr == "null" or expr == "nil":
        return None
    if "." not in expr and "[" not in expr and expr in ctx.get("vars", {}):
        return ctx["vars"][expr]
    # expand [x] segments
    out, i, cur_name, buf = [], 0, "", ""
    segs = []
    while i < len(expr):
        ch = expr[i]
        if ch == "[":
            if buf:
                segs.append(buf)
                buf = ""
            j, depth = i + 1, 1
            while j < len(expr) and depth:
                if expr[j] == "[":
                    depth += 1
                elif expr[j] == "]":
                    depth -= 1
                j += 1
            inner = expr[i + 1:j - 1]
            val = resolve_path(inner, ctx)
            segs.append(("__dyn__", val))
            i = j
            continue
        if ch == ".":
            if buf:
                segs.append(buf)
                buf = ""
            i += 1
            continue
        buf += ch
        i += 1
    if buf:
        segs.append(buf)

    cur = ctx
    for seg in segs:
        if isinstance(seg, tuple):
            key = seg[1]
        else:
            key = seg
        if isinstance(cur, dict):
            cur = cur.get(key)
        elif isinstance(cur, list):
            try:
                cur = cur[int(key)]
            except Exception:
                return None
        else:
            return None
    return cur


def apply_filter(value, name, args, ctx):
    if value is None:
        value = ""
    if name == "replace_first":
        needle = texture(args[0] if args else "")
        repl = texture(args[1] if len(args) > 1 else "")
        n = value.find(needle) if isinstance(value, str) and needle else -1
        return value[:n] + repl + value[n + len(needle):] if n >= 0 else value
    if name == "capitalize":
        return value[:1].upper() + value[1:] if isinstance(value, str) else value
    if name == "downcase":
        return value.lower()
    raise ValueError("unsupported filter " + name)


def eval_expr(expr, ctx):
    pipe = split_top(expr, "|")
    value = resolve_path(pipe[0], ctx)
    for f in pipe[1:]:
        f = f.strip()
        m = re.match(r"([a-z_]+)\s*:\s*(.*)$", f, re.S)
        if not m:
            if f == "capitalize":
                value = apply_filter(value, f, [], ctx)
            continue
        name, raw_args = m.group(1), m.group(2)
        args = [resolve_path(a, ctx) for a in split_top(raw_args, ",")]
        value = apply_filter(value, name, args, ctx)
    return value


def texture(v):
    return "" if v is None else str(v)


def translate(key, ctx):
    table = ctx["translations"]
    val = lookup(table["current"], key)
    if val is None:
        val = lookup(table["fallback"], key)
    if val is None:
        ctx["missing"].add(key)
        return key
    return val


def eval_condition(raw, ctx):
    parts = split_top(raw, "and")
    return all(eval_cond_single(p, ctx) for p in parts)


def eval_cond_single(raw, ctx):
    raw = raw.strip()
    for op in ("==", "!="):
        if op in raw:
            left, right = raw.split(op, 1)
            lv = resolve_path(left, ctx)
            rv = resolve_path(right, ctx)
            if op == "==":
                return lv == rv
            return lv != rv
    return bool(resolve_path(raw, ctx))


def render(text, ctx, stop_tags=None):
    tokens = TOKEN_RE.split(text)
    out, i, stop = _render(tokens, 0, ctx, stop_tags or set())
    return out, stop


def _render(tokens, i, ctx, stops):
    out = []
    while i < len(tokens):
        tok = tokens[i]
        if tok.startswith("{%"):
            inner = tok[2:-2].strip()
            name = inner.split(None, 1)[0] if inner else ""
            if name in ("endif", "endfor", "else", "endcapture", "endcomment"):
                if name in stops:
                    return "".join(out), i + 1, name
                i += 1
                continue
            if name == "if":
                cond = inner[2:].strip()
                then_s, i, stop_tag = _render(tokens, i + 1, ctx, {"else", "endif"})
                else_s = ""
                if stop_tag == "else":
                    else_s, i, stop_tag = _render(tokens, i, ctx, {"endif"})
                out.append(then_s if eval_condition(cond, ctx) else else_s)
                continue
            if name == "capture":
                varname = inner.split(None, 1)[1].strip()
                body, i, _ = _render(tokens, i + 1, ctx, {"endcapture"})
                ctx["vars"][varname] = body
                continue
            if name == "comment":
                _, i, _ = _render(tokens, i + 1, ctx, {"endcomment"})
                continue
            if name == "include":
                inc = inner.split(None, 1)[1].strip().strip("'\"")
                path = os.path.join(HTML, "_includes", inc)
                src = open(path, encoding="utf-8").read()
                out.append(render(src, ctx)[0])
                i += 1
                continue
            if name == "t":
                raw = inner[1:].strip()
                if raw[:1] in "'\"" and raw[-1:] == raw[:1]:
                    raw = raw[1:-1]
                val = lookup(ctx["translations"]["current"], raw)
                if val is None:
                    val = lookup(ctx["translations"]["fallback"], raw)
                if val is None:
                    key = eval_expr(raw, ctx)
                    val = translate(texture(key), ctx)
                out.append(texture(val))
                i += 1
                continue
            raise ValueError("unsupported tag: " + tok)
        if tok.startswith("{{"):
            expr = tok[2:-2].strip()
            if expr == "content":
                out.append(ctx["content"])
            else:
                out.append(texture(eval_expr(expr, ctx)))
            i += 1
            continue
        out.append(tok)
        i += 1
    return "".join(out), i, None


# ---------------------------------------------------------------- front matter
def parse_front_matter(src):
    if src.startswith("---"):
        end = src.find("\n---", 3)
        raw = src[3:end].strip("\n")
        body = src[end + 4:]
        meta = {}
        lines = raw.splitlines()
        k = 0
        while k < len(lines):
            line = lines[k]
            if not line.strip():
                k += 1
                continue
            m = re.match(r"(\w[\w-]*):\s*(.*)$", line)
            if m:
                key, val = m.group(1), m.group(2).strip()
                if val == "":
                    block = []
                    k += 1
                    while k < len(lines) and (lines[k].startswith("  ") or not lines[k].strip()):
                        block.append(lines[k][2:] if lines[k].startswith("  ") else lines[k])
                        k += 1
                    meta[key] = "\n".join(block).strip()
                else:
                    meta[key] = val
                    k += 1
            else:
                k += 1
        return meta, body.lstrip("\n")
    return {}, src


# ---------------------------------------------------------------- minify
def minify_html(s):
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n\s*\n", "\n", s)
    return s.strip() + "\n"


def build_language(code):
    cfg = LANGS[code]
    yml = load_yaml(os.path.join(HTML, "_i18n", cfg["yml"]))
    fallback = yml if code == "en" else load_yaml(os.path.join(HTML, "_i18n", "english.yml"))
    site_lang = cfg["site_lang"]

    results = {}

    def ctx_for(meta):
        return {
            "site": {"lang": site_lang, "translations": {site_lang: yml}},
            "page": meta,
            "content": "",
            "translations": {"current": yml, "fallback": fallback},
            "vars": {},
            "missing": set(),
        }

    for page in PAGES:
        meta, body = parse_front_matter(open(os.path.join(HTML, page + ".html"), encoding="utf-8").read())
        meta.setdefault("url", "/" if page == "index" else "/" + page + ".html")
        ctx = ctx_for(meta)
        content = render(body, ctx)[0]
        ctx["content"] = content
        layout = meta.get("layout")
        while layout:
            lmeta, lbody = parse_front_matter(open(os.path.join(HTML, "_layouts", layout + ".html"), encoding="utf-8").read())
            ctx["content"] = content
            content = render(lbody, ctx)[0]
            layout = lmeta.get("layout")
        result = content
        if "{%" in result or "{{" in result:
            raise RuntimeError("unresolved liquid in page " + page)
        results[("HTML", page)] = minify_html(result)
        if ctx["missing"]:
            print("  [%s] missing keys in %s: %s" % (code, page, sorted(ctx["missing"])))

    for js in JS_FILES:
        src = open(os.path.join(HTML, "js", js + ".js"), encoding="utf-8").read()
        meta, body = parse_front_matter(src)
        ctx = ctx_for(meta)
        ctx["url"] = ""
        body = body.replace("var ssid = getE('ssid')", "var ssid = getE('ssid')")
        result = render(body, ctx)[0]
        if "{%" in result or "{{" in result:
            raise RuntimeError("unresolved liquid in js " + js)
        results[("JS", js)] = result
        if ctx["missing"]:
            print("  [%s] missing keys in %s.js: %s" % (code, js, sorted(ctx["missing"])))

    return results


def gzip_bytes(text):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(text.encode("utf-8"))
    return buf.getvalue()


def to_c_array(name, data):
    body = ",".join("0x%02X" % b for b in data)
    return "const char %s[] PROGMEM = {%s};" % (name, body)


def main():
    en = build_language("en")
    zh = build_language("zh")

    blocks = {}
    for (kind, name), text in en.items():
        blocks["data_%s_%s" % (name, kind)] = gzip_bytes(text)
        blocks["data_%s_ZH_%s" % (name, kind)] = gzip_bytes(zh[(kind, name)])

    src = open(DATA_H_SRC, encoding="utf-8").read()
    # 先删除已存在的中文数组，保证脚本可重复执行（幂等）
    src = re.sub(r"const char data_[A-Za-z0-9_]+_ZH_(?:HTML|JS)\[\]\s*PROGMEM\s*=\s*\{.*?\};\n*",
                 "", src, flags=re.S)
    pat = re.compile(r"const char (data_[A-Za-z0-9_]+)\[\]\s*PROGMEM\s*=\s*\{.*?\};", re.S)

    replaced = 0
    out = []
    last = 0
    for m in pat.finditer(src):
        name = m.group(1)
        out.append(src[last:m.start()])
        last = m.end()
        if name in blocks:
            out.append(to_c_array(name, blocks[name]))
            zh_name = name.replace("_HTML", "_ZH_HTML").replace("_JS", "_ZH_JS")
            if zh_name != name and zh_name in blocks and name.endswith(("_HTML", "_JS")):
                out.append("\n" + to_c_array(zh_name, blocks[zh_name]))
            replaced += 1
        else:
            out.append(m.group(0))
    out.append(src[last:])

    new_src = "".join(out)
    missing = set(blocks) - set(re.findall(r"const char (data_[A-Za-z0-9_]+)\[\]", new_src))
    if missing:
        raise RuntimeError("arrays not written: " + str(sorted(missing)))

    open(DATA_H, "w", encoding="utf-8", newline="\n").write(new_src)
    total = sum(len(v) for v in blocks.values())
    print("data.h rewritten, %d arrays replaced, %d new arrays, %.1f KB gz total"
          % (replaced, len(blocks) - replaced, total / 1024))


if __name__ == "__main__":
    main()
