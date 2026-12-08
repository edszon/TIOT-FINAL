"""Serviço principal do simulador IoT que publica telemetria e atende comandos via MQTT."""

from __future__ import annotations

import json
import os
import signal
import sys
import time
from datetime import datetime, timezone
from typing import Any

import paho.mqtt.client as mqtt
from dotenv import load_dotenv

from banco_dados import (
    inicializar_banco,
    marcar_disparo_alerta,
    obter_alertas_ativos,
    registrar_leitura,
    semear_historico_inicial,
)
from fisica_sala import FisicaSala

load_dotenv()

MQTT_HOST = os.getenv("MQTT_HOST", "mosquitto")
MQTT_PORTA = int(os.getenv("MQTT_PORTA", "1883"))
INTERVALO_CICLO_SEG = 3.0
INTERVALO_BANCO_SEG = 15.0
COOLDOWN_ALERTA_SEG = 60.0

executando = True


def _tratar_sinal(signum: int, frame: Any) -> None:
    global executando
    executando = False


signal.signal(signal.SIGINT, _tratar_sinal)
signal.signal(signal.SIGTERM, _tratar_sinal)


def _avaliar_regra_alerta(valor_atual: float, condicao: str, limiar: float) -> bool:
    cond = (condicao or "").strip().lower()
    if cond in {"menor_que", "abaixo", "<", "menor"}:
        return valor_atual < limiar
    if cond in {"menor_ou_igual", "<="}:
        return valor_atual <= limiar
    if cond in {"maior_que", "acima", ">", "maior"}:
        return valor_atual > limiar
    if cond in {"maior_ou_igual", ">="}:
        return valor_atual >= limiar
    return False


def _pode_disparar_alerta(ultimo_disparo_iso: str | None) -> bool:
    if not ultimo_disparo_iso:
        return True
    try:
        ultimo = datetime.fromisoformat(ultimo_disparo_iso)
        agora = datetime.now(timezone.utc)
        return (agora - ultimo).total_seconds() >= COOLDOWN_ALERTA_SEG
    except ValueError:
        return True


