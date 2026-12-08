/**
 * Simulador visual do Grupo WhatsApp na Sala 3D.
 * Permite enviar texto, comandos diretos e mensagens de voz reais pelo microfone.
 */

export class PainelWhatsApp {
  constructor({ aoEnviarTexto, aoEnviarAudio }) {
    this.aoEnviarTexto = aoEnviarTexto;
    this.aoEnviarAudio = aoEnviarAudio;

    this.listaMensagens = document.getElementById("mensagens_chat");
    this.formChat = document.getElementById("form_chat");
    this.inputMensagem = document.getElementById("input_mensagem");
    this.selectRemetente = document.getElementById("select_remetente");
    this.btnGravarVoz = document.getElementById("btn_gravar_voz");
    this.statusGravacao = document.getElementById("status_gravacao");

    this.gravador = null;
    this.partesAudio = [];
    this.gravando = false;

    this._configurarEventos();
  }

  _obterRemetenteAtual() {
    return this.selectRemetente?.value || "simulador_web";
  }

  adicionarBolha(origem, texto, detalheExtra = "") {
    if (!this.listaMensagens || !texto) return;
    const div = document.createElement("div");
    div.className = `bolha ${
      origem === "usuario"
        ? "bolha_usuario"
        : origem === "sistema"
        ? "bolha_sistema"
        : "bolha_agente"
    }`;
    div.textContent = detalheExtra ? `${texto}\n${detalheExtra}` : texto;
    this.listaMensagens.appendChild(div);
    this.listaMensagens.scrollTop = this.listaMensagens.scrollHeight;
  }

  _configurarEventos() {
    this.formChat.addEventListener("submit", (e) => {
      e.preventDefault();
      const texto = this.inputMensagem.value.trim();
      if (!texto) return;

      const remetente = this._obterRemetenteAtual();
      this.adicionarBolha("usuario", texto, remetente !== "simulador_web" ? `(de: ${remetente})` : "");
      this.inputMensagem.value = "";
      this.aoEnviarTexto(texto, remetente);
    });

    document.querySelectorAll(".chip_atalho").forEach((chip) => {
      chip.addEventListener("click", () => {
        const msg = chip.getAttribute("data-msg") || "";
        this.inputMensagem.value = msg;
        this.formChat.requestSubmit();
      });
    });

    this.btnGravarVoz.addEventListener("click", () => {
      if (this.gravando) {
        this._pararGravacao();
      } else {
        this._iniciarGravacao();
      }
    });
  }

  async _iniciarGravacao() {
    if (!navigator.mediaDevices?.getUserMedia) {
      this.adicionarBolha("sistema", "Seu navegador não permite captura de microfone neste contexto.");
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mimePreferido = MediaRecorder.isTypeSupported("audio/webm") ? "audio/webm" : "";
      this.gravador = mimePreferido
        ? new MediaRecorder(stream, { mimeType: mimePreferido })
        : new MediaRecorder(stream);

      this.partesAudio = [];
      this.gravando = true;
      this.btnGravarVoz.classList.add("gravando");
      this.statusGravacao.textContent = "🔴 Gravando... clique em 🎙️ novamente para enviar!";

      this.gravador.ondataavailable = (evento) => {
        if (evento.data && evento.data.size > 0) {
          this.partesAudio.push(evento.data);
        }
      };

      this.gravador.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        const mimeFinal = this.gravador.mimeType || "audio/webm";
        const blob = new Blob(this.partesAudio, { type: mimeFinal });
        const leitor = new FileReader();
        leitor.onloadend = () => {
          const dataUrl = String(leitor.result || "");
          const base64 = dataUrl.includes(",") ? dataUrl.split(",")[1] : dataUrl;
          const remetente = this._obterRemetenteAtual();
          this.adicionarBolha("usuario", "🎙️ [Mensagem de voz enviada]", "Processando Speech-to-Text...");
          this.aoEnviarAudio({
            audio_base64: base64,
            mime_type: mimeFinal.split(";")[0],
            remetente,
          });
        };
        leitor.readAsDataURL(blob);
      };

      this.gravador.start();
    } catch (erro) {
      this.adicionarBolha("sistema", `Não foi possível acessar o microfone: ${erro.message}`);
    }
  }

  _pararGravacao() {
    if (this.gravador && this.gravando) {
      this.gravando = false;
      this.btnGravarVoz.classList.remove("gravando");
      this.statusGravacao.textContent = "Clique em 🎙️ para gravar um áudio";
      this.gravador.stop();
    }
  }
}
