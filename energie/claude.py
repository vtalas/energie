"""Claude API (Anthropic): reads the invoice file itself, PDF or photo, with no conversion to text first.

Credentials: the key from Settings, else whatever the Anthropic SDK finds (ANTHROPIC_API_KEY, `ant auth login`).
"""
import base64

from .documents import load

# Haiku: 39/40 invoices right in the benchmark (Opus and Sonnet 40/40) at a fraction of the price.
DEFAULT_MODEL = 'claude-haiku-5-5'
# id -> label for Settings, with the price per million input / output tokens
MODELS = {
    'claude-haiku-5-5': 'Claude Haiku 5.5 · doporučený, nejlevnější · $0,10 / $0,50',
    'claude-sonnet-5-5': 'Claude Sonnet 5.5 · $2 / $10',
    'claude-opus-5-5': 'Claude Opus 5.5 · nejpřesnější · $4 / $20',
}
# Models with a server-side fallback when a safety classifier declines a request (Haiku has none).
FALLBACKS = {'claude-opus-5-5', 'claude-sonnet-5-5'}


class Claude:
    remote = True
    reads_files = True  # the pipeline passes the file instead of Markdown

    def __init__(self, model=DEFAULT_MODEL, api_key=None, effort='medium'):
        self.model, self.api_key, self.effort = model, api_key, effort
        self._client = None

    @property
    def client(self):
        if self._client is None:
            import anthropic
            self._client = anthropic.Anthropic(api_key=self.api_key or None, max_retries=4, timeout=300)
        return self._client

    @staticmethod
    def file_block(path):
        data, media = load(path)
        source = {'type': 'base64', 'media_type': media, 'data': base64.standard_b64encode(data).decode()}
        block = {'type': 'document' if media == 'application/pdf' else 'image', 'source': source}
        # Several requests read the same file (type and supply point, then the data): cache it.
        block['cache_control'] = {'type': 'ephemeral'}
        return block

    def chat(self, messages, max_tokens, document=None):
        """Same message list as the other clients. The file goes first and the instructions after it,
        so every request about one file starts with the same cached prefix."""
        import anthropic
        system = '\n\n'.join(m['content'] for m in messages if m['role'] == 'system')
        rest = [m for m in messages if m['role'] != 'system']
        first = [{'type': 'text', 'text': (system + '\n\n' + rest[0]['content']).strip()}]
        if document:
            first.insert(0, self.file_block(document))
        msgs = [{'role': 'user', 'content': first}] + [{'role': m['role'], 'content': m['content']} for m in rest[1:]]
        kwargs = {'model': self.model, 'max_tokens': max(max_tokens, 16000), 'messages': msgs,
                  'output_config': {'effort': self.effort}}
        if self.model in FALLBACKS:
            kwargs.update(betas=['server-side-fallback-2026-07-01'], fallbacks='default')
        try:
            resp = self.client.beta.messages.create(**kwargs)
        except anthropic.AuthenticationError:
            raise RuntimeError('Claude API odmítlo API klíč. Zkontrolujte ho v Nastavení.') from None
        except anthropic.PermissionDeniedError as err:
            raise RuntimeError(f'Claude API: klíč nemá oprávnění ({err.message})') from None
        except anthropic.NotFoundError:
            raise RuntimeError(f'Claude API nezná model {self.model}.') from None
        except anthropic.RateLimitError:
            raise RuntimeError('Claude API: překročený limit požadavků, zkuste to za chvíli.') from None
        except anthropic.APIStatusError as err:
            raise RuntimeError(f'Claude API: HTTP {err.status_code} {err.message}') from None
        except anthropic.APIConnectionError:
            raise RuntimeError('Nepodařilo se spojit s Claude API. Je Mac připojený k internetu?') from None
        except TypeError as err:  # the SDK found no credentials at all
            if 'auth' in str(err).lower() or 'api_key' in str(err).lower():
                raise RuntimeError('Chybí API klíč pro Claude. Zadejte ho v Nastavení.') from None
            raise
        if resp.stop_reason == 'refusal':
            raise RuntimeError('Claude odmítl dokument zpracovat.')
        if resp.stop_reason == 'max_tokens':
            raise RuntimeError('Odpověď Claude se nevešla do limitu.')
        return ''.join(b.text for b in resp.content if b.type == 'text')
