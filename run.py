import os
import json
import subprocess
import sys
import shutil

# 1. 優先讀取測試模式檔 (temp_config.json)，沒有的話才讀取正式設定檔 (gui_config.json)
config_file = "temp_config.json" if os.path.exists("temp_config.json") else "gui_config.json"

config = {
    "font_size": "62",
    "en_font_size": "34",
    "margin_v": "480",
    "audio_gate": "8%",
    "margin_time": "0.15s",
    "font_name": "微軟正黑體",
    "enable_english": True,
    "remove_spaces": True,
    # 🟢 新增：影片畫質參數。crf 數字越小畫質越好、檔案越大，18~20 是社群平台常見的高畫質區間
    #    （預設不指定的話 ffmpeg 會用 23，疊字幕/貼圖後容易偏糊，所以這裡固定給比較高的畫質）。
    "video_crf": "18",
    "video_preset": "medium",  # 編碼速度與壓縮效率的取捨：ultrafast(快但檔案大)～veryslow(慢但檔案小)，medium 是均衡值
    # 🟢 rotate_video 已移除：不再需要手動勾選「順時針旋轉」，改成下面自動偵測。
}

if os.path.exists(config_file):
    try:
        with open(config_file, "r", encoding="utf-8") as f:
            config.update(json.load(f))
            print(f"[系統] 已載入設定檔: {config_file}")
    except Exception as e:
        print(f"⚠️ 載入設定檔失敗: {e}")

video_crf = str(config.get("video_crf", "18"))
video_preset = config.get("video_preset", "medium")

print(f"[除錯] 畫質 CRF: {video_crf} | 編碼速度: {video_preset}")

# 🟢 每支影片跑完後都要清掉的「單支影片暫存檔」，避免下一支誤用到上一支的殘留資料
PER_VIDEO_TEMP_FILES = [
    "edited.mp4", "edited.srt", "edited.txt", "edited.json",
    "keyword.ass", "keyword_zh.srt", "keyword_en.srt", "keyword.srt.bak", "字幕校對.txt",
    "output.wav", "word_timestamps.json"
]


def clean_temp_files(file_list, label):
    for temp_f in file_list:
        if os.path.exists(temp_f):
            try:
                os.remove(temp_f)
                print(f"[系統] {label}: 已清理 {temp_f}")
            except Exception as e:
                print(f"⚠️ 清理 {temp_f} 失敗: {e}")


# 2. 清理所有舊暫存檔 (徹底防止抓到舊字幕/舊時間戳)
clean_temp_files(PER_VIDEO_TEMP_FILES, "開始前")

# 3. 自動尋找輸入影片（🟢 抓出 input 資料夾內「全部」影片，而不是只抓第一支）
input_folder = "input"
output_folder = "output"
os.makedirs(input_folder, exist_ok=True)
os.makedirs(output_folder, exist_ok=True)

video_files = [f for f in os.listdir(input_folder) if f.lower().endswith(('.mp4', '.mov', '.mkv'))]

if not video_files:
    print("❌ input 資料夾內找不到影片檔案！請放入影片後再執行。")
    sys.exit(1)

total_videos = len(video_files)
print(f"🎬 偵測到 {total_videos} 支影片，將依序處理：")
for i, f in enumerate(video_files, 1):
    print(f"   {i}. {f}")


# ---------------------------------------------------------------
# 🟢 自動偵測影片旋轉：讀取影片檔案本身的旋轉中繼資料
#    手機拍攝時，如果拿反、拿橫的，鏡頭/感測器會自動把「該怎麼轉正才會正常」寫進影片檔案裡。
#    電腦上有時候看起來是橫的，其實是因為播放器沒讀這個中繼資料，畫面本身沒轉正。
#    這裡用 ffprobe 把它讀出來，自動決定要不要轉、要轉幾度，完全不用手動勾選。
# ---------------------------------------------------------------
def detect_rotation(video_path):
    """
    回傳「需要順時針旋轉幾度，畫面才會正常顯示」，只會是 0 / 90 / 180 / 270。
    涵蓋兩種常見的中繼資料格式：
    1. 舊式 tags:rotate（常見於較舊的匯出方式），數值本身就是順時針角度。
    2. 新式 side_data Display Matrix（現在主流手機都用這個），數值通常是負的，
       要轉成正的順時針角度需要取負號。
    讀不到中繼資料，或格式不認得，一律當作 0 度（不轉），不會影響原本沒問題的影片。
    """
    probe_cmd = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream_tags=rotate:stream_side_data=rotation",
        "-of", "json", video_path
    ]
    try:
        result = subprocess.run(probe_cmd, capture_output=True, text=True, check=True)
        info = json.loads(result.stdout)
        streams = info.get("streams", [])
        if not streams:
            return 0
        stream = streams[0]

        # 新式：Display Matrix 的 rotation 欄位
        for sd in stream.get("side_data_list", []):
            if "rotation" in sd:
                angle = -int(round(float(sd["rotation"])))
                return angle % 360

        # 舊式：tags.rotate
        tags = stream.get("tags", {})
        if "rotate" in tags:
            return int(tags["rotate"]) % 360
    except Exception as e:
        print(f"⚠️ 讀取影片旋轉中繼資料失敗，本次視為不需旋轉: {e}")
    return 0


