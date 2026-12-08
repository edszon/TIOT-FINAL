# Sistema IoT Inteligente com Agente LLM (Gemini + Home Assistant + MQTT + WhatsApp + Sala 3D)

# GRAVAÇÃO: https://drive.google.com/file/d/1eCumcWNim1IZ51uXpbri6YpLhSkkOXuu/view?usp=sharing

Projeto completo da **Unidade III** integrando **Home Assistant**, **Broker MQTT (Mosquitto)**, **Simulador IoT Físico**, **Ponte para Bot WhatsApp de Terceiros (em Grupo)**, **Agente LLM com Function Calling e Speech-to-Text via Gemini API**, além de um **Gêmeo Digital 3D interativo** com **Caixa de Som Reativa (Interfone Acústico)**.

---

## Arquitetura Geral

```text
Simulador IoT (Python) ──MQTT──► Mosquitto (:1883 / WS :9001) ◄──► Home Assistant (:8124)
                                       ▲            ▲
                                       │            │
                                       ▼            ▼
WhatsApp (Grupo / API 3º) ◄──► Ponte WhatsApp (:3001) ◄──MQTT──► Agente LLM (Gemini API)
                                                                          │
                                                                          ▼
                                                              Sala 3D + Caixa de Som (:8088)
```

---

## Estrutura do Projeto

- `docker-compose.yml` — Orquestra todos os 6 serviços em rede isolada (`rede_iot`).
- `.env.example` — Modelo das variáveis de ambiente (copiar para `.env`).
- `mosquitto/config/mosquitto.conf` — Broker MQTT na porta `1883` e WebSockets na porta `9001`.
- `home_assistant/`
  - `configuration.yaml` — Sensores, switches e seletor de cenários via MQTT.
  - `automations.yaml` — Automação fixa (sem LLM) para temperatura ≥ 30 °C, falha de sensor e desligamento automático de segurança da bomba.
  - `dashboard.yaml` — Painel Lovelace pronto para importar no Home Assistant.
- `simulador_iot/` — Física térmica/hídrica/acústica da sala, cenários (`normal`, `onda_calor`, `queda_umidade`, `falha_sensor`, `modo_festa`), persistência SQLite e alertas personalizados.
- `agente_llm/` — Agente com **Gemini API** (Function Calling + transcrição nativa de áudio `transcritor_audio.py`), camada de segurança (`seguranca.py`), comandos diretos de fallback (`fallback.py`) e trilha de auditoria.
- `ponte_whatsapp/` — Servidor Express sem lógica de decisão conectando webhooks de APIs WhatsApp de terceiros aos tópicos `bot/entrada` e `bot/saida`.
- `sala_3d/` — Aplicação web Three.js + Web Audio API com os eletrodomésticos simulados, chat do grupo com gravação de voz e Caixa de Som 3D reativa.
- `docs/documento_projeto.md` — Documento técnico do projeto (arquitetura, ferramentas, segurança, desafio criativo e uso responsável de IA).

---

## Como Executar

### 1. Configurar variáveis de ambiente
Copie `.env.example` para `.env`:

```bash
cp .env.example .env
```

Edite o `.env` e preencha no mínimo:
- `GEMINI_API_KEY`: sua chave da **Google Gemini API**.
- `NUMEROS_AUTORIZADOS`: números permitidos no grupo (apenas dígitos com DDI+DDD, separados por vírgula).
- `GRUPO_WHATSAPP_ID`: JID/ID do grupo do WhatsApp (ex.: `120363000000000000@g.us`).
- `WHATSAPP_PROVEDOR`: padrão **`whatsapp_web`** (roda o WhatsApp Web headless via `whatsapp-web.js` com QR Code no log e sessão salva em `.wwebjs_auth/`). Caso prefira usar uma API externa, altere para `generico`, `evolution` ou `custom`.

### 2. Subir os containers

```bash
docker compose up --build -d
```

### 2.1. Conectar o WhatsApp Web Headless (primeira vez)
1. Acompanhe o log da ponte para visualizar o QR Code:
   ```bash
   docker compose logs -f ponte_whatsapp
   ```
2. No celular, abra **WhatsApp → Aparelhos Conectados → Conectar um aparelho** e escaneie o QR Code exibido no terminal.
3. Assim que conectar, o log listará automaticamente os grupos encontrados com seus IDs (`...@g.us`). Copie o ID do seu grupo para `GRUPO_WHATSAPP_ID` no `.env` e reinicie apenas a ponte (`docker compose up -d ponte_whatsapp`) — a sessão fica salva em `ponte_whatsapp/.wwebjs_auth/`.

