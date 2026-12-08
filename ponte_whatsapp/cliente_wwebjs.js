/**
 * Cliente headless do WhatsApp Web usando whatsapp-web.js + LocalAuth.
 * Apenas recebe mensagens (texto e voz) e envia respostas do tópico bot/saida
 * para o grupo configurado, sem nenhuma lógica de decisão.
 */

const fs = require("fs");
const path = require("path");
const qrcode = require("qrcode-terminal");
const { Client, LocalAuth } = require("whatsapp-web.js");

function limparLocksChromium(pastaSessao = "./.wwebjs_auth/session") {
  for (const nome of ["SingletonLock", "SingletonCookie", "SingletonSocket"]) {
    const alvo = path.join(pastaSessao, nome);
    try {
      fs.rmSync(alvo, { force: true });
    } catch {
      // ignora caso não exista
    }
  }
}

function limparNumero(valor) {
  if (!valor) return "";
  return String(valor).split("@")[0].replace(/\D/g, "");
}

function criarClienteWhatsappWeb({
  grupoPadraoId,
  aceitarPropriasMensagens = false,
  aoReceberMensagem,
}) {
  let conectado = false;
  let ultimoQr = "";
  let numeroConectado = "";
  let gruposDetectados = [];
  let gravacaoAtiva = false;
  let promessaGravacao = null;
  let estadoGravacao = null;
  const idsEnviadosPeloBot = new Set();

  const opcoesPuppeteer = {
    headless: true,
    args: [
      "--no-sandbox",
      "--disable-setuid-sandbox",
      "--disable-dev-shm-usage",
      "--disable-gpu",
      "--no-first-run",
    ],
  };

  if (process.env.PUPPETEER_EXECUTABLE_PATH) {
    opcoesPuppeteer.executablePath = process.env.PUPPETEER_EXECUTABLE_PATH;
  }

  const cliente = new Client({
    authStrategy: new LocalAuth({ dataPath: "./.wwebjs_auth" }),
    puppeteer: opcoesPuppeteer,
  });

  cliente.on("qr", (qr) => {
    ultimoQr = qr;
    conectado = false;
    console.log("\n[WhatsApp Web] Escaneie o QR Code abaixo no seu celular (Aparelhos Conectados):");
    qrcode.generate(qr, { small: true });
  });

  cliente.on("authenticated", () => {
    ultimoQr = "";
    console.log("[WhatsApp Web] Autenticado com sucesso! Sessão salva em .wwebjs_auth/");
  });

  cliente.on("auth_failure", (mensagem) => {
    conectado = false;
    console.error("[WhatsApp Web] Falha de autenticação:", mensagem);
  });

  cliente.on("disconnected", (motivo) => {
    conectado = false;
    console.warn("[WhatsApp Web] Desconectado:", motivo);
  });

  cliente.on("ready", async () => {
    conectado = true;
    ultimoQr = "";
    numeroConectado = limparNumero(cliente.info?.wid?.user || "");
    console.log(`[WhatsApp Web] Cliente pronto em modo headless! Número: ${numeroConectado || "desconhecido"}`);

    try {
      const chats = await cliente.getChats();
      const grupos = chats.filter((c) => c.isGroup);
      gruposDetectados = grupos.map((g) => ({
        nome: g.name || "Sem nome",
        id: g.id._serialized,
      }));
      if (gruposDetectados.length > 0) {
        console.log("[WhatsApp Web] Grupos encontrados (copie o ID desejado para GRUPO_WHATSAPP_ID no .env):");
        gruposDetectados.forEach((g) => {
          console.log(`   • ${g.nome} => ${g.id}`);
        });
      }
    } catch (erro) {
      console.warn("[WhatsApp Web] Não foi possível listar grupos:", erro.message);
    }
  });

  const eventoEscuta = aceitarPropriasMensagens ? "message_create" : "message";
  cliente.on(eventoEscuta, async (msg) => {
    try {
      const idMensagem = msg.id?._serialized || `wweb_${Date.now()}`;

      // Evita responder às mensagens enviadas pelo próprio bot
      if (idsEnviadosPeloBot.has(idMensagem)) {
        return;
      }
      if (msg.fromMe && !aceitarPropriasMensagens) {
        return;
      }

      const chat = await msg.getChat();
      const ehGrupo = Boolean(chat?.isGroup || String(msg.from || "").endsWith("@g.us"));
      const grupoId = ehGrupo ? (chat?.id?._serialized || msg.from || "") : "";
      const remetenteBruto = ehGrupo ? (msg.author || msg.from) : msg.from;

      let nomeRemetente = "";
      let numeroContato = "";
      try {
        const contato = await msg.getContact();
        nomeRemetente = contato?.pushname || contato?.name || "";
        numeroContato = limparNumero(contato?.number || "");
      } catch {
        nomeRemetente = "";
      }

      const remetente =
        (msg.fromMe && numeroConectado) ||
        numeroContato ||
        limparNumero(remetenteBruto);

      let tipo = "texto";
      let audioBase64 = "";
      let mimeType = "audio/ogg";
      const texto = String(msg.body || "").trim();

      if (msg.hasMedia && (msg.type === "ptt" || msg.type === "audio")) {
        const midia = await msg.downloadMedia();
        if (midia?.data) {
          tipo = "audio";
          audioBase64 = midia.data;
          mimeType = midia.mimetype || "audio/ogg";
        }
      }

      if (!texto && !audioBase64) {
        return;
      }

      console.log(
        `[WhatsApp Web] Recebida (${tipo}) em ${grupoId || "privado"} de ${remetente}${nomeRemetente ? " (" + nomeRemetente + ")" : ""}`
      );

      await aoReceberMensagem({
        id_mensagem: idMensagem,
        remetente,
        nome_remetente: nomeRemetente,
        grupo_id: grupoId,
        eh_grupo: ehGrupo,
        tipo,
        texto,
        url_audio: "",
        audio_base64: audioBase64,
        mime_type: mimeType,
      });
    } catch (erro) {
      console.error("[WhatsApp Web] Erro ao processar mensagem recebida:", erro.message);
    }
  });

  async function enviarMensagemGrupo(grupoId, texto) {
    const destino = grupoId || grupoPadraoId;
    if (!conectado) {
      console.warn("[WhatsApp Web] Cliente ainda não conectado; mensagem não enviada:", texto);
      return { enviado: false, motivo: "nao_conectado" };
    }
    if (!destino) {
      console.warn("[WhatsApp Web] GRUPO_WHATSAPP_ID não definido; mensagem não enviada:", texto);
      return { enviado: false, motivo: "sem_grupo_destino" };
    }

    const enviada = await cliente.sendMessage(destino, texto);
    const idEnviado = enviada?.id?._serialized;
    if (idEnviado) {
      idsEnviadosPeloBot.add(idEnviado);
      if (idsEnviadosPeloBot.size > 200) {
        const primeiro = idsEnviadosPeloBot.values().next().value;
        idsEnviadosPeloBot.delete(primeiro);
      }
    }
    return { enviado: true, id: idEnviado || null };
  }

  async function abrirGrupoNaTela(grupoId) {
    const destino = grupoId || grupoPadraoId;
    if (!cliente.pupPage) {
      throw new Error("Página do WhatsApp Web ainda não inicializada.");
    }
    await cliente.pupPage.setViewport({ width: 960, height: 1080 });

    const grupoInfo = gruposDetectados.find((g) => g.id === destino);
    const nomeGrupo = grupoInfo?.nome || "";

    if (destino) {
      const abriuViaStore = await cliente.pupPage.evaluate(async (chatId) => {
        try {
          if (window.Store?.Cmd?.openChatAt && window.Store?.Chat?.get) {
            const chat = await window.Store.Chat.get(chatId);
            if (chat) {
              await window.Store.Cmd.openChatAt(chat);
              return true;
            }
          }
        } catch {
          // tenta fallback visual
        }
        return false;
      }, destino);

      if (!abriuViaStore && nomeGrupo) {
        await cliente.pupPage.evaluate((titulo) => {
          const alvos = Array.from(document.querySelectorAll("span[title]"));
          const item = alvos.find((el) => el.getAttribute("title") === titulo);
          if (item) item.click();
        }, nomeGrupo);
      }
    }

    return { ok: true, grupo_id: destino, nome_grupo: nomeGrupo };
  }

  async function pararGravacaoTela() {
    if (!gravacaoAtiva && !promessaGravacao) {
      return { parado: true, aviso: "Nenhuma gravação ativa." };
    }
    gravacaoAtiva = false;
    if (promessaGravacao) {
      try {
        await promessaGravacao;
      } catch {
        // ignora erro ao encerrar loop
      }
      promessaGravacao = null;
    }
    const resumo = estadoGravacao ? { ...estadoGravacao } : { total_frames: 0 };
    estadoGravacao = null;
    return resumo;
  }

  async function iniciarGravacaoTela(nomeCena, diretorioBase = "/app/gravacoes") {
    if (!cliente.pupPage) {
      throw new Error("Página do WhatsApp Web ainda não inicializada.");
    }
    if (gravacaoAtiva) {
      await pararGravacaoTela();
    }

    const nomeSeguro = String(nomeCena || "cena").replace(/[^a-zA-Z0-9_-]/g, "_");
    const pastaWa = path.join(diretorioBase, nomeSeguro, "wa");
    fs.mkdirSync(pastaWa, { recursive: true });
    for (const arq of fs.readdirSync(pastaWa)) {
      if (arq.endsWith(".jpg") || arq === "meta_wa.json") {
        fs.rmSync(path.join(pastaWa, arq), { force: true });
      }
    }

    await cliente.pupPage.setViewport({ width: 960, height: 1080 });

    gravacaoAtiva = true;
    const inicioMs = Date.now();
    let indice = 0;

    estadoGravacao = {
      cena: nomeSeguro,
      pasta_wa: pastaWa,
      total_frames: 0,
      duracao_seg: 0,
      fps_real: 3.0,
    };

    promessaGravacao = (async () => {
      while (gravacaoAtiva) {
        const inicioFrame = Date.now();
        indice += 1;
        const nomeArquivo = `frame_${String(indice).padStart(5, "0")}.jpg`;
        try {
          await cliente.pupPage.screenshot({
            path: path.join(pastaWa, nomeArquivo),
            type: "jpeg",
            quality: 85,
          });
          estadoGravacao.total_frames = indice;
        } catch (erroShot) {
          console.warn("[WhatsApp Web] Falha ao capturar frame:", erroShot.message);
        }

        const gasto = Date.now() - inicioFrame;
        const espera = Math.max(40, 333 - gasto);
        await new Promise((resolve) => setTimeout(resolve, espera));
      }

      const duracaoSeg = Math.max(0.5, (Date.now() - inicioMs) / 1000);
      const fpsReal = estadoGravacao.total_frames > 0
        ? Number((estadoGravacao.total_frames / duracaoSeg).toFixed(3))
        : 3.0;
      estadoGravacao.duracao_seg = Number(duracaoSeg.toFixed(3));
      estadoGravacao.fps_real = fpsReal;
      fs.writeFileSync(
        path.join(pastaWa, "meta_wa.json"),
        JSON.stringify(estadoGravacao, null, 2),
        "utf-8"
      );
    })();

    return { gravando: true, cena: nomeSeguro, pasta_wa: pastaWa };
  }

  limparLocksChromium("./.wwebjs_auth/session");

  cliente.initialize().catch((erro) => {
    console.error("[WhatsApp Web] Erro ao inicializar Chromium/WhatsApp:", erro);
  });

  return {
    estaConectado: () => conectado,
    obterQrAtual: () => ultimoQr,
    obterGrupos: () => gruposDetectados,
    obterNumeroConectado: () => numeroConectado,
    enviarMensagemGrupo,
    abrirGrupoNaTela,
    iniciarGravacaoTela,
    pararGravacaoTela,
  };
}

module.exports = {
  criarClienteWhatsappWeb,
};
