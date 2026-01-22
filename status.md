Status

Current
- Shorts pipeline working: select -> render -> export edit list
- Interactive QA 有 curses TUI（逐句捲動、非阻塞播放、任意句 check/uncheck）與 CLI fallback
- Renderers依 `selected_ranges` 真正跳剪（音檔 + 黑底影片）
- Quick Start + requirements updated; demo input available

Known Issues
- TUI 尚未追蹤即時播放進度/滑鼠操作；捲動畫面可再優化
- Fine-cut (stutter/filler/profanity) pending and requires word timestamps

Next (local laptop)
- Polish QA TUI (更好的播放游標、快速跳躍、滑鼠/觸控)
- Improve sentence segmentation for zh/en mixed speech

Notes
- CapCut/Premiere/FCP import formats are unverified
