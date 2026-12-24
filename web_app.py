import urllib.request
import urllib.parse
import urllib.error
import json
import os
import ssl
import time
import tempfile
import base64
import mimetypes
import gradio as gr

# ==========================================
# 1. APIキーの設定（★再度キーを入力してください）
# ==========================================
# os.getenv() を使って、Hugging Face の Secrets からキーを自動取得します
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip().replace('"', '')
FISH_AUDIO_API_KEY = os.getenv("FISH_AUDIO_API_KEY", "").strip().replace('"', '')
FISH_VOICE_ID = os.getenv("FISH_VOICE_ID", "").strip().replace('"', '')

# ==========================================
# 2. 初期設定
# ==========================================
gemini_url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.6-flash:generateContent"
fish_tts_url = "https://api.fish.audio/v1/tts"

# ★ 声質・速度の調整パラメータ（ここを変えるだけで微調整できます）
FISH_LATENCY = "normal"   # "normal"（品質優先） / "balanced"（標準） / "low"（最速）
FISH_TEMPERATURE = 0.6    # 0.0〜1.0（低いほど安定・落ち着いた声、高いほど抑揚豊か。標準0.7）

# ==========================================
# ▼ 新規追加：Googleフォーム設定（ご自身のIDに書き換えてください） ▼
# ==========================================
GOOGLE_FORM_URL = "https://docs.google.com/forms/d/e/1FAIpQLSeBw6WLsydkt64uYe69c6MJEUECH276jzBZWRbvijuaY4QFuQ/formResponse"
ENTRY_AI_TEXT = "entry.2062956169" # 「AIの回答」のID
ENTRY_FEEDBACK = "entry.1325197948" # 「違和感の内容」のID
# ==========================================

with open("knowledge.txt", "r", encoding="utf-8") as file:
    knowledge_text = file.read()

with open("knowledge.txt", "r", encoding="utf-8") as file:
    knowledge_text = file.read()

# ★ここから追加（共通の音声生成関数 ＆ あとから音声化ボタン用関数）
def generate_fish_audio(text):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    fish_data = {
        "text": text,
        "reference_id": FISH_VOICE_ID,
        "format": "mp3",
        "latency": FISH_LATENCY,
        "temperature": FISH_TEMPERATURE
    }
    fish_req_body = json.dumps(fish_data).encode('utf-8')
    fish_req = urllib.request.Request(fish_tts_url, data=fish_req_body, method='POST')
    fish_req.add_header('Authorization', f'Bearer {FISH_AUDIO_API_KEY}')
    fish_req.add_header('Content-Type', 'application/json')

    t_fish = time.time()
    with urllib.request.urlopen(fish_req, context=ctx, timeout=40) as f_response:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".mp3") as tmp:
            tmp.write(f_response.read())
            audio_path = tmp.name
    print(f"[計測] FishAudio完了: {time.time() - t_fish:.1f}秒 (文字数:{len(text)}字)", flush=True)
    return audio_path

def speak_last_reply(history):
    if not history:
        return None
    for msg in reversed(history):
        r = msg.get("role", "") if isinstance(msg, dict) else getattr(msg, "role", "")
        c = msg.get("content", "") if isinstance(msg, dict) else getattr(msg, "content", "")
        if r == "assistant" and isinstance(c, str) and c.strip() and not c.startswith("⚠️"):
            try:
                return generate_fish_audio(c)
            except Exception as e:
                print(f"[計測] FishAudio失敗(手動): {e}", flush=True)
                return None
    return None

# ==========================================
# 2. 音声生成の共通関数（自動生成・あとから音声化の両方で使用）
# ==========================================
def generate_fish_audio(text):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    fish_data = {
        "text": text,
        "reference_id": FISH_VOICE_ID,
        "format": "mp3",
        "latency": FISH_LATENCY,
        "temperature": FISH_TEMPERATURE
    }
    fish_req_body = json.dumps(fish_data).encode('utf-8')
    fish_req = urllib.request.Request(fish_tts_url, data=fish_req_body, method='POST')
    fish_req.add_header('Authorization', f'Bearer {FISH_AUDIO_API_KEY}')
    fish_req.add_header('Content-Type', 'application/json')

    t_fish = time.time()
    with urllib.request.urlopen(fish_req, context=ctx, timeout=40) as f_response:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".mp3") as tmp:
            tmp.write(f_response.read())
            audio_path = tmp.name
    print(f"[計測] FishAudio完了: {time.time() - t_fish:.1f}秒 (文字数:{len(text)}字)", flush=True)
    return audio_path

def speak_last_reply(history):
    if not history:
        return None
    for msg in reversed(history):
        r = msg.get("role", "") if isinstance(msg, dict) else getattr(msg, "role", "")
        c = msg.get("content", "") if isinstance(msg, dict) else getattr(msg, "content", "")
        if r == "assistant" and isinstance(c, str) and c.strip() and not c.startswith("⚠️"):
            try:
                return generate_fish_audio(c)
            except Exception as e:
                print(f"[計測] FishAudio失敗(手動): {e}", flush=True)
                return None
    return None

