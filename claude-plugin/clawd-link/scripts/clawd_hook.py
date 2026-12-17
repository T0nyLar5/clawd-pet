# -*- coding: utf-8 -*-
"""Clawd 連動：Claude Code hook 腳本。

Claude Code 觸發事件時，把事件內容（JSON）從 stdin 傳進來；這支腳本只做一件事：
更新狀態檔（Windows：%TEMP%\\clawd_cc.json；Mac：~/.clawd_cc.json），Clawd 桌寵每 0.5 秒看一次那個檔。

鐵則：不能影響 Claude Code。任何錯誤都吞掉、一律 exit 0、什麼都不輸出。
只用標準函式庫，而且不 import tempfile 這類重的東西，啟動要快（每次工具呼叫都會跑一次）。

狀態檔格式（詳見 docs/15-Claude-Code連動.md）：
  {"v": 2, "sessions": {"<session_id>": {"state": "type", "ts": 1700000000.1, "oops": 1700000000.1,
      "agents": {"<agent_id>": {"state": "search", "ts": 1700000000.1, "start": 1700000000.1, "oops": 1700000000.1}}}}}
  state／ts／oops 只屬於主代理；子代理（事件裡有 agent_id）各自記在 agents 底下，互不影響。
  舊格式（v1）的 agents 值是一個時間數字，讀到時當成 {"state": "idle", "ts": 那個數字, "start": 那個數字}。
"""
import json, os, re, sys, time

# 測試時可以用環境變數 CLAWD_CC_FILE 換一個路徑，才不會動到真正在用的狀態檔
PATH = os.environ.get('CLAWD_CC_FILE') or (
    (os.path.join(os.environ.get('TEMP') or os.environ.get('TMP') or os.path.expanduser('~'), 'clawd_cc.json') if os.name == 'nt'
     else os.path.expanduser('~/.clawd_cc.json')))   # Mac：家目錄的隱藏檔（TMPDIR 在 Claude Code 的 hook 裡可能和 Clawd 看到的不一樣）

WORK_TOOLS = {'Edit', 'Write', 'MultiEdit', 'NotebookEdit', 'Bash', 'PowerShell'}   # → type（拿出小鍵盤打字）
LOOK_TOOLS = {'Read', 'Grep', 'Glob'}                                               # → search（拿放大鏡找）
# 需要使用者回應的通知才算 ask。idle_prompt（回完話閒置一陣子的提醒）故意不算，不然每次回完話都會招手
ASK_TYPES = {'permission_prompt', 'elicitation_dialog', 'elicitation_url_dialog', 'agent_needs_input'}
KEEP_SECONDS = 3600        # 超過這麼久沒動靜的 session 直接從檔案裡刪掉，檔案才不會越長越大
AGENT_TTL = 600            # 子代理超過這麼久沒有任何事件就當作已經結束（漏掉 SubagentStop 時的保險；Clawd 那邊也用同樣的 600 秒）
DELEGATE_TOOLS = ('Agent', 'Task')

# 終端機指令：只讀的算 search（放大鏡），其他算 type。整串（管線、; 、&&）每一段都唯讀才算
READ_CMDS = {
    'cat', 'head', 'tail', 'less', 'more', 'ls', 'dir', 'tree', 'grep', 'egrep', 'fgrep', 'rg', 'ag', 'find', 'fd', 'wc',
    'stat', 'file', 'du', 'df', 'which', 'where', 'whereis', 'type', 'pwd', 'cd', 'echo', 'printf', 'sort', 'uniq', 'cut',
    'diff', 'cmp', 'basename', 'dirname', 'realpath', 'readlink', 'findstr', 'select-string', 'sls', 'get-content', 'gc',
    'get-childitem', 'gci', 'get-item', 'gi', 'get-itemproperty', 'test-path', 'resolve-path', 'get-location', 'gl',
    'set-location', 'sl', 'get-command', 'select-object', 'where-object', 'sort-object', 'measure-object', 'format-table',
    'format-list', 'out-string', 'write-output', 'write-host', 'get-filehash', 'get-help',
}
READ_GIT = {'log', 'status', 'diff', 'show', 'blame', 'grep', 'ls-files', 'ls-tree', 'rev-parse', 'rev-list', 'describe',
            'shortlog', 'cat-file', 'reflog', 'remote', 'config'}   # remote／config 只有查詢用法才算（seg_is_read 裡再檢查）
