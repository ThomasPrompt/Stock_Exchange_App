"""
Modular Bring-Your-Own-AI (BYO-AI) Service
==========================================
Allows users to connect their own preferred AI model (OpenAI, Anthropic Claude,
Google Gemini, or local free Ollama) or run completely standalone (0% external AI dependency).

Built using Python Standard Library (urllib.request) to ensure zero additional package requirements.
"""

import os
import json
import urllib.request
import urllib.error
from typing import Dict, Any, Optional

from app_paths import (
    atomic_write_json,
    ensure_user_data_file,
    get_ssl_context,
    get_user_data_dir,
)

CONFIG_FILE = ensure_user_data_file(
    "ai_config.json",
    bundled_rel_parts=("ai_config.json",),
    default_data={
        "provider": "none",
        "openai_api_key": "",
        "anthropic_api_key": "",
        "gemini_api_key": "",
        "ollama_base_url": "http://localhost:11434",
        "model_name": "",
    },
)

def load_ai_config() -> Dict[str, Any]:
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"[AI Config] Error loading config: {e}")
    return {
        "provider": "none",
        "openai_api_key": os.getenv("OPENAI_API_KEY", ""),
        "anthropic_api_key": os.getenv("ANTHROPIC_API_KEY", ""),
        "gemini_api_key": os.getenv("GEMINI_API_KEY", ""),
        "ollama_base_url": os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
        "model_name": ""
    }

def save_ai_config(cfg: Dict[str, Any]) -> bool:
    try:
        existing = load_ai_config()
        merged = dict(existing)
        if "provider" in cfg:
            merged["provider"] = str(cfg.get("provider") or "none").strip().lower()
        if "model_name" in cfg:
            merged["model_name"] = str(cfg.get("model_name") or "").strip()
        if "ollama_base_url" in cfg:
            merged["ollama_base_url"] = (
                str(cfg.get("ollama_base_url") or "http://localhost:11434").strip()
                or "http://localhost:11434"
            )
        for key_field in ("openai_api_key", "anthropic_api_key", "gemini_api_key"):
            if key_field in cfg:
                val = str(cfg.get(key_field) or "").strip()
                # Preserve existing stored key if UI sent sentinel "__KEEP__"
                if val != "__KEEP__":
                    merged[key_field] = val
        atomic_write_json(CONFIG_FILE, merged)
        return True
    except Exception as e:
        print(f"[AI Config] Error saving config: {e}")
        return False


def get_ai_config_public() -> Dict[str, Any]:
    """Return safe AI config metadata for the in-app settings UI without leaking raw secret keys."""
    cfg = load_ai_config()

    def _mask(secret: str) -> str:
        s = (secret or "").strip()
        if not s:
            return ""
        if len(s) <= 8:
            return "••••••••"
        return f"{s[:4]}••••{s[-4:]}"

    return {
        "provider": cfg.get("provider", "none"),
        "model_name": cfg.get("model_name", ""),
        "ollama_base_url": cfg.get("ollama_base_url", "http://localhost:11434"),
        "has_openai_key": bool((cfg.get("openai_api_key") or "").strip()),
        "has_anthropic_key": bool((cfg.get("anthropic_api_key") or "").strip()),
        "has_gemini_key": bool((cfg.get("gemini_api_key") or "").strip()),
        "openai_key_masked": _mask(cfg.get("openai_api_key", "")),
        "anthropic_key_masked": _mask(cfg.get("anthropic_api_key", "")),
        "gemini_key_masked": _mask(cfg.get("gemini_api_key", "")),
        "data_dir": get_user_data_dir(),
    }

def get_ai_status() -> Dict[str, Any]:
    cfg = load_ai_config()
    provider = cfg.get("provider", "none").lower()
    
    # Check environment variable fallbacks
    has_key = False
    active_model = cfg.get("model_name") or ""
    
    if provider == "openai":
        has_key = bool(cfg.get("openai_api_key") or os.getenv("OPENAI_API_KEY"))
        if not active_model: active_model = "gpt-4o-mini"
    elif provider == "anthropic":
        has_key = bool(cfg.get("anthropic_api_key") or os.getenv("ANTHROPIC_API_KEY"))
        if not active_model: active_model = "claude-3-5-sonnet-latest"
    elif provider == "gemini":
        has_key = bool(cfg.get("gemini_api_key") or os.getenv("GEMINI_API_KEY"))
        if not active_model: active_model = "gemini-1.5-flash"
    elif provider == "ollama":
        has_key = True
        if not active_model: active_model = "llama3:latest"
    else:
        provider = "none"
        active_model = "מודל מובנה עצמאי (חינם - מתמטיקה טהורה)"
    
    return {
        "provider": provider,
        "is_connected": (provider != "none" and has_key),
        "model_name": active_model,
        "display_name": {
            "none": "מודל מובנה עצמאי (ללא תלות ב-AI)",
            "openai": f"OpenAI ({active_model})",
            "anthropic": f"Anthropic Claude ({active_model})",
            "gemini": f"Google Gemini ({active_model})",
            "ollama": f"Ollama Local ({active_model})"
        }.get(provider, "מודל מובנה עצמאי")
    }

def call_openai(prompt: str, api_key: str, model: str = "gpt-4o-mini") -> str:
    url = "https://api.openai.com/v1/chat/completions"
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}"
    }
    payload = {
        "model": model or "gpt-4o-mini",
        "messages": [
            {"role": "system", "content": "אתה אנליסט מוסדי בכיר הפועל על פי עקרונות מארק מינרוויני, תומס בולקובסקי וקריסטיאן קולמאגי. ספק ניתוח חד, ענייני, וממוקד סיכונים בעברית."},
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.3
    }
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=20, context=get_ssl_context()) as resp:
        res = json.loads(resp.read().decode("utf-8"))
        return res["choices"][0]["message"]["content"]

