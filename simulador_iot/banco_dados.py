"""Gerenciamento do banco SQLite compartilhado entre o simulador IoT e o agente LLM."""

from __future__ import annotations

import math
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

CAMINHO_BANCO_PADRAO = os.getenv("CAMINHO_BANCO", "/dados/sistema_iot.db")


def _garantir_diretorio(caminho_banco: str) -> None:
    diretorio = os.path.dirname(os.path.abspath(caminho_banco))
    if diretorio:
        os.makedirs(diretorio, exist_ok=True)


def conectar(caminho_banco: str = CAMINHO_BANCO_PADRAO) -> sqlite3.Connection:
    """Abre conexão SQLite com modo WAL e timeout adequado para concorrência."""
    _garantir_diretorio(caminho_banco)
    conexao = sqlite3.connect(caminho_banco, timeout=10.0)
    conexao.row_factory = sqlite3.Row
    conexao.execute("PRAGMA journal_mode=WAL;")
    return conexao


def inicializar_banco(caminho_banco: str = CAMINHO_BANCO_PADRAO) -> None:
    """Cria as tabelas de telemetria, alertas personalizados e auditoria se não existirem."""
    with conectar(caminho_banco) as conexao:
        conexao.executescript(
            """
            CREATE TABLE IF NOT EXISTS leituras_sensores (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp_iso TEXT NOT NULL,
                temperatura REAL,
                umidade REAL,
                ruido REAL,
                cenario TEXT NOT NULL,
                status_sensor TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_leituras_timestamp
                ON leituras_sensores(timestamp_iso);

            CREATE TABLE IF NOT EXISTS alertas_usuario (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                criado_em TEXT NOT NULL,
                remetente TEXT NOT NULL,
                sensor TEXT NOT NULL,
                condicao TEXT NOT NULL,
                valor REAL NOT NULL,
                ativo INTEGER NOT NULL DEFAULT 1,
                ultimo_disparo_em TEXT
            );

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


def semear_historico_inicial(caminho_banco: str = CAMINHO_BANCO_PADRAO) -> None:
    """Popula 4 horas de histórico inicial realista caso o banco esteja vazio."""
    with conectar(caminho_banco) as conexao:
        total = conexao.execute("SELECT COUNT(*) FROM leituras_sensores").fetchone()[0]
        if total > 0:
            return

        agora = datetime.now(timezone.utc)
        registros = []
        # Um ponto a cada 5 minutos nas últimas 4 horas (48 registros)
        for indice in range(48, 0, -1):
            instante = agora - timedelta(minutes=indice * 5)
            curva = math.sin((48 - indice) / 8.0)
            temperatura = round(24.6 + 1.4 * curva, 2)
            umidade = round(55.0 - 3.5 * curva, 2)
            ruido = round(33.0 + 2.0 * abs(curva), 1)
            registros.append(
                (
                    instante.isoformat(),
                    temperatura,
                    umidade,
                    ruido,
                    "normal",
                    "online",
                )
            )

        conexao.executemany(
            """
            INSERT INTO leituras_sensores
                (timestamp_iso, temperatura, umidade, ruido, cenario, status_sensor)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            registros,
        )
        conexao.commit()


def registrar_leitura(
    temperatura: float | None,
    umidade: float | None,
    ruido: float | None,
    cenario: str,
    status_sensor: str,
    caminho_banco: str = CAMINHO_BANCO_PADRAO,
) -> None:
    """Grava uma leitura atual de telemetria no histórico."""
    agora_iso = datetime.now(timezone.utc).isoformat()
    with conectar(caminho_banco) as conexao:
        conexao.execute(
            """
            INSERT INTO leituras_sensores
                (timestamp_iso, temperatura, umidade, ruido, cenario, status_sensor)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (agora_iso, temperatura, umidade, ruido, cenario, status_sensor),
        )
        conexao.commit()


def obter_alertas_ativos(caminho_banco: str = CAMINHO_BANCO_PADRAO) -> list[dict[str, Any]]:
    """Retorna todos os alertas personalizados ativos criados pelos usuários."""
    with conectar(caminho_banco) as conexao:
        linhas = conexao.execute(
            "SELECT * FROM alertas_usuario WHERE ativo = 1 ORDER BY id ASC"
        ).fetchall()
    return [dict(linha) for linha in linhas]


def marcar_disparo_alerta(
    alerta_id: int,
    caminho_banco: str = CAMINHO_BANCO_PADRAO,
) -> None:
    """Atualiza o timestamp do último disparo para respeitar cooldown entre notificações."""
    agora_iso = datetime.now(timezone.utc).isoformat()
    with conectar(caminho_banco) as conexao:
        conexao.execute(
            "UPDATE alertas_usuario SET ultimo_disparo_em = ? WHERE id = ?",
            (agora_iso, alerta_id),
        )
        conexao.commit()
