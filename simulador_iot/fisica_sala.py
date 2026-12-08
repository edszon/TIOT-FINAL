"""Modelo físico simplificado da sala inteligente e seus atuadores simulados."""

from __future__ import annotations

import os
import random
import time
from typing import Any

CENARIOS_VALIDOS = {
    "normal",
    "onda_calor",
    "queda_umidade",
    "falha_sensor",
    "modo_festa",
}


class FisicaSala:
    """Simula temperatura, umidade, ruído ambiente e o efeito físico dos dispositivos."""

    def __init__(self) -> None:
        self.temperatura: float = 24.5
        self.umidade: float = 56.0
        self.ruido: float = 33.0
        self.cenario: str = "normal"
        self.status_sensor: str = "online"
        self.ultimo_audio_ate: float = 0.0
        self.nivel_audio_ativo: float = 0.0

        limite_bomba = float(os.getenv("LIMITE_MAX_BOMBA_MIN", "15"))
        limite_ventilador = float(os.getenv("LIMITE_MAX_VENTILADOR_MIN", "120"))

        self.dispositivos: dict[str, dict[str, Any]] = {
            "ventilador": {
                "ligado": False,
                "ligado_em": None,
                "duracao_max_min": limite_ventilador,
                "estilo": "normal",
            },
            "lampada": {
                "ligado": True,
                "ligado_em": time.time(),
                "duracao_max_min": 0.0,
                "estilo": "quente",
            },
            "bomba_agua": {
                "ligado": False,
                "ligado_em": None,
                "duracao_max_min": limite_bomba,
                "estilo": "normal",
            },
            "caixa_som": {
                "ligado": True,
                "ligado_em": time.time(),
                "duracao_max_min": 0.0,
                "estilo": "calmo",
            },
        }

    def definir_cenario(self, novo_cenario: str) -> bool:
        """Altera o cenário climático/operacional da simulação."""
        cenario_limpo = (novo_cenario or "").strip().lower()
        if cenario_limpo not in CENARIOS_VALIDOS:
            return False

        self.cenario = cenario_limpo
        if cenario_limpo == "falha_sensor":
            self.status_sensor = "falha_sensor"
        else:
            self.status_sensor = "online"

        if cenario_limpo == "modo_festa":
            self.aplicar_comando_dispositivo("caixa_som", "LIGAR")
            self.aplicar_comando_dispositivo("lampada", "LIGAR", estilo="modo_reativo")
        elif cenario_limpo == "normal" and self.dispositivos["lampada"]["estilo"] == "modo_reativo":
            self.dispositivos["lampada"]["estilo"] = "quente"

        return True

    def aplicar_comando_dispositivo(
        self,
        nome: str,
        acao: str,
        duracao_minutos: float | None = None,
        estilo: str | None = None,
    ) -> bool:
        """Atualiza o estado de um dispositivo permitido a partir de comando MQTT."""
        if nome not in self.dispositivos:
            return False

        acao_norm = (acao or "").strip().upper()
        if acao_norm in {"ON", "LIGAR", "TRUE", "1"}:
            ligar = True
        elif acao_norm in {"OFF", "DESLIGAR", "FALSE", "0"}:
            ligar = False
        else:
            return False

        dispositivo = self.dispositivos[nome]
        dispositivo["ligado"] = ligar
        dispositivo["ligado_em"] = time.time() if ligar else None

        if duracao_minutos is not None and duracao_minutos > 0:
            teto_padrao = float(os.getenv("LIMITE_MAX_BOMBA_MIN", "15")) if nome == "bomba_agua" else float(os.getenv("LIMITE_MAX_VENTILADOR_MIN", "120"))
            dispositivo["duracao_max_min"] = min(float(duracao_minutos), teto_padrao)

        if estilo:
            dispositivo["estilo"] = estilo

        return True

    def registrar_reproducao_audio(self, duracao_segundos: float = 8.0, volume: float = 0.8) -> None:
        """Eleva temporariamente o ruído simulado quando a caixa de som reproduz algo."""
        self.dispositivos["caixa_som"]["ligado"] = True
        if self.dispositivos["caixa_som"]["ligado_em"] is None:
            self.dispositivos["caixa_som"]["ligado_em"] = time.time()
        self.ultimo_audio_ate = time.time() + max(2.0, duracao_segundos)
        self.nivel_audio_ativo = max(0.2, min(1.0, volume))

    def avancar_passo(self, dt_segundos: float = 3.0) -> list[dict[str, Any]]:
        """Avança a física da sala em dt_segundos e retorna eventos de auto-desligamento."""
        agora = time.time()
        fator = dt_segundos / 3.0
        eventos_seguranca: list[dict[str, Any]] = []

        # 1. Alvos climáticos por cenário
        if self.cenario == "onda_calor":
            temp_alvo, umid_alvo, taxa_temp, taxa_umid = 34.5, 34.0, 0.24, 0.14
        elif self.cenario == "queda_umidade":
            temp_alvo, umid_alvo, taxa_temp, taxa_umid = 26.8, 24.0, 0.10, 0.25
        elif self.cenario == "modo_festa":
            temp_alvo, umid_alvo, taxa_temp, taxa_umid = 27.6, 52.0, 0.12, 0.08
        else:
            temp_alvo, umid_alvo, taxa_temp, taxa_umid = 25.0, 55.0, 0.09, 0.08

        # 2. Convergência climática + efeitos dos atuadores
        self.temperatura += (temp_alvo - self.temperatura) * min(1.0, taxa_temp * fator)
        self.umidade += (umid_alvo - self.umidade) * min(1.0, taxa_umid * fator)

        if self.dispositivos["ventilador"]["ligado"]:
            self.temperatura -= 0.42 * fator
        if self.dispositivos["lampada"]["ligado"]:
            self.temperatura += 0.03 * fator
        if self.dispositivos["bomba_agua"]["ligado"]:
            self.umidade += 1.45 * fator

        # Pequena oscilação natural
        self.temperatura += random.uniform(-0.07, 0.07)
        self.umidade += random.uniform(-0.18, 0.18)

        self.temperatura = round(max(16.0, min(45.0, self.temperatura)), 2)
        self.umidade = round(max(15.0, min(92.0, self.umidade)), 2)

        # 3. Nível de ruído (dB)
        ruido_base = 31.5
        if self.dispositivos["ventilador"]["ligado"]:
            ruido_base += 11.0
        if self.dispositivos["bomba_agua"]["ligado"]:
            ruido_base += 14.0
        if self.cenario == "modo_festa" and self.dispositivos["caixa_som"]["ligado"]:
            ruido_base += 34.0
        if agora < self.ultimo_audio_ate and self.dispositivos["caixa_som"]["ligado"]:
            ruido_base += 32.0 * self.nivel_audio_ativo
        self.ruido = round(max(25.0, min(95.0, ruido_base + random.uniform(-1.2, 1.2))), 1)

        # 4. Temporizadores de segurança para dispositivos críticos
        for nome, dados in self.dispositivos.items():
            limite_min = float(dados.get("duracao_max_min") or 0.0)
            if dados["ligado"] and limite_min > 0 and dados["ligado_em"] is not None:
                decorrido_min = (agora - float(dados["ligado_em"])) / 60.0
                if decorrido_min >= limite_min:
                    dados["ligado"] = False
                    dados["ligado_em"] = None
                    eventos_seguranca.append(
                        {
                            "dispositivo": nome,
                            "motivo": f"Tempo máximo de segurança ({limite_min:.0f} min) atingido.",
                        }
                    )

        return eventos_seguranca

    def exportar_resumo_dispositivos(self) -> dict[str, Any]:
        """Retorna resumo serializável de todos os dispositivos."""
        return {
            nome: {
                "ligado": dados["ligado"],
                "estado": "LIGAR" if dados["ligado"] else "DESLIGAR",
                "duracao_max_min": dados["duracao_max_min"],
                "estilo": dados["estilo"],
            }
            for nome, dados in self.dispositivos.items()
        }
