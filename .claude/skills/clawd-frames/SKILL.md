---
name: clawd-frames
description: 把 Clawd 的一段反應動畫畫成逐格拼圖 PNG，給使用者看或自己檢查（不用開 exe、不用真的戳 Clawd）。使用者說「逐格截圖／逐格看／這個動畫長怎樣」，或改完反應動畫、表情要確認時使用。參數是反應名稱，例如 /clawd-frames huff。
---

# 逐格截圖

```powershell
python -X utf8 tools\frames.py <反應> [--dur 秒] [--fps 每秒幾格] [--fx 特效] [--wake] -o <輸出.png>
```

- `<反應>`：`App.reaction_pose` 認得的名字：`dizzy`、`startle`、`happy`、`pet`、`huff`、`welcome`、`huh`。新增反應後自動支援。
- 秒數沒給就用程式裡的 `<反應>_DUR` 常數；找不到就 1.5 秒。
- `--fps` 預設 8。長動畫（例如 huff 5 秒）用 4 就夠，格子才不會太多。
- `--fx heart`／`bang`／`q`：頭上的特效（真正播放時由 `react()` 給，工具不知道每個反應配哪個，需要時自己加）。
- `--wake`：只對 welcome 有用，畫「從睡著醒來再揮手」的版本。
- 輸出位置：給使用者看的放專案根目錄（`frames_*.png` 已被 gitignore），自己檢查用的放 scratchpad。

## 之後
1. 用 Read 看圖，確認沒有嘴巴、動作順序對（終端機會印出每格的時間）。
2. 給使用者看時用 SendUserFile 傳圖，說明「左到右、上到下是時間順序，每格間隔 1/fps 秒」。

## 限制
- 只畫 `reaction_pose` 管的身體姿勢；走路、跳、飄浮、鑽地、子代理塔這類由 `step()` 控制的動作畫不出來。那些看 `python src\clawd_pet.pyw --sheet <路徑>.png` 的整張姿勢表。
