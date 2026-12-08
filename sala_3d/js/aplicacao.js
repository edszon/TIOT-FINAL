/**
 * Aplicação principal da Sala Inteligente 3D.
 * Integra MQTT via WebSockets (porta 9001), Cena Three.js, Motor de Áudio
 * e Simulador do Grupo WhatsApp, com Modo Demonstração Local caso offline.
 */

import { MotorCaixaSom } from "./caixa_som_audio.js";
import { CenaSala3D } from "./cena_sala.js";
import { PainelWhatsApp } from "./painel_whatsapp.js";

const urlBrokerWs = `ws://${window.location.hostname || "localhost"}:9001`;
const urlPonteHttp = window.location.origin;

const motorAudio = new MotorCaixaSom(urlPonteHttp);
const cenaSala = new CenaSala3D(document.getElementById("container_3d"), motorAudio);

let clienteMqtt = null;
let mqttConectado = false;
let modoDemoLocal = false;
let timerBalao = null;

const elIndicador = document.getElementById("indicador_mqtt");
const elSubtitulo = document.getElementById("subtitulo_conexao");
const elTemp = document.getElementById("valor_temperatura");
const elUmid = document.getElementById("valor_umidade");
const elRuido = document.getElementById("valor_ruido");
const elStatusSensor = document.getElementById("valor_status_sensor");
const elCardTemp = document.getElementById("card_temperatura");
const elBoxAuditoria = document.getElementById("box_auditoria");
const elBalao = document.getElementById("balao_caixa_som");
const elTextoBalao = document.getElementById("texto_balao_caixa");
const elTagHumor = document.getElementById("tag_humor_caixa");
const btnAtivarAudio = document.getElementById("btn_ativar_audio");

function mostrarBalaoCaixa(texto, humor = "calmo") {
  elTextoBalao.textContent = texto;
  elTagHumor.textContent = String(humor || "calmo").toUpperCase();
  elBalao.classList.remove("oculto");
  clearTimeout(timerBalao);
  timerBalao = setTimeout(() => elBalao.classList.add("oculto"), 7000);
}

motorAudio.aoMudarStatus = (texto, humor) => mostrarBalaoCaixa(texto, humor);

function atualizarInterfaceTelemetria(dados) {
  cenaSala.atualizarEstado(dados);

  const status = dados.status_sensor || cenaSala.estado.status_sensor;
  elStatusSensor.textContent = status;

  if (status === "falha_sensor" || dados.temperatura == null) {
    elTemp.textContent = "FALHA";
    elUmid.textContent = "FALHA";
    elRuido.textContent = "-- dB";
    elCardTemp.classList.add("alerta");
  } else {
    const temp = Number(dados.temperatura);
    const umid = Number(dados.umidade);
    const ruido = Number(dados.ruido ?? 33);
    elTemp.textContent = `${temp.toFixed(1)} °C`;
    elUmid.textContent = `${umid.toFixed(1)} %`;
    elRuido.textContent = `${ruido.toFixed(1)} dB`;
    elCardTemp.classList.toggle("alerta", temp >= 30);
  }

  const cenarioAtual = dados.cenario || cenaSala.estado.cenario;
  document.querySelectorAll(".btn_cenario").forEach((btn) => {
    btn.classList.toggle("ativo", btn.getAttribute("data-cenario") === cenarioAtual);
  });

  const disps = dados.dispositivos || cenaSala.estado.dispositivos;
  Object.entries(disps).forEach(([nome, info]) => {
    const badge = document.getElementById(`estado_${nome}`);
    if (badge) {
      const ligado = Boolean(info.ligado);
      badge.textContent = ligado ? "LIGADO" : "DESLIGADO";
      badge.classList.toggle("ligado", ligado);
    }
  });
}

async function enviarEntradaMqtt(payload) {
  if (mqttConectado && clienteMqtt) {
    clienteMqtt.publish("bot/entrada", JSON.stringify(payload));
    return;
  }

  // Modo demonstração offline caso o usuário abra a Sala 3D sem Docker
  if (payload.tipo === "audio") {
    await motorAudio.tocarEvento({
      tipo: "audio_enviado",
      texto: "Modo Demo Local: reproduzindo seu áudio na caixa de som 3D!",
      humor: "animado",
      audio_base64: payload.audio_base64,
      mime_type: payload.mime_type,
      efeito_interfone: true,
    });
    painelChat.adicionarBolha(
      "agente",
      "🔊 (Modo Demo Local sem broker MQTT) Seu áudio foi reproduzido direto na Caixa de Som 3D! Conecte o Docker + GEMINI_API_KEY para Speech-to-Text completo."
    );
  } else {
    painelChat.adicionarBolha(
      "sistema",
      "Broker MQTT desconectado — operando em Modo Demonstração Local apenas visual."
    );
  }
}

