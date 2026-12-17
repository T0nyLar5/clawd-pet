# -*- coding: utf-8 -*-
"""多語言：介面文字放在 lang\\<語言代碼>.json（每個語言一個檔），程式用 t('鍵名') 取字。

- 基準語言是 zh-TW：所有鍵都在 lang\\zh-TW.json；其他語言缺的鍵（或值是空字串）就退回繁中，繁中也沒有就回傳鍵名。
- 鍵名用點分的扁平字串（例如 'house.tab.mode'），JSON 裡不巢狀。底線開頭的鍵（'_meta'、'_readme'）不是介面文字。
- 格式參數用 {name}：t('menu.size_item', name='中')。翻譯可以換位置，但參數名稱要和繁中一樣（--selftest 會檢查）。
  參數對不上時退回繁中的句子，不會當掉。
- 'auto'＝照系統語言（system_lang 由平台層提供），對照規則在 normalize()。
- 不依賴 tkinter、不依賴平台層：tools\\bake_font.py、tools\\lang_check.py 也直接用。
怎麼新增語言、翻譯注意事項見 docs/17-多語言.md。
"""
import json, os, string, sys

BASE = 'zh-TW'                           # 基準語言：鍵的總表
ORDER = ('zh-TW', 'zh-CN', 'en')          # 小屋語言頁的排列順序（其他語言檔排在後面，照檔名）
AUTO = 'auto'
SYSTEM_FONT_KEYS = ('hint.bubble', 'menu.size_item')   # 用系統字型畫的（提示泡泡、原生選單），不用烤進像素字表

_cur = BASE
_cache = {}
problems = []                             # 讀檔失敗（JSON 格式錯）記在這裡，--selftest 和 lang_check 會印出來


def lang_dirs():
    """lang 資料夾（前面的優先）：exe 旁邊的 lang（不用重新打包就能放新翻譯）、打包進 exe 的、原始碼旁邊的"""
    out = []
    if getattr(sys, 'frozen', False):
        out.append(os.path.join(os.path.dirname(sys.executable), 'lang'))
        mp = getattr(sys, '_MEIPASS', None)
        if mp: out.append(os.path.join(mp, 'lang'))
    out.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lang'))
    return [d for d in dict.fromkeys(os.path.normcase(os.path.normpath(p)) for p in out) if os.path.isdir(d)]


def path_of(code):
    for d in lang_dirs():
        p = os.path.join(d, code + '.json')
        if os.path.isfile(p): return p
    return None


def table(code):
    """整個語言檔（dict）；讀不到或格式錯回傳空 dict"""
    if code not in _cache:
        data, p = {}, path_of(code)
        if p:
            try:
                with open(p, encoding='utf-8-sig') as fh: data = json.load(fh)
                if not isinstance(data, dict): raise ValueError('最外層要是 { }')
            except Exception as e:
                data = {}
                problems.append(f'{os.path.basename(p)} 讀不進來：{e}')
        _cache[code] = data
    return _cache[code]


def reload():
    """清掉快取，下次 t() 重新讀檔（小屋切換語言時呼叫：翻譯者改完 JSON 切一下語言就看得到）"""
    _cache.clear(); problems.clear()


def available():
    """有語言檔的語言代碼，照 ORDER 排"""
    codes = set()
    for d in lang_dirs():
        codes |= {fn[:-5] for fn in os.listdir(d) if fn.endswith('.json')}
    return sorted(codes, key=lambda c: (ORDER.index(c) if c in ORDER else len(ORDER), c))


def name_of(code):
    """語言選單上顯示的名字（各語言自己的寫法，從 _meta.name 來）"""
    meta = table(code).get('_meta')
    n = meta.get('name') if isinstance(meta, dict) else None
    return n if isinstance(n, str) and n else code


def normalize(tag):
    """系統語言標記 → 我們有的語言：zh-TW／HK／MO 與 zh-Hant → zh-TW，zh-CN／SG 與 zh-Hans、只寫 zh → zh-CN，其他 → en。
    看不懂（空的）→ zh-TW"""
    t = str(tag or '').strip().replace('_', '-').split('.')[0].split('@')[0].lower()
    if not t: return BASE
    parts = t.split('-')
    if parts[0] == 'zh':
        rest = set(parts[1:])
        if 'hant' in rest or rest & {'tw', 'hk', 'mo'}: return 'zh-TW'
        return 'zh-CN'
    return 'en'


def resolve(setting, detect=None):
    """settings.json 的 lang → 實際用的語言。'auto'（或檔案不在）就問系統；問不到就 zh-TW"""
    have = available()
    if setting and setting != AUTO and setting in have: return setting
    try: code = normalize(detect()) if detect else BASE
    except Exception: code = BASE
    return code if code in have else BASE


def set_lang(code):
    global _cur
    reload()
    _cur = code if code in available() else BASE
    return _cur


def current(): return _cur


def raw(key, lang=None, /):
    """沒有代入參數的原句：目前語言 → 繁中 → 鍵名"""
    for c in (lang or _cur, BASE):
        v = table(c).get(key)
        if isinstance(v, str) and v: return v
    return key


def t(key, lang=None, /, **kw):
    s = raw(key, lang)
    if not kw: return s
    try: return s.format(**kw)
    except (KeyError, IndexError, ValueError):
        try: return table(BASE)[key].format(**kw)
        except Exception: return s


def placeholders(s):
    """句子裡的 {參數} 名稱"""
    try: return {f for _, f, _, _ in string.Formatter().parse(s) if f is not None}
    except ValueError: return {'<格式錯誤>'}


def keys(code=BASE):
    return [k for k in table(code) if not k.startswith('_')]


def shown_strings(code):
    """這個語言會畫在像素字上的所有字串（介面文字 + 語言名稱）；烤字表和 --selftest 查缺字用"""
    tb = table(code)
    out = [v for k, v in tb.items() if not k.startswith('_') and k not in SYSTEM_FONT_KEYS and isinstance(v, str)]
    return out + [name_of(code)]


def check(code):
    """翻譯檔本身的問題（不含排版寬度，寬度見 clawd_house.check_layout）：
    回傳 (錯誤清單, 還沒翻的鍵)。錯誤：不是字串、鍵不在繁中裡、參數和繁中不一樣、沒有 _meta.name"""
    base, tb = table(BASE), table(code)
    errs, todo = [], []
    if not tb: errs.append(f'{code}.json 是空的或讀不進來')
    meta = tb.get('_meta')
    if not (isinstance(meta, dict) and isinstance(meta.get('name'), str) and meta['name']):
        errs.append(f'{code}.json 少了 "_meta": {{"name": "語言名稱"}}')
    for k, v in tb.items():
        if k.startswith('_'): continue
        if k not in base: errs.append(f'{code}: 鍵 {k} 不在 zh-TW.json 裡（打錯字？）'); continue
        if not isinstance(v, str): errs.append(f'{code}: {k} 要是字串'); continue
        if v and placeholders(v) != placeholders(base[k]):
            errs.append(f'{code}: {k} 的參數 {sorted(placeholders(v))} 和繁中 {sorted(placeholders(base[k]))} 不一樣')
    for k in keys(BASE):
        v = tb.get(k)
        if code != BASE and not (isinstance(v, str) and v): todo.append(k)
    return errs, todo
