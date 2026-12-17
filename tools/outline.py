r"""現查現印的程式地圖（不存檔、不 import 被掃描的程式，用 ast 解析）。

用法：python tools\outline.py              每個檔案的段落（行號、函式數）
      python tools\outline.py <關鍵字>     在函式名、說明第一行、所屬段落標題中不分大小寫搜尋；
                                           一個結果一行：檔:起-訖行 名稱 說明
      加 --all                             結果太多時列出全部（預設最多 30 筆）
段落標題＝以「# ──」開頭的註解行（例如「# ───── 像素畫 ─────」）。
"""
import ast
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent.parent / "src"
FILES = ("clawd_pet.pyw", "clawd_house.py")
LIMIT = 30
SEC = re.compile(r"^#\s*─{2,}\s*(.*?)\s*─*\s*$")


def clip(s, n):
    s = " ".join(s.split())
    return s if len(s) <= n else s[:n - 1] + "…"


def scan(path):
    """回傳 (行數, 段落[(起, 訖, 標題)], 項目[dict])。項目＝頂層函式、類別、類別方法。"""
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    secs = [(i + 1, m.group(1)) for i, l in enumerate(lines) if (m := SEC.match(l.strip()))]
    if not secs or secs[0][0] > 1:
        secs.insert(0, (1, "檔頭"))
    spans = [(s, (secs[k + 1][0] - 1 if k + 1 < len(secs) else len(lines)), t) for k, (s, t) in enumerate(secs)]

    def sec_of(line):
        return next((t for s, e, t in spans if s <= line <= e), "")

    def item(node, name, kind):
        doc = (ast.get_docstring(node) or "").strip()
        return {"name": name, "kind": kind, "start": node.lineno, "end": node.end_lineno,
                "doc": doc.splitlines()[0] if doc else "", "sec": sec_of(node.lineno)}

    items = []
    for n in ast.parse(text).body:
        if isinstance(n, ast.FunctionDef):
            items.append(item(n, n.name, "func"))
        elif isinstance(n, ast.ClassDef):
            items.append(item(n, n.name, "class"))
            items += [item(m, f"{n.name}.{m.name}", "func") for m in n.body if isinstance(m, ast.FunctionDef)]
    return len(lines), spans, items


def main():
    args = sys.argv[1:]
    show_all = "--all" in args
    kw = " ".join(a for a in args if a != "--all").strip().lower()
    scanned = {f: scan(ROOT / f) for f in FILES if (ROOT / f).exists()}
    if not kw:
        for f, (n, spans, items) in scanned.items():
            funcs = [i for i in items if i["kind"] == "func"]
            print(f"{f} {n} 行、{len(funcs)} 函式（起-訖 函式數 段落）")
            for s, e, t in spans:
                print(f"  {s}-{e} {sum(1 for i in funcs if s <= i['start'] <= e)}fn {clip(t, 40)}")
        return
    hits = [(f, i) for f, (_, _, items) in scanned.items() for i in items
            if kw in i["name"].lower() or kw in i["doc"].lower() or kw in i["sec"].lower()]
    if not hits:
        print(f"找不到含「{kw}」的函式（找過函式名、說明第一行、段落標題）")
        return
    shown = hits if show_all else hits[:LIMIT]
    for f, i in shown:
        label = ("class " if i["kind"] == "class" else "") + i["name"]
        print(f"{f}:{i['start']}-{i['end']} {label}  {clip(i['doc'] or '（' + i['sec'] + '）', 50)}")
    if len(hits) > len(shown):
        print(f"…共 {len(hits)} 筆，只列前 {len(shown)} 筆；加 --all 看全部，或用更精確的關鍵字")


if __name__ == "__main__":
    main()
