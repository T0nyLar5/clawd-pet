"""git push 前的自動檢查（由 .githooks/pre-push 呼叫；啟用方式：git config core.hooksPath .githooks）。

repo 是公開的，所以推之前擋下：
1. 作者／提交者信箱不是 GitHub noreply（會把私人信箱公開出去）
2. 新增的內容裡有本機的個人資料：使用者資料夾路徑、帳號名稱、git 全域設定的私人信箱
   （這些都在執行時從這台電腦讀，腳本裡不寫任何人的名字）
3. 推的是封存的舊歷史（private-main、full-history 分支，和公開版沒有共同祖先）
4. 測試沒過：tools/test_hook.py；有改到 src/ 時再跑 --selftest（要 0 錯誤）
有問題就印出原因並以非 0 結束，push 會被取消。
"""
import os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZERO = '0' * 40
OLD_BRANCHES = ('private-main', 'full-history')


def git(*a):
    return subprocess.run(('git',) + a, cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace').stdout


def personal_strings():
    """這台電腦上不該出現在公開 repo 的字串（執行時才讀，不寫死）"""
    out = set()
    home = os.path.expanduser('~')
    name = os.path.basename(home.rstrip('\\/'))
    if len(name) >= 3:
        out.add(home); out.add(home.replace('\\', '/')); out.add(home.replace('\\', '\\\\'))
        out.add(name)
    for scope in ('--global', '--local'):
        mail = git('config', scope, 'user.email').strip()
        if mail and not is_noreply(mail): out.add(mail)
    return {s for s in out if s}


def is_noreply(mail):
    return mail.endswith('@users.noreply.github.com') or mail in ('noreply@github.com', 'noreply@anthropic.com')


def roots(rev):
    return set(git('rev-list', '--max-parents=0', rev).split())


def main():
    errs = []
    ranges = []
    for line in sys.stdin.read().splitlines():
        parts = line.split()
        if len(parts) != 4: continue
        local_ref, local_sha, remote_ref, remote_sha = parts
        if local_sha == ZERO: continue                          # 刪除遠端分支
        if any(b in local_ref or b in remote_ref for b in OLD_BRANCHES):
            errs.append(f'不能推封存的舊歷史分支：{local_ref}')
            continue
        rng = [local_sha, '--not', '--remotes'] if remote_sha == ZERO else [f'{remote_sha}..{local_sha}']
        ranges.append((local_sha, rng))

    old_roots = set()
    for b in OLD_BRANCHES:
        if git('rev-parse', '--verify', '-q', b).strip(): old_roots |= roots(b)

    personal = personal_strings()
    src_changed = False
    for tip, rng in ranges:
        if old_roots and roots(tip) & old_roots:
            errs.append('要推的 commit 含有封存的舊歷史（和 private-main／full-history 同一個根），不能推到公開 repo')
            continue
        for row in git('log', '--format=%h %ae %ce', *rng).splitlines():
            h, ae, ce = row.split(' ', 2)
            for m in (ae, ce):
                if not is_noreply(m): errs.append(f'{h}：信箱不是 GitHub noreply（{m}）')
        diff = git('log', '-p', '--format=', *rng)
        for l in diff.splitlines():
            if l.startswith('+') and not l.startswith('+++'):
                low = l.lower()
                hit = [s for s in personal if s.lower() in low]
                if hit: errs.append(f'新增的內容有本機個人資料：{l[:100]}')
        if any(f.startswith('src/') for f in git('log', '--name-only', '--format=', *rng).splitlines()):
            src_changed = True

    if errs:
        print('push 前檢查沒過：', file=sys.stderr)
        for e in dict.fromkeys(errs): print('  - ' + e, file=sys.stderr)
        return 1

    py = sys.executable
    r = subprocess.run([py, '-X', 'utf8', os.path.join('tools', 'test_hook.py')], cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode != 0 or 'OK' not in r.stdout:
        print('push 前檢查沒過：tools/test_hook.py\n' + r.stdout[-800:] + r.stderr[-800:], file=sys.stderr); return 1
    if src_changed:
        print('pre-push：src/ 有改，跑 --selftest（約半分鐘）…', file=sys.stderr)
        r = subprocess.run([py, '-X', 'utf8', os.path.join('src', 'clawd_pet.pyw'), '--selftest'], cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace')
        m = re.search(r'selftest errors: (\d+)', r.stdout + r.stderr)
        if not m or m.group(1) != '0':
            fails = [l for l in (r.stdout + r.stderr).splitlines() if 'FAIL' in l or 'Error' in l][:10]
            print('push 前檢查沒過：--selftest\n' + '\n'.join(fails), file=sys.stderr); return 1
    print('pre-push：檢查通過', file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
