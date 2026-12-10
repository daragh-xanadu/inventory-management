#!/usr/bin/env python3
"""
Structural inventory of Vue single-file components.

Collects the measurable facts the vue-component-analyzer skill needs before it
reads any code: block sizes, API style, risky v-for keys, components used in a
template but never registered, helper functions defined in several files,
listeners/timers without cleanup, deep watchers and leftover console calls.

Everything here is a regex heuristic. It points at places worth reading; it
does not prove a problem exists. The skill confirms each signal by reading the
code before reporting it.

Usage:
    python3 inventory.py <path> [<path> ...] [--json]

Each <path> is a .vue file or a directory searched recursively (node_modules
and dist are skipped). Prints a markdown summary, or JSON with --json.
"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

SKIP_DIRS = {"node_modules", "dist", ".git", ".vite", "coverage"}

# Tags Vue or vue-router provide without registration.
BUILTIN_TAGS = {
    "component", "transition", "transition-group", "keep-alive", "teleport",
    "suspense", "slot", "template", "router-link", "router-view",
}

# Size thresholds for flagging a component as a split candidate. Rough
# guidance, not rules: a long but single-purpose component can be fine.
LARGE_TEMPLATE_LINES = 200
LARGE_SCRIPT_LINES = 250


def find_vue_files(paths):
    files = []
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.suffix == ".vue":
            files.append(p)
        elif p.is_dir():
            for f in p.rglob("*.vue"):
                if not any(part in SKIP_DIRS for part in f.parts):
                    files.append(f)
    return sorted(set(files))


def find_main_js(vue_files):
    """Look for the app entry (main.js/ts) to pick up globally registered components."""
    for f in vue_files:
        for parent in f.parents:
            for name in ("main.js", "main.ts"):
                candidate = parent / name
                if candidate.is_file():
                    return candidate
            if (parent / "package.json").is_file():
                break
    return None


def global_components(main_file):
    if not main_file:
        return set()
    text = main_file.read_text(encoding="utf-8", errors="replace")
    return {m.group(1) for m in re.finditer(r"\.component\(\s*['\"]([\w-]+)['\"]", text)}


def extract_block(text, tag):
    """Return (content, start_line) of the outermost <tag ...>...</tag> block, or (None, 0)."""
    # Templates nest <template> tags, so match the first opening tag to the LAST closing one.
    open_m = re.search(rf"<{tag}(\s[^>]*)?>", text)
    if not open_m:
        return None, 0
    close_idx = text.rfind(f"</{tag}>")
    if close_idx == -1 or close_idx < open_m.end():
        return None, 0
    start_line = text.count("\n", 0, open_m.end()) + 1
    return text[open_m.end():close_idx], start_line


def extract_scripts(text):
    """All <script> blocks (a component can have a plain one and a setup one)."""
    blocks = []
    for m in re.finditer(r"<script(\s[^>]*)?>(.*?)</script>", text, re.S):
        attrs = m.group(1) or ""
        start_line = text.count("\n", 0, m.start(2)) + 1
        blocks.append({"attrs": attrs, "content": m.group(2), "start_line": start_line})
    return blocks


def line_count(s):
    return 0 if not s else s.strip("\n").count("\n") + 1


def kebab(name):
    return re.sub(r"(?<!^)(?=[A-Z])", "-", name).lower()


def analyse_file(path, globals_registered):
    text = path.read_text(encoding="utf-8", errors="replace")
    template, template_line = extract_block(text, "template")
    scripts = extract_scripts(text)
    script = "\n".join(s["content"] for s in scripts)
    styles = re.findall(r"<style(\s[^>]*)?>(.*?)</style>", text, re.S)

    is_setup = any("setup" in s["attrs"] for s in scripts)
    if is_setup:
        api_style = "script-setup"
    elif re.search(r"\bsetup\s*\(", script):
        api_style = "options-with-setup()"
    elif re.search(r"\b(data|methods|computed)\s*[:(]", script):
        api_style = "options"
    else:
        api_style = "unknown"

    def tline(offset):
        # Absolute file line for an offset inside the template block.
        return template_line + template[:offset].count("\n") if template else 0

    def sline(block, offset):
        return block["start_line"] + block["content"][:offset].count("\n")

    findings = defaultdict(list)

    if template:
        # v-for without :key, or keyed by the loop index.
        for m in re.finditer(r"<([\w-]+)([^>]*?\bv-for\s*=\s*\"([^\"]+)\"[^>]*)>", template, re.S):
            attrs, expr = m.group(2), m.group(3)
            key_m = re.search(r":key\s*=\s*\"([^\"]+)\"", attrs)
            loop_vars = re.match(r"\s*\(?\s*([\w$]+)\s*(?:,\s*([\w$]+))?", expr)
            index_var = loop_vars.group(2) if loop_vars else None
            if m.group(1) == "template" and not key_m:
                continue  # Vue 3 puts the key on <template v-for>; children may carry it instead.
            if not key_m:
                findings["vfor_missing_key"].append({"line": tline(m.start()), "expr": expr.strip()})
            elif index_var and key_m.group(1).strip() == index_var:
                findings["vfor_index_key"].append({"line": tline(m.start()), "expr": expr.strip()})
            if re.search(r"\bv-if\s*=", attrs):
                findings["vfor_with_vif"].append({"line": tline(m.start()), "expr": expr.strip()})

        # Components used in the template.
        used = set()
        for m in re.finditer(r"<([A-Z][\w]*|[a-z][\w]*-[\w-]+)[\s/>]", template):
            used.add(m.group(1))

        # Registered locally: imported names (script setup) or the components option.
        imported = set(re.findall(r"import\s+([A-Z][\w]*)\s+from\s+['\"][^'\"]+\.vue['\"]", script))
        comp_opt = re.search(r"components\s*:\s*\{([^}]*)\}", script, re.S)
        registered_opt = set(re.findall(r"([A-Z][\w]*)", comp_opt.group(1))) if comp_opt else set()
        known = imported | registered_opt | globals_registered
        known |= {kebab(k) for k in known}
        for tag in sorted(used):
            if tag.lower() in BUILTIN_TAGS or tag in known or kebab(tag) in known:
                continue
            first = re.search(rf"<{re.escape(tag)}[\s/>]", template)
            findings["unregistered_components"].append({"line": tline(first.start()), "tag": tag})

        # Calls in interpolations that look like derived data (filter/sort/map) recomputed on every render.
        for m in re.finditer(r"\{\{([^}]*\.(?:filter|sort|map|reduce)\s*\([^}]*)\}\}", template):
            findings["template_array_ops"].append({"line": tline(m.start()), "expr": m.group(1).strip()[:80]})

    for block in scripts:
        content = block["content"]
        for m in re.finditer(r"console\.(log|debug|info)\s*\(", content):
            findings["console_calls"].append({"line": sline(block, m.start()), "kind": m.group(1)})
        for m in re.finditer(r"deep\s*:\s*true", content):
            findings["deep_watchers"].append({"line": sline(block, m.start())})
        for m in re.finditer(r"(?:window|document)\.addEventListener\s*\(\s*['\"](\w+)['\"]", content):
            event = m.group(1)
            if not re.search(rf"removeEventListener\s*\(\s*['\"]{event}['\"]", content):
                findings["listener_without_cleanup"].append({"line": sline(block, m.start()), "event": event})
        for m in re.finditer(r"\bset(Interval|Timeout)\s*\(", content):
            kind = m.group(1)
            if not re.search(rf"\bclear{kind}\s*\(", content):
                findings["timer_without_cleanup"].append({"line": sline(block, m.start()), "kind": f"set{kind}"})
        # Sequential awaits of api calls in one function are a Promise.all candidate.
        awaits = [sline(block, m.start()) for m in re.finditer(r"=\s*await\s+\w+\.\w+\(", content)]
        for a, b in zip(awaits, awaits[1:]):
            if 0 < b - a <= 3:
                findings["sequential_awaits"].append({"line": a})

    # Function names defined in this file, for cross-file duplicate detection.
    functions = set()
    for m in re.finditer(r"(?:const|let)\s+([a-zA-Z_$][\w$]*)\s*=\s*(?:async\s*)?\([^)]*\)\s*=>", script):
        functions.add(m.group(1))
    for m in re.finditer(r"function\s+([a-zA-Z_$][\w$]*)\s*\(", script):
        functions.add(m.group(1))
    # Options API methods: name(args) { at the start of a line.
    for m in re.finditer(r"^\s{2,}([a-zA-Z_$][\w$]*)\s*\([^)]*\)\s*\{", script, re.M):
        if m.group(1) not in {"if", "for", "while", "switch", "catch", "setup", "data", "function"}:
            functions.add(m.group(1))

    style_lines = sum(line_count(s[1]) for s in styles)
    sizes = {
        "total": line_count(text),
        "template": line_count(template),
        "script": line_count(script),
        "style": style_lines,
    }
    if sizes["template"] > LARGE_TEMPLATE_LINES or sizes["script"] > LARGE_SCRIPT_LINES:
        findings["large_component"].append({"line": 1, **sizes})

    return {
        "file": str(path),
        "api_style": api_style,
        "sizes": sizes,
        "functions": sorted(functions),
        "findings": {k: v for k, v in findings.items()},
    }


def build_report(paths):
    files = find_vue_files(paths)
    globals_registered = global_components(find_main_js(files))
    results = [analyse_file(f, globals_registered) for f in files]

    # Helper functions defined in 2+ files. Very common handler names are
    # excluded because sharing a name like "close" says nothing about duplication.
    generic = {"close", "open", "submit", "save", "load", "loadData", "reset", "toggle",
               "handleClick", "handleSubmit", "onClose", "cancel", "init", "fetchData"}
    by_name = defaultdict(list)
    for r in results:
        for fn in r["functions"]:
            if fn not in generic:
                by_name[fn].append(r["file"])
    duplicates = {name: fs for name, fs in sorted(by_name.items()) if len(fs) >= 2}

    styles = defaultdict(list)
    for r in results:
        styles[r["api_style"]].append(r["file"])

    return {
        "files_scanned": len(results),
        "global_components": sorted(globals_registered),
        "api_styles": {k: len(v) for k, v in styles.items()},
        "duplicate_function_names": duplicates,
        "files": results,
    }


LABELS = {
    "unregistered_components": "Component used but not registered (renders nothing)",
    "vfor_missing_key": "v-for without :key",
    "vfor_index_key": "v-for keyed by loop index",
    "vfor_with_vif": "v-for and v-if on the same element",
    "template_array_ops": "filter/sort/map/reduce inside template interpolation",
    "listener_without_cleanup": "addEventListener with no removeEventListener",
    "timer_without_cleanup": "Timer with no clear call",
    "deep_watchers": "Deep watcher",
    "sequential_awaits": "Back-to-back awaited API calls (Promise.all candidate)",
    "console_calls": "console.log/debug/info call",
    "large_component": "Large component (split candidate)",
}


def to_markdown(report):
    out = [f"# Vue component inventory ({report['files_scanned']} files)", ""]
    out.append("Heuristic signals only: read the code before reporting any of these.")
    out.append("")
    out.append("## Component sizes (lines)")
    out.append("")
    out.append("| File | API style | Template | Script | Style | Total |")
    out.append("|---|---|---|---|---|---|")
    for r in sorted(report["files"], key=lambda r: -r["sizes"]["total"]):
        s = r["sizes"]
        out.append(f"| {r['file']} | {r['api_style']} | {s['template']} | {s['script']} | {s['style']} | {s['total']} |")
    out.append("")
    out.append("API styles in use: " + ", ".join(f"{k} ({v})" for k, v in report["api_styles"].items()))
    if report["global_components"]:
        out.append("Globally registered components: " + ", ".join(report["global_components"]))
    out.append("")

    out.append("## Signals by type")
    out.append("")
    any_signal = False
    for key, label in LABELS.items():
        rows = [(r["file"], item) for r in report["files"] for item in r["findings"].get(key, [])]
        if not rows:
            continue
        any_signal = True
        out.append(f"### {label} ({len(rows)})")
        for file, item in rows:
            extra = ", ".join(f"{k}={v}" for k, v in item.items() if k != "line")
            out.append(f"- {file}:{item['line']}" + (f" ({extra})" if extra else ""))
        out.append("")
    if not any_signal:
        out.append("No per-file signals found.")
        out.append("")

    out.append("## Function names defined in more than one file")
    out.append("")
    if report["duplicate_function_names"]:
        for name, files in report["duplicate_function_names"].items():
            out.append(f"- `{name}`: " + ", ".join(files))
    else:
        out.append("None found.")
    out.append("")
    return "\n".join(out)


def main(argv):
    args = [a for a in argv if a != "--json"]
    if not args:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    report = build_report(args)
    if report["files_scanned"] == 0:
        print("No .vue files found under: " + ", ".join(args), file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2) if "--json" in argv else to_markdown(report))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
