# -*- coding: utf-8 -*-
"""測 clawd_hook.py 的唯讀指令判斷：python -X utf8 tools\\test_hook.py（全過印 OK，否則 exit 1）"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'claude-plugin', 'clawd-link', 'scripts'))
import clawd_hook as h

READ = [
    'cat foo.txt', 'head -n 20 a.py', 'ls -la', 'git status', 'git log --oneline -5', 'git --no-pager diff HEAD~1',
    'git show abc123', 'rg "foo|bar" src', 'grep -rn "a;b" .', 'find . -name "*.py"', 'cat a.txt | grep x | head -3',
    'cd src && ls', 'git status; git diff', 'git status 2>&1', 'ls nope 2>/dev/null', 'cat a >$null',
    'Get-Content a.txt', 'Get-ChildItem -Recurse | Select-String foo', 'gci . | Where-Object { $_.Length -gt 5 }',
    'C:\\Git\\bin\\git.exe log', 'FOO=1 cat x', 'git config --get user.name', 'git remote -v',
]
WRITE = [
    'python x.py', 'git commit -m hi', 'git add .', 'git push', 'echo hi > out.txt', 'cat a >> b', 'ls | tee out.txt',
    'cat a.txt && rm a.txt', 'git status; git commit -am x', 'find . -name "*.pyc" -delete', 'find . -exec rm {} +',
    'Get-Content a | Set-Content b', 'Remove-Item x', 'sort -o out.txt in.txt', 'echo $(rm x)', 'echo `rm x`',
    'git config user.name foo', 'git remote add o url', 'npm install', '', 'cat a.txt | python -c "print(1)"',
]
bad = [c for c in READ if not h.is_readonly_cmd(c)] + [c for c in WRITE if h.is_readonly_cmd(c)]
ev = lambda t, c: {'hook_event_name': 'PreToolUse', 'tool_name': t, 'tool_input': {'command': c}}
checks = [(h.tool_state(ev('Bash', 'ls')), 'search'), (h.tool_state(ev('PowerShell', 'Get-Content a')), 'search'),
          (h.tool_state(ev('Bash', 'npm test')), 'type'), (h.tool_state({'tool_name': 'Bash'}), 'type'),
          (h.tool_state({'tool_name': 'Edit'}), 'type'), (h.tool_state({'tool_name': 'Grep'}), 'search'),
          (h.tool_state({'tool_name': 'Foo'}), None)]
for got, want in checks:
    if got != want: bad.append('tool_state %r != %r' % (got, want))
for b in bad: print('FAIL:', b)
print('OK' if not bad else '%d failed' % len(bad))
sys.exit(1 if bad else 0)
