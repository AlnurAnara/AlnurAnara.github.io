"""EVE's internet brain: NVIDIA (free), DeepSeek, Claude, ChatGPT or Gemini over Wi-Fi (or the local Ollama).

Pick one with LLM_PROVIDER in config.py:
    "auto"    -> the first key found in api_keys.py: NVIDIA, DeepSeek, Claude, ChatGPT, Gemini
    "nvidia"  -> free models on NVIDIA (key from https://build.nvidia.com, starts with "nvapi-")
    "deepseek"-> DeepSeek (key from https://platform.deepseek.com/api_keys)
    "claude"  -> Claude   (key from https://console.anthropic.com/settings/keys)
    "openai"  -> ChatGPT  (key from https://platform.openai.com/api-keys)
    "gemini"  -> Gemini   (key from https://aistudio.google.com/apikey)
    "ollama"  -> the local Qwen model on the Pi (no internet needed)

Put your key in api_keys.py, or set NVIDIA_API_KEY / DEEPSEEK_API_KEY / ANTHROPIC_API_KEY / OPENAI_API_KEY / GEMINI_API_KEY
in the shell.
Gemini is called through Google's OpenAI-compatible endpoint, so both clouds
use the same request format and no extra Python packages are needed.
"""
import json
import os
import re
import urllib.error
import urllib.request

import config

