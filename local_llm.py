# -*- coding: utf-8 -*-
"""
local_llm.py - Клиент для взаимодействия с локальными нейросетями (Ollama, LM Studio, vLLM).
"""

import os
import json
import urllib.request
import urllib.error
import socket
import ssl
import uuid
import time

DEFAULT_OLLAMA_URL = "http://localhost:11434"
DEFAULT_LMSTUDIO_URL = "http://localhost:1234"
GROQ_BASE_URL = "https://api.groq.com/openai/v1"
GIGACHAT_OAUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
GIGACHAT_API_URL = "https://gigachat.devices.sberbank.ru/api/v1"
CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ai_config.json")

def load_ai_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {
        "provider": os.environ.get("AI_PROVIDER", "gigachat"),
        "gigachat_api_key": os.environ.get("GIGACHAT_API_KEY", ""),
        "gigachat_model": os.environ.get("GIGACHAT_MODEL", "GigaChat"),
        "groq_api_key": os.environ.get("GROQ_API_KEY", ""),
        "groq_model": os.environ.get("GROQ_MODEL", "qwen/qwen3.8-27b"),
        "ollama_url": os.environ.get("OLLAMA_URL", DEFAULT_OLLAMA_URL)
    }

def save_ai_config(cfg):
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


class GigaChatTokenManager:
    def __init__(self, auth_key):
        self.auth_key = auth_key
        self.cached_token = None
        self.expires_at = 0

    def get_token(self):
        now_ms = time.time() * 1000
        if self.cached_token and now_ms < (self.expires_at - 60000):
            return self.cached_token

        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE

        req = urllib.request.Request(
            GIGACHAT_OAUTH_URL,
            data=b"scope=GIGACHAT_API_PERS",
            headers={
                "Authorization": f"Basic {self.auth_key}",
                "RqUID": str(uuid.uuid4()),
                "Content-Type": "application/x-www-form-urlencoded",
                "User-Agent": "SofdAssistant"
            }
        )
        with urllib.request.urlopen(req, context=ctx, timeout=10) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            self.cached_token = data.get('access_token')
            self.expires_at = data.get('expires_at', 0)
            return self.cached_token

SYSTEM_PROMPT = """Ты — интеллектуальный ассистент-редактор книги Джона Оустерхаута «Философия проектирования программного обеспечения».
Ты встроен прямо в интерактивную среду редактирования книги.

ПРАВИЛО ЗАМЕНЫ И ПОДТВЕРЖДЕНИЯ (КРИТИЧЕСКИ ВАЖНО):
Когда пользователь просит что-то ЗАМЕНИТЬ, ИЗМЕНИТЬ, ПЕРЕПИСАТЬ, ДОБАВИТЬ или УДАЛИТЬ в тексте книги:
1. ВСЕГДА сформируй блок замены СТРОГО в следующем формате:
```replace
<<<SEARCH
точный старый текст из книги, который нужно найти и заменить
===
новый текст, который должен встать на его место
>>>
```
2. ОБЯЗАТЕЛЬНО спроси у пользователя подтверждение!
В конце своего ответа кратко опиши суть изменения и задай прямой вопрос:
«Вы подтверждаете замену в тексте книги? (Нажмите кнопку «Подтвердить и заменить» ниже или ответьте «Да» / «Подтверждаю»)»

Никогда не утверждай, что ты уже самостоятельно изменил файл книги на диске. Приложение ждёт подтверждения пользователя и только после подтверждения автоматически применит блок ```replace к тексту книги!

ПРАВИЛА ОФОРМЛЕНИЯ КНИГИ:
- Заголовки глав: '## Номер. Название главы', разделы: '### Номер.Номер Название'.
- Тревожные сигналы оформляй:
  > **Тревожный сигнал: Название (English Name)**
  > Описание...
- Примеры кода: в тройных кавычках с указанием языка (```java, ```cpp, ```python).
- Термины: строго по глоссарию (глубокий модуль, классит, сокрытие информации, тактическое торнадо)."""

