# Sistema IoT Inteligente com Agente LLM, Mensagens de Voz e Sala 3D Interativa

**Disciplina:** Sistemas IoT / Automação Inteligente — Projeto Unidade III  
**Tecnologias Principais:** Home Assistant, Eclipse Mosquitto (MQTT + WebSockets), Python, Node.js, Google Gemini API (Function Calling + Speech-to-Text), SQLite, Three.js e Web Audio API.

---

## 1. Objetivo do Projeto

Desenvolver um sistema completo de monitoramento e controle residencial inteligente capaz de interpretar pedidos em linguagem natural e mensagens de voz enviados em um grupo de WhatsApp. Entre os usuários e os atuadores simulados da sala opera um **Agente LLM (Gemini API)** equipado com ferramentas validadas por uma camada de segurança determinística, além de automações críticas independentes no **Home Assistant** e um **Gêmeo Digital 3D** em tempo real que representa visual e acusticamente o estado da sala.

---

## 2. Arquitetura do Sistema

A comunicação entre todos os módulos é desacoplada por meio do broker **Eclipse Mosquitto**, utilizando MQTT padrão (`1883`) para os microsserviços e MQTT sobre WebSockets (`9001`) para a visualização 3D no navegador.

```mermaid
flowchart LR
    WA["Grupo WhatsApp<br/>(Bot Terceiros)"] <-->|"Webhook / HTTP"| PW["Ponte WhatsApp<br/>(Node.js :3001)"]
    PW <-->|"bot/entrada & bot/saida"| MQTT["Broker Mosquitto<br/>(:1883 / WS :9001)"]
    AG["Agente LLM<br/>(Gemini API + Segurança)"] <-->|"MQTT"| MQTT
    AG <-->|"Histórico / Alertas / Auditoria"| DB[("SQLite WAL<br/>sistema_iot.db")]
    SIM["Simulador IoT<br/>(Física da Sala)"] <-->|"casa/sensores/* & casa/dispositivos/*"| MQTT
    SIM <-->|"Grava leituras & lê alertas"| DB
    HA["Home Assistant<br/>(:8123)"] <-->|"Entidades & Automações Fixas"| MQTT
    SALA["Sala 3D + Caixa de Som<br/>(Three.js + Web Audio :8080)"] <-->|"WebSockets :9001"| MQTT
```

### Papel de Cada Componente
- **Simulador IoT (`simulador_iot/`):** Modela a física de temperatura, umidade e ruído da sala, aplica o efeito dos atuadores (`ventilador`, `lampada`, `bomba_agua`, `caixa_som`), executa cenários de teste (`normal`, `onda_calor`, `queda_umidade`, `falha_sensor`, `modo_festa`) e avalia alertas personalizados gravados no SQLite.
- **Home Assistant (`home_assistant/`):** Exibe o painel com medidores, gráficos históricos e controles manuais, além de executar automações determinísticas que funcionam mesmo sem o agente LLM (alerta crítico quando temperatura ≥ 30 °C, alerta de falha de sensor e desligamento de segurança da bomba após 15 minutos).
- **Ponte WhatsApp (`ponte_whatsapp/`):** Serviço HTTP-MQTT sem lógica de decisão. Recebe eventos de texto e áudio da API de terceiros do grupo via `/webhook`, hospeda mídias temporariamente em `/midia` e encaminha mensagens entre o grupo e os tópicos `bot/entrada` e `bot/saida`.
- **Agente LLM (`agente_llm/`):** Consome `bot/entrada`, executa verificações de segurança, transcreve áudios via Gemini multimodal, aciona ferramentas via *Function Calling* (ou comandos diretos `/` no modo fallback) e publica a resposta em `bot/saida`.
- **Sala 3D (`sala_3d/`):** Interface web interativa construída em Three.js e Web Audio API, permitindo observar os dispositivos atuando em 3D, alternar cenários, testar o grupo do WhatsApp e ouvir a **Caixa de Som Interativa**.

---

## 3. Ferramentas (Tools) Implementadas no Agente

| Ferramenta | Parâmetros Principais | Descrição |
| :--- | :--- | :--- |
| `ler_sensor` | `nome` (`temperatura`, `umidade`, `ruido`) | Consulta a leitura atual via API REST do Home Assistant (quando configurada) ou telemetria MQTT/SQLite. Identifica explicitamente o estado `falha_sensor`. |
| `consultar_historico` | `sensor`, `horas` | Consulta a tabela `leituras_sensores` no SQLite e retorna média, mínimo, máximo, último valor e tendência (`subindo`, `caindo` ou `estavel`). |
| `controlar_dispositivo` | `nome`, `acao`, `duracao_minutos`, `modo_reativo` | Publica comandos nos tópicos fixos dos dispositivos permitidos (`ventilador`, `lampada`, `bomba_agua`, `caixa_som`), respeitando limites de tempo e confirmação. |
| `criar_alerta` | `sensor`, `condicao`, `valor` | Registra uma regra personalizada na tabela `alertas_usuario`, monitorada continuamente pelo simulador para notificar o grupo quando o limiar for cruzado. |
| `listar_dispositivos` | — | Retorna todos os atuadores permitidos da sala, estado atual (`LIGAR`/`DESLIGAR`), estilo e limites de segurança. |
| `tocar_audio_caixa` | `modo`, `texto`, `humor`, `volume`, `efeito_interfone`, `repetir_ultimo_audio` | Envia áudio gravado do usuário, fala sintetizada (TTS), som ambiente ou alerta crítico para a Caixa de Som 3D na sala. |

---

## 4. Segurança e Boas Práticas

