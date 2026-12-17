# Clawd Desktop Pet

**English** | [繁體中文](README.zh-TW.md)

<p align="center">
  <img src="docs/images/clawd_walk.gif" width="136" alt="walking">
  <img src="docs/images/clawd_pet.gif" width="136" alt="being petted">
  <img src="docs/images/clawd_typing.png" width="136" alt="typing along with Claude">
  <img src="docs/images/clawd_sleep.png" width="136" alt="sleeping">
</p>

A pixel-art Clawd that lives on your desktop. It runs on **Windows 10/11** and **macOS** (the Mac version is a first release). It is a single Python program that uses only the built-in `tkinter` and `ctypes`: no pip packages needed to run it.

> **Unofficial fan project.** Clawd is a character owned by Anthropic. This project is not affiliated with, endorsed by, or sponsored by Anthropic. See [Disclaimer](#disclaimer).

## Features

- **Desktop-pet mode (default)**: Clawd drops from the top of the screen and lives on your taskbar. It strolls, sits, daydreams and sleeps. It hops between monitors, stands on top of your windows (and rides along when you drag them), and runs away when your cursor gets close.
- **Follow mode**: Clawd trots along at the bottom-right of your cursor, gets dizzy when you shake the mouse, sits down when you stop, and falls asleep after a while. Clicks pass straight through it.
- **Play with it**: click it, pet it with the cursor, pick it up, shake it, throw it. Click it 10 times in a row and it sulks. Wave hello when you come back after being away.
- **Do-not-disturb**: let it sleep for 30 min, 60 min or indefinitely.
- **Hides during fullscreen** apps (games, video) and comes back afterwards.
- **Battery saver**: drops its frame rate when asleep or idle, and a bit more when a laptop is unplugged.
- **Clawd House**: a pixel-art settings window (right-click Clawd, then "Open Clawd House"). Choose the mode, the size (S/M/L), toggle habits (stand on windows, dodge cursor, cross monitors, hide on fullscreen, rainbow, zero gravity), pick the language and the system options (start with Windows, desktop shortcut, FPS, ...).
- **Claude Code link (optional plugin)**: Clawd reacts to what Claude Code is doing: types on a tiny keyboard while it edits files, scans with a magnifying glass while it searches, waves at you when it needs your approval, and sub-agents show up as smaller Clawds stacked on its head.
- **Languages**: Traditional Chinese, Simplified Chinese, English (follows your system language by default).
- **Privacy**: no network access, no keylogging. It only asks the OS how long since your last input (to know when you left and came back).

## Download

- **Windows**: download the latest `Clawd` zip from [GitHub Releases](../../releases), unzip it anywhere, and double-click `Clawd.exe` (keep the `_internal` folder next to it). The first launch asks (optionally) whether to create a desktop shortcut and start with Windows.
- **macOS**: there is no packaged app yet; run from source. You need Python 3 with **Tk 8.6 or newer** (`brew install python-tk`), then double-click `啟動Clawd.command` in Finder. No system permissions required.
- **Any platform, from source**: see [Run from source](#run-from-source-and-build).

## Controls

| Action | Windows | macOS |
|---|---|---|
| Switch between desktop-pet and follow mode | **F9** or Ctrl+Alt+C | **F9** (fn+F9 on laptops) or Ctrl+Option+C |
| Quit | Ctrl+Alt+Q, or right-click, then "Bye" | Ctrl+Option+Q, or right-click, then "Bye" |
| Can't find Clawd? Bring it back | Ctrl+Alt+H | Ctrl+Option+H |
| Right-click menu (desktop-pet mode) | Open Clawd House, size, quit | same |

All shortcuts are listed behind the "?" at the bottom of Clawd House. You can change the toggle key in `settings.json` (`"toggle_key": "F1"` ... `"F12"`).

## Claude Code plugin (optional)

The plugin `clawd-link` makes Clawd react to Claude Code. It only writes a tiny state file (no prompts or code are recorded) that Clawd reads; nothing goes over the network. It needs `python` on your PATH.

Run these in Claude Code, **one at a time** (the second command opens an install screen, so don't paste both together):

```
/plugin marketplace add T0nyLar5/clawd-pet
```

```
/plugin install clawd-link@clawd-pet
```

Choose "Install for you (user scope)", then run `/reload-plugins` if asked. The "System" tab of Clawd House also has buttons that copy these two lines for you and shows whether Clawd is receiving signals.

To remove: `/plugin uninstall clawd-link@clawd-pet`, then `/plugin marketplace remove clawd-pet`.

## Run from source and build

```
python src\clawd_pet.pyw              # Windows (or double-click 啟動Clawd.bat)
python3 src/clawd_pet.pyw             # macOS / or double-click 啟動Clawd.command
python src\clawd_pet.pyw --selftest   # built-in self test; last line should be "selftest errors: 0"
```

To build `Clawd\Clawd.exe` on Windows: `pip install pyinstaller`, then double-click `打包.bat`. Details are in [docs/09-打包exe.md](docs/09-打包exe.md).

The code is explained in [CLAUDE.md](CLAUDE.md) and `docs/`. They are written so that you can point Claude Code at this repo and ask it to make changes. Pull requests are welcome.

## Translating

All UI text lives in `src/lang/*.json`, one file per language (`zh-TW.json` is the base; missing keys fall back to it). To add or fix a language you only need to edit those JSON files; some text widths are limited, and `python -X utf8 tools\lang_check.py` checks them. See [docs/17-多語言.md](docs/17-多語言.md) (in Traditional Chinese) for the steps. If you add characters the pixel font does not have yet, the font table has to be re-baked (`tools\bake_font.py`); open an issue or PR and we will help.

## License

The source code is released under the [MIT License](LICENSE).

- The pixel font table (`src/pixel_font.py`) is derived from **Cubic 11** (俐方體11號) under the SIL Open Font License 1.1; see `licenses/`.
- The **Clawd character** is not covered by the MIT License; see below.

## Disclaimer

Clawd is a character created by Anthropic. This is an unofficial fan project: it is not affiliated with, endorsed by, or sponsored by Anthropic, and the name and likeness of Clawd remain the property of Anthropic. "Claude" and "Claude Code" are trademarks of Anthropic.

## Credits

- Pixel font: [Cubic 11](https://github.com/ACh-K/Cubic-11) (俐方體11號), SIL OFL 1.1.
- macOS port: GitHub [@Eas00000n](https://github.com/Eas00000n).
