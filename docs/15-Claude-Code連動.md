# Claude Code 連動

← [回到 CLAUDE.md](../CLAUDE.md)

讓 Clawd 跟著 Claude Code 在做的事反應：寫程式時拿出小鍵盤、找東西時拿放大鏡、等你批准時招手；每個子代理是一隻小一號的 Clawd，像樂高一樣疊在頭上，各做各的事。

## 架構

```
Claude Code ──事件──▶ hook 腳本 clawd_hook.py ──寫──▶ %TEMP%\clawd_cc.json ──每 0.5 秒讀──▶ Clawd（clawd_pet.pyw）
```

- **插件**在 `claude-plugin\`（納入 git）；**市集檔放在 repo 最上層**，所以整個 repo 就是一個市集，可以直接 `/plugin marketplace add T0nyLar5/clawd-pet`（決策 34）：

  ```
  .claude-plugin\marketplace.json            市集 clawd-pet，只有一個插件 clawd-link（source: ./claude-plugin/clawd-link）
  claude-plugin\
  └── clawd-link\                            插件本體
      ├── .claude-plugin\plugin.json
      ├── hooks\hooks.json                   訂閱哪些事件
      └── scripts\clawd_hook.py              hook 腳本（只用標準函式庫）
  ```

- 原作者自己的電腦在 `~/.claude/settings.json` 用 `directory` 來源指向本資料夾（不是 GitHub），改了 hook 腳本下個 session 就生效，不用先 push。

- **連動由 Claude Code 這邊開關**：裝／停用插件就是開／關，Clawd 小屋沒有開關（決策 27）。沒裝插件、狀態檔不存在時，`cc_poll()` 什麼都不做，Clawd 和平常一樣。
- hook 指令：`python "${CLAUDE_PLUGIN_ROOT}/scripts/clawd_hook.py"; python3 "${CLAUDE_PLUGIN_ROOT}/scripts/clawd_hook.py"; exit 0`（shell 形式）。Windows 上 hook 預設用 Git Bash，沒裝 Git Bash 就用 PowerShell 5.1，所以只用兩邊都懂的 `;` 和 `exit 0`，不用 `||`／`&&`／`2>/dev/null`。`python`、`python3` 都試：哪個不存在就只是那一行報錯，整串最後 `exit 0` 不會讓 Claude Code 顯示 hook 失敗；腳本從 stdin 讀事件，第一個成功的讀走後第二個讀到空的就安靜結束，所以不會重複寫。至少要有一個在 PATH 裡。
- **終端機工具看指令內容**：`Bash`／`PowerShell` 的指令每一段（以引號外的 `|`、`;`、`&`、換行切開）都是唯讀指令（`cat`、`ls`、`grep`、`rg`、`find`（沒有 `-delete`／`-exec`）、`git log/status/diff/show…`、`Get-Content`、`Get-ChildItem`、`Select-String` 等，清單是 `clawd_hook.py` 的 `READ_CMDS`／`READ_GIT`）才算 search（放大鏡），其他照舊 type。引號外有 `>` 寫檔重導向（`2>&1`、`>/dev/null`、`>$null` 除外）、`$(…)`、反引號都算 type。測試：`python -X utf8 tools\test_hook.py`。
- 事件內容從 stdin 傳入（JSON），腳本不輸出任何東西、一律 `exit 0`，所以不會影響 Claude Code。每次執行約 80 ms。

## 查過官方文件確認的事（2026-12-02，code.claude.com/docs）

- hook 事件裡有 `SubagentStart`／`SubagentStop`（欄位 `agent_id`、`agent_type`），所以不需要用 PreToolUse 判斷 Agent／Task 工具。
- 失敗用**另一個事件** `PostToolUseFailure`（欄位 `error`、`is_interrupt`），不是在 `PostToolUse` 裡看欄位。你自己中斷（`is_interrupt: true`）的不算出錯。被權限擋掉的呼叫不會觸發這個事件。
- `Notification` 的欄位是 `message`、`notification_type`。`notification_type` 有 `permission_prompt`、`idle_prompt`、`elicitation_dialog`、`agent_needs_input` 等。
- hooks.json 外面要包一層 `"hooks"`；plugin.json 只有 `name` 是必填；市集檔需要 `name`、`owner`、`plugins`，插件項目的 `source` 是從市集根目錄算起的相對路徑。
- 子代理裡的工具呼叫也會觸發 hook，session_id 一樣，另外多一個 `agent_id` 欄位。所以腳本**用有沒有 `agent_id` 分辨**主代理和子代理。
- 主代理派出背景子代理後，這一輪就結束並觸發 `Stop`，子代理還在跑；它結束時才有自己的 `SubagentStop`。

## 狀態檔 `%TEMP%\clawd_cc.json`

```json
{"v": 2, "sessions": {
  "<session_id>": {"state": "type", "ts": 1700000000.1, "oops": 1700000000.1,
                   "agents": {"<agent_id>": {"state": "search", "ts": 1700000000.1, "start": 1700000000.1, "oops": 1700000000.1}}}
}}
```

| 欄位 | 說明 |
|---|---|
| `state` | **主代理**的狀態：`listen`／`type`／`search`／`ask`／`idle`（沒有也可以） |
| `ts` | 主代理最後一次有事件的時間（`time.time()`）。子代理的事件不會更新它 |
| `oops` | 主代理最近一次工具出錯的時間（沒有就不存在）。**狀態不變**，只是多記一個時間，Clawd 看到比上次新的就冒一滴汗 |
| `agents` | 正在跑的子代理，`agent_id → {state, ts, start, oops}`：`state` 是 `type`／`search`／`idle`，`ts` 是這隻最後一次有事件的時間，`start` 是開始時間（塔由舊到新、由下往上疊），`oops` 同上但只屬於這隻 |

- **向下相容**：舊格式（`v: 1`）的 `agents` 值只是開始時間（數字），hook 腳本和 Clawd 都把它當成 `{"state": "idle", "ts": 那個數字, "start": 那個數字}`。hook 腳本下次寫檔時會順手轉成新格式。舊版 Clawd（還沒重新打包的 exe）讀新格式也不會壞：它只數 `agents` 有幾個。
- **子代理逾時**：超過 600 秒（hook 的 `AGENT_TTL`、Clawd 的 `CC_AGENT_TTL`）沒有任何事件就當作已經結束。兩邊都判斷：hook 寫檔時刪掉，Clawd 讀檔時也跳過（hook 不一定會再被觸發）。這是漏掉 `SubagentStop` 時的保險。
- 路徑可以用環境變數 `CLAWD_CC_FILE` 換掉（hook 腳本和 Clawd 都認），測試時用假檔，不會碰到真的。
- 寫檔：先拿鎖（`clawd_cc.json.lock`，`O_EXCL`，最多等 1 秒，鎖超過 2 秒視為殘留清掉），讀舊檔、改自己那個 session、寫 `.tmp`、`os.replace`。平行的 hook（同時好幾個工具呼叫）才不會互相蓋掉；Clawd 剛好在讀時 `os.replace` 會失敗，腳本會重試約 0.1 秒。
- 超過 1 小時沒動靜的 session（主代理和所有子代理都沒有事件）會在下次寫檔時被刪掉；`SessionEnd` 也會刪掉自己的 session（連同子代理）。

## 事件對照

| 事件 | 寫入 | Clawd |
|---|---|---|
| `UserPromptSubmit` | `state=listen` | 抬頭看、兩手輕輕搓，準備開工 |
| `PreToolUse`：Edit／Write／MultiEdit／NotebookEdit／Bash／PowerShell | `state=type` | 坐下拿小鍵盤打字（`typing_pose`） |
| `PreToolUse`：Read／Grep／Glob | `state=search` | 拿放大鏡左右掃，眼睛跟著看（`lens`） |
| `PostToolUseFailure`（非中斷） | `oops=現在` | 縮眼睛（`> <`）、冒一滴汗滑下臉（`oops`，`OOPS_DUR` 1.4 秒） |
| `Notification`（`permission_prompt`、`elicitation_dialog`、`elicitation_url_dialog`、`agent_needs_input`） | `state=ask` | 看著游標，小跳一下、揮 3 下手，再舉著手等 `ASK_REST` 秒，重複；頭上黃色「?」（`ask`） |
| **有 `agent_id` 的** `PreToolUse`／`PostToolUseFailure` | 只改 `agents[agent_id]` 的 `state`／`ts`／`oops`（不存在就補一筆） | 那隻小 Clawd 打字／拿放大鏡／冒汗；大 Clawd 不動 |
| `SubagentStart` | `agents` 加一筆；主代理 `state=idle`（`ask` 除外） | 新的小 Clawd 從上面掉下來疊上去，大 Clawd 被壓一下 |
| `SubagentStop` | `agents` 刪掉這一筆（主代理 `ts` 不動） | 那隻揮手 → 往旁邊跳下去 → 落地「啵」消失，上面的往下補位 |
| `Stop` | 只有主代理 `state=idle`，**不清 `agents`** | 大 Clawd 回到平常的樣子，不伸懶腰（決策 27）；背景子代理的小 Clawd 留著 |
| `SessionEnd` | 刪掉這個 session | 所有小 Clawd 揮手離開 |

- `SubagentStart` 把主代理改回 idle：工作交給子代理了，主代理不是在等前景子代理，就是會接著做別的事（下一個工具事件會把狀態換回來）。不改的話，大 Clawd 會一直維持派出子代理前的動作。
- `idle_prompt`（回完話閒置一陣子的提醒）**故意不算 ask**，不然每次回完話都會招手，太吵。
- 其他工具（WebFetch、Agent 等）的 PreToolUse 不訂閱，狀態維持上一個。
- 使用者批准之後，下一個 PreToolUse 會把 `ask` 換成 `type`／`search`；拒絕的話等 `Stop` 或下一則訊息。

## Clawd 這邊（`clawd_pet.pyw`）

`step()` 每格呼叫 `cc_poll(now)`，每 `CC_POLL`（0.5）秒才真的檢查一次：

1. `os.stat` 看修改時間；沒變就不重新解析（逾時還是每次重算，因為時間會過去）。讀不到或內容壞掉就沿用舊的，下次再試。
2. `cc_merge()` 合併所有 session：
   - 主代理：`ts` 超過 `CC_STALE`（120）秒的 session 當作 idle，避免 Claude 當掉或忘了送 `Stop` 時 Clawd 一直敲鍵盤。狀態優先順序 `CC_ORDER`：`ask` > `type` > `search` > `listen`。
   - 主代理的 `oops` 取最新的；比 `cc_oops_seen` 新、而且在 `CC_OOPS_FRESH`（3）秒內才演（剛開 Clawd 時不會補演舊事件）。
   - 子代理：所有 session 的子代理各算各的（不看 session 的 `ts`），`ts` 超過 `CC_AGENT_TTL`（600）秒的跳過，其餘依 `start` 排好交給 `tower_sync()`。壞掉的資料只跳過那一筆。
3. 結果存在 `cc_state`、`cc_agents`（子代理數）、`cc_oops_until`，以及塔 `tower`。

### 兩種動作：換整個姿勢 vs. 疊在頭上

| 種類 | 內容 | 什麼時候出現 |
|---|---|---|
| **換整個姿勢**（`cc_pose()`） | listen 抬頭、type 小鍵盤、search 放大鏡、ask 招手 | 站著、沒被拎、沒在播反應、沒有躲起來、不在空中、**不在無重力飄浮**時。桌寵模式接在 `step_pet()` 反應之後、`pick_behavior` 之前；跟隨模式取代了舊的打字那一格（優先順序見[跟隨模式](04-跟隨模式.md)） |
| **疊在頭上的圖示**（`cc_overlay()`） | ask 的黃色「?」、oops 的汗滴（和縮眼睛），都只看主代理 | 只要沒在播反應、沒躲起來就會顯示，**包括無重力飄浮中和被拎著** |
| **頭上的小 Clawd 塔**（`tower_step()`，另一個視窗） | 每隻子代理一隻小 Clawd | 有子代理就顯示（反應播放中也在），只有躲起來時收起來 |

- **無重力**（2026-12-02 補充規格）：飄著時不結束無重力、也不讓它降下來。頭上的小圖示照常顯示，尤其「?」不能漏掉；要換整個姿勢的動作等落地後再接上。
- **被拎著**：整個姿勢不連動（舉手冒汗的樣子照舊），但頭上的「?」照常顯示，小 Clawd 抓緊不掉下來。理由：你正抓著它時，Claude 要你批准這件事更值得讓你看到；圖示都在頭的右上和頭頂，不會和被拎的舉手、左上的汗滴重疊。
- **反應動畫播放中**：兩種都先不出現（一次只播一個，見[反應動畫](06-反應動畫.md)），播完自動接上。oops 不是反應動畫，它只是疊圖，不走 `react()`。
- **躲在全螢幕後面**（含鑽地、爬出來動畫）：`step()` 提早 return、`step_burrow()` 自己畫，所以都不會連動。塔跟著一起鑽進地裡（沉得比本體快，本體整隻下去時塔也全在地下），躲起來時收起塔的視窗，爬出來時跟在本體後面冒出來。
- **睡著時來了事件**（`cc_hold()`）：桌寵 `beh='sleep'` 或跟隨 `sleeping` 都會被叫醒並小跳一下，停在醒著的狀態。連動期間每格把 `last_act` 更新、`beh` 維持 `idle`、`beh_until` 延後 `CC_LINGER`（4）秒，所以忙完也不會馬上又睡著或亂走。
- 連動中桌寵不散步；游標停著不動的「嗯？」（`huh`）不會觸發。

### 新的姿勢鍵

| 鍵 | 說明 |
|---|---|
| `lens` | 放大鏡，值是目前時間（鏡片在 `X0+3` 到 `X0+9` 之間掃，柄拉到右手；`lens_dir(t)` 給眼睛看的方向）。搭配 `ar=3` |
| `strain` | 扛著小 Clawd 走路時，頭的左上角滑下的汗（值是秒）。舊的 `agents`（頭頂畫迷你 Clawd）已拿掉，改成下面的塔 |
| `ask` | 頭右上方的黃色「?」，會輕輕上下晃 |
| `oops` | 汗滴的年齡（秒）。0.2 秒內一小顆在頭頂，之後變大、沿著臉右側滑下去 |

這些鍵都在 `NEW_POSES`，`--sheet` 和 `--selftest` 都會畫到。

- **勿擾中**：Clawd 照樣睡、掛著小月亮，但 Claude Code 的姿勢（打字、找東西、等批准）和頭上圖示照常出現，勿擾不會因此結束；只有點它或時間到才醒。理由：勿擾是「別為游標和閒逛吵我」，Claude 要你批准的事仍然重要。深度待機遇到連動事件會立刻回到正常 FPS。

## 頭上的小 Clawd 塔（子代理）


- **一隻子代理一隻小 Clawd**，倍率 `S2` 比本體小一號（`tower_scale()`：大 → 中、中 → 小；本體最小時照「小÷中」的比例再縮，至少比本體小 1、最小 1 倍）。
- **疊法**（`tower_step()`）：像樂高，第一隻的腳踩在本體頭頂的外框上，下一隻踩在下面那隻的頭頂外框上；坐著打字的比較矮，上面的就跟著低一點。**含本體最多 3 隻**（`TOWER_MAX` = 2）；更多的不畫，塔頂站著「．．．」（三個小點輪流跳一格）。舊的在下、新的在上（依 `start`）。
- **各自的動畫**（`sub_pose()`）：`type` 坐著打小鍵盤（每隻節奏不同）、`search` 拿放大鏡、`oops` 縮眼睛冒汗、閒著就慢慢左看右看、各自眨眼。沒有嘴巴（決策 26）。本體被拎著 → 抓緊（手壓著下面那隻）；在空中 → 睜大眼抓緊；本體暈了 → 一起暈。
- **來和走**：新的從上面 `T_DROP` 格掉下來疊上去，落地壓扁一下（疊在本體上的那隻會讓本體也被壓一下）。結束的先揮手 `T_WAVE` 秒，再往旁邊跳下去、落到地面揮最後一下，「啵」一聲（煙＋四顆星星）消失；上面的因為重力往下掉補位。藏在「．．．」裡的直接離開，不演。
- **疊疊樂晃動**：每一層的水平位置用彈簧＋阻尼追下面那一層（`T_SWAY_K`、`T_SWAY_C`），所以本體走路、被拖著時塔慢半拍跟上，越上層晃越多；每層最多偏 `T_SWAY_MAX` 格，不會晃散。走路時再加一點一步一步的推力。跟隨模式換邊的瞬移不算（整座塔直接跟過去）。
- **太重了**（`heavy()`，只有桌寵模式）：見[桌寵模式](05-桌寵模式與視窗平台.md)第 1 步。不跳、不跳上視窗、不會無重力（飄到一半就提早落地）、站在視窗上會滑下去、不去別的螢幕；走路變慢、縮眼睛、一步一沉、頭邊冒汗。可以被拎起來、丟出去（落下來只會停在地面）。
- **視窗**：另一個 `Toplevel`（`tower_window()`），透明、**點擊穿透**、置頂，寬 `TW` 格、高 `TH` 格（往下一直到地面，跳下去的才有地方落地）。位置每格依本體視窗和本體頭頂列（`compose()` 存的 `gr.top`）算，所以跳、坐、壓扁時塔跟著上下。本體視窗沒有加高，點擊範圍不變。顯示／隱藏用 `SetWindowPos`，不搶焦點。
- **效能**：小 Clawd 的圖依姿勢快取（`sprite()`，放大鏡和汗滴的時間有量化），整座塔的內容（各圖的位置＋倍率＋彩虹）跟上一格一樣就不重畫，同 `render()` 的 `last_key`。量過三隻時每格約 0.1～0.2 ms。沒有子代理時什麼都不做。
- **DPI、多螢幕**：塔和本體都用系統 DPI 的倍率、都用實際像素放位置，所以跨螢幕時兩個視窗的比例和對齊不會跑掉（兩個螢幕都測過大小和置中）。各螢幕 DPI 不同時的限制和本體一樣（見[已知限制](12-已知限制.md)）。
- **彩虹**：小 Clawd 也一起變色。

## 常調的數字

見[常調數字](10-常調數字.md)：`CC_POLL`、`CC_STALE`、`CC_OOPS_FRESH`、`CC_LINGER`、`CC_ORDER`、`CC_AGENT_TTL`（行為）和 `OOPS_DUR`、`TOWER_MAX`、`T_*`（畫面）。

## 測試

- hook 腳本：把 JSON 餵給 stdin（`echo '{...}' | python clawd_hook.py`），用 `CLAWD_CC_FILE` 指到假檔，看檔案內容。亂碼、空輸入也都要 exit 0。要確認：有 `agent_id` 的事件不改主代理的 `state`／`ts`／`oops`；`Stop` 後 `agents` 還在；舊格式會被轉成新格式；超過 600 秒的子代理被刪。
- Clawd 這邊：用 `importlib` 載入 `.pyw`（先設好 `CLAWD_CC_FILE`），把 `cursor`、`key_down`、`fullscreen_app`、`window_platforms` 換成假的，建立 `App(selftest=True)`，寫假狀態檔後呼叫 `app.cc_t = 0; app.step()`，攔 `app.render` 看姿勢。`--selftest` 也有一段用假資料檢查合併規則和各姿勢能不能畫。
- 塔：同上的方法，但讓 `tk` 主迴圈真的跑（`root.after` 排時間表），用 hook 腳本寫假狀態檔，檢查 `app.tower`、`app.tw_key`（有沒有「．．．」）、`app.heavy()`；用 `GetWindowRect` 比對兩個視窗的大小和中心、`PIL.ImageGrab` 截圖。游標用假的，不會動到真的滑鼠。
- 還沒實測：真的在 Claude Code 裡裝插件跑一輪。見[已知限制](12-已知限制.md)。

## 安裝與維護

安裝／停用的指令寫在 [README](../README.md) 的「Claude Code 插件」一節。用本機資料夾當市集時是直接讀檔案（不複製快取），所以改了 hook 腳本或 `hooks.json` 之後，下個 session 或 `/reload-plugins` 就生效，不必改 `version`。**但從 GitHub 裝的人靠 `plugin.json` 的 `version` 判斷有沒有新版：改了插件（hook 腳本、`hooks.json`）要 push 給別人時，記得把版本號往上加**（小改加第三位、新行為加第二位，例如唯讀指令拿放大鏡是 1.0.0→1.1.0）。狀態檔裡只有狀態、時間和 id，不含你的訊息或工具內容。