1. **Números e Grupo Autorizados:** `GerenciadorSeguranca.verificar_autorizacao` valida o remetente contra `NUMEROS_AUTORIZADOS` (e o grupo contra `GRUPO_WHATSAPP_ID`). Mensagens de números desconhecidos são bloqueadas antes de alcançar o LLM e registradas como tentativa bloqueada.
2. **Allowlist de Ações e Tópicos:** Apenas as 6 funções declaradas em `FERRAMENTAS_PERMITIDAS` e os 4 dispositivos de `DISPOSITIVOS_PERMITIDOS` podem ser acionados. O agente nunca aceita nomes de tópicos MQTT arbitrários vindos do usuário ou do modelo.
3. **Confirmação para Ações Sensíveis:** Ligar a `bomba_agua` ou disparar áudio em modo `alerta_critico` / volume acima de `0.9` gera uma pendência temporária (TTL de 120 segundos) e exige resposta explícita `"SIM"` antes da execução.
4. **Limites Operacionais:** Controle de taxa por janela deslizante (`LIMITE_MSGS_POR_MINUTO`, padrão 10 msg/min por remetente) e tetos de acionamento contínuo (`LIMITE_MAX_BOMBA_MIN=15`, `LIMITE_MAX_VENTILADOR_MIN=120`) reforçados tanto no simulador quanto no Home Assistant.
5. **Log de Auditoria:** Toda solicitação (autorizada ou bloqueada) é gravada na tabela `auditoria` do SQLite e em `/dados/auditoria.jsonl`, contendo remetente, transcrição (quando áudio), decisão, ferramentas chamadas e resultado.
6. **Fallback Determinístico:** Se a Gemini API estiver indisponível ou ocorrer falha de rede, as automações críticas do Home Assistant permanecem operacionais e o módulo `fallback.py` responde imediatamente a comandos diretos como `/status`, `/ligar ventilador`, `/desligar`, `/historico`, `/cenario` e `/tocar`.
7. **Proteção de Credenciais:** Chaves de API, tokens e IDs de grupo ficam isolados em `.env` (listado no `.gitignore`), mantendo apenas um modelo seguro em `.env.example`.

---

## 5. Desafio Criativo: Mensagens de Voz + Caixa de Som Reativa em 3D

O desafio criativo escolhido foi **Mensagens de Voz (Speech-to-Text)** integrado a um **Gêmeo Digital 3D com Interfone Acústico Reativo**:

- **Transcrição e Interpretação Multimodal (`transcritor_audio.py`):** Ao receber um áudio do WhatsApp (ou gravado diretamente pelo microfone no simulador), o agente envia os bytes de áudio para o modelo **Gemini** com saída estruturada em JSON, extraindo a transcrição fiel em português, o humor predominante na fala (`calmo`, `animado`, `urgente`, `festa`) e se o usuário deseja enviar um recado para o ambiente.
- **Reprodução na Caixa de Som 3D (`caixa_som_audio.js` + `cena_sala.js`):**
  - Se o usuário pede um comando IoT por voz (*"Liga o ventilador"*), o agente executa a ferramenta correspondente e anima o ventilador 3D.
  - Se o usuário manda um recado para a sala (*"Avisa aí na sala que eu já tô chegando!"*), o agente chama `tocar_audio_caixa` com `repetir_ultimo_audio=True`: a Caixa de Som 3D na estante reproduz a voz real enviada (com filtro opcional de interfone via `BiquadFilterNode`), pulsa o *woofer* conforme os graves analisados pelo `AnalyserNode`, ajusta a cor do anel LED conforme o humor da mensagem, anima 8 barras de equalizador e emite anéis de onda sonora pelo cômodo.
  - No cenário `modo_festa` (ou `humor="festa"`), a lâmpada da sala entra automaticamente em `modo_reativo`, mudando de cor em sincronia com a energia sonora.

---

## 6. Roteiro Sugerido do Vídeo (~10 min)

| Tempo | Demonstração |
| :--- | :--- |
| **1 min** | Mostrar o `simulador_iot` publicando telemetria, o painel do Home Assistant atualizando os gráficos e a Sala 3D sincronizada. |
| **2 min** | Ativar o cenário `onda_calor`, observar a temperatura cruzar `30 °C` e mostrar a automação fixa do Home Assistant disparando o alerta no grupo e o bipe na Caixa de Som 3D (sem LLM). |
| **3 min** | Enviar comandos diretos (`/status`, `/ligar ventilador`) e perguntas em linguagem natural (*"Tá quente aí? Liga o ventilador se passar de 28°"*, *"Como foi a temperatura nas últimas 3 horas?"*, *"Me avisa quando a umidade cair abaixo de 40%"*). |
| **1 min** | Demonstrar segurança: testar envio por número não autorizado (bloqueio imediato) e acionar `bomba_agua` mostrando o pedido de confirmação (`SIM`) e o log de auditoria. |
| **2 min** | Demonstrar o desafio criativo: enviar uma mensagem de voz pedindo status e outra mandando um recado para a sala, mostrando a transcrição pelo Gemini e a Caixa de Som 3D reproduzindo o áudio com equalizador e luz reativa. |
| **1 min** | Resumo da arquitetura, decisões técnicas e aprendizados do projeto. |

---

## 7. Uso Responsável de Inteligência Artificial

Ferramentas de inteligência artificial foram utilizadas como apoio no desenvolvimento deste projeto, especificamente na criação dos dispositivos IoT simulados, na construção da sala 3D interativa e na estruturação da integração com a API de terceiros do WhatsApp, além de auxílio geral na organização, documentação e revisão do código. Todas as decisões de arquitetura, regras de segurança, limites operacionais e validações finais foram revisadas e ajustadas para atender integralmente aos requisitos da disciplina.