# ==========================================
# 3. チャットと音声生成の裏側処理（ストリーミング＋2段階音声再生）
# ==========================================
def chat_and_speak(user_message, history, use_web_search, enable_audio):
    history = history or []
    if not user_message:
        yield {"text": "", "files": []}, history, None
        return

    gemini_history = []

    # [A] 過去の履歴をGemini用に変換
    for msg in history:
        r = msg.get("role", "user") if isinstance(msg, dict) else getattr(msg, "role", "user")
        c = msg.get("content", "") if isinstance(msg, dict) else getattr(msg, "content", "")

        if isinstance(c, str) and c.strip() and not c.startswith("⚠️"):
            role = "user" if r == "user" else "model"
            gemini_history.append({"role": role, "parts": [{"text": str(c)}]})

    # ユーザー入力と添付ファイルを取り出す
    user_text = user_message.get("text", "")
    raw_files = user_message.get("files", [])

    files = []
    for f in raw_files:
        if isinstance(f, str):
            files.append(f)
        elif isinstance(f, dict) and "path" in f:
            files.append(f["path"])
        elif hasattr(f, "path"):
            files.append(f.path)

    if files and not user_text.strip():
        user_text = "添付ファイルを確認してください。"

    # [B] 今回のメッセージとファイルを準備
    current_parts = []
    for filepath in files:
        if not os.path.exists(filepath):
            continue
        try:
            mime_type, _ = mimetypes.guess_type(filepath)
            if not mime_type:
                mime_type = "application/octet-stream"
            with open(filepath, "rb") as f:
                b64_data = base64.b64encode(f.read()).decode('utf-8')
            current_parts.append({
                "inlineData": {
                    "mimeType": mime_type,
                    "data": b64_data
                }
            })
        except Exception:
            continue

    if user_text:
        current_parts.append({"text": user_text})

    if not current_parts:
        yield {"text": "", "files": []}, history, None
        return

    gemini_history.append({"role": "user", "parts": current_parts})

    # 送信直後にユーザーの発言と「思考中」を即座に画面へ反映
    for filepath in files:
        if os.path.exists(filepath):
            history.append({"role": "user", "content": gr.FileData(path=filepath)})
    history.append({"role": "user", "content": user_text})
    status_label = "🌐 最新情報を確認しながら考えています..." if use_web_search else "⏳ 考えています..."
    history.append({"role": "assistant", "content": status_label})
    yield {"text": "", "files": []}, history, None

    # [C] Geminiへストリーミング送信（3.8 medium → 3.6 medium 優先）
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    model_candidates = [
        "gemini-3.8-flash",
        "gemini-3.6-flash",
        "gemini-3.5-flash-lite",
        "gemini-2.5-flash",
    ]
    search_modes = (True, False) if use_web_search else (False,)

    reply_text = ""
    last_error_code = None
    last_error_detail = ""
    t_gemini_start = time.time()

    for model_name in model_candidates:
        target_url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:streamGenerateContent?alt=sse"

        for search_flag in search_modes:
            generation_config = {"maxOutputTokens": 2048}
            if model_name in ("gemini-3.8-flash", "gemini-3.6-flash"):
                generation_config["thinkingConfig"] = {"thinkingLevel": "medium"}

            gemini_data = {
                "system_instruction": {"parts": [{"text": knowledge_text}]},
                "contents": gemini_history,
                "generationConfig": generation_config
            }
            if search_flag:
                gemini_data["tools"] = [{"google_search": {}}]

            t_try = time.time()
            first_token_time = None
            stream_buf = ""

            try:
                req_body = json.dumps(gemini_data).encode('utf-8')
                req = urllib.request.Request(target_url, data=req_body, method='POST')
                req.add_header('Content-Type', 'application/json')
                req.add_header('x-goog-api-key', GEMINI_API_KEY)

                with urllib.request.urlopen(req, context=ctx, timeout=30) as response:
                    for raw_line in response:
                        line = raw_line.decode('utf-8', errors='ignore').strip()
                        if not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if not data_str or data_str == "[DONE]":
                            continue
                        try:
                            chunk_json = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue

                        candidates = chunk_json.get("candidates", [])
                        if not candidates:
                            continue
                        parts = candidates[0].get("content", {}).get("parts", [])
                        delta = "".join(
                            p.get("text", "") for p in parts
                            if "text" in p and not p.get("thought")
                        )
                        if delta:
                            if first_token_time is None:
                                first_token_time = time.time() - t_try
                            stream_buf += delta.replace("<", "＜").replace(">", "＞")
                            history[-1] = {"role": "assistant", "content": stream_buf}
                            yield gr.update(), history, gr.update()

                if stream_buf.strip():
                    reply_text = stream_buf
                    ttft_str = f"{first_token_time:.1f}秒" if first_token_time is not None else "-"
                    print(
                        f"[計測] Gemini成功: 初文字={ttft_str} / 完了={time.time() - t_try:.1f}秒 "
                        f"(総計:{time.time() - t_gemini_start:.1f}秒 / model={model_name} / search={search_flag})",
                        flush=True
                    )
                    break
            except urllib.error.HTTPError as e:
                last_error_code = e.code
                last_error_detail = e.read().decode('utf-8', errors='ignore')
                print(
                    f"[計測] Gemini失敗: {time.time() - t_try:.1f}秒 "
                    f"(HTTP {e.code} / model={model_name} / search={search_flag})",
                    flush=True
                )
                if e.code == 503:
                    break
                continue
            except Exception as e:
                last_error_code = "TIMEOUT/NET"
                last_error_detail = str(e)
                print(
                    f"[計測] Gemini例外: {time.time() - t_try:.1f}秒 "
                    f"({e} / model={model_name} / search={search_flag})",
                    flush=True
                )
                if stream_buf.strip():
                    reply_text = stream_buf
                    break
                break

        if reply_text:
            break

    # すべての予備モデルでも失敗した場合はエラー表示のみ（Fish Audioは呼ばない）
    if not reply_text:
        err_msg = f"⚠️ Gemini APIが現在すべて混雑・上限に達しています ({last_error_code})。\n【詳細】\n{last_error_detail}"
        history[-1] = {"role": "assistant", "content": err_msg}
        yield gr.update(), history, None
        return

    # 音声自動生成がOFFならここで終了（Fish Audioのトークン消費ゼロ）
    if not enable_audio:
        yield gr.update(), history, None
        return

    # [D] ストリーミング完了後、裏側でFish Audioの音声を生成し自動再生する
    try:
        audio_path = generate_fish_audio(reply_text)
    except Exception as e:
        print(f"[計測] FishAudio失敗: {e}", flush=True)
        audio_path = None
        history[-1] = {
            "role": "assistant",
            "content": reply_text + "\n\n*(※現在、音声APIが一時的に制限に達しているためテキストのみでお答えしています)*"
        }

    yield gr.update(), history, audio_path