def main() -> None:
    inicializar_banco()
    semear_historico_inicial()

    sala = FisicaSala()
    ultimo_registro_banco = 0.0

    cliente = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id="simulador_iot_sala",
    )

    def ao_conectar(client: mqtt.Client, userdata: Any, flags: Any, reason_code: Any, properties: Any = None) -> None:
        print(f"[Simulador IoT] Conectado ao broker MQTT ({MQTT_HOST}:{MQTT_PORTA}) -> {reason_code}")
        client.subscribe("casa/dispositivos/+/comando")
        client.subscribe("casa/dispositivos/lampada/estilo")
        client.subscribe("casa/dispositivos/caixa_som/tocar")
        client.subscribe("casa/simulacao/cenario/comando")

    def ao_receber_mensagem(client: mqtt.Client, userdata: Any, msg: mqtt.MQTTMessage) -> None:
        topico = msg.topic
        payload_texto = msg.payload.decode("utf-8", errors="replace").strip()

        try:
            if topico == "casa/simulacao/cenario/comando":
                cenario = payload_texto
                if payload_texto.startswith("{"):
                    dados = json.loads(payload_texto)
                    cenario = str(dados.get("cenario", payload_texto))
                if sala.definir_cenario(cenario):
                    print(f"[Simulador IoT] Cenário alterado para: {sala.cenario}")
                return

            if topico == "casa/dispositivos/lampada/estilo":
                estilo = payload_texto
                if payload_texto.startswith("{"):
                    estilo = str(json.loads(payload_texto).get("estilo", "quente"))
                sala.dispositivos["lampada"]["estilo"] = estilo
                print(f"[Simulador IoT] Estilo da lâmpada: {estilo}")
                return

            if topico == "casa/dispositivos/caixa_som/tocar":
                volume = 0.8
                if payload_texto.startswith("{"):
                    dados = json.loads(payload_texto)
                    volume = float(dados.get("volume", 0.8))
                sala.registrar_reproducao_audio(duracao_segundos=8.0, volume=volume)
                return

            if topico.startswith("casa/dispositivos/") and topico.endswith("/comando"):
                partes = topico.split("/")
                if len(partes) == 4:
                    dispositivo = partes[2]
                    acao = payload_texto
                    duracao_min = None
                    estilo = None
                    if payload_texto.startswith("{"):
                        dados = json.loads(payload_texto)
                        acao = str(dados.get("acao", ""))
                        duracao_min = dados.get("duracao_minutos")
                        estilo = dados.get("estilo")
                    if sala.aplicar_comando_dispositivo(dispositivo, acao, duracao_min, estilo):
                        print(f"[Simulador IoT] Comando aplicado: {dispositivo} -> {acao}")
        except Exception as erro:
            print(f"[Simulador IoT] Erro ao processar tópico {topico}: {erro}")

    cliente.on_connect = ao_conectar
    cliente.on_message = ao_receber_mensagem

    while executando:
        try:
            cliente.connect(MQTT_HOST, MQTT_PORTA, keepalive=60)
            break
        except Exception as erro:
            print(f"[Simulador IoT] Aguardando Mosquitto ({MQTT_HOST}:{MQTT_PORTA}): {erro}")
            time.sleep(3)

    cliente.loop_start()

    try:
        while executando:
            eventos_seguranca = sala.avancar_passo(INTERVALO_CICLO_SEG)
            agora_ts = time.time()

            # Publicar sensores individuais (para Home Assistant)
            if sala.status_sensor == "online":
                cliente.publish("casa/sensores/temperatura", f"{sala.temperatura:.2f}", retain=True)
                cliente.publish("casa/sensores/umidade", f"{sala.umidade:.2f}", retain=True)
                cliente.publish("casa/sensores/ruido", f"{sala.ruido:.1f}", retain=True)
            else:
                cliente.publish("casa/sensores/temperatura", "unavailable", retain=True)
                cliente.publish("casa/sensores/umidade", "unavailable", retain=True)
                cliente.publish("casa/sensores/ruido", "unavailable", retain=True)

            cliente.publish("casa/sensores/status", sala.status_sensor, retain=True)
            cliente.publish("casa/simulacao/cenario/estado", sala.cenario, retain=True)

            # Publicar estados individuais dos switches
            for nome, dados in sala.dispositivos.items():
                estado_str = "LIGAR" if dados["ligado"] else "DESLIGAR"
                cliente.publish(f"casa/dispositivos/{nome}/estado", estado_str, retain=True)

            resumo_dispositivos = sala.exportar_resumo_dispositivos()
            cliente.publish("casa/dispositivos/resumo", json.dumps(resumo_dispositivos, ensure_ascii=False), retain=True)

            telemetria = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "temperatura": sala.temperatura if sala.status_sensor == "online" else None,
                "umidade": sala.umidade if sala.status_sensor == "online" else None,
                "ruido": sala.ruido if sala.status_sensor == "online" else None,
                "cenario": sala.cenario,
                "status_sensor": sala.status_sensor,
                "dispositivos": resumo_dispositivos,
            }
            cliente.publish("casa/sensores/telemetria", json.dumps(telemetria, ensure_ascii=False), retain=True)

            # Persistência periódica no SQLite
            if agora_ts - ultimo_registro_banco >= INTERVALO_BANCO_SEG:
                registrar_leitura(
                    temperatura=telemetria["temperatura"],
                    umidade=telemetria["umidade"],
                    ruido=telemetria["ruido"],
                    cenario=sala.cenario,
                    status_sensor=sala.status_sensor,
                )
                ultimo_registro_banco = agora_ts

            # Eventos de auto-desligamento por segurança
            for evento in eventos_seguranca:
                aviso = (
                    f"🛡️ SEGURANÇA (Simulador IoT): Dispositivo '{evento['dispositivo']}' "
                    f"foi desligado automaticamente. Motivo: {evento['motivo']}"
                )
                cliente.publish(
                    "bot/saida",
                    json.dumps({"origem": "seguranca_simulador", "texto": aviso}, ensure_ascii=False),
                )

            # Avaliação dos alertas personalizados criados via agente LLM
            if sala.status_sensor == "online":
                mapa_valores = {
                    "temperatura": sala.temperatura,
                    "umidade": sala.umidade,
                    "ruido": sala.ruido,
                }
                for alerta in obter_alertas_ativos():
                    valor_atual = mapa_valores.get(alerta["sensor"])
                    if valor_atual is None:
                        continue
                    if _avaliar_regra_alerta(valor_atual, alerta["condicao"], float(alerta["valor"])):
                        if _pode_disparar_alerta(alerta["ultimo_disparo_em"]):
                            marcar_disparo_alerta(int(alerta["id"]))
                            unidade = "°C" if alerta["sensor"] == "temperatura" else ("%" if alerta["sensor"] == "umidade" else "dB")
                            mensagem_alerta = (
                                f"🔔 ALERTA PERSONALIZADO (#{alerta['id']}): "
                                f"{alerta['sensor'].capitalize()} está em {valor_atual:.1f}{unidade} "
                                f"(regra: {alerta['condicao']} {alerta['valor']}{unidade})."
                            )
                            cliente.publish(
                                "bot/saida",
                                json.dumps(
                                    {
                                        "origem": "alerta_personalizado",
                                        "remetente_destino": alerta["remetente"],
                                        "texto": mensagem_alerta,
                                    },
                                    ensure_ascii=False,
                                ),
                            )
                            cliente.publish(
                                "casa/alertas/evento",
                                json.dumps(
                                    {
                                        "alerta_id": alerta["id"],
                                        "sensor": alerta["sensor"],
                                        "valor_atual": valor_atual,
                                        "mensagem": mensagem_alerta,
                                    },
                                    ensure_ascii=False,
                                ),
                            )

            time.sleep(INTERVALO_CICLO_SEG)
    finally:
        cliente.loop_stop()
        cliente.disconnect()
        print("[Simulador IoT] Encerrado.")


if __name__ == "__main__":
    main()
