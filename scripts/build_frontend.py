"""Build the front end into dist/ without npm or Vite.

python3 -I scripts/build_frontend.py      (run scripts/vendor.py once first)

What Vite did, done here instead:
- Bare imports ('three', '@tauri-apps/api/core', ...) are resolved against vendor/<pkg>/package.json
  ("exports" import/default conditions, then "module", then "main"). Each one is rewritten to a
  relative path, and only the files actually reached from src/ are copied into dist/vendor/.
- `__APP_VERSION__` is replaced with the version from package.json (Vite `define`).
- `../../CHANGELOG.md?raw` becomes a generated module that exports the changelog text.
- '@tauri-apps/plugin-updater' maps to scripts/stubs/updater.js. The fork never self-updates
  (upstream ships Windows installers only).
No minification and no bundling: the files are served as native ES modules, which WebKitGTK and WKWebView support.
"""
import json
import os
import re
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
DIST = os.path.join(ROOT, "dist")
VENDOR = os.path.join(ROOT, "vendor")
STUBS = {"@tauri-apps/plugin-updater": os.path.join(ROOT, "scripts", "stubs", "updater.js")}

# import x from '...'; export {..} from '...'; import '...'; import('...')
SPEC_RE = re.compile(r"""(\bfrom\s*|\bimport\s*\(\s*|(?:^|;|\n)\s*import\s+)(['"])([@\w$][\w@$./\-]*(?:\?raw)?|\.{1,2}/[\w@$./\-]*(?:\?raw)?)\2""")
JS_EXT = (".js", ".mjs")
LUCIDE_ENTRY = os.path.join(VENDOR, "lucide", "dist", "esm", "lucide.mjs")


def pick(target):
    """Resolve an "exports" target (string or condition object) to a path string."""
    if isinstance(target, str):
        return target
    if isinstance(target, dict):
        for cond in ("import", "module", "browser", "default"):
            if cond in target:
                r = pick(target[cond])
                if r:
                    return r
    return None


def split_bare(spec):
    parts = spec.split("/")
    n = 2 if spec.startswith("@") else 1
    return "/".join(parts[:n]), "/".join(parts[n:])


def resolve_bare(spec):
    if spec in STUBS:
        return STUBS[spec]
    pkg, sub = split_bare(spec)
    base = os.path.join(VENDOR, pkg)
    meta_path = os.path.join(base, "package.json")
    if not os.path.exists(meta_path):
        sys.exit(f"unknown package '{pkg}' (imported as '{spec}'); add it to scripts/vendor.py")
    meta = json.load(open(meta_path, encoding="utf-8"))
    exports = meta.get("exports")
    key = "./" + sub if sub else "."
    rel = None
    if isinstance(exports, dict) and any(k.startswith(".") for k in exports):
        if key in exports:
            rel = pick(exports[key])
        else:  # pattern exports like "./*"
            for k, v in exports.items():
                if "*" in k:
                    pre, post = k.split("*", 1)
                    if key.startswith(pre) and key.endswith(post):
                        star = key[len(pre):len(key) - len(post) if post else None]
                        t = pick(v)
                        rel = t.replace("*", star) if t else None
                        break
    elif exports is not None and not sub:
        rel = pick(exports)
    if rel is None:
        rel = sub if sub else (meta.get("module") or meta.get("main") or "index.js")
    path = os.path.normpath(os.path.join(base, rel))
    if not os.path.exists(path) and os.path.exists(path + ".js"):
        path += ".js"
    if not os.path.exists(path):
        sys.exit(f"cannot resolve '{spec}' -> {path}")
    return path


def dist_path(src_path):
    if src_path.startswith(SRC + os.sep):
        return os.path.join(DIST, os.path.relpath(src_path, SRC))
    if src_path.startswith(VENDOR + os.sep):
        return os.path.join(DIST, "vendor", os.path.relpath(src_path, VENDOR))
    return os.path.join(DIST, "vendor", "_stubs", os.path.basename(src_path))