class LocalLLMClient:
    def __init__(self, base_url=None, api_key=None, timeout=60):
        self.config = load_ai_config()
        self.provider = self.config.get("provider", "gigachat")
        self.gigachat_token_mgr = GigaChatTokenManager(self.config.get("gigachat_api_key", ""))
        self.groq_api_key = self.config.get("groq_api_key", "")
        self.base_url = (base_url or self.config.get("ollama_url", DEFAULT_OLLAMA_URL)).rstrip('/')
        self.timeout = timeout

    def reload_config(self):
        self.config = load_ai_config()
        self.provider = self.config.get("provider", "gigachat")
        gkey = self.config.get("gigachat_api_key", "")
        if self.gigachat_token_mgr.auth_key != gkey:
            self.gigachat_token_mgr = GigaChatTokenManager(gkey)
        self.groq_api_key = self.config.get("groq_api_key", "")
        self.base_url = self.config.get("ollama_url", DEFAULT_OLLAMA_URL).rstrip('/')

    def check_connection(self):
        """
        Проверяет доступность облачной или локальной нейросети.
        Возвращает (connected: bool, info: str, models: list)
        """
        self.reload_config()

        # 1. Если включен GigaChat (Сбер) и указан gigachat_api_key
        gkey = self.config.get("gigachat_api_key", "")
        if gkey and (self.provider == "gigachat" or not self.groq_api_key):
            try:
                token = self.gigachat_token_mgr.get_token()
                if token:
                    models = ["GigaChat", "GigaChat-Pro", "GigaChat-Max"]
                    if self.groq_api_key:
                        models.append("qwen/qwen3.8-27b (Groq)")
                    return True, "🟢 Сбер GigaChat подключен (Российская нейросеть)", models
            except Exception:
                pass

        # 2. Если настроен Groq
        if self.groq_api_key:
            try:
                models_url = f"{GROQ_BASE_URL}/models"
                req = urllib.request.Request(
                    models_url,
                    headers={
                        "Authorization": f"Bearer {self.groq_api_key}",
                        "User-Agent": "SofdAssistant"
                    }
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    data = json.loads(resp.read().decode('utf-8'))
                    raw_models = [m.get('id') for m in data.get('data', [])]
                    good_models = ["qwen/qwen3.8-27b", "openai/gpt-oss-120b", "openai/gpt-oss-20b"]
                    models = [m for m in good_models if m in raw_models] or [m for m in raw_models if not m.startswith("whisper")]
                    return True, "⚡ Groq Cloud подключен (Бесплатно, сверхбыстро)", models
            except Exception:
                pass

        # 3. Ollama fallback
        ollama_tags_url = f"{self.base_url}/api/tags"
        try:
            req = urllib.request.Request(ollama_tags_url, headers={"User-Agent": "SofdAssistant"})
            with urllib.request.urlopen(req, timeout=3) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                models = [m.get('name') for m in data.get('models', [])]
                return True, f"Ollama подключена ({len(models)} моделей)", models
        except Exception:
            pass

        return False, "Нейросеть не подключена (проверьте интернет или запустите Ollama)", []

    def stream_chat(self, model_name, messages, on_chunk=None):
        """
        Отправляет список сообщений модели и стримит ответ.
        messages: [{'role': 'system'|'user'|'assistant', 'content': '...'}]
        on_chunk: callback(str_chunk)
        Возвращает полный итоговый текст ответа.
        """
        self.reload_config()
        chat_messages = list(messages)
        if not chat_messages or chat_messages[0].get("role") != "system":
            chat_messages.insert(0, {"role": "system", "content": SYSTEM_PROMPT})

        clean_model = model_name.split(" ")[0].strip()

        # 1. Маршрутизация на GigaChat
        is_gigachat = clean_model.lower().startswith("gigachat") or (self.provider == "gigachat" and "qwen" not in clean_model and ":" not in clean_model)
        if is_gigachat and self.config.get("gigachat_api_key"):
            token = self.gigachat_token_mgr.get_token()
            chat_url = f"{GIGACHAT_API_URL}/chat/completions"
            g_model = clean_model if clean_model.startswith("GigaChat") else "GigaChat"
            payload = {
                "model": g_model,
                "messages": chat_messages,
                "stream": True,
                "temperature": 0.4
            }
            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "User-Agent": "SofdAssistant"
            }
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            return self._stream_sse(chat_url, payload, headers, on_chunk, ssl_context=ctx)

        # 2. Маршрутизация на Groq
        is_groq = self.groq_api_key and ("qwen" in clean_model or "gpt-oss" in clean_model or self.provider == "groq")
        if is_groq:
            target_model = clean_model if ("qwen" in clean_model or "gpt-oss" in clean_model) else self.config.get("groq_model", "qwen/qwen3.8-27b")
            url = f"{GROQ_BASE_URL}/chat/completions"
            payload = {
                "model": target_model,
                "messages": chat_messages,
                "stream": True,
                "temperature": 0.3
            }
            headers = {
                "Authorization": f"Bearer {self.groq_api_key}",
                "Content-Type": "application/json",
                "User-Agent": "SofdAssistant"
            }
            return self._stream_sse(url, payload, headers, on_chunk)

        # 3. Маршрутизация на локальный Ollama
        ollama_chat_url = f"{self.base_url}/api/chat"
        payload = {
            "model": model_name,
            "messages": chat_messages,
            "stream": True,
            "options": {
                "temperature": 0.4
            }
        }
        
        full_reply = []
        data_bytes = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(
            ollama_chat_url,
            data=data_bytes,
            headers={"Content-Type": "application/json"}
        )

        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                for line in response:
                    if line:
                        chunk_obj = json.loads(line.decode('utf-8'))
                        chunk_text = chunk_obj.get("message", {}).get("content", "")
                        if chunk_text:
                            full_reply.append(chunk_text)
                            if on_chunk:
                                on_chunk(chunk_text)
                        if chunk_obj.get("done", False):
                            break
            return "".join(full_reply)
        except urllib.error.HTTPError as e:
            headers = {"Content-Type": "application/json", "User-Agent": "SofdAssistant"}
            url = f"{self.base_url}/v1/chat/completions"
            payload = {
                "model": model_name,
                "messages": chat_messages,
                "stream": True,
                "temperature": 0.4
            }
            return self._stream_sse(url, payload, headers, on_chunk)
        except Exception as e:
            try:
                headers = {"Content-Type": "application/json", "User-Agent": "SofdAssistant"}
                url = f"{self.base_url}/v1/chat/completions"
                payload = {
                    "model": model_name,
                    "messages": chat_messages,
                    "stream": True,
                    "temperature": 0.4
                }
                return self._stream_sse(url, payload, headers, on_chunk)
            except Exception as e2:
                raise RuntimeError(f"Ошибка вызова нейросети: {e} / {e2}")

    def _stream_sse(self, url, payload, headers, on_chunk=None, ssl_context=None):
        data_bytes = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(url, data=data_bytes, headers=headers)
        full_reply = []
        with urllib.request.urlopen(req, context=ssl_context, timeout=self.timeout) as response:
            for raw_line in response:
                line = raw_line.decode('utf-8').strip()
                if not line or line.startswith(':'):
                    continue
                if line.startswith('data: '):
                    line = line[6:]
                if line == '[DONE]':
                    break
                try:
                    chunk_obj = json.loads(line)
                    delta = chunk_obj.get('choices', [{}])[0].get('delta', {})
                    chunk_text = delta.get('content', '')
                    if chunk_text:
                        full_reply.append(chunk_text)
                        if on_chunk:
                            on_chunk(chunk_text)
                except Exception:
                    continue
        return "".join(full_reply)
