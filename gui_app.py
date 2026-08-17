import os
import json
import sys
import tkinter as tk
from tkinter import ttk, messagebox

CONFIG_FILE = "gui_config.json"

# 預設範本設定
default_config = {
    "font_size": "62",
    "en_font_size": "34",
    "margin_v": "600",
    "audio_gate": "8%",
    "margin_time": "0.05s",
    "font_name": "微軟正黑體",
    "enable_english": True,
    "remove_spaces": True
}

def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return default_config

def save_config(config):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=4)

# 🔴 按下視窗右上方 X 鍵時，傳送 99 告訴 BAT 檔「使用者取消了」
def on_closing():
    root.destroy()
    sys.exit(99)

def run_process():
    is_test_mode = var_test_mode.get()
    
    # 🟢 自動過濾並補齊單位，確保後續 Auto-Editor 能正常讀取
    raw_audio = entry_audio.get().strip().replace("%", "")
    raw_margin = entry_margin.get().strip().replace("s", "")
    
    audio_gate_val = f"{raw_audio}%" if raw_audio else "8%"
    margin_time_val = f"{raw_margin}s" if raw_margin else "0.05s"
    
    config = {
        "font_size": entry_fontsize.get().strip(),
        "en_font_size": entry_en_fontsize.get().strip(),
        "margin_v": entry_marginv.get().strip(),
        "audio_gate": audio_gate_val,
        "margin_time": margin_time_val,
        "font_name": entry_fontname.get().strip(),
        "enable_english": var_english.get(),
        "remove_spaces": var_remove_spaces.get()
    }
    
    if is_test_mode:
        with open("temp_config.json", "w", encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False, indent=4)
        messagebox.showinfo("測試模式執行", "⚠️ 已開啟測試模式：本次調整的參數僅套用於本次影片！")
    else:
        save_config(config)
        if os.path.exists("temp_config.json"):
            os.remove("temp_config.json")
        messagebox.showinfo("正式儲存並執行", "✅ 設定已更新！開始執行影片處理...")
        
    root.destroy()
    sys.exit(0)  # 🔴 按下按鈕正常完成，傳送 0 繼續執行 run.py

root = tk.Tk()
root.title("短影音 AI 自動剪輯與字幕控制台 | 豪哥 IG:jeremylin0728 ver1.0")
root.geometry("480x680")
root.resizable(False, False)

# 綁定按 X 關閉視窗的事件
root.protocol("WM_DELETE_WINDOW", on_closing)

style = ttk.Style()
style.theme_use('vista')

current_cfg = load_config()

lbl_title = ttk.Label(root, text="🎬 影片剪輯與字幕參數設定", font=("微軟正黑體", 14, "bold"))
lbl_title.pack(pady=12)

frame_main = ttk.Frame(root, padding=15)
frame_main.pack(fill="both", expand=True)

# 1. 中文字體大小
ttk.Label(frame_main, text="中文字幕大小 (FontSize):", font=("微軟正黑體", 10)).grid(row=0, column=0, sticky="w", pady=(4, 0))
entry_fontsize = ttk.Entry(frame_main, width=15)
entry_fontsize.insert(0, current_cfg.get("font_size", "62"))
entry_fontsize.grid(row=0, column=1, sticky="e", pady=(4, 0))
ttk.Label(frame_main, text="建議 58～68（直式手機螢幕閱讀舒適）", font=("微軟正黑體", 8), foreground="#888888").grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 6))

# 2. 英文字體大小
ttk.Label(frame_main, text="英文字幕大小 (EN FontSize):", font=("微軟正黑體", 10)).grid(row=2, column=0, sticky="w", pady=(4, 0))
entry_en_fontsize = ttk.Entry(frame_main, width=15)
entry_en_fontsize.insert(0, current_cfg.get("en_font_size", "34"))
entry_en_fontsize.grid(row=2, column=1, sticky="e", pady=(4, 0))
ttk.Label(frame_main, text="建議約為中文大小的一半（例：中文62→英文32～37）", font=("微軟正黑體", 8), foreground="#888888").grid(row=3, column=0, columnspan=2, sticky="w", pady=(0, 6))

