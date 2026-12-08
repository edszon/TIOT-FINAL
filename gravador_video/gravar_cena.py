"""Gravador sincronizado de cenas (WhatsApp Web real + Sala 3D + Home Assistant)."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import time
from pathlib import Path

import paho.mqtt.client as mqtt
import requests
from playwright.sync_api import sync_playwright

PONTE_URL = os.getenv("PONTE_LOCAL_URL", "http://127.0.0.1:3001").rstrip("/")
SALA_3D_URL = os.getenv("SALA_3D_LOCAL_URL", "http://127.0.0.1:8088").rstrip("/")
HA_URL = os.getenv("HA_LOCAL_URL", "http://127.0.0.1:8124").rstrip("/")
MQTT_HOST = os.getenv("MQTT_LOCAL_HOST", "127.0.0.1")
MQTT_PORTA = int(os.getenv("MQTT_PORTA", "1883"))
DIR_GRAVACOES = Path(os.getenv("DIR_GRAVACOES", "/gravacoes"))
CHROMIUM_BIN = os.getenv("CHROMIUM_EXECUTABLE", "/usr/bin/chromium")


def _publicar_cenario(cenario: str) -> None:
    if not cenario:
        return
    cliente = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="gravador_cenario")
    cliente.connect(MQTT_HOST, MQTT_PORTA, keepalive=30)
    cliente.loop_start()
    cliente.publish("casa/simulacao/cenario/comando", json.dumps({"cenario": cenario}))
    time.sleep(0.5)
    cliente.loop_stop()
    cliente.disconnect()


def _aguardar_ou_sinal(duracao: int, arquivo_sinal: Path) -> None:
    inicio = time.time()
    while True:
        if arquivo_sinal.exists():
            arquivo_sinal.unlink(missing_ok=True)
            print("[Gravador] Sinal de parada recebido.")
            break
        if duracao > 0 and (time.time() - inicio) >= duracao:
            break
        time.sleep(0.4)


def gravar_cena(args: argparse.Namespace) -> None:
    pasta_cena = DIR_GRAVACOES / args.cena
    pasta_nav = pasta_cena / "navegador"
    pasta_cena.mkdir(parents=True, exist_ok=True)
    if pasta_nav.exists():
        shutil.rmtree(pasta_nav)
    pasta_nav.mkdir(parents=True, exist_ok=True)

    arquivo_sinal = DIR_GRAVACOES / "parar"
    arquivo_sinal.unlink(missing_ok=True)

    usa_wa = "wa" in args.modo
    usa_sala = "sala" in args.modo
    usa_ha = "ha" in args.modo
    split_screen = usa_wa and (usa_sala or usa_ha)

    largura = 960 if split_screen else 1920
    altura = 1080

    if args.cenario:
        print(f"[Gravador] Definindo cenário '{args.cenario}'...")
        _publicar_cenario(args.cenario)

    if usa_wa and args.abrir_grupo:
        resp = requests.post(f"{PONTE_URL}/gravacao/abrir-grupo", json={}, timeout=10)
        print(f"[Gravador] Abrir grupo no WhatsApp Web: {resp.status_code} {resp.text}")
        time.sleep(1.5)

    if usa_wa:
        resp = requests.post(
            f"{PONTE_URL}/gravacao/iniciar",
            json={"nome_cena": args.cena},
            timeout=10,
        )
        print(f"[Gravador] WhatsApp Web gravando: {resp.status_code} {resp.text}")

    video_gerado: str | None = None

    if usa_sala or usa_ha:
        url_alvo = SALA_3D_URL if usa_sala else HA_URL
        with sync_playwright() as p:
            navegador = p.chromium.launch(
                executable_path=CHROMIUM_BIN,
                headless=True,
                args=[
                    "--no-sandbox",
                    "--disable-setuid-sandbox",
                    "--disable-dev-shm-usage",
                    "--use-gl=angle",
                    "--use-angle=swiftshader",
                    "--enable-webgl",
                    "--ignore-gpu-blocklist",
                ],
            )
            contexto = navegador.new_context(
                viewport={"width": largura, "height": altura},
                record_video_dir=str(pasta_nav),
                record_video_size={"width": largura, "height": altura},
            )
            pagina = contexto.new_page()
            pagina.goto(url_alvo, wait_until="domcontentloaded", timeout=30000)
            time.sleep(2.5)

            if usa_sala:
                try:
                    pagina.click("#btn_ativar_audio", timeout=3000)
                except Exception:
                    pass
                if args.recolher_chat:
                    try:
                        pagina.click("#painel_direito .btn_recolher", timeout=2000)
                    except Exception:
                        pass
                if args.recolher_esquerdo:
                    try:
                        pagina.click("#painel_esquerdo .btn_recolher", timeout=2000)
                    except Exception:
                        pass

            if usa_ha and args.ha_usuario and args.ha_senha:
                try:
                    if pagina.locator("input[name='username']").count() > 0:
                        pagina.fill("input[name='username']", args.ha_usuario)
                        pagina.fill("input[name='password']", args.ha_senha)
                        pagina.click("mwc-button, button[type='submit']")
                        time.sleep(3)
                except Exception as erro_ha:
                    print(f"[Gravador] Aviso login HA: {erro_ha}")

            print(f"[Gravador] Cena '{args.cena}' capturando ({args.duracao}s)...")
            _aguardar_ou_sinal(args.duracao, arquivo_sinal)

            caminho_tmp = pagina.video.path() if pagina.video else None
            contexto.close()
            navegador.close()

            if caminho_tmp and os.path.exists(caminho_tmp):
                destino = pasta_cena / "navegador.webm"
                shutil.move(caminho_tmp, destino)
                video_gerado = str(destino)
    else:
        print(f"[Gravador] Cena '{args.cena}' capturando apenas WhatsApp Web ({args.duracao}s)...")
        _aguardar_ou_sinal(args.duracao, arquivo_sinal)

    meta_wa = None
    if usa_wa:
        resp = requests.post(f"{PONTE_URL}/gravacao/parar", json={}, timeout=10)
        if resp.ok:
            meta_wa = resp.json()
        print(f"[Gravador] WhatsApp Web parado: {meta_wa}")

    meta_cena = {
        "cena": args.cena,
        "modo": args.modo,
        "video_navegador": video_gerado,
        "meta_wa": meta_wa,
    }
    (pasta_cena / "meta_cena.json").write_text(
        json.dumps(meta_cena, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"[Gravador] Metadados salvos em {pasta_cena / 'meta_cena.json'}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Grava cena do sistema IoT em container.")
    parser.add_argument("--cena", required=True, help="Nome identificador da cena")
    parser.add_argument(
        "--modo",
        default="sala_e_wa",
        choices=["sala_e_wa", "ha_e_wa", "sala_3d", "ha", "wa"],
        help="Layout de captura",
    )
    parser.add_argument("--duracao", type=int, default=30, help="Duração em segundos (0 = até /gravacoes/parar)")
    parser.add_argument("--cenario", default="", help="Cenário MQTT opcional para ativar antes")
    parser.add_argument("--abrir-grupo", action="store_true", help="Abre o grupo no WhatsApp Web antes de gravar")
    parser.add_argument("--recolher-chat", action="store_true", help="Recolhe o simulador lateral da Sala 3D")
    parser.add_argument("--recolher-esquerdo", action="store_true", help="Recolhe o painel esquerdo da Sala 3D")
    parser.add_argument("--ha-usuario", default=os.getenv("HA_USUARIO", ""))
    parser.add_argument("--ha-senha", default=os.getenv("HA_SENHA", ""))
    args = parser.parse_args()
    gravar_cena(args)


if __name__ == "__main__":
    main()
