/**
 * Adaptador para APIs de Bot WhatsApp de Terceiros (em Grupo).
 *
 * Responsabilidade única: traduzir o webhook da API externa para o formato
 * interno da ponte e enviar respostas de volta ao grupo configurado.
 * NÃO contém lógica de decisão nem regras do agente LLM.
 */

function limparNumero(valor) {
  if (!valor) return "";
  return String(valor).split("@")[0].replace(/\D/g, "");
}

/**
 * Extrai os campos normalizados a partir do payload do webhook recebido.
 * Suporta os provedores: "generico", "evolution" (Evolution API) e "custom".
 */
function extrairMensagemWebhook(corpo, provedor = "generico") {
  const modo = (provedor || "generico").toLowerCase();

  if (modo === "evolution") {
    const dados = corpo?.data || corpo;
    const chave = dados?.key || {};
    const mensagem = dados?.message || {};

    // Ignora mensagens enviadas pelo próprio bot para evitar loops
    if (chave.fromMe === true) {
      return { ignorar: true, motivo: "Mensagem enviada pelo próprio bot" };
    }

    const remoteJid = chave.remoteJid || "";
    const ehGrupo = remoteJid.endsWith("@g.us");
    const remetenteBruto = ehGrupo ? (chave.participant || remoteJid) : remoteJid;

    const texto =
      mensagem.conversation ||
      mensagem.extendedTextMessage?.text ||
      mensagem.imageMessage?.caption ||
      "";

    const audioMsg = mensagem.audioMessage || null;
    const ehAudio = Boolean(audioMsg || corpo?.tipo === "audio");

    return {
      ignorar: false,
      id_mensagem: chave.id || `evo_${Date.now()}`,
      remetente: limparNumero(remetenteBruto),
      nome_remetente: dados?.pushName || "",
      grupo_id: ehGrupo ? remoteJid : "",
      eh_grupo: ehGrupo,
      tipo: ehAudio ? "audio" : "texto",
      texto: String(texto || "").trim(),
      url_audio: audioMsg?.url || dados?.mediaUrl || "",
      audio_base64: dados?.base64 || mensagem?.base64 || "",
      mime_type: audioMsg?.mimetype || "audio/ogg",
    };
  }

  if (modo === "custom") {
    /*
     * =========================================================================
     * PONTO DE AJUSTE PARA API DE TERCEIROS PERSONALIZADA (ex.: Z-API, WPPConnect,
     * Baileys HTTP, Twilio, Meta Cloud API, etc.):
     * Mapeie os campos abaixo de acordo com o JSON enviado pelo seu provedor.
     * =========================================================================
     */
    const ehProprioBot = Boolean(corpo?.fromMe || corpo?.isFromMe);
    if (ehProprioBot) {
      return { ignorar: true, motivo: "Mensagem do próprio bot" };
    }

    const grupoId = corpo?.groupId || corpo?.chatId || corpo?.remoteJid || "";
    const ehGrupo = Boolean(corpo?.isGroup || String(grupoId).endsWith("@g.us"));
    const remetente = limparNumero(corpo?.sender || corpo?.participant || corpo?.phone || corpo?.from);
    const audioBase64 = corpo?.audioBase64 || corpo?.media?.base64 || "";
    const urlAudio = corpo?.audioUrl || corpo?.media?.url || "";
    const ehAudio = Boolean(corpo?.type === "audio" || corpo?.type === "ptt" || audioBase64 || urlAudio);

    return {
      ignorar: false,
      id_mensagem: corpo?.messageId || `custom_${Date.now()}`,
      remetente,
      nome_remetente: corpo?.senderName || "",
      grupo_id: ehGrupo ? grupoId : "",
      eh_grupo: ehGrupo,
      tipo: ehAudio ? "audio" : "texto",
      texto: String(corpo?.text || corpo?.body || "").trim(),
      url_audio: urlAudio,
      audio_base64: audioBase64,
      mime_type: corpo?.mimeType || "audio/ogg",
    };
  }

  // Modo padrão "generico" (fácil para testes com curl, Postman ou webhook intermediário)
  if (corpo?.enviado_pelo_bot === true || corpo?.fromMe === true) {
    return { ignorar: true, motivo: "Mensagem do próprio bot" };
  }

  const grupoId = corpo?.grupo_id || corpo?.group_id || "";
  const ehGrupo = corpo?.eh_grupo !== undefined ? Boolean(corpo.eh_grupo) : Boolean(grupoId);
  const audioBase64 = corpo?.audio_base64 || "";
  const urlAudio = corpo?.url_audio || "";
  const tipo = corpo?.tipo || (audioBase64 || urlAudio ? "audio" : "texto");

  return {
    ignorar: false,
    id_mensagem: corpo?.id_mensagem || `gen_${Date.now()}`,
    remetente: limparNumero(corpo?.remetente || corpo?.from || "desconhecido") || String(corpo?.remetente || "desconhecido"),
    nome_remetente: corpo?.nome_remetente || "",
    grupo_id: grupoId,
    eh_grupo: ehGrupo,
    tipo,
    texto: String(corpo?.texto || corpo?.mensagem || "").trim(),
    url_audio: urlAudio,
    audio_base64: audioBase64,
    mime_type: corpo?.mime_type || "audio/ogg",
  };
}

/**
 * Envia uma mensagem de texto para o grupo configurado via API HTTP de terceiros.
 */
async function enviarMensagemGrupo({
  grupoId,
  texto,
  provedor,
  apiUrl,
  apiToken,
  instancia,
}) {
  if (!apiUrl) {
    console.log(`[Ponte WhatsApp - Modo Simulado] Envio para grupo (${grupoId || "padrão"}): ${texto}`);
    return { enviado: false, simulado: true };
  }

  const modo = (provedor || "generico").toLowerCase();
  const destino = grupoId || process.env.GRUPO_WHATSAPP_ID || "";

  let urlFinal = apiUrl;
  let corpoEnvio = {
    grupo_id: destino,
    texto,
    instancia,
  };
  const cabecalhos = {
    "Content-Type": "application/json",
  };

  if (apiToken) {
    cabecalhos.Authorization = `Bearer ${apiToken}`;
    cabecalhos.apikey = apiToken;
  }

  if (modo === "evolution") {
    // Formato padrão Evolution API v2: /message/sendText/{instancia}
    if (!apiUrl.includes("/message/sendText")) {
      urlFinal = `${apiUrl.replace(/\/$/, "")}/message/sendText/${instancia || "principal"}`;
    }
    corpoEnvio = {
      number: destino,
      text: texto,
    };
  } else if (modo === "custom") {
    // Ajuste aqui caso sua API de terceiros espere outros nomes de campo
    corpoEnvio = {
      chatId: destino,
      message: texto,
      instance: instancia,
    };
  }

  const resposta = await fetch(urlFinal, {
    method: "POST",
    headers: cabecalhos,
    body: JSON.stringify(corpoEnvio),
  });

  if (!resposta.ok) {
    const detalhe = await resposta.text();
    throw new Error(`Erro HTTP ${resposta.status} na API WhatsApp: ${detalhe}`);
  }

  return { enviado: true, simulado: false };
}

module.exports = {
  extrairMensagemWebhook,
  enviarMensagemGrupo,
};