# 3. 距離底部高度 (MarginV)
ttk.Label(frame_main, text="字幕距底部高度 (MarginV):", font=("微軟正黑體", 10)).grid(row=4, column=0, sticky="w", pady=(4, 0))
entry_marginv = ttk.Entry(frame_main, width=15)
entry_marginv.insert(0, current_cfg.get("margin_v", "600"))
entry_marginv.grid(row=4, column=1, sticky="e", pady=(4, 0))
ttk.Label(frame_main, text="建議 400～600（避免被 IG/TikTok 底部介面擋住）", font=("微軟正黑體", 8), foreground="#888888").grid(row=5, column=0, columnspan=2, sticky="w", pady=(0, 6))

# 4. Auto-Editor audio 靜音門檻 (%)
ttk.Label(frame_main, text="無聲剪輯門檻 (音量 %):", font=("微軟正黑體", 10)).grid(row=6, column=0, sticky="w", pady=(4, 0))
entry_audio = ttk.Entry(frame_main, width=15)
# 🟢 只保留數字部分（去除 %）
audio_gate_clean = str(current_cfg.get("audio_gate", "8")).replace("%", "")
entry_audio.insert(0, audio_gate_clean)
entry_audio.grid(row=6, column=1, sticky="e", pady=(4, 0))
ttk.Label(frame_main, text="建議 5～10（數字越大剪得越乾淨，但可能誤剪停頓）", font=("微軟正黑體", 8), foreground="#888888").grid(row=7, column=0, columnspan=2, sticky="w", pady=(0, 6))

# 5. Auto-Editor margin 緩衝時間 (s)
ttk.Label(frame_main, text="剪輯前後留白 (秒 s):", font=("微軟正黑體", 10)).grid(row=8, column=0, sticky="w", pady=(4, 0))
entry_margin = ttk.Entry(frame_main, width=15)
# 🟢 只保留數字部分（去除 s）
margin_time_clean = str(current_cfg.get("margin_time", "0.05")).replace("s", "")
entry_margin.insert(0, margin_time_clean)
entry_margin.grid(row=8, column=1, sticky="e", pady=(4, 0))
ttk.Label(frame_main, text="建議 0.05～0.15（太小容易吃字，太大剪得不乾淨）", font=("微軟正黑體", 8), foreground="#888888").grid(row=9, column=0, columnspan=2, sticky="w", pady=(0, 6))

# 6. 字體名稱
ttk.Label(frame_main, text="字幕字型 (FontName):", font=("微軟正黑體", 10)).grid(row=10, column=0, sticky="w", pady=(4, 0))
entry_fontname = ttk.Entry(frame_main, width=15)
entry_fontname.insert(0, current_cfg.get("font_name", "微軟正黑體"))
entry_fontname.grid(row=10, column=1, sticky="e", pady=(4, 0))
ttk.Label(frame_main, text="建議維持預設，清晰度與辨識度最好", font=("微軟正黑體", 8), foreground="#888888").grid(row=11, column=0, columnspan=2, sticky="w", pady=(0, 6))

# ---- 選項勾選區 ----
var_english = tk.BooleanVar(value=current_cfg.get("enable_english", True))
chk_english = ttk.Checkbutton(frame_main, text="自動生成英文字幕 (雙語)", variable=var_english)
chk_english.grid(row=12, column=0, columnspan=2, sticky="w", pady=3)

var_remove_spaces = tk.BooleanVar(value=current_cfg.get("remove_spaces", True))
chk_spaces = ttk.Checkbutton(frame_main, text="自動刪除中文字幕內的所有空白", variable=var_remove_spaces)
chk_spaces.grid(row=13, column=0, columnspan=2, sticky="w", pady=3)

# 🧪 測試模式選項
var_test_mode = tk.BooleanVar(value=False)
chk_test = ttk.Checkbutton(frame_main, text="🧪 測試模式（本次修改僅套用一次，不覆蓋日常設定）", variable=var_test_mode)
chk_test.grid(row=14, column=0, columnspan=2, sticky="w", pady=6)

# 生成按鈕
btn_generate = tk.Button(
    root, text="🚀 開始生成影片", font=("微軟正黑體", 11, "bold"),
    bg="#4CAF50", fg="white", activebackground="#45a049",
    command=run_process, height=2
)
btn_generate.pack(fill="x", padx=20, pady=10)

# 版本/作者資訊（角落小字，不佔用主要操作區域）
lbl_credit = ttk.Label(
    root, text="豪哥 IG:jeremylin0728  ver1.0",
    font=("微軟正黑體", 8), foreground="#888888"
)
lbl_credit.pack(side="bottom", pady=(0, 6))

root.mainloop()