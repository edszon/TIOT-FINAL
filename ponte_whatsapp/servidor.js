/**
 * Servidor Express da Ponte WhatsApp <-> MQTT.
 * Apenas encaminha mensagens recebidas (via whatsapp-web.js headless ou webhook
 * de terceiros) para "bot/entrada" e envia mensagens de "bot/saida" ao grupo.
 */

require("dotenv").config();

const cors = require("cors");
const express = require("express");
const fs = require("fs");
const mqtt = require("mqtt");
const path = require("path");
const QRCode = require("qrcode");

const {
  extrairMensagemWebhook,
  enviarMensagemGrupo,
} = require("./adaptador_whatsapp");
const { criarClienteWhatsappWeb } = require("./cliente_wwebjs");

const PORTA = Number(process.env.PONTE_PORTA || 3001);
const MQTT_HOST = process.env.MQTT_HOST || "mosquitto";
const MQTT_PORTA = Number(process.env.MQTT_PORTA || 1883);
const WHATSAPP_PROVEDOR = (process.env.WHATSAPP_PROVEDOR || "whatsapp_web").toLowerCase();
const WHATSAPP_API_URL = process.env.WHATSAPP_API_URL || "";
const WHATSAPP_API_TOKEN = process.env.WHATSAPP_API_TOKEN || "";
const WHATSAPP_INSTANCIA = process.env.WHATSAPP_INSTANCIA || "principal";
const GRUPO_WHATSAPP_ID = process.env.GRUPO_WHATSAPP_ID || "";
const ACEITAR_PROPRIAS_MENSAGENS =
  String(process.env.ACEITAR_PROPRIAS_MENSAGENS || "false").toLowerCase() === "true";
const PUBLICO_PONTE_URL = (process.env.PUBLICO_PONTE_URL || `http://localhost:${PORTA}`).replace(/\/$/, "");

const DIRETORIO_MIDIA = path.join(__dirname, "midia");
fs.mkdirSync(DIRETORIO_MIDIA, { recursive: true });

function extensaoPorMime(mimeType) {
  const limpo = String(mimeType || "").toLowerCase();
  if (limpo.includes("mpeg") || limpo.includes("mp3")) return "mp3";
  if (limpo.includes("wav")) return "wav";
  if (limpo.includes("webm")) return "webm";
  if (limpo.includes("mp4") || limpo.includes("m4a")) return "m4a";
  return "ogg";
}

function salvarAudioBase64(audioBase64, mimeType, idMensagem) {
  const conteudoLimpo = String(audioBase64).includes(",")
    ? String(audioBase64).split(",", 2)[1]
    : String(audioBase64);
  const buffer = Buffer.from(conteudoLimpo, "base64");
  const ext = extensaoPorMime(mimeType);
  const nomeSeguro = `${String(idMensagem).replace(/[^a-zA-Z0-9_-]/g, "_")}_${Date.now()}.${ext}`;
  const caminho = path.join(DIRETORIO_MIDIA, nomeSeguro);
  fs.writeFileSync(caminho, buffer);
  return {
    nomeArquivo: nomeSeguro,
    urlInterna: `http://ponte_whatsapp:${PORTA}/midia/${nomeSeguro}`,
    urlPublica: `${PUBLICO_PONTE_URL}/midia/${nomeSeguro}`,
  };
}

const app = express();
app.use(cors());
app.use(express.json({ limit: "15mb" }));
app.use("/midia", express.static(DIRETORIO_MIDIA));

let mqttConectado = false;
const clienteMqtt = mqtt.connect(`mqtt://${MQTT_HOST}:${MQTT_PORTA}`, {
  clientId: "ponte_whatsapp_grupo",
  reconnectPeriod: 3000,
});

function publicarEntradaNormalizada(msg) {
  let urlAudio = msg.url_audio || "";
  let urlAudioPublica = msg.url_audio || "";

  if (msg.tipo === "audio" && msg.audio_base64 && !urlAudio) {
    const salvo = salvarAudioBase64(msg.audio_base64, msg.mime_type, msg.id_mensagem);
    urlAudio = salvo.urlInterna;
    urlAudioPublica = salvo.urlPublica;
  }

  const payloadEntrada = {
    id_mensagem: msg.id_mensagem,
    remetente: msg.remetente,
    nome_remetente: msg.nome_remetente,
    grupo_id: msg.grupo_id || GRUPO_WHATSAPP_ID,
    eh_grupo: msg.eh_grupo,
    tipo: msg.tipo,
    texto: msg.texto,
    url_audio: urlAudio,
    url_audio_publica: urlAudioPublica,
    audio_base64: !urlAudio ? msg.audio_base64 : "",
    mime_type: msg.mime_type,
  };

  clienteMqtt.publish("bot/entrada", JSON.stringify(payloadEntrada));
}

