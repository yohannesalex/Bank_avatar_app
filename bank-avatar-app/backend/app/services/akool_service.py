import httpx
from app.core.config import settings
from typing import Optional, Dict

AUTH_ENDPOINT = '/auth/token'

class AkoolClient:
    def __init__(self):
        self.base_url = settings.AKOOL_BASE_URL.rstrip('/')
        self._static_token = settings.AKOOL_TOKEN.strip()
        self._dynamic_token: Optional[str] = None

    @property
    def token(self) -> str:
        return self._dynamic_token or self._static_token

    def _headers(self) -> dict:
        return {
            'Authorization': f'Bearer {self.token}',
            'X-API-Key': self.token,
            'Content-Type': 'application/json'
        }

    async def ensure_token(self):
        if self._static_token:
            return
        if self._dynamic_token:
            return
        # Attempt client credential style exchange
        if not settings.AKOOL_CLIENT_ID or not settings.AKOOL_SECRET:
            raise RuntimeError('Akool credentials not configured')
        async with httpx.AsyncClient(timeout=10) as client:
            try:
                r = await client.post(f"{self.base_url}{AUTH_ENDPOINT}", json={
                    'client_id': settings.AKOOL_CLIENT_ID,
                    'client_secret': settings.AKOOL_SECRET,
                    'grant_type': 'client_credentials'
                })
                r.raise_for_status()
                data = r.json()
                tok = data.get('access_token') or data.get('token')
                if not tok:
                    raise RuntimeError('No access_token in auth response')
                self._dynamic_token = tok
            except Exception as e:
                raise RuntimeError(f'Akool auth failed: {e}') from e

    async def create_session(
        self,
        avatar_id: str,
        *,
        voice_id: Optional[str] = 'iP95p4xoKVk53GoZ742B',
        knowledge_id: Optional[str] = None,
        duration: int = 600,
    ) -> dict:
        """
        Create a live avatar session (v4) with minimal, documented fields.
        """
        await self.ensure_token()
        payload = {
            'avatar_id': avatar_id,
            'duration': duration,
        }
        if voice_id:
            payload['voice_id'] = voice_id
        if knowledge_id:
            payload['knowledge_id'] = knowledge_id

        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.post(f"{self.base_url}/liveAvatar/session/create", json=payload, headers=self._headers())
            r.raise_for_status()
            return r.json()

    async def open_stream(self, session_id: str) -> dict:
        """Ensure streaming endpoints are opened (for FLV/WHEP fallbacks)."""
        await self.ensure_token()
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.post(f"{self.base_url}/liveAvatar/session/openStream", json={'id': session_id}, headers=self._headers())
            r.raise_for_status()
            return r.json()

    async def get_session_detail(self, session_id: str) -> dict:
        """Fetch session detail to retrieve stream_urls."""
        await self.ensure_token()
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.get(f"{self.base_url}/liveAvatar/session/detail", params={'id': session_id}, headers=self._headers())
            r.raise_for_status()
            return r.json()

    async def send_message(self, session_id: str, text: str, voice: Optional[str] = None) -> dict:
        await self.ensure_token()

        def build_payload(text_key: str) -> dict:
            payload = {
                'id': session_id,
                'session_id': session_id,
                text_key: text,
                'language': 'en-US',
                'animation_config': { 'gesture_enabled': True, 'lip_sync_enabled': True }
            }
            # If voice looks like a voice_id (Akool style), send as voice_id; otherwise treat as voice_type
            if voice:
                if isinstance(voice, str) and len(voice) >= 20:
                    payload['voice_id'] = voice
                else:
                    payload['voice_config'] = { 'voice_type': voice, 'emotion': 'professional', 'speaking_rate': 1.0 }
            else:
                # Default voice id fallback
                payload['voice_id'] = 'iP95p4xoKVk53GoZ742B'
            return payload

        paths = [
            '/liveAvatar/message/send',
            '/liveAvatar/session/message/send',
            '/liveAvatar/session/message',
            '/liveAvatar/message',
        ]
        text_keys = ['text', 'message', 'input_text', 'content']

        last_err: Optional[Exception] = None
        async with httpx.AsyncClient(timeout=20) as client:
            for path in paths:
                for key in text_keys:
                    try:
                        payload = build_payload(key)
                        r = await client.post(f"{self.base_url}{path}", json=payload, headers=self._headers())
                        r.raise_for_status()
                        return r.json()
                    except Exception as e:
                        last_err = e
                        continue
        if last_err:
            raise last_err
        raise RuntimeError('Akool speak: no route succeeded')

    async def close_session(self, session_id: str) -> dict:
        await self.ensure_token()
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.post(f"{self.base_url}/liveAvatar/session/close", json={'id': session_id}, headers=self._headers())
            r.raise_for_status()
            return r.json()

akool_client = AkoolClient()
