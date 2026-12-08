"""Transcrição de mensagens de voz (Speech-to-Text) e análise de contexto via Gemini API."""

from __future__ import annotations

import base64
import json
from typing import Any

import requests
from google import genai
from google.genai import types

from configuracao import GEMINI_API_KEY, GEMINI_MODELO


def _obter_bytes_audio(url_audio: str | None, audio_base64: str | None) -> bytes:
    if audio_base64:
        conteudo = audio_base64.split(",", 1)[-1].strip()
        return base64.b64decode(conteudo)

    if url_audio:
        resposta = requests.get(url_audio, timeout=15)
        resposta.raise_for_status()
        return resposta.content

    raise ValueError("Nenhum conteúdo de áudio (URL ou base64) foi recebido.")


def transcrever_audio(
    url_audio: str | None = None,
    audio_base64: str | None = None,
    mime_type: str = "audio/ogg",
) -> dict[str, Any]:
    """Transcreve o áudio em português usando Gemini multimodal e identifica o humor."""
    if not GEMINI_API_KEY or "coloque_sua_chave" in GEMINI_API_KEY:
        return {
            "sucesso": False,
            "erro": "GEMINI_API_KEY não configurada. Adicione sua chave no arquivo .env para habilitar o Speech-to-Text.",
        }

    try:
        dados_audio = _obter_bytes_audio(url_audio, audio_base64)
        if not dados_audio:
            return {"sucesso": False, "erro": "Arquivo de áudio vazio."}

        tipo_mime = (mime_type or "audio/ogg").split(";")[0].strip()
        cliente = genai.Client(api_key=GEMINI_API_KEY)

        prompt = (
            "Transcreva fielmente este áudio em português brasileiro. "
            "Responda EXCLUSIVAMENTE em JSON válido com os campos:\n"
            '- "transcricao": texto exato falado no áudio\n'
            '- "humor": um dentre "calmo", "animado", "urgente", "festa"\n'
            '- "parece_recado_sala": booleano indicando se a pessoa pediu para tocar, reproduzir ou mandar um recado/aviso na caixa de som da sala.'
        )

        resposta = cliente.models.generate_content(
            model=GEMINI_MODELO,
            contents=[
                types.Part.from_bytes(data=dados_audio, mime_type=tipo_mime),
                prompt,
            ],
            config=types.GenerateContentConfig(
                temperature=0.1,
                response_mime_type="application/json",
            ),
        )

        bruto = (resposta.text or "").strip()
        dados = json.loads(bruto)
        transcricao = str(dados.get("transcricao", "")).strip()
        humor = str(dados.get("humor", "calmo")).strip().lower()
        if humor not in {"calmo", "animado", "urgente", "festa"}:
            humor = "calmo"

        return {
            "sucesso": bool(transcricao),
            "transcricao": transcricao,
            "humor": humor,
            "parece_recado_sala": bool(dados.get("parece_recado_sala", False)),
        }
    except Exception as erro:
        return {
            "sucesso": False,
            "erro": f"Falha ao transcrever áudio na Gemini API: {erro}",
        }