let clienteWwebjs = null;
if (WHATSAPP_PROVEDOR === "whatsapp_web") {
  clienteWwebjs = criarClienteWhatsappWeb({
    grupoPadraoId: GRUPO_WHATSAPP_ID,
    aceitarPropriasMensagens: ACEITAR_PROPRIAS_MENSAGENS,
    aoReceberMensagem: async (msg) => {
      publicarEntradaNormalizada(msg);
    },
  });
}

clienteMqtt.on("connect", () => {
  mqttConectado = true;
  console.log(`[Ponte WhatsApp] Conectado ao broker MQTT (${MQTT_HOST}:${MQTT_PORTA})`);
  clienteMqtt.subscribe("bot/saida", (erro) => {
    if (erro) {
      console.error("[Ponte WhatsApp] Falha ao assinar bot/saida:", erro.message);
    }
  });
});

clienteMqtt.on("close", () => {
  mqttConectado = false;
});

clienteMqtt.on("message", async (topico, payloadBuffer) => {
  if (topico !== "bot/saida") return;

  const bruto = payloadBuffer.toString("utf-8").trim();
  if (!bruto) return;

  let texto = bruto;
  let grupoId = GRUPO_WHATSAPP_ID;

  if (bruto.startsWith("{")) {
    try {
      const dados = JSON.parse(bruto);
      texto = dados.texto || dados.mensagem || "";
      if (dados.grupo_id && dados.grupo_id !== "simulador_web") {
        grupoId = dados.grupo_id;
      }
    } catch {
      texto = bruto;
    }
  }

  if (!texto) return;

  try {
    if (WHATSAPP_PROVEDOR === "whatsapp_web" && clienteWwebjs) {
      await clienteWwebjs.enviarMensagemGrupo(grupoId, texto);
    } else {
      await enviarMensagemGrupo({
        grupoId,
        texto,
        provedor: WHATSAPP_PROVEDOR,
        apiUrl: WHATSAPP_API_URL,
        apiToken: WHATSAPP_API_TOKEN,
        instancia: WHATSAPP_INSTANCIA,
      });
    }
  } catch (erro) {
    console.error("[Ponte WhatsApp] Erro ao enviar resposta ao grupo:", erro.message);
  }
});

app.get("/saude", (_req, res) => {
  res.json({
    status: "ok",
    mqtt_conectado: mqttConectado,
    provedor_whatsapp: WHATSAPP_PROVEDOR,
    whatsapp_web_conectado: clienteWwebjs ? clienteWwebjs.estaConectado() : null,
    api_configurada: Boolean(WHATSAPP_API_URL),
    grupo_padrao: GRUPO_WHATSAPP_ID || null,
  });
});

app.get("/qr", async (_req, res) => {
  if (!clienteWwebjs) {
    return res.json({ modo: WHATSAPP_PROVEDOR, mensagem: "Modo whatsapp_web não está ativo." });
  }
  const qrTexto = clienteWwebjs.obterQrAtual();
  let qrDataUrl = null;
  if (qrTexto) {
    try {
      qrDataUrl = await QRCode.toDataURL(qrTexto, { width: 300, margin: 2 });
    } catch {
      qrDataUrl = null;
    }
  }
  return res.json({
    conectado: clienteWwebjs.estaConectado(),
    numero_conectado: clienteWwebjs.obterNumeroConectado(),
    qr_data_url: qrDataUrl,
    grupos: clienteWwebjs.obterGrupos(),
  });
});

