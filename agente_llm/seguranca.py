"""Camada de segurança, controle de acesso, confirmações, limites e log de auditoria."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any

from configuracao import (
    CAMINHO_AUDITORIA_JSONL,
    CAMINHO_BANCO,
    DISPOSITIVOS_PERMITIDOS,
    FERRAMENTAS_PERMITIDAS,
    GRUPO_WHATSAPP_ID,
    LIMITE_MSGS_POR_MINUTO,
    NUMEROS_AUTORIZADOS,
    PERMITIR_SIMULADOR_WEB,
    TTL_CONFIRMACAO_SEG,
    apenas_digitos,
)

PALAVRAS_CONFIRMACAO = {"sim", "s", "confirmo", "pode ligar", "pode tocar", "ok", "autorizo"}
PALAVRAS_CANCELAMENTO = {"nao", "não", "n", "cancelar", "cancela", "abortar"}


class GerenciadorSeguranca:
    """Centraliza autenticação, rate limit, allowlists, confirmação e auditoria."""

    def __init__(self) -> None:
        self._historico_mensagens: dict[str, deque[float]] = defaultdict(deque)
        self._pendencias_confirmacao: dict[str, dict[str, Any]] = {}
        self._garantir_tabela_auditoria()

    def _garantir_tabela_auditoria(self) -> None:
        diretorio = os.path.dirname(os.path.abspath(CAMINHO_BANCO))
        if diretorio:
            os.makedirs(diretorio, exist_ok=True)
        with sqlite3.connect(CAMINHO_BANCO, timeout=10.0) as conexao:
            conexao.execute("PRAGMA journal_mode=WAL;")
            conexao.execute(
                """
                CREATE TABLE IF NOT EXISTS auditoria (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp_iso TEXT NOT NULL,
                    remetente TEXT NOT NULL,
                    grupo_id TEXT,
                    tipo_entrada TEXT NOT NULL,
                    mensagem_original TEXT NOT NULL,
                    transcricao TEXT,
                    decisao_agente TEXT,
                    ferramentas_chamadas TEXT,
                    resultado TEXT NOT NULL,
                    bloqueado INTEGER NOT NULL DEFAULT 0
                );
                """
            )
            conexao.commit()

    def normalizar_chave_remetente(self, remetente: str) -> str:
        if (remetente or "").strip().lower() == "simulador_web":
            return "simulador_web"
        digitos = apenas_digitos(remetente)
        return digitos or (remetente or "desconhecido").strip()

    def verificar_autorizacao(
        self,
        remetente: str,
        grupo_id: str = "",
        eh_grupo: bool = True,
    ) -> tuple[bool, str]:
        """Valida número autorizado e grupo permitido."""
        chave = self.normalizar_chave_remetente(remetente)

        if eh_grupo and GRUPO_WHATSAPP_ID and grupo_id:
            if grupo_id != GRUPO_WHATSAPP_ID and grupo_id != "simulador_web":
                return False, f"Grupo não autorizado ({grupo_id})."

        if chave == "simulador_web":
            if PERMITIR_SIMULADOR_WEB:
                return True, "OK"
            return False, "Simulador web desabilitado por segurança."

        if not NUMEROS_AUTORIZADOS:
            return False, "Nenhum número autorizado configurado em NUMEROS_AUTORIZADOS."

        if chave not in NUMEROS_AUTORIZADOS:
            return False, f"Número não autorizado ({chave}). Mensagem ignorada pela camada de segurança."

        return True, "OK"

    def verificar_limite_taxa(self, remetente: str) -> tuple[bool, str]:
        """Aplica janela deslizante de 60 segundos por remetente."""
        chave = self.normalizar_chave_remetente(remetente)
        agora = time.time()
        janela = self._historico_mensagens[chave]

        while janela and agora - janela[0] > 60.0:
            janela.popleft()

        if len(janela) >= LIMITE_MSGS_POR_MINUTO:
            return False, (
                f"Limite de {LIMITE_MSGS_POR_MINUTO} mensagens por minuto atingido para {chave}. "
                "Aguarde alguns segundos antes de enviar outro pedido."
            )

        janela.append(agora)
        return True, "OK"

    def validar_allowlist_ferramenta(self, nome_ferramenta: str) -> bool:
        return nome_ferramenta in FERRAMENTAS_PERMITIDAS

    def validar_dispositivo(self, nome_dispositivo: str) -> bool:
        return nome_dispositivo in DISPOSITIVOS_PERMITIDOS

    def registrar_pendencia_confirmacao(
        self,
        remetente: str,
        ferramenta: str,
        argumentos: dict[str, Any],
        descricao_acao: str,
    ) -> None:
        chave = self.normalizar_chave_remetente(remetente)
        self._pendencias_confirmacao[chave] = {
            "ferramenta": ferramenta,
            "argumentos": argumentos,
            "descricao_acao": descricao_acao,
            "expira_em": time.time() + TTL_CONFIRMACAO_SEG,
        }

    def obter_pendencia(self, remetente: str) -> dict[str, Any] | None:
        chave = self.normalizar_chave_remetente(remetente)
        pendencia = self._pendencias_confirmacao.get(chave)
        if not pendencia:
            return None
        if time.time() > float(pendencia["expira_em"]):
            self._pendencias_confirmacao.pop(chave, None)
            return None
        return pendencia

    def remover_pendencia(self, remetente: str) -> None:
        chave = self.normalizar_chave_remetente(remetente)
        self._pendencias_confirmacao.pop(chave, None)

    def interpretar_resposta_confirmacao(self, texto: str) -> str | None:
        """Retorna 'confirmado', 'cancelado' ou None se o texto não for resposta de confirmação."""
        limpo = (texto or "").strip().lower().rstrip("!.?,")
        if limpo in PALAVRAS_CONFIRMACAO:
            return "confirmado"
        if limpo in PALAVRAS_CANCELAMENTO:
            return "cancelado"
        return None

    def registrar_auditoria(
        self,
        remetente: str,
        grupo_id: str,
        tipo_entrada: str,
        mensagem_original: str,
        transcricao: str | None,
        decisao_agente: str,
        ferramentas_chamadas: list[dict[str, Any]],
        resultado: str,
        bloqueado: bool = False,
    ) -> None:
        """Persiste trilha completa de auditoria no SQLite e em arquivo JSONL."""
        agora_iso = datetime.now(timezone.utc).isoformat()
        ferramentas_json = json.dumps(ferramentas_chamadas, ensure_ascii=False)
        chave_remetente = self.normalizar_chave_remetente(remetente)

        try:
            with sqlite3.connect(CAMINHO_BANCO, timeout=10.0) as conexao:
                conexao.execute(
                    """
                    INSERT INTO auditoria (
                        timestamp_iso, remetente, grupo_id, tipo_entrada,
                        mensagem_original, transcricao, decisao_agente,
                        ferramentas_chamadas, resultado, bloqueado
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        agora_iso,
                        chave_remetente,
                        grupo_id,
                        tipo_entrada,
                        mensagem_original[:1000],
                        transcricao,
                        decisao_agente[:1000],
                        ferramentas_json,
                        resultado[:1000],
                        1 if bloqueado else 0,
                    ),
                )
                conexao.commit()
        except Exception as erro:
            print(f"[Segurança] Falha ao gravar auditoria no SQLite: {erro}")

        try:
            dir_jsonl = os.path.dirname(os.path.abspath(CAMINHO_AUDITORIA_JSONL))
            if dir_jsonl:
                os.makedirs(dir_jsonl, exist_ok=True)
            registro = {
                "timestamp": agora_iso,
                "remetente": chave_remetente,
                "grupo_id": grupo_id,
                "tipo_entrada": tipo_entrada,
                "mensagem_original": mensagem_original[:500],
                "transcricao": transcricao,
                "decisao_agente": decisao_agente[:500],
                "ferramentas_chamadas": ferramentas_chamadas,
                "resultado": resultado[:500],
                "bloqueado": bloqueado,
            }
            with open(CAMINHO_AUDITORIA_JSONL, "a", encoding="utf-8") as arquivo:
                arquivo.write(json.dumps(registro, ensure_ascii=False) + "\n")
        except Exception as erro:
            print(f"[Segurança] Falha ao gravar auditoria JSONL: {erro}")
