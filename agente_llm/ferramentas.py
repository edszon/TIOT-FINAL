"""Implementação das ferramentas (tools) do agente LLM e declarações para o Gemini."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

import paho.mqtt.client as mqtt
import requests
from google.genai import types

from configuracao import (
    CAMINHO_BANCO,
    DISPOSITIVOS_PERMITIDOS,
    HA_TOKEN,
    HA_URL,
    LIMITE_MAX_BOMBA_MIN,
    LIMITE_MAX_VENTILADOR_MIN,
    SENSORES_PERMITIDOS,
)
from seguranca import GerenciadorSeguranca


class ExecutorFerramentas:
    """Executa ferramentas validadas por allowlist em nome do agente LLM ou fallback."""

    def __init__(self, cliente_mqtt: mqtt.Client, seguranca: GerenciadorSeguranca) -> None:
        self.cliente_mqtt = cliente_mqtt
        self.seguranca = seguranca
        self.telemetria_atual: dict[str, Any] = {
            "temperatura": None,
            "umidade": None,
            "ruido": None,
            "cenario": "normal",
            "status_sensor": "desconhecido",
        }
        self.dispositivos_atuais: dict[str, Any] = {}
        self.ultimos_audios_remetente: dict[str, dict[str, str]] = {}

    def atualizar_telemetria(self, dados: dict[str, Any]) -> None:
        self.telemetria_atual.update(dados)
        if isinstance(dados.get("dispositivos"), dict):
            self.dispositivos_atuais = dados["dispositivos"]

    def atualizar_dispositivos(self, dados: dict[str, Any]) -> None:
        self.dispositivos_atuais = dados

    def registrar_audio_remetente(
        self,
        remetente: str,
        url_audio_publica: str = "",
        audio_base64: str = "",
        mime_type: str = "audio/ogg",
    ) -> None:
        chave = self.seguranca.normalizar_chave_remetente(remetente)
        self.ultimos_audios_remetente[chave] = {
            "url_audio_publica": url_audio_publica,
            "audio_base64": audio_base64,
            "mime_type": mime_type,
        }

    def _ler_sensor_home_assistant(self, entidade_ha: str) -> float | None:
        if not HA_TOKEN:
            return None
        try:
            resp = requests.get(
                f"{HA_URL}/api/states/{entidade_ha}",
                headers={"Authorization": f"Bearer {HA_TOKEN}"},
                timeout=3,
            )
            if resp.status_code == 200:
                estado = resp.json().get("state")
                if estado not in {None, "unavailable", "unknown"}:
                    return float(estado)
        except Exception:
            return None
        return None

    def ler_sensor(self, nome: str) -> dict[str, Any]:
        """Retorna temperatura, umidade ou ruído atual da sala."""
        nome_norm = (nome or "").strip().lower()
        aliases = {
            "temp": "temperatura",
            "umid": "umidade",
            "som": "ruido",
            "barulho": "ruido",
        }
        nome_norm = aliases.get(nome_norm, nome_norm)

        if nome_norm not in SENSORES_PERMITIDOS:
            return {
                "erro": f"Sensor '{nome}' não permitido. Sensores válidos: {list(SENSORES_PERMITIDOS.keys())}."
            }

        status_sensor = self.telemetria_atual.get("status_sensor", "online")
        if status_sensor == "falha_sensor":
            return {
                "sensor": nome_norm,
                "status_sensor": "falha_sensor",
                "erro": "O sensor virtual está atualmente em modo 'falha_sensor' (leituras indisponíveis).",
            }

        info = SENSORES_PERMITIDOS[nome_norm]
        valor = self._ler_sensor_home_assistant(info["entidade_ha"])
        origem = "home_assistant_rest"

        if valor is None:
            valor = self.telemetria_atual.get(nome_norm)
            origem = "mqtt_telemetria"

        if valor is None:
            with sqlite3.connect(CAMINHO_BANCO, timeout=10.0) as conexao:
                linha = conexao.execute(
                    f"SELECT {nome_norm}, timestamp_iso FROM leituras_sensores "
                    f"WHERE {nome_norm} IS NOT NULL ORDER BY id DESC LIMIT 1"
                ).fetchone()
                if linha:
                    valor = linha[0]
                    origem = "sqlite_historico"

        return {
            "sensor": nome_norm,
            "valor": valor,
            "unidade": info["unidade"],
            "cenario_atual": self.telemetria_atual.get("cenario", "normal"),
            "status_sensor": status_sensor,
            "origem": origem,
        }

    def consultar_historico(self, sensor: str, horas: float = 3.0) -> dict[str, Any]:
        """Retorna média, mínimo, máximo e tendência do sensor nas últimas horas."""
        sensor_norm = (sensor or "").strip().lower()
        if sensor_norm not in SENSORES_PERMITIDOS:
            return {
                "erro": f"Sensor '{sensor}' inválido. Use: {list(SENSORES_PERMITIDOS.keys())}."
            }

        horas_val = max(0.1, min(72.0, float(horas or 3.0)))
        inicio_iso = (datetime.now(timezone.utc) - timedelta(hours=horas_val)).isoformat()

        with sqlite3.connect(CAMINHO_BANCO, timeout=10.0) as conexao:
            linhas = conexao.execute(
                f"""
                SELECT {sensor_norm} FROM leituras_sensores
                WHERE timestamp_iso >= ? AND {sensor_norm} IS NOT NULL
                ORDER BY timestamp_iso ASC
                """,
                (inicio_iso,),
            ).fetchall()

        valores = [float(item[0]) for item in linhas]
        if not valores:
            return {
                "sensor": sensor_norm,
                "horas": horas_val,
                "total_leituras": 0,
                "mensagem": "Sem leituras válidas registradas nesse período.",
            }

        media = round(sum(valores) / len(valores), 2)
        minimo = round(min(valores), 2)
        maximo = round(max(valores), 2)

        # Calcula tendência comparando a metade inicial com a metade final do período
        if len(valores) >= 4:
            meio = len(valores) // 2
            media_inicio = sum(valores[:meio]) / meio
            media_fim = sum(valores[meio:]) / (len(valores) - meio)
            diferenca = media_fim - media_inicio
            if diferenca > 0.6:
                tendencia = "subindo"
            elif diferenca < -0.6:
                tendencia = "caindo"
            else:
                tendencia = "estavel"
        else:
            tendencia = "estavel"

        return {
            "sensor": sensor_norm,
            "unidade": SENSORES_PERMITIDOS[sensor_norm]["unidade"],
            "horas": horas_val,
            "total_leituras": len(valores),
            "media": media,
            "minimo": minimo,
            "maximo": maximo,
            "ultimo_valor": round(valores[-1], 2),
            "tendencia": tendencia,
        }

    def listar_dispositivos(self) -> dict[str, Any]:
        """Lista todos os dispositivos permitidos da sala e seu estado atual."""
        resultado = []
        for nome, meta in DISPOSITIVOS_PERMITIDOS.items():
            atual = self.dispositivos_atuais.get(nome, {})
            resultado.append(
                {
                    "nome": nome,
                    "descricao": meta["descricao"],
                    "ligado": bool(atual.get("ligado", False)),
                    "estado": atual.get("estado", "DESLIGAR"),
                    "estilo": atual.get("estilo", "normal"),
                    "limite_max_min": meta["limite_max_min"],
                    "exige_confirmacao_ao_ligar": bool(meta["sensivel"]),
                }
            )
        return {"dispositivos": resultado, "cenario_atual": self.telemetria_atual.get("cenario", "normal")}

    def controlar_dispositivo(
        self,
        nome: str,
        acao: str,
        duracao_minutos: int | None = None,
        modo_reativo: bool = False,
        confirmado: bool = False,
        remetente: str = "",
    ) -> dict[str, Any]:
        """Liga ou desliga um dispositivo permitido respeitando limites e confirmação."""
        nome_norm = (nome or "").strip().lower()
        aliases_disp = {
            "bomba": "bomba_agua",
            "bomba d'agua": "bomba_agua",
            "bomba de agua": "bomba_agua",
            "luz": "lampada",
            "lâmpada": "lampada",
            "caixa": "caixa_som",
            "som": "caixa_som",
            "speaker": "caixa_som",
        }
        nome_norm = aliases_disp.get(nome_norm, nome_norm)

        if not self.seguranca.validar_dispositivo(nome_norm):
            return {
                "erro": f"Dispositivo '{nome}' fora da allowlist. Permitidos: {list(DISPOSITIVOS_PERMITIDOS.keys())}."
            }

        acao_norm = (acao or "").strip().lower()
        if acao_norm in {"ligar", "on", "ativar"}:
            payload_acao = "LIGAR"
            ligar = True
        elif acao_norm in {"desligar", "off", "desativar"}:
            payload_acao = "DESLIGAR"
            ligar = False
        else:
            return {"erro": f"Ação inválida '{acao}'. Use 'ligar' ou 'desligar'."}

        meta = DISPOSITIVOS_PERMITIDOS[nome_norm]
        teto_min = int(meta["limite_max_min"] or 0)

        duracao_final: int | None = None
        aviso_limite = ""
        if ligar and duracao_minutos is not None:
            duracao_req = max(1, int(duracao_minutos))
            if teto_min > 0 and duracao_req > teto_min:
                duracao_final = teto_min
                aviso_limite = f" Duração ajustada ao limite máximo de segurança ({teto_min} min)."
            else:
                duracao_final = duracao_req
        elif ligar and teto_min > 0:
            duracao_final = teto_min

        # Ação sensível exige confirmação explícita do usuário
        if ligar and bool(meta["sensivel"]) and not confirmado:
            minutos_txt = duracao_final or LIMITE_MAX_BOMBA_MIN
            pergunta = (
                f"⚠️ Confirmação necessária: deseja realmente ligar '{nome_norm}' "
                f"por até {minutos_txt} minuto(s)? Responda SIM para confirmar ou NÃO para cancelar."
            )
            self.seguranca.registrar_pendencia_confirmacao(
                remetente=remetente,
                ferramenta="controlar_dispositivo",
                argumentos={
                    "nome": nome_norm,
                    "acao": "ligar",
                    "duracao_minutos": minutos_txt,
                    "modo_reativo": modo_reativo,
                    "confirmado": True,
                },
                descricao_acao=f"Ligar {nome_norm} por {minutos_txt} min",
            )
            return {
                "status": "AGUARDANDO_CONFIRMACAO",
                "mensagem": pergunta,
            }

        estilo = "modo_reativo" if (nome_norm == "lampada" and modo_reativo and ligar) else None
        payload = {
            "acao": payload_acao,
            "duracao_minutos": duracao_final,
            "estilo": estilo,
            "origem": "agente_llm",
        }
        self.cliente_mqtt.publish(
            str(meta["topico_comando"]),
            json.dumps(payload, ensure_ascii=False),
        )

        return {
            "status": "EXECUTADO",
            "dispositivo": nome_norm,
            "acao": payload_acao,
            "duracao_minutos": duracao_final,
            "estilo": estilo,
            "mensagem": f"Comando '{payload_acao}' enviado para '{nome_norm}'.{aviso_limite}",
        }

    def criar_alerta(
        self,
        sensor: str,
        condicao: str,
        valor: float,
        remetente: str = "",
    ) -> dict[str, Any]:
        """Registra um limiar personalizado de alerta para notificar o grupo."""
        sensor_norm = (sensor or "").strip().lower()
        if sensor_norm not in SENSORES_PERMITIDOS:
            return {"erro": f"Sensor '{sensor}' inválido. Use: {list(SENSORES_PERMITIDOS.keys())}." }

        cond_norm = (condicao or "").strip().lower()
        mapa_cond = {
            "<": "menor_que",
            "abaixo": "menor_que",
            "menor": "menor_que",
            "menor_que": "menor_que",
            "<=": "menor_ou_igual",
            "menor_ou_igual": "menor_ou_igual",
            ">": "maior_que",
            "acima": "maior_que",
            "maior": "maior_que",
            "maior_que": "maior_que",
            ">=": "maior_ou_igual",
            "maior_ou_igual": "maior_ou_igual",
        }
        if cond_norm not in mapa_cond:
            return {"erro": "Condição inválida. Use 'menor_que', 'maior_que', '<', '>' etc."}

        cond_padrao = mapa_cond[cond_norm]
        agora_iso = datetime.now(timezone.utc).isoformat()
        chave_rem = self.seguranca.normalizar_chave_remetente(remetente)

        with sqlite3.connect(CAMINHO_BANCO, timeout=10.0) as conexao:
            cursor = conexao.execute(
                """
                INSERT INTO alertas_usuario (criado_em, remetente, sensor, condicao, valor, ativo)
                VALUES (?, ?, ?, ?, ?, 1)
                """,
                (agora_iso, chave_rem, sensor_norm, cond_padrao, float(valor)),
            )
            conexao.commit()
            alerta_id = cursor.lastrowid

        unidade = SENSORES_PERMITIDOS[sensor_norm]["unidade"]
        return {
            "status": "CRIADO",
            "alerta_id": alerta_id,
            "sensor": sensor_norm,
            "condicao": cond_padrao,
            "valor": float(valor),
            "mensagem": f"Alerta #{alerta_id} registrado: avisar quando {sensor_norm} ficar {cond_padrao} {valor}{unidade}.",
        }

    def tocar_audio_caixa(
        self,
        modo: str,
        texto: str = "",
        humor: str = "calmo",
        volume: float = 0.8,
        efeito_interfone: bool = True,
        repetir_ultimo_audio: bool = False,
        confirmado: bool = False,
        remetente: str = "",
    ) -> dict[str, Any]:
        """Envia evento sonoro/visual para a Caixa de Som 3D da sala."""
        modo_norm = (modo or "fala_tts").strip().lower()
        if modo_norm not in {"audio_enviado", "fala_tts", "alerta_critico", "som_ambiente"}:
            modo_norm = "fala_tts"

        humor_norm = (humor or "calmo").strip().lower()
        if humor_norm not in {"calmo", "animado", "urgente", "festa"}:
            humor_norm = "calmo"

        vol_seguro = max(0.1, min(1.0, float(volume or 0.8)))

        # Confirmação para alerta sonoro crítico ou volume máximo extremo
        if (modo_norm == "alerta_critico" or vol_seguro > 0.9) and not confirmado:
            pergunta = (
                f"⚠️ Confirmação necessária: deseja disparar '{modo_norm}' na caixa de som da sala "
                f"com volume {int(vol_seguro * 100)}%? Responda SIM para confirmar ou NÃO para cancelar."
            )
            self.seguranca.registrar_pendencia_confirmacao(
                remetente=remetente,
                ferramenta="tocar_audio_caixa",
                argumentos={
                    "modo": modo_norm,
                    "texto": texto,
                    "humor": humor_norm,
                    "volume": vol_seguro,
                    "efeito_interfone": efeito_interfone,
                    "repetir_ultimo_audio": repetir_ultimo_audio,
                    "confirmado": True,
                },
                descricao_acao=f"Tocar '{modo_norm}' na caixa de som ({int(vol_seguro * 100)}%)",
            )
            return {
                "status": "AGUARDANDO_CONFIRMACAO",
                "mensagem": pergunta,
            }

        chave_rem = self.seguranca.normalizar_chave_remetente(remetente)
        audio_salvo = self.ultimos_audios_remetente.get(chave_rem, {})

        url_audio_publica = ""
        audio_base64 = ""
        mime_type = ""
        if repetir_ultimo_audio or modo_norm == "audio_enviado":
            url_audio_publica = audio_salvo.get("url_audio_publica", "")
            audio_base64 = audio_salvo.get("audio_base64", "")
            mime_type = audio_salvo.get("mime_type", "")
            if not url_audio_publica and not audio_base64 and texto:
                modo_norm = "fala_tts"

        # Garante que a caixa de som esteja ligada
        self.cliente_mqtt.publish(
            str(DISPOSITIVOS_PERMITIDOS["caixa_som"]["topico_comando"]),
            json.dumps({"acao": "LIGAR", "origem": "agente_llm"}, ensure_ascii=False),
        )

        # Se humor for festa ou animado, ativa iluminação reativa na lâmpada
        if humor_norm == "festa":
            self.cliente_mqtt.publish(
                "casa/dispositivos/lampada/estilo",
                json.dumps({"estilo": "modo_reativo"}, ensure_ascii=False),
            )

        evento = {
            "tipo": modo_norm,
            "texto": texto,
            "humor": humor_norm,
            "volume": vol_seguro,
            "efeito_interfone": bool(efeito_interfone),
            "url_audio": url_audio_publica,
            "audio_base64": audio_base64 if not url_audio_publica else "",
            "mime_type": mime_type,
            "remetente": chave_rem,
            "origem": "agente_llm",
        }
        self.cliente_mqtt.publish(
            "casa/dispositivos/caixa_som/tocar",
            json.dumps(evento, ensure_ascii=False),
        )

        return {
            "status": "TOCANDO_NA_SALA",
            "modo": modo_norm,
            "humor": humor_norm,
            "volume": vol_seguro,
            "usou_audio_original": bool(url_audio_publica or audio_base64),
            "mensagem": f"Áudio enviado para a Caixa de Som 3D da sala (modo='{modo_norm}', humor='{humor_norm}').",
        }

    def executar_por_nome(
        self,
        nome_ferramenta: str,
        argumentos: dict[str, Any],
        remetente: str,
    ) -> dict[str, Any]:
        """Despacha uma chamada de ferramenta somente se estiver na allowlist."""
        if not self.seguranca.validar_allowlist_ferramenta(nome_ferramenta):
            return {"erro": f"Ferramenta '{nome_ferramenta}' bloqueada pela allowlist de segurança."}

        args = dict(argumentos or {})
        if nome_ferramenta == "ler_sensor":
            return self.ler_sensor(str(args.get("nome", "")))
        if nome_ferramenta == "consultar_historico":
            return self.consultar_historico(
                str(args.get("sensor", "temperatura")),
                float(args.get("horas", 3.0)),
            )
        if nome_ferramenta == "listar_dispositivos":
            return self.listar_dispositivos()
        if nome_ferramenta == "controlar_dispositivo":
            return self.controlar_dispositivo(
                nome=str(args.get("nome", "")),
                acao=str(args.get("acao", "")),
                duracao_minutos=args.get("duracao_minutos"),
                modo_reativo=bool(args.get("modo_reativo", False)),
                confirmado=bool(args.get("confirmado", False)),
                remetente=remetente,
            )
        if nome_ferramenta == "criar_alerta":
            return self.criar_alerta(
                sensor=str(args.get("sensor", "")),
                condicao=str(args.get("condicao", "")),
                valor=float(args.get("valor", 0)),
                remetente=remetente,
            )
        if nome_ferramenta == "tocar_audio_caixa":
            return self.tocar_audio_caixa(
                modo=str(args.get("modo", "fala_tts")),
                texto=str(args.get("texto", "")),
                humor=str(args.get("humor", "calmo")),
                volume=float(args.get("volume", 0.8)),
                efeito_interfone=bool(args.get("efeito_interfone", True)),
                repetir_ultimo_audio=bool(args.get("repetir_ultimo_audio", False)),
                confirmado=bool(args.get("confirmado", False)),
                remetente=remetente,
            )

        return {"erro": f"Ferramenta '{nome_ferramenta}' não implementada."}


def obter_declaracoes_gemini() -> list[types.Tool]:
    """Declara as ferramentas permitidas para o Function Calling da Gemini API."""
    declaracoes = [
        types.FunctionDeclaration(
            name="ler_sensor",
            description="Lê o valor atual de um sensor da sala (temperatura, umidade ou ruido).",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "nome": types.Schema(
                        type=types.Type.STRING,
                        description="Nome do sensor: 'temperatura', 'umidade' ou 'ruido'.",
                    )
                },
                required=["nome"],
            ),
        ),
        types.FunctionDeclaration(
            name="consultar_historico",
            description="Consulta média, mínimo, máximo e tendência de um sensor nas últimas horas.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "sensor": types.Schema(
                        type=types.Type.STRING,
                        description="Sensor desejado: 'temperatura', 'umidade' ou 'ruido'.",
                    ),
                    "horas": types.Schema(
                        type=types.Type.NUMBER,
                        description="Janela de tempo em horas (ex.: 3).",
                    ),
                },
                required=["sensor"],
            ),
        ),
        types.FunctionDeclaration(
            name="controlar_dispositivo",
            description=(
                "Liga ou desliga um dispositivo permitido da sala: 'ventilador', 'lampada', "
                "'bomba_agua' ou 'caixa_som'. A bomba_agua exige confirmação prévia do usuário."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "nome": types.Schema(
                        type=types.Type.STRING,
                        description="Dispositivo: 'ventilador', 'lampada', 'bomba_agua' ou 'caixa_som'.",
                    ),
                    "acao": types.Schema(
                        type=types.Type.STRING,
                        description="Ação desejada: 'ligar' ou 'desligar'.",
                    ),
                    "duracao_minutos": types.Schema(
                        type=types.Type.INTEGER,
                        description=f"Opcional: duração em minutos (máximo bomba={LIMITE_MAX_BOMBA_MIN}, ventilador={LIMITE_MAX_VENTILADOR_MIN}).",
                    ),
                    "modo_reativo": types.Schema(
                        type=types.Type.BOOLEAN,
                        description="Para 'lampada': se true, ativa iluminação sincronizada com o som.",
                    ),
                },
                required=["nome", "acao"],
            ),
        ),
        types.FunctionDeclaration(
            name="criar_alerta",
            description="Registra um alerta personalizado para avisar no grupo quando um sensor cruzar um limiar.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "sensor": types.Schema(
                        type=types.Type.STRING,
                        description="Sensor monitorado: 'temperatura', 'umidade' ou 'ruido'.",
                    ),
                    "condicao": types.Schema(
                        type=types.Type.STRING,
                        description="Condição: 'menor_que', 'maior_que', 'menor_ou_igual' ou 'maior_ou_igual'.",
                    ),
                    "valor": types.Schema(
                        type=types.Type.NUMBER,
                        description="Valor numérico do limiar (ex.: 40 para 40%).",
                    ),
                },
                required=["sensor", "condicao", "valor"],
            ),
        ),
        types.FunctionDeclaration(
            name="listar_dispositivos",
            description="Lista todos os dispositivos da sala e informa se estão ligados ou desligados.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={},
            ),
        ),
        types.FunctionDeclaration(
            name="tocar_audio_caixa",
            description=(
                "Reproduz uma fala, som ambiente, alerta ou o próprio áudio de voz enviado pelo usuário "
                "na Caixa de Som 3D da sala, animando o equalizador e o LED conforme o humor."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "modo": types.Schema(
                        type=types.Type.STRING,
                        description="'audio_enviado' (toca a voz gravada do usuário), 'fala_tts' (fala sintetizada), 'alerta_critico' ou 'som_ambiente'.",
                    ),
                    "texto": types.Schema(
                        type=types.Type.STRING,
                        description="Texto do recado ou transcrição para exibir/falar na caixa de som.",
                    ),
                    "humor": types.Schema(
                        type=types.Type.STRING,
                        description="Clima visual do LED da caixa: 'calmo', 'animado', 'urgente' ou 'festa'.",
                    ),
                    "volume": types.Schema(
                        type=types.Type.NUMBER,
                        description="Volume entre 0.1 e 1.0 (acima de 0.9 exige confirmação).",
                    ),
                    "efeito_interfone": types.Schema(
                        type=types.Type.BOOLEAN,
                        description="Aplica filtro acústico de interfone na caixa de som.",
                    ),
                    "repetir_ultimo_audio": types.Schema(
                        type=types.Type.BOOLEAN,
                        description="Se true, reproduz na sala o áudio original recém-enviado pelo remetente.",
                    ),
                },
                required=["modo"],
            ),
        ),
    ]
    return [types.Tool(function_declarations=declaracoes)]
