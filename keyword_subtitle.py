import os
import re
import sys
import json
import subprocess
import pysubs2

# 1. 讀取 GUI 設定檔
config_file = "temp_config.json" if os.path.exists("temp_config.json") else "gui_config.json"

config = {
    "font_size": 62,
    "en_font_size": 34,
    "margin_v": 480,
    "font_name": "微軟正黑體",
    "enable_english": True,
    "remove_spaces": True,
}

if os.path.exists(config_file):
    try:
        with open(config_file, "r", encoding="utf-8") as f:
            cfg_data = json.load(f)
            config["font_size"] = int(cfg_data.get("font_size", 62))
            config["en_font_size"] = int(cfg_data.get("en_font_size", 34))
            config["margin_v"] = int(cfg_data.get("margin_v", 480))
            config["font_name"] = cfg_data.get("font_name", "微軟正黑體")
            config["enable_english"] = cfg_data.get("enable_english", True)
            config["remove_spaces"] = cfg_data.get("remove_spaces", True)
    except Exception as e:
        print(f"⚠️ 讀取 GUI 設定檔失敗: {e}")

# 2. 讀取字典檔關鍵字，自動組出 Whisper initial_prompt
keywords_list = []
typo_map = {}
if os.path.exists("dictionary.json"):
    try:
        with open("dictionary.json", "r", encoding="utf-8") as f:
            dict_data = json.load(f)
            keywords_list = dict_data.get("keywords", [])
            typo_map = dict_data.get("typo_map", {})
    except Exception as e:
        print(f"⚠️ 讀取 dictionary.json 失敗（將略過關鍵字/錯字字典）: {e}")

if keywords_list:
    prompt_str = "以下是繁體中文口播影片，內容可能包含專有名詞：" + "、".join(keywords_list) + "。"
else:
    prompt_str = "以下是繁體中文口播影片。"


def fix_typos(text: str) -> str:
    for wrong, right in typo_map.items():
        text = text.replace(wrong, right)
    return text


# 3. Whisper 辨識（--word_timestamps True + json 輸出，拿到逐字時間戳）
input_json = "edited.json"
if not os.path.exists(input_json):
    print("🎙️ 正在執行 Whisper AI 語音辨識（含逐字時間戳）...")
    python_exe = sys.executable
    whisper_cmd = (
        f'"{python_exe}" -m whisper edited.mp4 --language Chinese --model medium '
        f'--output_format json --word_timestamps True '
        f'--condition_on_previous_text False --no_speech_threshold 0.6 '
        f'--initial_prompt "{prompt_str}"'
    )
    res = subprocess.run(whisper_cmd, shell=True)
    if res.returncode != 0 or not os.path.exists(input_json):
        print("❌ Whisper 語音辨識失敗，請檢查環境設定！")
        sys.exit(1)

with open(input_json, "r", encoding="utf-8") as f:
    whisper_data = json.load(f)


# ---------------------------------------------------------------
# 4. 把每個 segment 的逐字清單整理出來，並「去除重複咬字」
# ---------------------------------------------------------------
def dedupe_words(words):
    """相鄰兩個字文字相同、且時間幾乎沒有間隔（或重疊）時，視為重複咬字，合併成一個"""
    cleaned = []
    for w in words:
        # 🟢 修正：將時間間隔縮小到 0.05 秒，避免口播重複字（如：這個多吃、這個少吃）被誤刪
        if cleaned and cleaned[-1]["text"] == w["text"] and (w["start"] - cleaned[-1]["end"]) < 0.05:
            cleaned[-1]["end"] = w["end"]  # 合併：把結束時間延到重複那個字結束
            continue
        cleaned.append(dict(w))
    return cleaned


segments_words = []  # 每個元素是一個 segment 的逐字清單

for seg in whisper_data.get("segments", []):
    seg_words = []
    for w in seg.get("words", []):
        text = w.get("word", "").strip()
        if not text:
            continue
        if config["remove_spaces"]:
            text = text.replace(" ", "")
        seg_words.append({"text": text, "start": w["start"], "end": w["end"]})

    seg_words = dedupe_words(seg_words)
    if seg_words:
        segments_words.append(seg_words)