### 3. Configurar o Home Assistant
1. Acesse **`http://localhost:8124`** e crie sua conta local inicial.
2. Vá em **Configurações → Dispositivos e Serviços → Adicionar Integração → MQTT**.
3. Informe o broker **`mosquitto`** e porta **`1883`**.
4. Para carregar o painel pronto:
   - Na tela inicial, clique no ícone de lápis (**Editar painel**) → menu de três pontos → **Editor de configuração bruto**.
   - Cole o conteúdo de `home_assistant/dashboard.yaml` e salve.

### 4. Abrir a Sala 3D Interativa
Acesse **`http://localhost:8088`**:
1. Clique em **🔊 Ativar Áudio da Sala** no topo direito para liberar a Web Audio API do navegador.
2. Teste enviar mensagens de texto ou clique em **🎙️** no painel direito para gravar uma mensagem de voz real!
3. Experimente os cenários no painel esquerdo (`Onda de Calor`, `Queda Umidade`, `Falha Sensor`, `Modo Festa`).

---

## Conectando sua API de WhatsApp de Terceiros (Grupo)

Aponte o webhook do seu provedor para:
```text
POST http://<SEU_IP_OU_NGROK>:3001/webhook
```

- Se usar **Evolution API v2**, defina `WHATSAPP_PROVEDOR=evolution` no `.env`.
- Se usar outro provedor (Z-API, WPPConnect, Baileys HTTP etc.), defina `WHATSAPP_PROVEDOR=custom` e ajuste o mapeamento de campos indicado em `ponte_whatsapp/adaptador_whatsapp.js`.
- Para testar localmente via terminal (`WHATSAPP_PROVEDOR=generico`):

```bash
curl -X POST http://localhost:3001/webhook \
  -H "Content-Type: application/json" \
  -d '{
    "remetente": "5583999999999",
    "grupo_id": "120363000000000000@g.us",
    "eh_grupo": true,
    "tipo": "texto",
    "texto": "Tá quente aí? Liga o ventilador se passar de 28°."
  }'
```

---

## Principais Tópicos MQTT

| Tópico | Direção | Função |
| :--- | :--- | :--- |
| `casa/sensores/temperatura` | Simulador → HA | Temperatura atual (°C) |
| `casa/sensores/umidade` | Simulador → HA | Umidade atual (%) |
| `casa/sensores/ruido` | Simulador → HA | Nível de ruído (dB) |
| `casa/sensores/status` | Simulador → HA | `online` ou `falha_sensor` |
| `casa/sensores/telemetria` | Simulador → Agente / Sala 3D | Pacote JSON completo da sala |
| `casa/dispositivos/<nome>/comando` | HA / Agente / 3D → Simulador | `LIGAR` ou `DESLIGAR` (`ventilador`, `lampada`, `bomba_agua`, `caixa_som`) |
| `casa/dispositivos/<nome>/estado` | Simulador → HA / Sala 3D | Estado atual do atuador |
| `casa/dispositivos/caixa_som/tocar` | Agente / HA → Sala 3D / Simulador | Dispara áudio, TTS ou alerta na Caixa de Som 3D |
| `casa/simulacao/cenario/comando` | HA / Sala 3D → Simulador | Troca cenário climático |
| `bot/entrada` | Ponte / Sala 3D → Agente | Mensagens de texto ou áudio vindas do grupo |
| `bot/saida` | Agente / HA / Simulador → Ponte / Sala 3D | Respostas e alertas para o grupo |

---

## Exemplos de Comandos Suportados

- **Linguagem Natural:**
  - *"Tá quente aí? Liga o ventilador se passar de 28°."*
  - *"Como foi a temperatura nas últimas 3 horas?"*
  - *"Me avisa quando a umidade cair abaixo de 40%."*
  - *"Liga a bomba d'água por 5 minutos."* (exige responder `SIM` para confirmar!)
- **Mensagens de Voz (Desafio Criativo):**
  - Grave um áudio dizendo: *"Avisa na sala que o café ficou pronto!"* → o Gemini transcreve, detecta que é recado para o ambiente e reproduz sua voz real na Caixa de Som 3D com efeito de interfone e equalizador reativo!
- **Comandos Diretos (Fallback sem LLM):**
  - `/status`, `/ligar ventilador`, `/desligar ventilador`, `/historico temperatura 3`, `/cenario onda_calor`, `/tocar Olá sala!`, `/ajuda`.
