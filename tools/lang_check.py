# -*- coding: utf-8 -*-
"""翻譯檢查（給翻譯者用，不用開 Clawd）：
    python -X utf8 tools\\lang_check.py [語言代碼…] [--todo]
沒給語言就檢查全部。會列出：
- 格式錯誤：JSON 讀不進來、少了 _meta.name、值不是字串、鍵名打錯（不在 zh-TW.json 裡）、{參數} 和繁中不一樣
- 缺字：像素字表裡沒有的字（要重烤字表：python -X utf8 tools\\bake_font.py <俐方體11號.ttf>）
- 排版：放不進小屋或選單的欄位（太寬、切太多行）
- 還沒翻的鍵（會先顯示繁中）；加 --todo 會連繁中原文一起列出來
有錯誤時結束碼是 1。畫出來看：python -X utf8 tools\\house_shot.py <語言代碼>
"""
import os, sys

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
sys.path.insert(0, ROOT)
import i18n, pixel_ui, clawd_house   # noqa: E402


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    todo_list = '--todo' in sys.argv
    codes = args or i18n.available()
    bad = 0
    for code in codes:
        if code not in i18n.available():
            print(f'[{code}] 找不到 lang\\{code}.json'); bad += 1; continue
        errs, todo = i18n.check(code)
        miss = pixel_ui.missing_chars(i18n.shown_strings(code))
        lay = clawd_house.check_layout(code)
        print(f'[{code}] {i18n.name_of(code)}：{len(i18n.keys(code))}/{len(i18n.keys())} 個鍵，'
              f'{len(todo)} 個還沒翻（先顯示繁中）')
        for e in i18n.problems + errs: print('  格式：', e)
        if miss: print('  缺字（要重烤字表）：', ''.join(sorted(miss)))
        for k, e in lay: print(f'  排版：{k} {e}')
        if todo_list:
            for k in todo: print(f'  待翻：{k} = {i18n.raw(k, i18n.BASE)!r}')
        bad += len(errs) + len(lay) + bool(miss) + len(i18n.problems)
    print('沒有問題' if not bad else f'共 {bad} 個問題')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