def rotation_to_filter(angle):
    """
    把偵測到的順時針旋轉角度轉成對應的 ffmpeg -vf 濾鏡片段。
    回傳 (濾鏡字串或 None, 是否需要對調寬高)。
    """
    if angle == 90:
        return "transpose=1", True    # 順時針轉 90 度（常見：手機直拍卻被讀成橫的）
    elif angle == 180:
        return "hflip,vflip", False   # 上下顛倒（拿反了）
    elif angle == 270:
        return "transpose=2", True    # 逆時針轉 90 度（等於順時針轉 270 度）
    else:
        return None, False


def run_ffmpeg_with_audio_fallback(build_cmd):
    """
    🟢 執行 ffmpeg 指令，音訊優先用「直接複製」(最快、無音質損失)；
    如果來源音訊格式跟輸出容器不相容（常見於 .mkv 來源，例如 Opus/Vorbis 音軌）導致複製失敗，
    自動退回改用 AAC 重新編碼音訊，不會讓整支影片直接處理失敗。
    build_cmd(audio_args) 會回傳一份完整的 ffmpeg 指令 list。
    """
    try:
        subprocess.run(build_cmd(["-c:a", "copy"]), check=True)
    except subprocess.CalledProcessError:
        print("⚠️ 音訊直接複製失敗（來源音訊格式可能跟 mp4 不相容），改用 AAC 重新編碼音訊...")
        subprocess.run(build_cmd(["-c:a", "aac", "-b:a", "192k"]), check=True)


# 🟢 記錄每支影片的處理結果，最後統一列出總結
results = []