# ==========================================
# 4. フィードバック送信処理
# ==========================================
def send_feedback(history, feedback_text):
    if not feedback_text:
        return "⚠️ 内容が入力されていません。", feedback_text
    if not history:
        return "⚠️ 会話履歴がありません。", feedback_text

    last_ai_message = "取得できませんでした"
    for msg in reversed(history):
        r = msg.get("role", "") if isinstance(msg, dict) else getattr(msg, "role", "")
        c = msg.get("content", "") if isinstance(msg, dict) else getattr(msg, "content", "")
        if r == "assistant" and isinstance(c, str):
            last_ai_message = c
            break

    data = {
        ENTRY_AI_TEXT: last_ai_message,
        ENTRY_FEEDBACK: feedback_text
    }
    data_encoded = urllib.parse.urlencode(data).encode('utf-8')
    req = urllib.request.Request(GOOGLE_FORM_URL, data=data_encoded, method='POST')

    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        with urllib.request.urlopen(req, context=ctx) as response:
            pass
    except Exception:
        pass

    return "✅ 報告を送信しました！ご協力ありがとうございます。", ""

# ==========================================
# 5. Web画面（UI）のレイアウト
# ==========================================
with gr.Blocks(title="佐竹教授 AIチャット") as demo:
    gr.Markdown("## 佐竹教授 AIチャットボット")
    gr.Markdown("※本アプリは佐竹隆幸氏の著書・研究知見に基づき視点を再現する対話モデルであり、ご本人の発言ではありません。思考を問い直す議論の触媒としてご活用ください。")

    chatbot = gr.Chatbot(label="会話", height=400)
    audio_output = gr.Audio(label="音声", autoplay=True, visible=True)

    with gr.Row():
        use_web_search = gr.Checkbox(
            label="🌐 最新情報をWeb検索する（時事問題・最新の話題を聞くときだけON）",
            value=False
        )
        enable_audio = gr.Checkbox(
            label="🔊 自動で音声生成する（OFFでテキストのみ）",
            value=False
        )
        speak_btn = gr.Button("🎧 直前の回答を音声で聴く", scale=1)

    msg = gr.MultimodalTextbox(label="", placeholder="質問やファイルを添付して送信...", interactive=True)

    with gr.Accordion("📝 AIの回答に違和感がある場合はこちら", open=False):
        gr.Markdown("直前の教授の回答で、事実誤認や不自然な口調があればお知らせください。")
        with gr.Row():
            feedback_msg = gr.Textbox(label="違和感の内容", placeholder="例：口調が若すぎる、〇〇という言葉はおかしい...など", scale=4)
            feedback_btn = gr.Button("報告を送信", scale=1)
        feedback_status = gr.Markdown("")

    msg.submit(
        chat_and_speak,
        inputs=[msg, chatbot, use_web_search, enable_audio],
        outputs=[msg, chatbot, audio_output]
    )

    speak_btn.click(
        speak_last_reply,
        inputs=[chatbot],
        outputs=[audio_output]
    )

    feedback_btn.click(
        send_feedback,
        inputs=[chatbot, feedback_msg],
        outputs=[feedback_status, feedback_msg]
    )

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 7860))
    demo.launch(server_name="0.0.0.0", server_port=port)