const painelChat = new PainelWhatsApp({
  aoEnviarTexto: (texto, remetente) => {
    enviarEntradaMqtt({
      id_mensagem: `web_${Date.now()}`,
      remetente,
      grupo_id: "simulador_web",
      eh_grupo: true,
      tipo: "texto",
      texto,
    });
  },
  aoEnviarAudio: async ({ audio_base64, mime_type, remetente }) => {
    let urlAudio = "";
    let urlAudioPublica = "";
    try {
      const resp = await fetch(`${urlPonteHttp}/midia`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ audio_base64, mime_type }),
      });
      if (resp.ok) {
        const dados = await resp.json();
        urlAudio = dados.url_audio || "";
        urlAudioPublica = dados.url_audio_publica || "";
      }
    } catch {
      // Sem ponte HTTP acessível; envia base64 diretamente no MQTT
    }

    await enviarEntradaMqtt({
      id_mensagem: `web_audio_${Date.now()}`,
      remetente,
      grupo_id: "simulador_web",
      eh_grupo: true,
      tipo: "audio",
      texto: "",
      url_audio: urlAudio,
      url_audio_publica: urlAudioPublica,
      audio_base64: urlAudio ? "" : audio_base64,
      mime_type,
    });
  },
});

function conectarMqtt() {
  if (typeof window.mqtt === "undefined") {
    elSubtitulo.textContent = "Biblioteca MQTT indisponível — Modo Demonstração Local";
    iniciarLoopDemoLocal();
    return;
  }

  clienteMqtt = window.mqtt.connect(urlBrokerWs, {
    clientId: `sala_3d_${Math.random().toString(16).slice(2, 8)}`,
    reconnectPeriod: 4000,
  });

  const timeoutDemo = setTimeout(() => {
    if (!mqttConectado) {
      modoDemoLocal = true;
      elSubtitulo.textContent = "Modo Demonstração Local (aguardando broker :9001)";
      iniciarLoopDemoLocal();
    }
  }, 3500);

  clienteMqtt.on("connect", () => {
    clearTimeout(timeoutDemo);
    mqttConectado = true;
    modoDemoLocal = false;
    elIndicador.classList.add("conectado");
    elSubtitulo.textContent = `Conectado ao MQTT (${urlBrokerWs})`;

    clienteMqtt.subscribe([
      "casa/sensores/telemetria",
      "casa/dispositivos/resumo",
      "casa/dispositivos/caixa_som/tocar",
      "casa/auditoria/evento",
      "bot/saida",
    ]);
  });

  clienteMqtt.on("close", () => {
    mqttConectado = false;
    elIndicador.classList.remove("conectado");
    elSubtitulo.textContent = "Reconectando ao broker MQTT...";
  });

  clienteMqtt.on("message", (topico, buffer) => {
    const bruto = buffer.toString("utf-8").trim();
    try {
      if (topico === "casa/sensores/telemetria") {
        atualizarInterfaceTelemetria(JSON.parse(bruto));
        return;
      }

      if (topico === "casa/dispositivos/resumo") {
        atualizarInterfaceTelemetria({ dispositivos: JSON.parse(bruto) });
        return;
      }

      if (topico === "casa/dispositivos/caixa_som/tocar") {
        const evento = JSON.parse(bruto);
        motorAudio.tocarEvento(evento);
        return;
      }

      if (topico === "casa/auditoria/evento") {
        const aud = JSON.parse(bruto);
        elBoxAuditoria.innerHTML =
          `<strong>Remetente:</strong> ${aud.remetente}<br>` +
          (aud.transcricao ? `<strong>Voz:</strong> "${aud.transcricao}"<br>` : "") +
          `<strong>Ação:</strong> ${aud.decisao || "Resposta direta"}`;
        return;
      }

      if (topico === "bot/saida") {
        const dados = bruto.startsWith("{") ? JSON.parse(bruto) : { texto: bruto, origem: "sistema" };
        const origem = dados.origem && dados.origem !== "agente_llm" ? "sistema" : "agente";
        painelChat.adicionarBolha(origem, dados.texto || bruto);
      }
    } catch (erro) {
      console.warn("[Sala 3D] Erro ao processar mensagem MQTT:", erro);
    }
  });
}

