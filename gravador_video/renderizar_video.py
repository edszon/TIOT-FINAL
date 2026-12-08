"""Renderizador final do vídeo de ~10 minutos com narração real pt-BR (edge-tts) e FFmpeg."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
from pathlib import Path
from typing import Any

import edge_tts
from PIL import Image, ImageDraw, ImageFont

DIR_GRAVACOES = Path(os.getenv("DIR_GRAVACOES", "/gravacoes"))
DIR_SAIDA = Path(os.getenv("DIR_SAIDA", "/saida"))
VOZ_NARRACAO = os.getenv("VOZ_NARRACAO", "pt-BR-AntonioNeural")
FONTE_NEGRITO = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONTE_REGULAR = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

# Roteiro alinhado aos 6 blocos exigidos na Seção 9 do enunciado (~10 minutos totais)
ROTEIRO_BLOCOS: list[dict[str, Any]] = [
    {
        "id": "01_intro_e_telemetria",
        "titulo": "1. Visão Geral, Simulador IoT e Dashboard (1 min)",
        "cena": "01_intro_e_telemetria",
        "duracao_minima": 60.0,
        "slide_subtitulo": "Home Assistant + Broker Mosquitto + Simulador IoT + Gêmeo Digital 3D",
        "slide_itens": [
            "Simulador físico em Python publica temperatura, umidade e ruído via MQTT a cada 3 segundos",
            "Home Assistant recebe entidades nativas e registra histórico em gráfico contínuo",
            "Sala 3D em Three.js sincronizada via WebSockets (porta 9001) com atuadores animados",
        ],
        "narracao": (
            "Olá! Neste vídeo vamos apresentar o nosso Sistema IoT Inteligente com Agente LLM, "
            "integrando Home Assistant, broker MQTT Mosquitto, ponte WhatsApp Web em grupo, "
            "inteligência artificial com a API do Gemini e um Gêmeo Digital em três dimensões. "
            "Logo no início podemos observar o simulador físico da sala em operação contínua, "
            "publicando leituras de temperatura, umidade e nível de ruído a cada três segundos "
            "nos tópicos MQTT do broker Mosquitto. Esses dados alimentam simultaneamente o banco "
            "SQLite local para consultas históricas, o painel do Home Assistant com medidores e "
            "gráficos em tempo real, e a nossa Sala 3D interativa conectada por WebSockets. "
            "No ambiente simulado temos quatro atuadores controláveis: ventilador, lâmpada inteligente, "
            "bomba d'água para irrigação da planta e uma caixa de som acústica reativa."
        ),
    },
    {
        "id": "02_automacao_fixa_calor",
        "titulo": "2. Automação Fixa Determinística — Onda de Calor ≥ 30 °C (2 min)",
        "cena": "02_onda_calor",
        "duracao_minima": 115.0,
        "slide_subtitulo": "Regra crítica no Home Assistant independente do Agente LLM",
        "slide_itens": [
            "Cenário 'onda_calor' eleva a temperatura acima do limiar crítico de 30 °C",
            "Automação determinística do Home Assistant dispara alerta automático no grupo WhatsApp",
            "Lâmpada muda para vermelho pulsante e Caixa de Som 3D emite aviso sonoro de emergência",
        ],
        "narracao": (
            "Agora vamos demonstrar a camada determinística de automações críticas do Home Assistant, "
            "que funciona de forma totalmente independente do modelo de linguagem. "
            "Ao ativarmos o cenário de onda de calor no simulador, a temperatura da sala sobe "
            "progressivamente até atingir e ultrapassar trinta graus Celsius. "
            "Assim que o sensor registra o cruzamento desse limiar, uma automação fixa configurada "
            "no Home Assistant entra em ação imediatamente, sem depender do agente Gemini. "
            "Ela publica uma notificação crítica no tópico de saída do bot, fazendo com que a ponte "
            "do WhatsApp entregue o alerta automático diretamente no nosso grupo, e ao mesmo tempo "
            "envia um evento para a caixa de som da sala emitir o sinal sonoro de alerta enquanto "
            "a iluminação muda para vermelho pulsante. Dessa forma, mesmo se a internet ou a API "
            "de inteligência artificial falharem, a segurança e o monitoramento crítico continuam garantidos."
        ),
    },
    {
        "id": "03_comandos_e_linguagem_natural",
        "titulo": "3. Comandos Diretos e Linguagem Natural com Gemini (3 min)",
        "cena": "03_comandos_naturais",
        "duracao_minima": 175.0,
        "slide_subtitulo": "Ponte WhatsApp ↔ MQTT ↔ Agente LLM com Function Calling",
        "slide_itens": [
            "Comandos diretos de fallback (/status, /ligar ventilador) funcionam sem LLM",
            "Perguntas condicionais em linguagem natural: 'Tá quente aí? Liga o ventilador se passar de 28°'",
            "Consultas históricas ('últimas 3 horas') e alertas personalizados ('umidade < 40%')",
        ],
        "narracao": (
            "Nesta etapa demonstramos a interação real pelo grupo do WhatsApp com o nosso agente. "
            "Primeiro testamos comandos diretos com barra, como barra status e barra ligar ventilador, "
            "que são atendidos pelo módulo de fallback determinístico caso o LLM esteja fora do ar. "
            "Em seguida passamos para pedidos em linguagem natural usando Function Calling na API do Gemini. "
            "Ao enviarmos a pergunta 'Tá quente aí? Liga o ventilador se passar de vinte e oito graus', "
            "o agente não inventa valores: primeiro ele chama a ferramenta ler sensor de temperatura, "
            "verifica o valor real retornado pelo simulador e decide ligar o ventilador apenas se a condição "
            "for verdadeira, atualizando imediatamente o ventilador girando na Sala 3D e no Home Assistant. "
            "Também consultamos o histórico das últimas três horas com a ferramenta consultar histórico, "
            "que retorna média, mínimo, máximo e tendência calculados sobre o SQLite, e criamos uma "
            "regra personalizada pedindo para avisar quando a umidade cair abaixo de quarenta por cento. "
            "Ao ativarmos o cenário de queda de umidade, o simulador detecta o limiar e envia a notificação no grupo."
        ),
    },
    {
        "id": "04_seguranca_e_confirmacao",
        "titulo": "4. Camada de Segurança, Bloqueios e Auditoria (1 min)",
        "cena": "04_seguranca",
        "duracao_minima": 65.0,
        "slide_subtitulo": "6 Pilares: Autorização, Allowlist, Confirmação, Limites, Auditoria e Fallback",
        "slide_itens": [
            "Números não autorizados são bloqueados antes do LLM e registrados em auditoria",
            "Acionar a bomba d'água exige confirmação explícita ('SIM') com TTL de 120s",
            "Limites máximos de acionamento (15 min bomba) e trilha completa em SQLite + JSONL",
        ],
        "narracao": (
            "Um ponto fundamental do projeto é a camada de segurança que protege os dispositivos. "
            "Quando um número não listado na variável de números autorizados tenta enviar um comando "
            "no grupo, a camada de segurança bloqueia a requisição antes mesmo de chamar o Gemini e "
            "registra a tentativa na tabela de auditoria. Além disso, o agente possui uma allowlist fechada "
            "de ferramentas e dispositivos, impedindo publicação em tópicos MQTT arbitrários. "
            "Para ações sensíveis, como ligar a bomba d'água da planta, o sistema não executa direto: "
            "ele cria uma pendência temporária e solicita confirmação explícita no grupo. Somente após "
            "o usuário responder SIM é que a bomba é ligada na Sala 3D com gotas de água animadas "
            "e limite máximo automático de quinze minutos, tudo registrado no log de auditoria."
        ),
    },
    {
        "id": "05_desafio_criativo_voz",
        "titulo": "5. Desafio Criativo: Voz (Speech-to-Text) + Caixa de Som 3D (2 min)",
        "cena": "05_desafio_voz",
        "duracao_minima": 120.0,
        "slide_subtitulo": "Transcrição multimodal no Gemini + Interfone Acústico Reativo",
        "slide_itens": [
            "Áudio enviado no WhatsApp é transcrito e analisado quanto ao humor pelo Gemini",
            "Comandos por voz acionam sensores/atuadores normalmente",
            "Recados para o ambiente tocam na Caixa de Som 3D com equalizador, ondas sonoras e luz reativa",
        ],
        "narracao": (
            "Como desafio criativo, implementamos suporte completo a mensagens de voz com Speech-to-Text "
            "usando a capacidade multimodal do Gemini, combinado a uma Caixa de Som inteligente em 3D. "
            "Quando o usuário grava um áudio no grupo do WhatsApp, a ponte extrai a mídia e o agente envia "
            "os bytes para o Gemini transcrever em português, detectar o humor da fala e identificar se é "
            "um comando de controle ou um recado para quem está na sala. "
            "Primeiro enviamos um áudio solicitando o status da casa ou o acionamento de um dispositivo, "
            "e o sistema responde normalmente no grupo mostrando a transcrição exata. "
            "Depois enviamos um áudio mandando um recado animado para a sala! O agente aciona a ferramenta "
            "tocar áudio na caixa, e na Sala 3D vemos a caixa de som reproduzir o recado com filtro acústico "
            "de interfone, pulsar o woofer e as oito barras do equalizador em tempo real, emitir anéis "
            "de ondas sonoras pelo ambiente e sincronizar a lâmpada no modo reativo de luzes."
        ),
    },
    {
        "id": "06_arquitetura_e_conclusao",
        "titulo": "6. Arquitetura Final, Aprendizados e Uso Responsável de IA (1 min)",
        "cena": "06_arquitetura",
        "duracao_minima": 65.0,
        "slide_subtitulo": "Desacoplamento via MQTT, Segurança Determinística e Entregáveis",
        "slide_itens": [
            "Arquitetura em 6 containers Docker: Mosquitto, HA, Simulador, Agente, Ponte e Sala 3D",
            "Separação clara: regras críticas no Home Assistant e intenção natural no Agente LLM",
            "Documentação, código e declaração de uso responsável de IA completos no repositório",
        ],
        "narracao": (
            "Para concluir, revisamos a arquitetura completa do projeto rodando em containers Docker. "
            "O desacoplamento via broker MQTT Mosquitto permitiu integrar de forma limpa o simulador físico, "
            "o Home Assistant, a ponte do WhatsApp Web em modo headless, o agente Gemini e o gêmeo digital 3D. "
            "Um dos principais aprendizados foi garantir que regras críticas de segurança, como alertas de "
            "superaquecimento, limites de tempo da bomba e autorização de usuários, nunca dependam exclusivamente "
            "do modelo de linguagem, operando de forma determinística tanto no código Python quanto nas automações "
            "do Home Assistant. O repositório completo, os arquivos YAML exportados e o documento técnico com a "
            "declaração de uso responsável de inteligência artificial estão disponíveis para entrega. Obrigado!"
        ),
    },
]


def _executar(cmd: list[str]) -> None:
    print(f"[FFmpeg] {' '.join(cmd)}")
    subprocess.run(cmd, check=True)


def _duracao_midia(caminho: Path) -> float:
    resultado = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(caminho),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(resultado.stdout.strip())


async def _gerar_tts(texto: str, destino_mp3: Path) -> None:
    comunicador = edge_tts.Communicate(texto, VOZ_NARRACAO)
    await comunicador.save(str(destino_mp3))


def _quebrar_linhas(draw: ImageDraw.ImageDraw, texto: str, fonte: ImageFont.FreeTypeFont, largura_max: int) -> list[str]:
    palavras = texto.split()
    linhas: list[str] = []
    atual = ""
    for palavra in palavras:
        teste = f"{atual} {palavra}".strip()
        caixa = draw.textbbox((0, 0), teste, font=fonte)
        if (caixa[2] - caixa[0]) <= largura_max:
            atual = teste
        else:
            if atual:
                linhas.append(atual)
            atual = palavra
    if atual:
        linhas.append(atual)
    return linhas


def _gerar_slide_png(bloco: dict[str, Any], destino_png: Path) -> None:
    img = Image.new("RGB", (1920, 1080), "#0b101b")
    draw = ImageDraw.Draw(img)

    fonte_tag = ImageFont.truetype(FONTE_NEGRITO, 28)
    fonte_titulo = ImageFont.truetype(FONTE_NEGRITO, 56)
    fonte_sub = ImageFont.truetype(FONTE_REGULAR, 32)
    fonte_item = ImageFont.truetype(FONTE_REGULAR, 34)

    # Barra superior estilizada
    draw.rectangle([0, 0, 1920, 14], fill="#38bdf8")
    draw.rounded_rectangle([90, 95, 1830, 985], radius=24, fill="#131c2e", outline="#283548", width=3)

    draw.text((150, 145), "SISTEMA IoT INTELIGENTE COM AGENTE LLM", fill="#38bdf8", font=fonte_tag)

    y = 210
    for linha in _quebrar_linhas(draw, bloco["titulo"], fonte_titulo, 1600):
        draw.text((150, y), linha, fill="#f8fafc", font=fonte_titulo)
        y += 70

    y += 15
    for linha in _quebrar_linhas(draw, bloco["slide_subtitulo"], fonte_sub, 1600):
        draw.text((150, y), linha, fill="#94a3b8", font=fonte_sub)
        y += 46

    draw.line([(150, y + 20), (1770, y + 20)], fill="#334155", width=2)
    y += 60

    for item in bloco["slide_itens"]:
        draw.ellipse([155, y + 12, 173, y + 30], fill="#22c55e")
        for linha in _quebrar_linhas(draw, item, fonte_item, 1540):
            draw.text((198, y), linha, fill="#e2e8f0", font=fonte_item)
            y += 48
        y += 26

    img.save(destino_png)


def _montar_video_wa(pasta_wa: Path, meta_wa: dict[str, Any], destino_mp4: Path) -> bool:
    frames = sorted(pasta_wa.glob("frame_*.jpg"))
    if not frames:
        return False
    fps = float(meta_wa.get("fps_real") or 3.0)
    fps = max(0.5, min(30.0, fps))
    _executar(
        [
            "ffmpeg",
            "-y",
            "-framerate",
            str(fps),
            "-i",
            str(pasta_wa / "frame_%05d.jpg"),
            "-vf",
            "scale=960:1080:force_original_aspect_ratio=decrease,pad=960:1080:(ow-iw)/2:(oh-ih)/2:color=#0b101b,fps=30",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(destino_mp4),
        ]
    )
    return True


def _preparar_video_base(bloco: dict[str, Any], pasta_tmp: Path, duracao_alvo: float) -> Path:
    cena_nome = bloco["cena"]
    pasta_cena = DIR_GRAVACOES / cena_nome
    meta_path = pasta_cena / "meta_cena.json"
    slide_png = pasta_tmp / f"{bloco['id']}_slide.png"
    _gerar_slide_png(bloco, slide_png)

    video_bruto = pasta_tmp / f"{bloco['id']}_bruto.mp4"
    tem_composto = False

    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        nav_path = Path(meta["video_navegador"]) if meta.get("video_navegador") else None
        wa_mp4 = pasta_tmp / f"{bloco['id']}_wa.mp4"
        tem_wa = False
        if meta.get("meta_wa"):
            pasta_wa = pasta_cena / "wa"
            tem_wa = _montar_video_wa(pasta_wa, meta["meta_wa"], wa_mp4)

        tem_nav = bool(nav_path and nav_path.exists())

        if tem_wa and tem_nav:
            # Split-screen 1920x1080: WhatsApp Web real (esquerda) + Sala 3D/HA (direita)
            _executar(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    str(wa_mp4),
                    "-i",
                    str(nav_path),
                    "-filter_complex",
                    "[0:v]scale=960:1080,fps=30[esq];[1:v]scale=960:1080:force_original_aspect_ratio=decrease,pad=960:1080:(ow-iw)/2:(oh-ih)/2:color=#0b101b,fps=30[dir];[esq][dir]hstack=inputs=2[out]",
                    "-map",
                    "[out]",
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    str(video_bruto),
                ]
            )
            tem_composto = True
        elif tem_nav:
            _executar(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    str(nav_path),
                    "-vf",
                    "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=#0b101b,fps=30",
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    str(video_bruto),
                ]
            )
            tem_composto = True
        elif tem_wa:
            _executar(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    str(wa_mp4),
                    "-vf",
                    "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=#0b101b,fps=30",
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    str(video_bruto),
                ]
            )
            tem_composto = True

    video_final_bloco = pasta_tmp / f"{bloco['id']}_final.mp4"
    if tem_composto:
        dur_vid = _duracao_midia(video_bruto)
        # Coloca slide de abertura por 7s no início do bloco + cena real estendida até cobrir toda a narração
        dur_slide = 7.0
        dur_cena_necessaria = max(dur_vid, duracao_alvo - dur_slide)
        extra_pad = max(0.0, dur_cena_necessaria - dur_vid)

        slide_mp4 = pasta_tmp / f"{bloco['id']}_slide.mp4"
        _executar(
            [
                "ffmpeg",
                "-y",
                "-loop",
                "1",
                "-t",
                f"{dur_slide:.2f}",
                "-i",
                str(slide_png),
                "-vf",
                "fps=30,format=yuv420p",
                "-c:v",
                "libx264",
                str(slide_mp4),
            ]
        )

        cena_pad_mp4 = pasta_tmp / f"{bloco['id']}_cena_pad.mp4"
        _executar(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(video_bruto),
                "-vf",
                f"tpad=stop_mode=clone:stop_duration={extra_pad:.2f},fps=30,format=yuv420p",
                "-t",
                f"{dur_cena_necessaria:.2f}",
                "-c:v",
                "libx264",
                str(cena_pad_mp4),
            ]
        )

        lista_txt = pasta_tmp / f"{bloco['id']}_concat.txt"
        lista_txt.write_text(f"file '{slide_mp4}'\nfile '{cena_pad_mp4}'\n", encoding="utf-8")
        _executar(
            [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(lista_txt),
                "-c",
                "copy",
                str(video_final_bloco),
            ]
        )
    else:
        _executar(
            [
                "ffmpeg",
                "-y",
                "-loop",
                "1",
                "-t",
                f"{duracao_alvo:.2f}",
                "-i",
                str(slide_png),
                "-vf",
                "fps=30,format=yuv420p",
                "-c:v",
                "libx264",
                str(video_final_bloco),
            ]
        )

    return video_final_bloco


async def renderizar_tudo() -> None:
    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    pasta_tmp = DIR_GRAVACOES / "_render_tmp"
    pasta_tmp.mkdir(parents=True, exist_ok=True)

    segmentos_finais: list[Path] = []
    duracao_total = 0.0

    for bloco in ROTEIRO_BLOCOS:
        mp3_path = pasta_tmp / f"{bloco['id']}.mp3"
        print(f"[Render] Gerando narração pt-BR para '{bloco['id']}'...")
        await _gerar_tts(bloco["narracao"], mp3_path)
        dur_audio = _duracao_midia(mp3_path)
        dur_bloco = max(float(bloco["duracao_minima"]), dur_audio + 2.0)

        video_sem_audio = _preparar_video_base(bloco, pasta_tmp, dur_bloco)
        segmento_com_audio = pasta_tmp / f"{bloco['id']}_completo.mp4"

        _executar(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(video_sem_audio),
                "-i",
                str(mp3_path),
                "-af",
                "apad",
                "-t",
                f"{dur_bloco:.2f}",
                "-c:v",
                "libx264",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-ar",
                "44100",
                "-ac",
                "2",
                str(segmento_com_audio),
            ]
        )
        segmentos_finais.append(segmento_com_audio)
        duracao_total += dur_bloco

    lista_final = pasta_tmp / "lista_final.txt"
    lista_final.write_text(
        "\n".join(f"file '{seg}'" for seg in segmentos_finais) + "\n",
        encoding="utf-8",
    )

    saida_mp4 = DIR_SAIDA / "video_demonstracao.mp4"
    _executar(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(lista_final),
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "22",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            str(saida_mp4),
        ]
    )
    print(f"[Render] Vídeo final gerado em {saida_mp4} (duração ~{duracao_total / 60:.1f} min)")


def main() -> None:
    asyncio.run(renderizar_tudo())


if __name__ == "__main__":
    main()