ENDPOINTS = {
    "nvidia": "https://integrate.api.nvidia.com/v1/chat/completions",
    "deepseek": "https://api.deepseek.com/chat/completions",
    "openai": "https://api.openai.com/v1/chat/completions",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
}
KEY_NAMES = {"nvidia": "NVIDIA_API_KEY", "deepseek": "DEEPSEEK_API_KEY", "claude": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY", "gemini": "GEMINI_API_KEY"}
CLAUDE_URL = "https://api.anthropic.com/v1/messages"
CLAUDE_API_VERSION = "2026-10-21"


class LLMError(Exception):
    """Something EVE should say out loud instead of crashing (no Wi-Fi, bad key...)."""
    def __init__(self, spoken, detail):
        super().__init__(detail)
        self.spoken = spoken


def provider():
    p = config.LLM_PROVIDER.lower()
    if p == "anthropic":
        p = "claude"
    if p == "auto":
        for name in ("nvidia", "deepseek", "claude", "openai", "gemini"):
            if _key(KEY_NAMES[name]):
                return name
        return "gemini"
    return p


def model_name(p=None):
    return {"nvidia": config.NVIDIA_MODEL, "deepseek": config.DEEPSEEK_MODEL, "claude": config.CLAUDE_MODEL, "openai": config.OPENAI_MODEL,
            "gemini": config.GEMINI_MODEL, "ollama": config.OLLAMA_MODEL}[p or provider()]


def api_key(p=None):
    return _key(KEY_NAMES[p or provider()])


def _key(name):
    key = os.environ.get(name, "")
    if not key:
        try:
            import api_keys
            key = getattr(api_keys, name, "")
        except ImportError:
            pass
    return key.strip()


def check_setup():
    """Return a problem description, or None if the provider looks usable."""
    p = provider()
    if p not in ("nvidia", "deepseek", "claude", "openai", "gemini", "ollama"):
        return f"LLM_PROVIDER must be auto, nvidia, deepseek, claude, openai, gemini or ollama (not '{config.LLM_PROVIDER}')"
    if p != "ollama" and not api_key():
        return (f"No {KEY_NAMES[p]}. Put it in api_keys.py or export {KEY_NAMES[p]}=... "
                "(EVE still answers from her own knowledge.txt)")
    return None


def _post(url, body, headers, timeout):
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def _ask_cloud(p, messages, max_tokens, timeout):
    body = {"model": model_name(p), "messages": messages}
    if p == "nvidia":
        # The model may think first, and thinking counts as tokens: allow more
        body["max_tokens"] = max(max_tokens, config.NVIDIA_MAX_TOKENS)
        if not config.NVIDIA_THINKING:
            # Ask the model to skip its thinking step (much faster). Models that
            # don't know this option answer 400, and we retry without it below.
            body["chat_template_kwargs"] = {"thinking": False, "enable_thinking": False}
    elif p == "deepseek":
        body["max_tokens"] = max_tokens              # deepseek-chat doesn't think first
    else:
        body["max_completion_tokens"] = max_tokens
    if config.LLM_REASONING_EFFORT and p not in ("nvidia", "deepseek"):
        # Thinking models (GPT-5, Gemini 2.5+) think before answering; keep it short
        # so the reply is fast and the thinking doesn't use up the token budget.
        body["reasoning_effort"] = config.LLM_REASONING_EFFORT
    headers = {"Authorization": f"Bearer {api_key(p)}"}
    try:
        reply = _post(ENDPOINTS[p], body, headers, timeout)
    except urllib.error.HTTPError as e:
        if e.code == 400 and ("reasoning_effort" in body or "chat_template_kwargs" in body):
            # Some models don't accept these options: try once without them
            body.pop("reasoning_effort", None)
            body.pop("chat_template_kwargs", None)
            reply = _post(ENDPOINTS[p], body, headers, timeout)
        else:
            raise
    choice = reply["choices"][0]
    # Thinking models put their reasoning in "reasoning_content" (ignored here) or
    # inside <think>...</think> in the answer: EVE only says the final answer.
    answer = choice.get("message", {}).get("content") or ""
    answer = re.sub(r"<think>.*?(</think>|$)", "", answer, flags=re.S).strip()
    return answer, choice.get("finish_reason") == "length"


def _ask_claude(messages, max_tokens, timeout):
    """Claude's Messages API: the system prompt is its own field, not a message."""
    body = {"model": config.CLAUDE_MODEL, "max_tokens": max_tokens,
            "system": messages[0]["content"], "messages": messages[1:]}
    if config.LLM_REASONING_EFFORT:
        # Claude thinks before answering; low effort keeps spoken replies fast
        body["output_config"] = {"effort": config.LLM_REASONING_EFFORT}
    headers = {"x-api-key": api_key("claude"), "anthropic-version": CLAUDE_API_VERSION}
    reply = _post(CLAUDE_URL, body, headers, timeout)
    if reply.get("stop_reason") == "refusal":
        return "UNKNOWN", False
    answer = " ".join(block["text"] for block in reply.get("content", [])
                      if block.get("type") == "text").strip()
    return answer, reply.get("stop_reason") == "max_tokens"


def _ask_ollama(messages, max_tokens):
    body = {"model": config.OLLAMA_MODEL, "messages": messages, "stream": False,
            "keep_alive": "30m", "options": {"num_predict": max_tokens, "temperature": 0.6}}
    reply = _post(config.OLLAMA_URL, body, {}, config.LLM_TIMEOUT_SECONDS)
    return reply["message"]["content"].strip(), reply.get("done_reason") == "length"


def ask(question, history, max_tokens=None, use=None, timeout=None):
    """Send the question (plus recent history) and return EVE's answer text.

    use="ollama" asks the local model on the Pi whatever LLM_PROVIDER says.
    timeout: seconds to wait (default CLOUD_TIMEOUT_SECONDS, or LLM_TIMEOUT_SECONDS for Ollama).
    """
    messages = [{"role": "system", "content": config.SYSTEM_PROMPT}] + history
    messages.append({"role": "user", "content": question})
    p = use or provider()
    try:
        if p == "ollama":
            answer, cut = _ask_ollama(messages, max_tokens or config.MAX_ANSWER_TOKENS)
        elif p == "claude":
            answer, cut = _ask_claude(messages, max_tokens or config.CLOUD_MAX_TOKENS,
                                      timeout or config.CLOUD_TIMEOUT_SECONDS)
        else:
            answer, cut = _ask_cloud(p, messages, max_tokens or config.CLOUD_MAX_TOKENS,
                                     timeout or config.CLOUD_TIMEOUT_SECONDS)
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="ignore")[-300:]
        if e.code in (401, 403):
            raise LLMError(config.LLM_KEY_REPLY, f"{p} rejected the API key ({e.code}): {detail}")
        if e.code in (402, 429, 529) or (e.code == 400 and "credit balance" in detail):
            raise LLMError(config.LLM_BUSY_REPLY, f"{p} rate limit or no credit (429): {detail}")
        raise LLMError(config.UNKNOWN_REPLY, f"{p} error {e.code}: {detail}")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        if "timed out" in str(e):
            raise LLMError(config.LLM_SLOW_REPLY, f"{p} did not answer in time ({e})")
        raise LLMError(config.LLM_OFFLINE_REPLY, f"can't reach {p}: {e}")
    if cut:
        answer = trim_to_sentence(answer)
    return answer