def lucide_names():
    """Names imported from 'lucide' across src/, or None if the full set is needed."""
    names = set()
    for dp, _, fs in os.walk(SRC):
        for fn in fs:
            if fn.endswith(JS_EXT):
                code = open(os.path.join(dp, fn), encoding="utf-8").read()
                for m in re.finditer(r"^\s*import\s+([^;]*?)\s*from\s*['\"]lucide['\"]", code, re.S | re.M):
                    clause = m.group(1).strip()
                    if not (clause.startswith("{") and clause.endswith("}")):
                        return None  # default / namespace import: keep everything
                    for part in clause[1:-1].split(","):
                        name = part.strip().split(" as ")[0].strip()
                        if name:
                            names.add(name)
    if "icons" in names:
        return None
    return names


def slim_lucide(code, names):
    """lucide.mjs re-exports ~1,600 icons; keep only the imported ones (and createIcons)."""
    out = []
    for line in code.splitlines(keepends=True):
        m = re.match(r"export \{ (default as [^}]+) \} from '([^']+)';", line)
        if m:
            exported = {x.strip().split(" as ")[1] for x in m.group(1).split(",")}
            if exported & names:
                out.append(line)
            continue
        if "iconsAndAliases" in line:  # the all-icons namespace: not needed by createIcons
            continue
        out.append(line)
    return "".join(out)


def build():
    version = json.load(open(os.path.join(ROOT, "package.json"), encoding="utf-8"))["version"]
    if not os.path.isdir(VENDOR):  # first build: fetch + verify the packages
        import importlib.util
        spec = importlib.util.spec_from_file_location("vendor", os.path.join(ROOT, "scripts", "vendor.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.main()
    shutil.rmtree(DIST, ignore_errors=True)
    # Non-JS assets of src/ as they are (html, css, fonts, images).
    for dirpath, _, files in os.walk(SRC):
        for fn in files:
            if not fn.endswith(JS_EXT):
                s = os.path.join(dirpath, fn)
                d = dist_path(s)
                os.makedirs(os.path.dirname(d), exist_ok=True)
                shutil.copy2(s, d)
    # Generated changelog module (replaces Vite's `?raw`).
    changelog = os.path.join(ROOT, "CHANGELOG.md")
    text = open(changelog, encoding="utf-8").read() if os.path.exists(changelog) else ""
    gen = os.path.join(DIST, "vendor", "_gen", "changelog.js")
    os.makedirs(os.path.dirname(gen), exist_ok=True)
    with open(gen, "w", encoding="utf-8") as f:
        f.write("export default " + json.dumps(text) + ";\n")

    lucide_keep = lucide_names()
    # Walk the import graph from every JS file under src/.
    queue = [os.path.join(dp, fn) for dp, _, fs in os.walk(SRC) for fn in fs if fn.endswith(JS_EXT)]
    done = set()
    while queue:
        path = queue.pop()
        if path in done:
            continue
        done.add(path)
        out = dist_path(path)
        code = open(path, encoding="utf-8").read()
        if path == LUCIDE_ENTRY and lucide_keep is not None:
            code = slim_lucide(code, lucide_keep)

        def rewrite(m, path=path, out=out):
            prefix, q, spec = m.groups()
            if spec.endswith("CHANGELOG.md?raw"):
                target_out = gen
            elif spec.startswith((".", "/")):
                target = os.path.normpath(os.path.join(os.path.dirname(path), spec))
                if not target.endswith(JS_EXT) or not os.path.exists(target):
                    return m.group(0)  # css or other asset; left as is
                queue.append(target)
                target_out = dist_path(target)
            elif re.match(r"^(https?:|data:)", spec):
                return m.group(0)
            else:
                target = resolve_bare(spec)
                queue.append(target)
                target_out = dist_path(target)
            rel = os.path.relpath(target_out, os.path.dirname(out)).replace(os.sep, "/")
            if not rel.startswith("."):
                rel = "./" + rel
            return f"{prefix}{q}{rel}{q}"

        code = SPEC_RE.sub(rewrite, code)
        code = re.sub(r"\b__APP_VERSION__\b", json.dumps(version), code)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            f.write(code)
    n_vendor = sum(1 for p in done if p.startswith(VENDOR))
    print(f"dist/: {len(done) - n_vendor} app modules, {n_vendor} vendor modules, version {version}")


if __name__ == "__main__":
    build()
