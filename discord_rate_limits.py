"""Compatibility fix for discord.py 2.7.1's premature acquire timeout.

Its acquire() checks window duration before checking available tokens. A long
window is not itself an exhausted bucket. Keep upstream handling when no token
is available, including all server 429/retry_after processing.
"""
import logs as audit
import aiohttp
from discord.http import Ratelimit


def install():
    if getattr(Ratelimit.acquire, '_ryze_available_tokens', False):
        return
    original = Ratelimit.acquire

    async def acquire(self):
        if self.remaining > 0 and not self.is_expired():
            # No await here: reserve one existing token atomically on the loop.
            self._last_request = self._loop.time()
            self.remaining -= 1
            self.outgoing += 1
            return
        return await original(self)

    acquire._ryze_available_tokens = True
    Ratelimit.acquire = acquire


def trace_config():
    trace = aiohttp.TraceConfig()

    async def response_received(session, context, params):
        if params.method != 'POST' or not params.url.path.endswith('/channels') or '/guilds/' not in params.url.path:
            return
        h = params.response.headers
        audit.get_logger('ryzebot.http').info(
            'Criar canal: HTTP=%s limite=%s restantes=%s janela_segundos=%s retry_after=%s data_servidor=%s',
            params.response.status, h.get('X-RateLimit-Limit'), h.get('X-RateLimit-Remaining'),
            h.get('X-RateLimit-Reset-After'), h.get('Retry-After'), h.get('Date'))

    trace.on_request_end.append(response_received)
    return trace