WRITE_FLAGS = {'-delete', '-exec', '-execdir', '-ok', '-fprint', '-o', '--output'}   # find／sort 的寫入用法


def split_cmd(cmd):
    """依引號外的 | ; & 換行把指令切成片段。引號外出現 > 就回傳 None（有寫檔重導向）。$( ) 和反引號也回傳 None（看不懂）"""
    segs, cur, q, i, n = [], [], None, 0, len(cmd)
    while i < n:
        c = cmd[i]
        if q:
            if c == q: q = None
            elif c == '`' and q == '"': return None
            elif c == '$' and q == '"' and cmd[i + 1:i + 2] == '(': return None
            cur.append(c)
        elif c in '\'"': q = c; cur.append(c)
        elif c == '`' or (c == '$' and cmd[i + 1:i + 2] == '('): return None
        elif c in '|;&\n':
            segs.append(''.join(cur)); cur = []
        elif c == '>':
            m = re.match(r'>&\d|>>?\s*(?:/dev/null|\$null)(?![\w/.])', cmd[i:])   # 只放行 2>&1、>/dev/null、>$null
            if not m: return None
            i += len(m.group(0)) - 1
        else: cur.append(c)
        i += 1
    segs.append(''.join(cur))
    return [x.strip() for x in segs if x.strip()]


def seg_is_read(seg):
    toks = re.findall(r'"[^"]*"|\'[^\']*\'|\S+', seg)
    while toks and re.match(r'^[A-Za-z_]\w*=', toks[0]): toks.pop(0)   # FOO=bar cmd
    if toks and toks[0] in ('&', '.'): toks.pop(0)
    if not toks: return True
    name = re.split(r'[\\/]', toks[0].strip('"\''))[-1].lower()
    if name.endswith('.exe'): name = name[:-4]
    args = [t.strip('"\'').lower() for t in toks[1:]]
    if name == 'git':
        rest = [a for a in args if a != '--no-pager']
        sub = rest[0] if rest else ''
        if sub not in READ_GIT: return False
        if sub == 'remote': return len(rest) == 1 or rest[1] in ('-v', 'show', 'get-url')
        if sub == 'config': return any(a in ('--get', '--get-all', '--list', '-l') for a in rest)
        return True
    if name not in READ_CMDS: return False
    if name in ('find', 'sort') and any(a in WRITE_FLAGS for a in args): return False
    return True


def is_readonly_cmd(cmd):
    segs = split_cmd(str(cmd or ''))
    return bool(segs) and all(seg_is_read(x) for x in segs)


def tool_state(ev):
    """PreToolUse 的工具 → 'type'／'search'／None（無關）。終端機工具看指令內容：唯讀 → search"""
    tool = ev.get('tool_name')
    if tool in ('Bash', 'PowerShell'):
        ti = ev.get('tool_input')
        return 'search' if isinstance(ti, dict) and is_readonly_cmd(ti.get('command')) else 'type'
    if tool in WORK_TOOLS: return 'type'
    if tool in LOOK_TOOLS: return 'search'
    return None


def agent_rec(v, now):
    """把 agents 裡的一筆整理成 dict。舊格式只有開始時間（數字）"""
    if isinstance(v, dict):
        try: ts = float(v.get('ts', 0))
        except (TypeError, ValueError): ts = 0.0
        v['ts'] = ts; v.setdefault('start', ts)
        return v
    try: t = float(v)
    except (TypeError, ValueError): t = now
    return {'state': 'idle', 'ts': t, 'start': t}


def apply_agent(ev, s, aid, now):
    """事件來自子代理（有 agent_id）：只改 agents[aid]，主代理的 state／ts／oops 完全不動"""
    name = ev.get('hook_event_name')
    agents = s.setdefault('agents', {})
    a = agents.get(aid)
    a = agent_rec(a, now) if a is not None else {'state': 'idle', 'start': now}
    if name == 'PreToolUse':
        st = tool_state(ev)
        if st: a['state'] = st
    elif name == 'PostToolUseFailure':
        if ev.get('is_interrupt'): return False
        a['oops'] = now
    else:
        return False
    a['ts'] = now
    agents[aid] = a                                   # 漏掉 SubagentStart 也沒關係：有事件就代表它在跑
    return True


