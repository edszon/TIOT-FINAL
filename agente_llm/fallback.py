"""Modo fallback determinístico para comandos diretos iniciados com '/'."""

from __future__ import annotations

import json
from typing import Any

from ferramentas import ExecutorFerramentas


def processar_comando_fallback(
    texto: str,
    remetente: str,
    executor: ExecutorFerramentas,
) -> tuple[str, list[dict[str, Any]]]:
    """Executa comandos simples ('/ligar ventilador', '/status', etc.) sem depender do LLM."""
    partes = texto.strip().split()
    comando = partes[0].lower()
    args = partes[1:]
    ferramentas_usadas: list[dict[str, Any]] = []

    if comando in {"/ajuda", "/help"}:
        resposta = (
            "⚙️ *Comandos diretos (Modo Fallback sem LLM):*\n"
            "• `/status` — sensores e dispositivos\n"
            "• `/ligar <ventilador|lampada|bomba_agua|caixa_som> [min]`\n"
            "• `/desligar <dispositivo>`\n"
            "• `/historico [temperatura|umidade|ruido] [horas]`\n"
            "• `/cenario <normal|onda_calor|queda_umidade|falha_sensor|modo_festa>`\n"
            "• `/tocar <mensagem>` — fala o texto na Caixa de Som 3D"
        )
        return resposta, ferramentas_usadas

    if comando == "/status":
        temp = executor.ler_sensor("temperatura")
        umid = executor.ler_sensor("umidade")
        ruido = executor.ler_sensor("ruido")
        disps = executor.listar_dispositivos()
        ferramentas_usadas.extend(
            [
                {"ferramenta": "ler_sensor", "args": {"nome": "temperatura"}},
                {"ferramenta": "ler_sensor", "args": {"nome": "umidade"}},
                {"ferramenta": "listar_dispositivos", "args": {}},
            ]
        )
        linhas_disp = [
            f"- {d['nome']}: {'LIGADO' if d['ligado'] else 'DESLIGADO'}"
            for d in disps.get("dispositivos", [])
        ]
        temp_txt = f"{temp.get('valor')}°C" if temp.get("valor") is not None else "indisponível"
        umid_txt = f"{umid.get('valor')}%" if umid.get("valor") is not None else "indisponível"
        ruido_txt = f"{ruido.get('valor')} dB" if ruido.get("valor") is not None else "indisponível"
        resposta = (
            f"📊 *Status da Sala (Fallback)*\n"
            f"• Temperatura: {temp_txt}\n"
            f"• Umidade: {umid_txt}\n"
            f"• Ruído: {ruido_txt}\n"
            f"• Cenário: {disps.get('cenario_atual')}\n"
            f"*Dispositivos:*\n" + "\n".join(linhas_disp)
        )
        return resposta, ferramentas_usadas

    if comando in {"/ligar", "/desligar"}:
        if not args:
            return "Uso: `/ligar <dispositivo> [minutos]` ou `/desligar <dispositivo>`.", ferramentas_usadas
        dispositivo = args[0]
        duracao = int(args[1]) if (len(args) > 1 and args[1].isdigit()) else None
        acao = "ligar" if comando == "/ligar" else "desligar"
        res = executor.controlar_dispositivo(
            nome=dispositivo,
            acao=acao,
            duracao_minutos=duracao,
            remetente=remetente,
        )
        ferramentas_usadas.append(
            {"ferramenta": "controlar_dispositivo", "args": {"nome": dispositivo, "acao": acao}}
        )
        return str(res.get("mensagem") or res.get("erro") or res), ferramentas_usadas

    if comando == "/historico":
        sensor = args[0] if args else "temperatura"
        horas = float(args[1]) if len(args) > 1 else 3.0
        res = executor.consultar_historico(sensor=sensor, horas=horas)
        ferramentas_usadas.append(
            {"ferramenta": "consultar_historico", "args": {"sensor": sensor, "horas": horas}}
        )
        if "erro" in res:
            return str(res["erro"]), ferramentas_usadas
        return (
            f"📈 *Histórico de {res['sensor']} ({res['horas']}h)*\n"
            f"Média: {res.get('media')}{res.get('unidade', '')} | "
            f"Mín: {res.get('minimo')} | Máx: {res.get('maximo')} | "
            f"Tendência: {res.get('tendencia')}",
            ferramentas_usadas,
        )

    if comando == "/cenario":
        if not args:
            return "Uso: `/cenario <normal|onda_calor|queda_umidade|falha_sensor|modo_festa>`.", ferramentas_usadas
        cenario = args[0].lower()
        executor.cliente_mqtt.publish(
            "casa/simulacao/cenario/comando",
            json.dumps({"cenario": cenario}, ensure_ascii=False),
        )
        return f"🧪 Cenário solicitado via fallback: `{cenario}`.", ferramentas_usadas

    if comando == "/tocar":
        mensagem = " ".join(args).strip()
        if not mensagem:
            return "Uso: `/tocar <mensagem para falar na caixa de som>`.", ferramentas_usadas
        res = executor.tocar_audio_caixa(
            modo="fala_tts",
            texto=mensagem,
            humor="animado",
            remetente=remetente,
        )
        ferramentas_usadas.append({"ferramenta": "tocar_audio_caixa", "args": {"texto": mensagem}})
        return str(res.get("mensagem", "Áudio enviado.")), ferramentas_usadas

    return "Comando desconhecido. Envie `/ajuda` para ver os comandos diretos.", ferramentas_usadas