# ---------------------------------------------------------------
# 5. 分句邏輯：先用 Whisper 自己判斷出的 segment 當作「一定要斷開」的邊界，
#    段落太長才在裡面二次切（依字數上限或句中停頓），
#    另外只要出現句子的標點符號就強制斷句 —— 這樣每句字幕才會是完整、
#    長度適中的一句話，不會累積成一長串文字才一次跳出來。
# ---------------------------------------------------------------
MAX_CHARS_PER_GROUP = 12
MAX_PAUSE = 0.6  # 秒；segment 內部超過這個停頓也視為新的一句
BREAK_PUNCT = "。！？，、,.!?"  # 只要唸到標點符號就自然斷句

groups = []
for seg_words in segments_words:
    current, current_len, prev_end = [], 0, None
    for w in seg_words:
        gap = (w["start"] - prev_end) if prev_end is not None else 0
        if current and (current_len + len(w["text"]) > MAX_CHARS_PER_GROUP or gap > MAX_PAUSE):
            groups.append(current)
            current, current_len = [], 0
        current.append(w)
        current_len += len(w["text"])
        prev_end = w["end"]
        # 🟢 遇到標點（一句話的自然結尾）就直接斷句，
        #    避免多句話擠在一起、畫面上突然跳出一長串文字
        if current_len >= 2 and any(ch in BREAK_PUNCT for ch in w["text"]):
            groups.append(current)
            current, current_len, prev_end = [], 0, None
    if current:
        groups.append(current)


# ---------------------------------------------------------------
# 6. 橋接段落間的小空隙（加入最大停留時間限制，防單字卡住）
# ---------------------------------------------------------------
BRIDGE_GAP_MAX = 0.5   # 秒；小於這個間隔的空隙直接補滿
MIN_DURATION = 0.8     # 秒；每句字幕至少留在畫面上這麼久
MAX_DURATION = 2.5     # 🟢 單句字幕最長停留時間，避免只有 1~2 個字卻停留在畫面上不消失

for i, group in enumerate(groups):
    group_start = group[0]["start"]
    group_end = group[-1]["end"]

    if i + 1 < len(groups):
        next_start = groups[i + 1][0]["start"]
        gap = next_start - group_end
        if 0 < gap <= BRIDGE_GAP_MAX:
            group_end = next_start  # 橋接：延伸到下一句開始，畫面不留白
        elif group_end - group_start < MIN_DURATION:
            group_end = min(group_start + MIN_DURATION, next_start)
    else:
        if group_end - group_start < MIN_DURATION:
            group_end = group_start + MIN_DURATION

    # 🟢 防呆機制：如果字數很少 (<=3 個字) 但時間被拉得太長，強制限制最大顯示時間
    group_text = "".join(w["text"] for w in group)
    if (group_end - group_start) > MAX_DURATION and len(group_text) <= 3:
        group_end = group_start + MAX_DURATION

    group[0]["_display_start"] = group_start
    group[-1]["_display_end"] = group_end


# ---------------------------------------------------------------
# 6.5 錯字校對關卡：跳出一個視窗，每一句都是獨立的輸入框，
#     使用者只需要修改文字內容本身，不需要維護任何編號或行數，
#     順序、對應關係都是由介面直接固定住，改完按確認才會繼續翻譯、燒字幕。
# ---------------------------------------------------------------
review_texts = []
for group in groups:
    raw_text = "".join(w["text"] for w in group)
    review_texts.append(fix_typos(raw_text))

# 🟢 校對視窗回傳的不再是「跟 groups 一一對應的文字陣列」，
#    而是「合併後的最終清單」，每個元素都是一句獨立的字幕：
#    {"text": 文字, "start": 開始秒數, "end": 結束秒數}
# 這樣使用者在視窗裡把兩句合併成一句，也可以正確反映到最後輸出的字幕上。


