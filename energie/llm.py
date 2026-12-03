"""Language model clients: local MLX (default) or any OpenAI-compatible chat API."""
import json
import urllib.error
import urllib.request


class LocalMLX:
    """Model running on this Mac's GPU through MLX. Loaded once, on first use."""

    remote = False

    def __init__(self, model):
        self.model = model
        self._loaded = None

    def chat(self, messages, max_tokens):
        try:
            from mlx_lm import generate, load
        except ImportError:
            raise RuntimeError('Lokální model není nainstalovaný (instalace --remote nebo Mac bez Apple Silicon). '
                               'V Nastavení zadejte vzdálené API pro čtení faktur.') from None
        if self._loaded is None:
            self._loaded = load(self.model)
        model, tokenizer = self._loaded
        prompt = tokenizer.apply_chat_template(messages, add_generation_prompt=True, tokenize=False)
        return generate(model, tokenizer, prompt=prompt, max_tokens=max_tokens, verbose=False)


class OpenAICompatible:
    """POST {base_url}/chat/completions: OpenAI, OpenRouter, Ollama, LM Studio, vLLM, mlx_lm.server…"""

    remote = True

    def __init__(self, base_url, model, api_key=None, timeout=300):
        self.base_url, self.model, self.api_key, self.timeout = base_url.rstrip('/'), model, api_key, timeout

    def chat(self, messages, max_tokens):
        body = json.dumps({'model': self.model, 'messages': messages, 'max_tokens': max_tokens, 'temperature': 0}).encode()
        req = urllib.request.Request(self.base_url + '/chat/completions', data=body, headers={'Content-Type': 'application/json'})
        if self.api_key:
            req.add_header('Authorization', f'Bearer {self.api_key}')
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.load(resp)
        except urllib.error.HTTPError as err:
            raise RuntimeError(f'model API {self.base_url}: HTTP {err.code} {err.read()[:300].decode(errors="replace")}') from None
        return data['choices'][0]['message']['content'] or ''


def make_llm(model, base_url=None, api_key=None):
    return OpenAICompatible(base_url, model, api_key) if base_url else LocalMLX(model)
