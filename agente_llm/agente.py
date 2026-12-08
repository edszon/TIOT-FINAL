"""Serviço principal do Agente LLM (Gemini API + Speech-to-Text + Segurança + MQTT)."""

from __future__ import annotations

import json
import signal
import time
from typing import Any

import paho.mqtt.client as mqtt
from google import genai
from google.genai import types

from configuracao import GEMINI_API_KEY, GEMINI_MODELO, MQTT_HOST, MQTT_PORTA
from fallback import processar_comando_fallback
from ferramentas import ExecutorFerramentas, obter_declaracoes_gemini
from seguranca import GerenciadorSeguranca
from transcritor_audio import transcrever_audio

INSTRUCAO_SISTEMA = """
Você é o Agente Inteligente da Sala IoT, atendendo mensagens em um grupo de WhatsApp em português brasileiro.

Regras obrigatórias de conduta e segurança:
1. NUNCA invente valores de temperatura, umidade, ruído ou estados de dispositivos. Sempre chame as ferramentas (`ler_sensor`, `consultar_historico`, `listar_dispositivos`) antes de responder sobre a sala.
2. Só utilize as ferramentas declaradas. Dispositivos válidos: `ventilador`, `lampada`, `bomba_agua`, `caixa_som`.
3. Se `controlar_dispositivo` ou `tocar_audio_caixa` retornar `"AGUARDANDO_CONFIRMACAO"`, repasse EXATAMENTE a pergunta de confirmação ao usuário e aguarde o "SIM". Nunca tente contornar a confirmação.
4. Para pedidos condicionais como "tá quente aí? liga o ventilador se passar de 28°", primeiro leia o sensor `temperatura`, avalie a condição e só ligue o ventilador se a condição for verdadeira, explicando o raciocínio na resposta.
5. Quando a entrada vier de uma mensagem de voz transcrita:
   - Se a pessoa pedir para tocar/avisar/mandar recado na caixa de som ou na sala ("avisa na sala que...", "toca isso aí na caixa", "manda um alô na sala"), chame `tocar_audio_caixa` com `modo="audio_enviado"`, `repetir_ultimo_audio=True`, preenchendo `texto` com a transcrição e `humor` adequado (`calmo`, `animado`, `urgente` ou `festa`).
   - Se a pessoa estiver dando um comando normal por voz (ex.: "liga o ventilador" ou "como está a umidade?"), execute normalmente as ferramentas IoT correspondentes.
6. Seja claro, direto, amigável e responda sempre em português brasileiro.
""".strip()

executando = True


def _tratar_sinal(signum: int, frame: Any) -> None:
    global executando
    executando = False


signal.signal(signal.SIGINT, _tratar_sinal)
signal.signal(signal.SIGTERM, _tratar_sinal)


def _executar_agente_gemini(
    texto_usuario: str,
    remetente: str,
    executor: ExecutorFerramentas,
    contexto_extra: str = "",
) -> tuple[str, list[dict[str, Any]], str]:
    """Executa o ciclo de Function Calling com a Gemini API."""
    if not GEMINI_API_KEY or "coloque_sua_chave" in GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY não configurada no arquivo .env.")

    cliente_gemini = genai.Client(api_key=GEMINI_API_KEY)
    ferramentas = obter_declaracoes_gemini()

    entrada_completa = texto_usuario
    if contexto_extra:
        entrada_completa = f"{contexto_extra}\n\nPedido do usuário: {texto_usuario}"

    historico: list[types.Content] = [
        types.Content(role="user", parts=[types.Part.from_text(text=entrada_completa)])
    ]
    ferramentas_chamadas: list[dict[str, Any]] = []

    for _ in range(6):
        resposta = cliente_gemini.models.generate_content(
            model=GEMINI_MODELO,
            contents=historico,
            config=types.GenerateContentConfig(
                system_instruction=INSTRUCAO_SISTEMA,
                tools=ferramentas,
                temperature=0.2,
            ),
        )

        candidato = resposta.candidates[0] if resposta.candidates else None
        if candidato and candidato.content:
            historico.append(candidato.content)

        chamadas = resposta.function_calls or []
        if not chamadas:
            texto_final = (resposta.text or "").strip()
            if not texto_final:
                texto_final = "Solicitação processada."
            return texto_final, ferramentas_chamadas, "gemini_function_calling"

        partes_resposta_tools: list[types.Part] = []
        for chamada in chamadas:
            nome_fn = chamada.name or ""
            args_fn = dict(chamada.args or {})
            resultado_fn = executor.executar_por_nome(nome_fn, args_fn, remetente=remetente)
            ferramentas_chamadas.append(
                {"ferramenta": nome_fn, "args": args_fn, "resultado": resultado_fn}
            )
            partes_resposta_tools.append(
                types.Part.from_function_response(
                    name=nome_fn,
                    response={"resultado": resultado_fn},
                )
            )

        historico.append(types.Content(role="user", parts=partes_resposta_tools))

    return (
        "Não foi possível concluir a sequência de ações no limite de iterações.",
        ferramentas_chamadas,
        "limite_iteracoes",
    )