app.get("/conectar", (_req, res) => {
  res.setHeader("Content-Type", "text/html; charset=utf-8");
  res.send(`<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Conectar WhatsApp Web — Sala IoT</title>
  <style>
    body {
      font-family: "Segoe UI", system-ui, sans-serif;
      background: #0b101b;
      color: #f1f5f9;
      margin: 0;
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 24px;
    }
    .cartao {
      background: #131c2e;
      border: 1px solid rgba(255,255,255,0.12);
      border-radius: 16px;
      padding: 26px;
      max-width: 560px;
      width: 100%;
      text-align: center;
      box-shadow: 0 20px 50px rgba(0,0,0,0.45);
    }
    h1 { font-size: 1.3rem; margin: 0 0 8px 0; }
    p { color: #94a3b8; font-size: 0.92rem; line-height: 1.45; }
    #area_qr {
      margin: 18px auto;
      background: #ffffff;
      border-radius: 12px;
      padding: 12px;
      width: 324px;
      min-height: 324px;
      display: flex;
      align-items: center;
      justify-content: center;
      color: #334155;
      font-weight: 600;
    }
    #area_qr img { display: block; width: 300px; height: 300px; }
    .oculto { display: none !important; }
    .status_ok {
      background: rgba(34,197,94,0.16);
      border: 1px solid rgba(34,197,94,0.4);
      color: #86efac;
      padding: 12px;
      border-radius: 10px;
      margin: 14px 0;
      font-weight: 600;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      margin-top: 12px;
      text-align: left;
      font-size: 0.85rem;
    }
    th, td {
      border-bottom: 1px solid rgba(255,255,255,0.1);
      padding: 8px 6px;
    }
    code {
      background: rgba(0,0,0,0.35);
      padding: 2px 6px;
      border-radius: 5px;
      font-size: 0.8rem;
    }
    button {
      background: #38bdf8;
      color: #082f49;
      border: none;
      border-radius: 6px;
      padding: 5px 10px;
      font-weight: 700;
      cursor: pointer;
      font-size: 0.78rem;
    }
  </style>
</head>
<body>
  <div class="cartao">
    <h1>Pareamento WhatsApp Web (Headless)</h1>
    <p id="instrucao">Abra o WhatsApp no celular → <strong>Aparelhos conectados</strong> → <strong>Conectar aparelho</strong> e aponte a câmera para o QR Code abaixo:</p>

    <div id="area_qr">Gerando QR Code...</div>

    <div id="area_conectado" class="oculto">
      <div class="status_ok" id="texto_conectado">✅ WhatsApp conectado!</div>
      <p>Copie o ID do seu grupo abaixo e informe aqui no chat (ou coloque em <code>GRUPO_WHATSAPP_ID</code> no <code>.env</code>):</p>
      <table>
        <thead><tr><th>Grupo</th><th>ID (GRUPO_WHATSAPP_ID)</th><th></th></tr></thead>
        <tbody id="tabela_grupos"></tbody>
      </table>
    </div>
  </div>

  <script>
    async function atualizar() {
      try {
        const resp = await fetch("/qr", { cache: "no-store" });
        const dados = await resp.json();
        const areaQr = document.getElementById("area_qr");
        const areaOk = document.getElementById("area_conectado");
        const instrucao = document.getElementById("instrucao");

        if (dados.conectado) {
          areaQr.classList.add("oculto");
          instrucao.classList.add("oculto");
          areaOk.classList.remove("oculto");
          document.getElementById("texto_conectado").textContent =
            "✅ WhatsApp conectado!" + (dados.numero_conectado ? " (Número: " + dados.numero_conectado + ")" : "");

          const tbody = document.getElementById("tabela_grupos");
          const grupos = dados.grupos || [];
          tbody.innerHTML = grupos.length
            ? grupos.map((g) =>
                "<tr><td>" + g.nome + "</td><td><code>" + g.id + "</code></td>" +
                "<td><button onclick=\\"navigator.clipboard.writeText('" + g.id + "')\\">Copiar</button></td></tr>"
              ).join("")
            : "<tr><td colspan='3'>Carregando lista de grupos...</td></tr>";
          return;
        }

        areaOk.classList.add("oculto");
        instrucao.classList.remove("oculto");
        areaQr.classList.remove("oculto");

        if (dados.qr_data_url) {
          areaQr.innerHTML = '<img src="' + dados.qr_data_url + '" alt="QR Code WhatsApp" />';
        } else {
          areaQr.textContent = "Aguardando QR Code do WhatsApp Web...";
        }
      } catch {
        document.getElementById("area_qr").textContent = "Reconectando à ponte...";
      }
    }

    atualizar();
    setInterval(atualizar, 3000);
  </script>
</body>
</html>`);
});

// Divide texto longo em blocos <= 180 caracteres para geração de TTS pt-BR
function dividirTextoTts(texto, limite = 180) {
  const palavras = String(texto || "").trim().split(/\s+/);
  const blocos = [];
  let atual = "";
  for (const palavra of palavras) {
    if ((atual + " " + palavra).trim().length > limite) {
      if (atual) blocos.push(atual);
      atual = palavra.slice(0, limite);
    } else {
      atual = atual ? `${atual} ${palavra}` : palavra;
    }
  }
  if (atual) blocos.push(atual);
  return blocos;
}