def apply(ev, s, now):
    """依事件修改這個 session 的紀錄 s。回傳 False = 這個事件和連動無關，不用寫檔"""
    name = ev.get('hook_event_name')
    aid = ev.get('agent_id')
    aid = str(aid)[:100] if aid else None
    if aid and name in ('PreToolUse', 'PostToolUseFailure'):
        return apply_agent(ev, s, aid, now)
    if name == 'UserPromptSubmit':
        s['state'] = 'listen'
    elif name == 'PreToolUse':
        st = tool_state(ev)
        if not st: return False
        s['state'] = st
    elif name == 'PostToolUseFailure':
        if ev.get('is_interrupt'): return False          # 你自己按 Esc 中斷的不算出錯
        s['oops'] = now                                   # 狀態維持原樣，Clawd 看到新的 oops 時間就冒一滴汗
    elif name == 'Notification':
        nt = ev.get('notification_type')
        if nt:
            if nt not in ASK_TYPES: return False
        elif 'waiting for your input' in str(ev.get('message', '')): return False   # 舊版沒有 notification_type：閒置提醒不算
        s['state'] = 'ask'
    elif name == 'SubagentStart':
        agents = s.setdefault('agents', {})
        k = aid or 'agent'
        if k not in agents: agents[k] = {'state': 'idle', 'ts': now, 'start': now}
        if s.get('state') != 'ask': s['state'] = 'idle'   # 工作交給子代理了：主代理自己沒在敲（等你回答的「?」照留）
    elif name == 'SubagentStop':
        s.setdefault('agents', {}).pop(aid or 'agent', None)
        return True                                       # 只有子代理結束，主代理的 ts 不動
    elif name == 'Stop':
        s['state'] = 'idle'                               # 只結束主代理的動畫（不伸懶腰）。背景子代理可能還在跑，agents 不清，等各自的 SubagentStop
    else:
        return False
    s['ts'] = now
    return True


def tidy(sess, now):
    """清掉太久沒動靜的子代理（AGENT_TTL）和 session（KEEP_SECONDS），順便把舊格式的 agents 轉成新格式"""
    for k in list(sess):
        v = sess[k]
        if not isinstance(v, dict): del sess[k]; continue
        ag = v.get('agents')
        if not isinstance(ag, dict): ag = {}
        ag = {a: agent_rec(r, now) for a, r in ag.items()}
        v['agents'] = {a: r for a, r in ag.items() if now - r['ts'] <= AGENT_TTL}
        try: last = float(v.get('ts', 0))
        except (TypeError, ValueError): last = 0.0
        last = max([last] + [r['ts'] for r in v['agents'].values()])
        if now - last > KEEP_SECONDS: del sess[k]


def update(ev):
    sid = str(ev.get('session_id') or '')[:100]
    if not sid: return
    now = time.time()
    ending = ev.get('hook_event_name') == 'SessionEnd'
    lock = PATH + '.lock'
    got = False
    t0 = time.time()
    while time.time() - t0 < 1.0:                         # 平行的 hook（同時好幾個工具呼叫）輪流寫，免得互相蓋掉
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)); got = True; break
        except FileExistsError:
            try:
                if now - os.path.getmtime(lock) > 2: os.remove(lock)   # 鎖留太久（上一個被中斷了）就清掉
            except OSError: pass
            time.sleep(0.01)
        except OSError:
            break                                         # 鎖都開不了就不等了，直接寫
    try:
        try:
            with open(PATH, encoding='utf-8') as fh: data = json.load(fh)
            sess = data['sessions']
            if not isinstance(sess, dict): raise ValueError
        except Exception:
            sess = {}
        if ending:
            if sess.pop(sid, None) is None: return
        else:
            s = sess.get(sid)
            if not isinstance(s, dict): s = {}
            if not apply(ev, s, now): return
            sess[sid] = s
        tidy(sess, now)
        tmp = '%s.%d.tmp' % (PATH, os.getpid())           # 先寫暫存檔再換名字：Clawd 永遠讀到完整的檔
        with open(tmp, 'w', encoding='utf-8') as fh: json.dump({'v': 2, 'sessions': sess}, fh)
        for i in range(10):                               # Clawd 剛好在讀的瞬間 Windows 不讓換名字，等一下再試
            try: os.replace(tmp, PATH); break
            except PermissionError: time.sleep(0.01)
        else:
            os.remove(tmp)
    finally:
        if got:
            try: os.remove(lock)
            except OSError: pass


def main():
    ev = json.loads(sys.stdin.buffer.read().decode('utf-8', 'replace'))
    if isinstance(ev, dict): update(ev)


if __name__ == '__main__':
    try: main()
    except BaseException: pass                            # 任何錯誤都不能影響 Claude Code
    sys.exit(0)