def format_ts(seconds: float) -> str:
    """把秒數轉成 mm:ss.s，方便在校對視窗顯示每句對應的時間點"""
    m = int(seconds // 60)
    s = seconds - m * 60
    return f"{m:02d}:{s:04.1f}"


def review_with_gui(texts, groups_):
    """跳出視窗，逐句顯示「時間軸 + 可編輯文字框」，
    每一句都可以：① 直接修改文字內容 ② 跟下一句合併成一句 ③ 從游標位置分割成兩句 ④ 復原上一步操作。
    按下確認才會回傳最終結果並繼續往下跑。
    """
    import tkinter as tk
    import copy

    # 內部用一個 list 保存目前的「最終項目」狀態，每項是 {"text", "start", "end"}
    items = [
        {"text": t, "start": g[0]["_display_start"], "end": g[-1]["_display_end"]}
        for t, g in zip(texts, groups_)
    ]
    result = {"items": items}
    history = []  # 每次合併/分割前，把當時的 items 存一份快照進來，供「復原上一步」使用

    root = tk.Tk()
    root.title("字幕校對 - 確認或修改文字後請按下方按鈕")
    root.geometry("960x640")

    tk.Label(
        root,
        text="直接在輸入框裡修改文字即可。🔗 = 跟下一句合併成一句；✂️ = 把游標所在位置切成兩句\n"
             "（先點一下文字框把游標移到想切開的地方，再按 ✂️）。改壞了可以按「↩️ 復原上一步」。\n"
             "改完按下面的「確認」按鈕才會繼續翻譯英文、產生字幕。",
        justify="left", anchor="w", padx=12, pady=10
    ).pack(fill="x")

    container = tk.Frame(root)
    container.pack(fill="both", expand=True, padx=12, pady=4)

    canvas = tk.Canvas(container, borderwidth=0, highlightthickness=0)
    scrollbar = tk.Scrollbar(container, orient="vertical", command=canvas.yview)
    scroll_frame = tk.Frame(canvas)

    scroll_frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.create_window((0, 0), window=scroll_frame, anchor="nw")
    canvas.configure(yscrollcommand=scrollbar.set)
    canvas.pack(side="left", fill="both", expand=True)
    scrollbar.pack(side="right", fill="y")

    def _on_mousewheel(event):
        canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
    canvas.bind_all("<MouseWheel>", _on_mousewheel)

    entry_vars = []      # 目前畫面上每一列對應的 StringVar，跟 items 保持同樣順序/長度
    entry_widgets = []   # 對應的 Entry 元件本身，分割時要讀取目前游標位置
    undo_btn_ref = {}

    def sync_vars_into_items():
        """把畫面上目前輸入框裡的文字寫回 items（在合併/分割/確認之前都要先做這步）"""
        for it, var in zip(items, entry_vars):
            it["text"] = var.get()

    def refresh_undo_state():
        if "btn" in undo_btn_ref:
            undo_btn_ref["btn"].config(state="normal" if history else "disabled")

    def render():
        for w in scroll_frame.winfo_children():
            w.destroy()
        entry_vars.clear()
        entry_widgets.clear()

        for i, it in enumerate(items):
            time_label = f"{format_ts(it['start'])} ~ {format_ts(it['end'])}"

            row = tk.Frame(scroll_frame)
            row.pack(fill="x", pady=3, padx=2)

            tk.Label(row, text=f"{i + 1:03d}", width=4, fg="#999999").pack(side="left")
            tk.Label(row, text=time_label, width=13, fg="#4a90d9").pack(side="left")

            var = tk.StringVar(value=it["text"])
            entry = tk.Entry(row, textvariable=var, font=("Microsoft JhengHei", 11))
            entry.pack(side="left", fill="x", expand=True, padx=(4, 4))
            entry_vars.append(var)
            entry_widgets.append(entry)

            # 🔗 跟下一句合併：文字接起來、時間延伸到下一句結束，下一句從清單移除
            merge_btn = tk.Button(row, text="🔗合併下一句", width=10,
                                   command=lambda idx=i: on_merge(idx))
            merge_btn.pack(side="left", padx=2)
            if i == len(items) - 1:
                merge_btn.config(state="disabled")  # 最後一句沒有下一句可合併

            # ✂️ 從游標位置分割成兩句
            split_btn = tk.Button(row, text="✂️分割", width=7,
                                   command=lambda idx=i: on_split(idx))
            split_btn.pack(side="left", padx=2)

    def on_merge(idx):
        sync_vars_into_items()
        if idx + 1 >= len(items):
            return
        history.append(copy.deepcopy(items))  # 合併前先存快照，供復原使用
        cur, nxt = items[idx], items[idx + 1]
        cur["text"] = cur["text"] + nxt["text"]
        cur["end"] = nxt["end"]  # 時間延伸到下一句結束
        del items[idx + 1]
        render()
        refresh_undo_state()

    def on_split(idx):
        sync_vars_into_items()
        entry = entry_widgets[idx]
        pos = entry.index(tk.INSERT)  # 目前游標在這個輸入框裡的字元位置
        text = items[idx]["text"]

        if pos <= 0 or pos >= len(text):
            print(f"⚠️ 第 {idx + 1:03d} 句：請先點一下文字框、把游標移到句子中間想切開的地方，再按分割。")
            return

        history.append(copy.deepcopy(items))  # 分割前先存快照，供復原使用

        text1, text2 = text[:pos], text[pos:]
        start, end = items[idx]["start"], items[idx]["end"]
        duration = end - start
        # 依前後兩段文字的字數比例分配時間，比單純對半切更貼近實際講話節奏
        ratio = len(text1) / len(text) if text else 0.5
        mid_time = start + duration * ratio

        items[idx] = {"text": text1, "start": start, "end": mid_time}
        items.insert(idx + 1, {"text": text2, "start": mid_time, "end": end})
        render()
        refresh_undo_state()

    def on_undo():
        sync_vars_into_items()
        if not history:
            return
        items[:] = history.pop()
        render()
        refresh_undo_state()

    render()

    def on_confirm():
        sync_vars_into_items()
        result["items"] = items
        root.destroy()

    btn_frame = tk.Frame(root)
    btn_frame.pack(fill="x", pady=10)
    undo_btn_ref["btn"] = tk.Button(
        btn_frame, text="↩️ 復原上一步", command=on_undo, state="disabled",
        font=("Microsoft JhengHei", 11), padx=10, pady=8
    )
    undo_btn_ref["btn"].pack(side="left", padx=(0, 10))
    tk.Button(
        btn_frame, text="✅ 確認，開始翻譯並產生字幕", command=on_confirm,
        bg="#4a90d9", fg="white", font=("Microsoft JhengHei", 11, "bold"), padx=14, pady=8
    ).pack(side="left")

    # 按右上角關閉視窗，視同用目前畫面上的內容送出確認，不會讓程式卡住
    root.protocol("WM_DELETE_WINDOW", on_confirm)

    root.mainloop()
    return result["items"]


print("\n📝 正在開啟字幕校對視窗，請檢查有沒有錯字（也可以合併或分割句子）...")
try:
    final_items = review_with_gui(review_texts, groups)
    print("✅ 校對完成，開始翻譯英文並產生字幕...\n")
except Exception as e:
    # 🟢 保底機制：如果沒有圖形介面環境（例如遠端伺服器）導致視窗開不起來，
    #    改用文字檔的方式讓使用者校對。文字檔版本也支援合併/分割：
    #    - 想跟「上一句」合併：把這一行文字最前面加上 [合併]（合併後的文字＝上一句+這一句）
    #    - 想把這一句從第 N 個字切成兩句：在文字最前面加上 [分割:N]（例如 [分割:3] 代表從第3個字後面切開）
    print(f"⚠️ 無法開啟校對視窗（{e}），改用文字檔方式進行校對...")
    review_path = "字幕校對.txt"
    with open(review_path, "w", encoding="utf-8") as f:
        f.write("# 每一行前面的編號（如 0001|）請保留，只要改編號後面的文字就好。\n")
        f.write("# 想跟上一句合併：文字最前面加 [合併]。\n")
        f.write("# 想把這句從第N個字切開分成兩句：文字最前面加 [分割:N]，例如 [分割:3]。\n\n")
        for i, line in enumerate(review_texts):
            f.write(f"{i + 1:04d}| {line}\n")
    print(f"📝 已產生逐句校對檔：{os.path.abspath(review_path)}")
    print("👉 請檢查並修改，存檔後回來這個視窗按 Enter 繼續...")
    try:
        os.startfile(review_path)
    except Exception:
        print("（無法自動開啟檔案，請手動開啟上面路徑進行編輯）")
    input()

    final_texts = list(review_texts)
    line_pattern = re.compile(r"^\s*(\d{1,5})\s*\|\s?(.*)$")
    with open(review_path, "r", encoding="utf-8") as f:
        raw_lines = f.readlines()
    matched = {}
    for ln in raw_lines:
        m = line_pattern.match(ln.rstrip("\n"))
        if m:
            idx = int(m.group(1))
            if 1 <= idx <= len(review_texts):
                matched[idx] = m.group(2)
    for i in range(len(review_texts)):
        if (i + 1) in matched:
            final_texts[i] = matched[i + 1]

    # 把「文字陣列＋原始 groups 的時間」轉換成跟 GUI 版本一樣的 final_items 格式，
    # 依序處理 [分割:N] 再處理 [合併] 標記
    split_pattern = re.compile(r"^\[分割:(\d+)\](.*)$")
    raw_items = []
    for t, g in zip(final_texts, groups):
        start, end = g[0]["_display_start"], g[-1]["_display_end"]
        m = split_pattern.match(t.strip())
        if m:
            n = int(m.group(1))
            text = m.group(2)
            if 0 < n < len(text):
                text1, text2 = text[:n], text[n:]
                duration = end - start
                ratio = len(text1) / len(text) if text else 0.5
                mid_time = start + duration * ratio
                raw_items.append({"text": text1, "start": start, "end": mid_time})
                raw_items.append({"text": text2, "start": mid_time, "end": end})
                continue
            else:
                text = m.group(2)  # N 不合法就當作沒有分割標記，仍去掉標記本身
                raw_items.append({"text": text, "start": start, "end": end})
                continue
        raw_items.append({"text": t, "start": start, "end": end})

    final_items = []
    for it in raw_items:
        text = it["text"].strip()
        if text.startswith("[合併]") and final_items:
            final_items[-1]["text"] += text[len("[合併]"):]
            final_items[-1]["end"] = it["end"]
        else:
            final_items.append(it)

    print("✅ 校對完成，開始翻譯英文並產生字幕...\n")


# 5. ASS 樣式
new_subs = pysubs2.SSAFile()
new_subs.info["PlayResX"] = "1080"
new_subs.info["PlayResY"] = "1920"

zh_style = pysubs2.SSAStyle(
    fontname=config["font_name"], fontsize=config["font_size"], bold=True,
    primarycolor=pysubs2.Color(255, 255, 255),
    outlinecolor=pysubs2.Color(0, 0, 0, 0), outline=0,
    backcolor=pysubs2.Color(0, 0, 0, 150), shadow=3,
    alignment=2, marginl=80, marginr=80, marginv=config["margin_v"]
)

en_marginv = max(50, config["margin_v"] - 75)
en_style = pysubs2.SSAStyle(
    fontname="Arial", fontsize=config["en_font_size"], bold=True,
    primarycolor=pysubs2.Color(230, 230, 230),
    outlinecolor=pysubs2.Color(0, 0, 0, 0), outline=0,
    backcolor=pysubs2.Color(0, 0, 0, 150), shadow=2,
    alignment=2, marginl=80, marginr=80, marginv=en_marginv
)

new_subs.styles["ZH"] = zh_style
new_subs.styles["EN"] = en_style

# 給獨立輸出的 .srt 用：純文字、不含任何 ASS 特效標籤，方便匯入其他剪輯軟體或平台
# 🟢 中文、英文分開輸出成兩份獨立的 .srt 檔
srt_subs_zh = pysubs2.SSAFile()
srt_subs_en = pysubs2.SSAFile()

# 整句一次出現，只在句首觸發一次彈跳動畫（不逐字動畫）
SUB_POP = r"{\fad(80,80)\fscx112\fscy112\t(0,120,\fscx100\fscy100)}"

# 關鍵字高亮顏色（ASS 顏色格式為 &HBBGGRR&，這裡是黃色）
ACCENT_COLOR = r"{\c&H00FFFF&}"
RESET_COLOR = r"{\c&HFFFFFF&}"


def highlight_keywords(text: str) -> str:
    """比對 dictionary.json 的 keywords 陣列，命中的詞加上變色 tag"""
    if not keywords_list:
        return text
    for kw in sorted(keywords_list, key=len, reverse=True):
        if kw and kw in text:
            text = text.replace(kw, f"{ACCENT_COLOR}{kw}{RESET_COLOR}")
    return text


# 6. 離線翻譯（argos-translate）—— 一定要等錯字校對完成後才會執行到這裡
translate_offline = None
if config["enable_english"]:
    try:
        import argostranslate.translate as argos_translate

        installed_languages = argos_translate.get_installed_languages()
        from_lang = next((l for l in installed_languages if l.code == "zh"), None)
        to_lang = next((l for l in installed_languages if l.code == "en"), None)
        if from_lang and to_lang:
            translation_obj = from_lang.get_translation(to_lang)
            translate_offline = translation_obj.translate
        else:
            print("⚠️ 找不到已安裝的 zh→en 離線翻譯模型，本次將略過英文字幕。")
    except ImportError:
        print("⚠️ 尚未安裝 argostranslate，本次將略過英文字幕。")

# 7. 產生「整句出現 + 開頭彈跳一次」的中文字幕 + 整句英文字幕
# 🟢 中英文字幕使用同一個 final_items 項目的 start / end，
#    確保每一句中文跟它對應的英文翻譯永遠同時出現、同時消失。
#    final_items 已經是使用者在校對視窗合併過後的最終清單。
for item in final_items:
    display_start = item["start"]
    display_end = item["end"]

    # 🟢 已經是使用者校對過的文字，不再重新用原始辨識結果
    corrected_full_text = item["text"]
    display_text = highlight_keywords(corrected_full_text)

    new_subs.events.append(pysubs2.SSAEvent(
        start=int(display_start * 1000),
        end=int(display_end * 1000),
        text=f"{SUB_POP}{display_text}",
        style="ZH"
    ))

    en_text = None
    if translate_offline:
        try:
            en_text = translate_offline(corrected_full_text)
            if en_text and en_text.strip():
                if len(en_text) > 36 and " " in en_text:
                    words_en = en_text.split(" ")
                    mid = len(words_en) // 2
                    en_text = " ".join(words_en[:mid]) + r"\N" + " ".join(words_en[mid:])
                new_subs.events.append(pysubs2.SSAEvent(
                    start=int(display_start * 1000),
                    end=int(display_end * 1000),
                    text=f"{SUB_POP}{en_text}",
                    style="EN"
                ))
        except Exception:
            en_text = None

    # 分別收集中文、英文純文字版本給各自獨立輸出的 .srt（時間完全對齊）
    srt_subs_zh.events.append(pysubs2.SSAEvent(
        start=int(display_start * 1000),
        end=int(display_end * 1000),
        text=corrected_full_text
    ))
    if en_text and en_text.strip():
        srt_subs_en.events.append(pysubs2.SSAEvent(
            start=int(display_start * 1000),
            end=int(display_end * 1000),
            text=en_text.replace(r"\N", "\n")
        ))

new_subs.save("keyword.ass")
srt_subs_zh.save("keyword_zh.srt")
srt_subs_en.save("keyword_en.srt")
print("✅ 字幕 `keyword.ass` 已成功生成（整句彈跳、依語意/標點分句、中英文時間完全對齊）！")
print("✅ 純文字字幕已分別輸出：`keyword_zh.srt`（中文）、`keyword_en.srt`（英文），可直接匯入其他平台或剪輯軟體。")