def call_anthropic(prompt: str, api_key: str, model: str = "claude-3-5-sonnet-latest") -> str:
    url = "https://api.anthropic.com/v1/messages"
    headers = {
        "Content-Type": "application/json",
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01"
    }
    payload = {
        "model": model or "claude-3-5-sonnet-latest",
        "max_tokens": 1000,
        "messages": [
            {"role": "user", "content": prompt}
        ]
    }
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=20, context=get_ssl_context()) as resp:
        res = json.loads(resp.read().decode("utf-8"))
        return res["content"][0]["text"]

def call_gemini(prompt: str, api_key: str, model: str = "gemini-1.5-flash") -> str:
    m = model or "gemini-1.5-flash"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={api_key}"
    headers = {"Content-Type": "application/json"}
    payload = {
        "contents": [{"parts": [{"text": prompt}]}]
    }
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=20, context=get_ssl_context()) as resp:
        res = json.loads(resp.read().decode("utf-8"))
        return res["candidates"][0]["content"]["parts"][0]["text"]

def call_ollama(prompt: str, base_url: str = "http://localhost:11434", model: str = "llama3") -> str:
    url = f"{base_url.rstrip('/')}/api/generate"
    headers = {"Content-Type": "application/json"}
    payload = {
        "model": model or "llama3",
        "prompt": prompt,
        "stream": False
    }
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    ssl_ctx = get_ssl_context() if url.lower().startswith("https://") else None
    with urllib.request.urlopen(req, timeout=30, context=ssl_ctx) as resp:
        res = json.loads(resp.read().decode("utf-8"))
        return res.get("response", "")

def generate_ai_second_opinion(ticker: str, data: Dict[str, Any]) -> Dict[str, Any]:
    cfg = load_ai_config()
    provider = cfg.get("provider", "none").lower()
    
    if provider == "none":
        return {
            "has_ai": False,
            "provider": "none",
            "message": "המערכת פועלת במצב עצמאי מקומי ללא מודל חיצוני. הניתוח מבוסס 100% על המודלים המתמטיים של מינרוויני ובולקובסקי."
        }
    
    # Build concise Investment Committee prompt (Bull vs. Bear Red Team -> CIO)
    master = data.get("master_decision", {})
    tech = data.get("technical_summary", {})
    mc = data.get("monte_carlo", {})
    ic = data.get("investment_committee", {})
    bull_txt = " | ".join((ic.get("bull_case") or [])[:3])
    bear_txt = " | ".join((ic.get("bear_case") or [])[:3])
    mem_txt = (ic.get("memory_recall") or {}).get("ticker_history_note") or "ללא היסטוריית עסקאות קודמות במניה זו"

    prompt = f"""
אתה יושב-ראש ועדת ההשקעות (CIO) ב"קרן גידור של אדם אחד". נתח את מניית {ticker} בשיטת קופיילוט (ללא הזיות, על בסיס הנתונים הבאים בלבד):
- מחיר נוכחי: ${tech.get('price')} | החלטת מנוע: {master.get('action')} (ציון {master.get('composite_score')})
- מרחק מ-SMA 150: {tech.get('dist_from_sma_150_pct'):+.1f}% | RVOL: {tech.get('rvol')}x
- סטופ: ${master.get('stop_loss')} (-{master.get('risk_pct')}%) | TP1: ${master.get('take_profit_1')} (+{master.get('tp1_gain_pct')}%) | TP2: ${master.get('take_profit_2')} (+{master.get('tp2_gain_pct')}%)
- מונטה קרלו: {mc.get('target_win_pct', 0)}% הגעה ל-TP1
- תיק השוורים (Bull Case): {bull_txt}
- מתקפת הצוות האדום (Red Team Bear Case): {bear_txt}
- זיכרון ארגוני של הקרן: {mem_txt}
- מגבלות ברוקר: עמלת $8 לכל פקודה + 25% מס רווחי הון במקור.

ספק פרוטוקול ועדת השקעות קצר, חד וישיר בעברית (3 סעיפים קצרים):
1. האם הטיעון השוורי גובר על מתקפת הצוות האדום?
2. תרחיש Pre-Mortem — מה עלול להפיל את העסקה?
3. פסיקת CIO סופית (כניסה / חצי מנה / המתנה / דחייה).
"""
    try:
        if provider == "openai":
            key = cfg.get("openai_api_key") or os.getenv("OPENAI_API_KEY")
            if not key: raise ValueError("חסר מפתח API של OpenAI ב-ai_config.json")
            text = call_openai(prompt, key, cfg.get("model_name"))
        elif provider == "anthropic":
            key = cfg.get("anthropic_api_key") or os.getenv("ANTHROPIC_API_KEY")
            if not key: raise ValueError("חסר מפתח API של Anthropic ב-ai_config.json")
            text = call_anthropic(prompt, key, cfg.get("model_name"))
        elif provider == "gemini":
            key = cfg.get("gemini_api_key") or os.getenv("GEMINI_API_KEY")
            if not key: raise ValueError("חסר מפתח API של Google Gemini ב-ai_config.json")
            text = call_gemini(prompt, key, cfg.get("model_name"))
        elif provider == "ollama":
            base = cfg.get("ollama_base_url") or "http://localhost:11434"
            text = call_ollama(prompt, base, cfg.get("model_name") or "llama3")
        else:
            text = "ספק AI לא נתמך."

        return {
            "has_ai": True,
            "provider": provider,
            "model": cfg.get("model_name"),
            "opinion": text
        }
    except Exception as e:
        return {
            "has_ai": False,
            "provider": provider,
            "error": str(e),
            "message": f"שגיאה בהפעלת מודל {provider}: {str(e)}"
        }
