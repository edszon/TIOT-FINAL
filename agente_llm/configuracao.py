"""Configurações centralizadas, listas de permissão (allowlists) e variáveis de ambiente."""

from __future__ import annotations

import os
import re
from dotenv import load_dotenv

load_dotenv()


def apenas_digitos(valor: str) -> str:
    """Remove caracteres não numéricos de números de telefone ou JIDs do WhatsApp."""
    if not valor:
        return ""
    parte_local = valor.split("@", 1)[0]
    return re.sub(r"\D", "", parte_local)


GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODELO: str = os.getenv("GEMINI_MODELO", "gemini-2.5-flash").strip()

MQTT_HOST: str = os.getenv("MQTT_HOST", "mosquitto").strip()
MQTT_PORTA: int = int(os.getenv("MQTT_PORTA", "1883"))

HA_URL: str = os.getenv("HA_URL", "http://homeassistant:8123").rstrip("/")
HA_TOKEN: str = os.getenv("HA_TOKEN", "").strip()

CAMINHO_BANCO: str = os.getenv("CAMINHO_BANCO", "/dados/sistema_iot.db").strip()
CAMINHO_AUDITORIA_JSONL: str = os.getenv("CAMINHO_AUDITORIA_JSONL", "/dados/auditoria.jsonl").strip()

GRUPO_WHATSAPP_ID: str = os.getenv("GRUPO_WHATSAPP_ID", "").strip()
PERMITIR_SIMULADOR_WEB: bool = os.getenv("PERMITIR_SIMULADOR_WEB", "true").strip().lower() in {
    "1",
    "true",
    "sim",
    "yes",
}

NUMEROS_AUTORIZADOS: set[str] = {
    apenas_digitos(item)
    for item in os.getenv("NUMEROS_AUTORIZADOS", "").split(",")
    if apenas_digitos(item)
}

LIMITE_MSGS_POR_MINUTO: int = int(os.getenv("LIMITE_MSGS_POR_MINUTO", "10"))
LIMITE_MAX_BOMBA_MIN: int = int(os.getenv("LIMITE_MAX_BOMBA_MIN", "15"))
LIMITE_MAX_VENTILADOR_MIN: int = int(os.getenv("LIMITE_MAX_VENTILADOR_MIN", "120"))
TTL_CONFIRMACAO_SEG: int = 120

# Allowlist fechada de ferramentas que o agente pode invocar
FERRAMENTAS_PERMITIDAS: set[str] = {
    "ler_sensor",
    "consultar_historico",
    "controlar_dispositivo",
    "criar_alerta",
    "listar_dispositivos",
    "tocar_audio_caixa",
}

# Allowlist fechada de dispositivos e seus tópicos MQTT exatos
DISPOSITIVOS_PERMITIDOS: dict[str, dict[str, object]] = {
    "ventilador": {
        "topico_comando": "casa/dispositivos/ventilador/comando",
        "topico_estado": "casa/dispositivos/ventilador/estado",
        "descricao": "Ventilador de chão da sala (reduz temperatura)",
        "limite_max_min": LIMITE_MAX_VENTILADOR_MIN,
        "sensivel": False,
    },
    "lampada": {
        "topico_comando": "casa/dispositivos/lampada/comando",
        "topico_estado": "casa/dispositivos/lampada/estado",
        "descricao": "Lâmpada inteligente da sala (suporta modo reativo ao som)",
        "limite_max_min": 0,
        "sensivel": False,
    },
    "bomba_agua": {
        "topico_comando": "casa/dispositivos/bomba_agua/comando",
        "topico_estado": "casa/dispositivos/bomba_agua/estado",
        "descricao": "Bomba d'água da planta da sala (eleva umidade)",
        "limite_max_min": LIMITE_MAX_BOMBA_MIN,
        "sensivel": True,
    },
    "caixa_som": {
        "topico_comando": "casa/dispositivos/caixa_som/comando",
        "topico_estado": "casa/dispositivos/caixa_som/estado",
        "descricao": "Caixa de som inteligente da sala (reproduz voz e áudios do grupo)",
        "limite_max_min": 0,
        "sensivel": False,
    },
}

SENSORES_PERMITIDOS: dict[str, dict[str, str]] = {
    "temperatura": {
        "entidade_ha": "sensor.temperatura_da_sala",
        "unidade": "°C",
    },
    "umidade": {
        "entidade_ha": "sensor.umidade_da_sala",
        "unidade": "%",
    },
    "ruido": {
        "entidade_ha": "sensor.nivel_de_ruido_da_sala",
        "unidade": "dB",
    },
}