// Rota TTS pt-BR real (evita sotaque em inglês do SpeechSynthesis do navegador)
app.get("/tts", async (req, res) => {
  try {
    const texto = String(req.query.texto || "").trim();
    if (!texto) {
      return res.status(400).json({ erro: "Parâmetro 'texto' é obrigatório." });
    }

    const blocos = dividirTextoTts(texto, 180);
    const buffers = [];

    for (const bloco of blocos) {
      const url = `https://translate.google.com/translate_tts?ie=UTF-8&tl=pt-BR&client=tw-ob&q=${encodeURIComponent(bloco)}`;
      const resp = await fetch(url, {
        headers: {
          "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
          Referer: "https://translate.google.com/",
        },
      });
      if (!resp.ok) {
        throw new Error(`Falha ao gerar TTS pt-BR (HTTP ${resp.status})`);
      }
      const arr = await resp.arrayBuffer();
      buffers.push(Buffer.from(arr));
    }

    const audioFinal = Buffer.concat(buffers);
    console.log(`[Ponte WhatsApp] TTS pt-BR gerado (${audioFinal.length} bytes)`);
    res.setHeader("Content-Type", "audio/mpeg");
    res.setHeader("Cache-Control", "no-store");
    return res.send(audioFinal);
  } catch (erro) {
    console.error("[Ponte WhatsApp] Erro no endpoint /tts:", erro.message);
    return res.status(502).json({ erro: erro.message });
  }
});

// Endpoint auxiliar para hospedar áudios gravados pelo simulador web
app.post("/midia", (req, res) => {
  try {
    const { audio_base64, mime_type = "audio/webm" } = req.body || {};
    if (!audio_base64) {
      return res.status(400).json({ erro: "Campo audio_base64 é obrigatório." });
    }
    const salvo = salvarAudioBase64(audio_base64, mime_type, "web");
    return res.json({
      url_audio: salvo.urlInterna,
      url_audio_publica: salvo.urlPublica,
    });
  } catch (erro) {
    return res.status(500).json({ erro: erro.message });
  }
});

// Webhook que recebe mensagens de texto e voz do bot WhatsApp de terceiros
app.post("/webhook", (req, res) => {
  try {
    const msg = extrairMensagemWebhook(req.body, WHATSAPP_PROVEDOR);
    if (msg.ignorar) {
      return res.json({ status: "ignorado", motivo: msg.motivo });
    }

    publicarEntradaNormalizada(msg);
    return res.json({ status: "encaminhado_mqtt", id_mensagem: msg.id_mensagem, tipo: msg.tipo });
  } catch (erro) {
    console.error("[Ponte WhatsApp] Erro no webhook:", erro);
    return res.status(500).json({ erro: erro.message });
  }
});

// Endpoints de controle de gravação da tela real do WhatsApp Web
app.post("/gravacao/abrir-grupo", async (req, res) => {
  if (!clienteWwebjs) {
    return res.status(400).json({ erro: "Modo whatsapp_web não está ativo." });
  }
  try {
    const grupoId = req.body?.grupo_id || GRUPO_WHATSAPP_ID;
    const resultado = await clienteWwebjs.abrirGrupoNaTela(grupoId);
    return res.json(resultado);
  } catch (erro) {
    return res.status(500).json({ erro: erro.message });
  }
});

app.post("/gravacao/iniciar", async (req, res) => {
  if (!clienteWwebjs) {
    return res.status(400).json({ erro: "Modo whatsapp_web não está ativo." });
  }
  try {
    const nomeCena = req.body?.nome_cena || `cena_${Date.now()}`;
    const resultado = await clienteWwebjs.iniciarGravacaoTela(nomeCena, "/app/gravacoes");
    return res.json(resultado);
  } catch (erro) {
    return res.status(500).json({ erro: erro.message });
  }
});

app.post("/gravacao/parar", async (_req, res) => {
  if (!clienteWwebjs) {
    return res.status(400).json({ erro: "Modo whatsapp_web não está ativo." });
  }
  try {
    const resultado = await clienteWwebjs.pararGravacaoTela();
    return res.json(resultado);
  } catch (erro) {
    return res.status(500).json({ erro: erro.message });
  }
});

app.listen(PORTA, () => {
  console.log(`[Ponte WhatsApp] Servidor HTTP ouvindo na porta ${PORTA} (provedor: ${WHATSAPP_PROVEDOR})`);
});