# ==================================================================
# 🟢 主迴圈：依序處理 input 資料夾內的每一支影片
# ==================================================================
for idx, video_filename in enumerate(video_files, 1):
    print("\n" + "=" * 60)
    print(f"▶ 開始處理第 {idx}/{total_videos} 支影片：{video_filename}")
    print("=" * 60)

    input_video = os.path.join(input_folder, video_filename)
    video_name = os.path.splitext(video_filename)[0]

    # 🟢 四個最終產出物的路徑（僅去空白影片 / 中文字幕 / 英文字幕 / 完整影片）
    cut_only_path = os.path.join(output_folder, f"{video_name}_去空白版.mp4")
    full_output_path = os.path.join(output_folder, f"{video_name}_完整影片.mp4")
    srt_zh_output_path = os.path.join(output_folder, f"{video_name}_中文.srt")
    srt_en_output_path = os.path.join(output_folder, f"{video_name}_英文.srt")

    try:
        detected_angle = detect_rotation(input_video)
        rotate_filter, dims_swapped = rotation_to_filter(detected_angle)

        if rotate_filter:
            print(f"[偵測] 🟢 偵測到影片旋轉中繼資料：需順時針校正 {detected_angle} 度，將自動套用 {rotate_filter}")
        else:
            print("[偵測] ⚪ 未偵測到需要校正的旋轉中繼資料，維持原樣。")

        # 4. 步驟一：Auto-Editor 無聲自動剪輯 (加入 --no-open 防止播放器自動彈出)
        print("[剪輯] 開始執行 Auto-Editor 無聲剪輯...")
        audio_gate = config.get("audio_gate", "8%")
        margin_time = config.get("margin_time", "0.15s")

        cmd_ae = [
            "auto-editor", input_video,
            "--edit", f"audio:{audio_gate}",
            "--margin", margin_time,
            "--output", "edited.mp4",
            "--no-open"
        ]
        subprocess.run(cmd_ae, check=True)

        # 5. 🟢 先輸出一份「僅去空白、尚未壓字幕」的版本，供四項產出物之一使用
        #    （不需要旋轉的情況下直接複製檔案，完全不重新編碼，畫質零損失、速度最快）
        print("[輸出] 正在輸出「僅去空白」版本...")
        if rotate_filter:
            def _build_cut_cmd(audio_args, _rotate_filter=rotate_filter, _cut_only_path=cut_only_path):
                return [
                    "ffmpeg", "-y", "-nostdin",
                    "-i", "edited.mp4",
                    "-vf", _rotate_filter,
                    "-metadata:s:v:0", "rotate=0",  # 已經實際轉正畫面了，清掉舊的旋轉標記避免播放器又轉一次
                    "-c:v", "libx264", "-crf", video_crf, "-preset", video_preset,
                ] + audio_args + [_cut_only_path]

            run_ffmpeg_with_audio_fallback(_build_cut_cmd)
        else:
            shutil.copy("edited.mp4", cut_only_path)
        print(f"📼 已輸出「僅去空白」版本：{cut_only_path}")

        # 6. 步驟二：執行字幕產生腳本 (keyword_subtitle.py)
        #    此腳本內會先暫停，等使用者確認/修改錯字後才會繼續翻譯英文
        print(f"[字幕] 開始辨識語音並生成字幕（第 {idx}/{total_videos} 支，過程中會暫停請你確認錯字）...")
        subprocess.run([sys.executable, "keyword_subtitle.py"], check=True)

        # 7. 🟢 輸出獨立的中文、英文 .srt 字幕檔（兩項產出物）
        if os.path.exists("keyword_zh.srt"):
            shutil.copy("keyword_zh.srt", srt_zh_output_path)
            print(f"📝 已輸出中文字幕檔：{srt_zh_output_path}")
        else:
            print("⚠️ 找不到 keyword_zh.srt，中文字幕檔這次沒有產生。")

        if os.path.exists("keyword_en.srt"):
            shutil.copy("keyword_en.srt", srt_en_output_path)
            print(f"📝 已輸出英文字幕檔：{srt_en_output_path}")
        else:
            print("⚠️ 找不到 keyword_en.srt，英文字幕檔這次沒有產生（可能未啟用英文翻譯）。")

        # 8. 步驟三：FFmpeg 壓製影片、字幕（四項產出物之一）
        print("[壓製] 正在壓製最終完整影片...")
        sub_file = "keyword.ass"
        sub_path_escaped = sub_file.replace(":", "\\:").replace("\\", "/")

        if rotate_filter:
            base_vf = f"{rotate_filter},subtitles='{sub_path_escaped}'"
            print(f"[壓製] 🟢 套用自動偵測到的旋轉校正 ({rotate_filter})...")
        else:
            base_vf = f"subtitles='{sub_path_escaped}'"
            print("[壓製] ⚪ 不需旋轉，保持原樣...")

        def _build_full_cmd(audio_args, _base_vf=base_vf, _rotate_filter=rotate_filter, _full_output_path=full_output_path):
            cmd = [
                "ffmpeg", "-y", "-nostdin",
                "-i", "edited.mp4",
                "-vf", _base_vf,
            ]
            if _rotate_filter:
                cmd += ["-metadata:s:v:0", "rotate=0"]
            cmd += [
                "-c:v", "libx264", "-crf", video_crf, "-preset", video_preset,
            ] + audio_args + [_full_output_path]
            return cmd

        run_ffmpeg_with_audio_fallback(_build_full_cmd)

        print(f"✅ 第 {idx}/{total_videos} 支影片處理完成：{video_filename}")
        results.append((video_filename, True, None))

    except Exception as e:
        print(f"❌ 第 {idx}/{total_videos} 支影片處理失敗：{video_filename}")
        print(f"   錯誤原因：{e}")
        results.append((video_filename, False, str(e)))

    finally:
        # 🟢 每支影片跑完（不論成功或失敗）都清一次暫存檔，避免污染下一支影片
        clean_temp_files(PER_VIDEO_TEMP_FILES, f"第 {idx} 支影片跑完後")

# ==================================================================
# 🟢 全部影片跑完後的總結
# ==================================================================
print("\n" + "=" * 60)
print(f"🎉 全部 {total_videos} 支影片處理完畢！")
print("=" * 60)
success_count = sum(1 for _, ok, _ in results if ok)
fail_count = total_videos - success_count
print(f"成功：{success_count} 支｜失敗：{fail_count} 支")
for filename, ok, err in results:
    if ok:
        print(f"   ✅ {filename}")
    else:
        print(f"   ❌ {filename}（原因：{err}）")

# 清理測試模式臨時檔
if os.path.exists("temp_config.json"):
    try:
        os.remove("temp_config.json")
        print("[系統] 已清理測試模式臨時檔")
    except Exception:
        pass

if fail_count > 0:
    sys.exit(1)