def _publicar_saida(
    cliente_mqtt: mqtt.Client,
    texto: str,
    grupo_id: str,
    remetente: str,
    transcricao: str | None = None,
    decisao: str = "",
) -> None:
    payload = {
        "origem": "agente_llm",
        "grupo_id": grupo_id,
        "remetente_destino": remetente,
        "texto": texto,
        "transcricao": transcricao,
    }
    cliente_mqtt.publish("bot/saida", json.dumps(payload, ensure_ascii=False))
    cliente_mqtt.publish(
        "casa/auditoria/evento",
        json.dumps(
            {
                "remetente": remetente,
                "transcricao": transcricao,
                "decisao": decisao,
                "resposta": texto,
            },
            ensure_ascii=False,
        ),
    )


def main() -> None:
    seguranca = GerenciadorSeguranca()
    cliente_mqtt = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id="agente_llm_sala",
    )
    executor = ExecutorFerramentas(cliente_mqtt=cliente_mqtt, seguranca=seguranca)

    def ao_conectar(client: mqtt.Client, userdata: Any, flags: Any, reason_code: Any, properties: Any = None) -> None:
        print(f"[Agente LLM] Conectado ao broker MQTT ({MQTT_HOST}:{MQTT_PORTA}) -> {reason_code}")
        client.subscribe("bot/entrada")
        client.subscribe("casa/sensores/telemetria")
        client.subscribe("casa/dispositivos/resumo")

    def ao_receber_mensagem(client: mqtt.Client, userdata: Any, msg: mqtt.MQTTMessage) -> None:
        topico = msg.topic
        bruto = msg.payload.decode("utf-8", errors="replace").strip()

        try:
            if topico == "casa/sensores/telemetria":
                executor.atualizar_telemetria(json.loads(bruto))
                return

            if topico == "casa/dispositivos/resumo":
                executor.atualizar_dispositivos(json.loads(bruto))
                return

            if topico != "bot/entrada":
                return

            dados = json.loads(bruto) if bruto.startswith("{") else {"tipo": "texto", "texto": bruto}
            remetente = str(dados.get("remetente", "desconhecido"))
            grupo_id = str(dados.get("grupo_id", ""))
            eh_grupo = bool(dados.get("eh_grupo", bool(grupo_id)))
            tipo_entrada = str(dados.get("tipo", "texto")).lower()
            texto = str(dados.get("texto", "")).strip()
            transcricao: str | None = None
            contexto_extra = ""

            # 1. Segurança: Números e grupo autorizados
            autorizado, motivo_auth = seguranca.verificar_autorizacao(remetente, grupo_id, eh_grupo)
            if not autorizado:
                print(f"[Segurança] Bloqueado: {motivo_auth}")
                seguranca.registrar_auditoria(
                    remetente=remetente,
                    grupo_id=grupo_id,
                    tipo_entrada=tipo_entrada,
                    mensagem_original=texto or "[áudio]",
                    transcricao=None,
                    decisao_agente="bloqueio_autorizacao",
                    ferramentas_chamadas=[],
                    resultado=motivo_auth,
                    bloqueado=True,
                )
                if remetente == "simulador_web" or str(dados.get("simular_intruso")) == "true" or grupo_id == "simulador_web":
                    _publicar_saida(
                        client,
                        f"🚫 {motivo_auth}",
                        grupo_id=grupo_id,
                        remetente=remetente,
                        decisao="Bloqueado por número não autorizado",
                    )
                return

            # 2. Segurança: Limite de mensagens por minuto
            dentro_limite, motivo_limite = seguranca.verificar_limite_taxa(remetente)
            if not dentro_limite:
                seguranca.registrar_auditoria(
                    remetente=remetente,
                    grupo_id=grupo_id,
                    tipo_entrada=tipo_entrada,
                    mensagem_original=texto or "[áudio]",
                    transcricao=None,
                    decisao_agente="bloqueio_rate_limit",
                    ferramentas_chamadas=[],
                    resultado=motivo_limite,
                    bloqueado=True,
                )
                _publicar_saida(
                    client,
                    f"⏳ {motivo_limite}",
                    grupo_id=grupo_id,
                    remetente=remetente,
                    decisao="Rate limit atingido",
                )
                return

            # 3. Desafio Criativo: Speech-to-Text se a mensagem for áudio
            if tipo_entrada == "audio":
                url_audio = str(dados.get("url_audio", ""))
                url_audio_publica = str(dados.get("url_audio_publica", "")) or url_audio
                audio_base64 = str(dados.get("audio_base64", ""))
                mime_type = str(dados.get("mime_type", "audio/ogg"))

                executor.registrar_audio_remetente(
                    remetente=remetente,
                    url_audio_publica=url_audio_publica,
                    audio_base64=audio_base64,
                    mime_type=mime_type,
                )

                resultado_stt = transcrever_audio(
                    url_audio=url_audio or None,
                    audio_base64=audio_base64 or None,
                    mime_type=mime_type,
                )
                if not resultado_stt.get("sucesso"):
                    erro_stt = str(resultado_stt.get("erro", "Falha ao transcrever áudio."))
                    seguranca.registrar_auditoria(
                        remetente=remetente,
                        grupo_id=grupo_id,
                        tipo_entrada="audio",
                        mensagem_original="[áudio]",
                        transcricao=None,
                        decisao_agente="erro_stt",
                        ferramentas_chamadas=[],
                        resultado=erro_stt,
                    )
                    _publicar_saida(
                        client,
                        f"🎙️ Não consegui transcrever seu áudio: {erro_stt}",
                        grupo_id=grupo_id,
                        remetente=remetente,
                        decisao="Falha na transcrição",
                    )
                    return

                transcricao = str(resultado_stt["transcricao"])
                texto = transcricao
                contexto_extra = (
                    f"[Áudio transcrito automaticamente via Gemini Speech-to-Text] "
                    f"Humor detectado na voz: {resultado_stt.get('humor', 'calmo')}. "
                    f"Parece pedido para tocar/avisar na caixa de som da sala: {resultado_stt.get('parece_recado_sala', False)}."
                )

            if not texto:
                return

            # 4. Segurança: Verifica resposta a confirmação pendente
            pendencia = seguranca.obter_pendencia(remetente)
            if pendencia:
                decisao_conf = seguranca.interpretar_resposta_confirmacao(texto)
                if decisao_conf == "confirmado":
                    seguranca.remover_pendencia(remetente)
                    res_exec = executor.executar_por_nome(
                        pendencia["ferramenta"],
                        pendencia["argumentos"],
                        remetente=remetente,
                    )
                    msg_final = f"✅ Ação confirmada e executada: {res_exec.get('mensagem', res_exec)}"
                    seguranca.registrar_auditoria(
                        remetente=remetente,
                        grupo_id=grupo_id,
                        tipo_entrada=tipo_entrada,
                        mensagem_original=texto,
                        transcricao=transcricao,
                        decisao_agente="confirmacao_aprovada",
                        ferramentas_chamadas=[
                            {"ferramenta": pendencia["ferramenta"], "args": pendencia["argumentos"], "resultado": res_exec}
                        ],
                        resultado=msg_final,
                    )
                    _publicar_saida(
                        client,
                        msg_final,
                        grupo_id=grupo_id,
                        remetente=remetente,
                        transcricao=transcricao,
                        decisao=f"Confirmado: {pendencia['descricao_acao']}",
                    )
                    return

                if decisao_conf == "cancelado":
                    seguranca.remover_pendencia(remetente)
                    msg_cancel = f"❎ Ação cancelada pelo usuário ({pendencia['descricao_acao']})."
                    seguranca.registrar_auditoria(
                        remetente=remetente,
                        grupo_id=grupo_id,
                        tipo_entrada=tipo_entrada,
                        mensagem_original=texto,
                        transcricao=transcricao,
                        decisao_agente="confirmacao_cancelada",
                        ferramentas_chamadas=[],
                        resultado=msg_cancel,
                    )
                    _publicar_saida(
                        client,
                        msg_cancel,
                        grupo_id=grupo_id,
                        remetente=remetente,
                        transcricao=transcricao,
                        decisao="Ação sensível cancelada",
                    )
                    return

            # 5. Fallback por comandos diretos ('/')
            if texto.startswith("/"):
                resposta_fb, ferramentas_fb = processar_comando_fallback(texto, remetente, executor)
                seguranca.registrar_auditoria(
                    remetente=remetente,
                    grupo_id=grupo_id,
                    tipo_entrada=tipo_entrada,
                    mensagem_original=texto,
                    transcricao=transcricao,
                    decisao_agente="comando_direto_fallback",
                    ferramentas_chamadas=ferramentas_fb,
                    resultado=resposta_fb,
                )
                _publicar_saida(
                    client,
                    resposta_fb,
                    grupo_id=grupo_id,
                    remetente=remetente,
                    transcricao=transcricao,
                    decisao="Comando direto (/)",
                )
                return

            # 6. Processamento em Linguagem Natural com Gemini API
            try:
                resposta_llm, ferramentas_llm, decisao_llm = _executar_agente_gemini(
                    texto_usuario=texto,
                    remetente=remetente,
                    executor=executor,
                    contexto_extra=contexto_extra,
                )
                if transcricao:
                    resposta_final = f"🎙️ *Transcrição:* \"{transcricao}\"\n\n{resposta_llm}"
                else:
                    resposta_final = resposta_llm

                seguranca.registrar_auditoria(
                    remetente=remetente,
                    grupo_id=grupo_id,
                    tipo_entrada=tipo_entrada,
                    mensagem_original=texto,
                    transcricao=transcricao,
                    decisao_agente=decisao_llm,
                    ferramentas_chamadas=ferramentas_llm,
                    resultado=resposta_final,
                )
                _publicar_saida(
                    client,
                    resposta_final,
                    grupo_id=grupo_id,
                    remetente=remetente,
                    transcricao=transcricao,
                    decisao=", ".join(f["ferramenta"] for f in ferramentas_llm) or "Resposta direta Gemini",
                )
            except Exception as erro_llm:
                print(f"[Agente LLM] Falha no Gemini, ativando aviso de fallback: {erro_llm}")
                aviso_fallback = (
                    f"⚠️ O agente Gemini está indisponível no momento ({erro_llm}).\n"
                    "As automações fixas do Home Assistant continuam ativas normalmente.\n"
                    "Você também pode usar comandos diretos como `/status`, `/ligar ventilador` ou `/ajuda`."
                )
                seguranca.registrar_auditoria(
                    remetente=remetente,
                    grupo_id=grupo_id,
                    tipo_entrada=tipo_entrada,
                    mensagem_original=texto,
                    transcricao=transcricao,
                    decisao_agente="falha_llm_fallback",
                    ferramentas_chamadas=[],
                    resultado=aviso_fallback,
                )
                _publicar_saida(
                    client,
                    aviso_fallback,
                    grupo_id=grupo_id,
                    remetente=remetente,
                    transcricao=transcricao,
                    decisao="Fallback acionado por indisponibilidade do LLM",
                )

        except Exception as erro:
            print(f"[Agente LLM] Erro inesperado ao processar mensagem: {erro}")

    cliente_mqtt.on_connect = ao_conectar
    cliente_mqtt.on_message = ao_receber_mensagem

    while executando:
        try:
            cliente_mqtt.connect(MQTT_HOST, MQTT_PORTA, keepalive=60)
            break
        except Exception as erro:
            print(f"[Agente LLM] Aguardando Mosquitto ({MQTT_HOST}:{MQTT_PORTA}): {erro}")
            time.sleep(3)

    cliente_mqtt.loop_start()
    try:
        while executando:
            time.sleep(1)
    finally:
        cliente_mqtt.loop_stop()
        cliente_mqtt.disconnect()
        print("[Agente LLM] Encerrado.")


if __name__ == "__main__":
    main()