def trim_to_sentence(text):
    """Drop a half-finished last sentence so EVE doesn't stop mid-word."""
    ends = [m.end() for m in re.finditer(r"[.!?]", text)]
    return text[:ends[-1]] if ends else text


# Words in model names that are not plain chat models, or that think slowly first
NOT_CHAT = re.compile(r"embed|rerank|retriev|guard|safety|reward|parse|ocr|clip|whisper|asr|tts|"
                      r"vision|vlm|-vl|kosmos|deplot|paligemma|fuyu|neva|cosmos|bge|nv-embed|"
                      r"translate|riva|audio|speech|detector|pii|coder|starcoder|codegemma")
THINKERS = re.compile(r"r1|think|reason|qwq|magistral|nemotron-.*super|ultra|-oss")


def _model_size(name):
    """Billions of parameters from a name like 'llama-3.1-8b-instruct' (99 if unknown)."""
    sizes = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)b(?![a-z])", name.lower())]
    return min(sizes) if sizes else 99.0


def nvidia_chat_models():
    """The models NVIDIA offers right now, small non-thinking chat models first."""
    req = urllib.request.Request("https://integrate.api.nvidia.com/v1/models",
                                 headers={"Authorization": f"Bearer {api_key('nvidia')}"})
    with urllib.request.urlopen(req, timeout=20) as r:
        names = [m["id"] for m in json.load(r).get("data", [])]
    # Below ~3B the answers get too poor, even if they are fast
    chat = [n for n in names if not NOT_CHAT.search(n.lower()) and _model_size(n) >= 3]
    return sorted(chat, key=lambda n: (bool(THINKERS.search(n.lower())), _model_size(n)))


def try_nvidia_models(how_many=8):
    """Try the best-looking NVIDIA models and save the fastest one in config.py."""
    import time
    from pathlib import Path
    try:
        models = nvidia_chat_models()
    except Exception as e:
        raise SystemExit(f"Could not get NVIDIA's model list: {e}")
    print(f"NVIDIA offers {len(models)} chat models. Trying {how_many} (up to 15 s each):\n")
    results = []
    for name in models[:how_many]:
        config.NVIDIA_MODEL = name
        start = time.time()
        try:
            answer = ask("Why is the sky blue?", [], use="nvidia", timeout=15)
            if not answer:
                raise LLMError("", "empty answer")
            took = time.time() - start
            results.append((took, name))
            print(f"  OK   {took:5.1f} s  {name}: {answer[:50]}")
        except LLMError as e:
            print(f"  FAIL {time.time() - start:5.1f} s  {name}: {str(e)[:60]}")
    if not results:
        print("\nNone answered. NVIDIA may be busy: try again later, or use DeepSeek.")
        return
    took, best = min(results)
    path = Path(__file__).resolve().parent / "config.py"
    text = path.read_text(encoding="utf-8")
    text = re.sub(r'^NVIDIA_MODEL = "[^"]*"', f'NVIDIA_MODEL = "{best}"', text, count=1, flags=re.M)
    path.write_text(text, encoding="utf-8")
    print(f"\nFastest: {best} ({took:.1f} s). Saved in config.py as NVIDIA_MODEL.")


if __name__ == "__main__":
    # Quick connection test:  python llm.py
    # Compare NVIDIA models:  python llm.py --nvidia
    import sys
    import time
    problem = check_setup()
    if problem:
        raise SystemExit(problem)
    if "--nvidia" in sys.argv:
        try_nvidia_models()
        raise SystemExit
    print(f"Asking {provider()} ({model_name()}), waiting up to {config.CLOUD_TIMEOUT_SECONDS} s ...")
    start = time.time()
    try:
        print(f"Answer: {ask('Why is the sky blue?', [])}")
        print(f"OK in {time.time() - start:.1f} s")
    except LLMError as e:
        print(f"FAILED after {time.time() - start:.1f} s: {e}")