function iniciarLoopDemoLocal() {
  setInterval(() => {
    if (!modoDemoLocal) return;
    const est = cenaSala.estado;
    const alvoT = est.cenario === "onda_calor" ? 33.5 : 25.0;
    const alvoU = est.cenario === "queda_umidade" ? 28.0 : 55.0;
    est.temperatura = Number((est.temperatura + (alvoT - est.temperatura) * 0.12 - (est.dispositivos.ventilador.ligado ? 0.35 : 0)).toFixed(1));
    est.umidade = Number((est.umidade + (alvoU - est.umidade) * 0.12 + (est.dispositivos.bomba_agua.ligado ? 1.1 : 0)).toFixed(1));
    atualizarInterfaceTelemetria(est);
  }, 2000);
}

// Botões de cenário
document.querySelectorAll(".btn_cenario").forEach((btn) => {
  btn.addEventListener("click", () => {
    const cenario = btn.getAttribute("data-cenario");
    if (mqttConectado && clienteMqtt) {
      clienteMqtt.publish("casa/simulacao/cenario/comando", JSON.stringify({ cenario }));
    } else {
      cenaSala.estado.cenario = cenario;
      cenaSala.estado.status_sensor = cenario === "falha_sensor" ? "falha_sensor" : "online";
      if (cenario === "modo_festa") {
        cenaSala.estado.dispositivos.lampada.estilo = "modo_reativo";
        motorAudio.humorAtual = "festa";
      }
      atualizarInterfaceTelemetria(cenaSala.estado);
    }
  });
});

// Botões de dispositivos
document.querySelectorAll(".btn_dispositivo").forEach((btn) => {
  btn.addEventListener("click", () => {
    const nome = btn.getAttribute("data-dispositivo");
    const atualLigado = Boolean(cenaSala.estado.dispositivos[nome]?.ligado);
    const acao = atualLigado ? "DESLIGAR" : "LIGAR";

    if (mqttConectado && clienteMqtt) {
      clienteMqtt.publish(`casa/dispositivos/${nome}/comando`, acao);
    } else {
      cenaSala.estado.dispositivos[nome].ligado = !atualLigado;
      atualizarInterfaceTelemetria(cenaSala.estado);
    }
  });
});

// Alternar luz reativa ao som
document.getElementById("btn_luz_reativa").addEventListener("click", () => {
  const atual = cenaSala.estado.dispositivos.lampada.estilo;
  const proximo = atual === "modo_reativo" ? "quente" : "modo_reativo";
  if (mqttConectado && clienteMqtt) {
    clienteMqtt.publish("casa/dispositivos/lampada/estilo", JSON.stringify({ estilo: proximo }));
  } else {
    cenaSala.estado.dispositivos.lampada.estilo = proximo;
    atualizarInterfaceTelemetria(cenaSala.estado);
  }
});

// Testar caixa de som localmente
document.getElementById("btn_testar_caixa").addEventListener("click", async () => {
  await motorAudio.desbloquearAudio();
  const evento = {
    tipo: "fala_tts",
    texto: "Olá! Caixa de som interativa da sala funcionando em tempo real!",
    humor: "animado",
    volume: 0.9,
  };
  if (mqttConectado && clienteMqtt) {
    clienteMqtt.publish("casa/dispositivos/caixa_som/tocar", JSON.stringify(evento));
  } else {
    motorAudio.tocarEvento(evento);
  }
});

// Desbloquear Web Audio API por interação do usuário
btnAtivarAudio.addEventListener("click", async () => {
  await motorAudio.desbloquearAudio();
  btnAtivarAudio.classList.add("ativo");
  btnAtivarAudio.textContent = "🔊 Áudio da Sala Ativo";
});

// Recolher painéis laterais
document.querySelectorAll(".btn_recolher").forEach((btn) => {
  btn.addEventListener("click", () => {
    const alvo = document.getElementById(btn.getAttribute("data-alvo"));
    alvo.classList.toggle("recolhido");
  });
});

atualizarInterfaceTelemetria(cenaSala.estado);
conectarMqtt();
