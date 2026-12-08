/**
 * Motor de Áudio da Caixa de Som 3D (Web Audio API + SpeechSynthesis).
 * Analisa frequências em tempo real para animar o woofer, as barras de
 * equalizador 3D e as luzes reativas da sala.
 */

export class MotorCaixaSom {
  constructor(urlPonteHttp = "") {
    this.urlPonteHttp = urlPonteHttp;
    this.contextoAudio = null;
    this.analisador = null;
    this.ganhoPrincipal = null;
    this.dadosFrequencia = null;
    this.audioDesbloqueado = false;
    this.tocandoAgora = false;
    this.humorAtual = "calmo";
    this.falaAtivaAte = 0;
    this.fonteAtual = null;
    this.aoMudarStatus = null;
    this.vozesDisponiveis = [];

    if ("speechSynthesis" in window) {
      this._carregarVozes();
      window.speechSynthesis.addEventListener("voiceschanged", () => this._carregarVozes());
    }
  }

  _carregarVozes() {
    this.vozesDisponiveis = window.speechSynthesis.getVoices() || [];
  }

  async desbloquearAudio() {
    if (!this.contextoAudio) {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      this.contextoAudio = new AudioCtx();
      this.analisador = this.contextoAudio.createAnalyser();
      this.analisador.fftSize = 128;
      this.analisador.smoothingTimeConstant = 0.78;

      this.ganhoPrincipal = this.contextoAudio.createGain();
      this.ganhoPrincipal.gain.value = 0.85;

      this.analisador.connect(this.ganhoPrincipal);
      this.ganhoPrincipal.connect(this.contextoAudio.destination);
      this.dadosFrequencia = new Uint8Array(this.analisador.frequencyBinCount);
    }

    if (this.contextoAudio.state === "suspended") {
      await this.contextoAudio.resume();
    }
    this.audioDesbloqueado = true;
    return true;
  }

  _notificarBalao(texto, humor) {
    if (typeof this.aoMudarStatus === "function") {
      this.aoMudarStatus(texto, humor);
    }
  }

  async _tocarBuffer(arrayBuffer, volume = 0.85, efeitoInterfone = true) {
    await this.desbloquearAudio();
    if (this.fonteAtual) {
      try {
        this.fonteAtual.stop();
      } catch {
        // ignora se já finalizou
      }
    }

    const audioBuffer = await this.contextoAudio.decodeAudioData(arrayBuffer.slice(0));
    const fonte = this.contextoAudio.createBufferSource();
    fonte.buffer = audioBuffer;

    const ganho = this.contextoAudio.createGain();
    ganho.gain.value = Math.max(0.1, Math.min(1.0, volume));

    if (efeitoInterfone) {
      const filtro = this.contextoAudio.createBiquadFilter();
      filtro.type = "bandpass";
      filtro.frequency.value = 1350;
      filtro.Q.value = 0.65;
      fonte.connect(filtro);
      filtro.connect(ganho);
    } else {
      fonte.connect(ganho);
    }

    ganho.connect(this.analisador);
    this.fonteAtual = fonte;
    this.tocandoAgora = true;

    fonte.onended = () => {
      this.tocandoAgora = false;
      this.fonteAtual = null;
    };

    fonte.start(0);
  }

  async _tocarBipeAlerta(volume = 0.85) {
    await this.desbloquearAudio();
    const agora = this.contextoAudio.currentTime;
    const frequencias = [880, 1174, 880, 1174];
    this.tocandoAgora = true;

    frequencias.forEach((freq, indice) => {
      const osc = this.contextoAudio.createOscillator();
      const ganho = this.contextoAudio.createGain();
      osc.type = "triangle";
      osc.frequency.setValueAtTime(freq, agora + indice * 0.22);
      ganho.gain.setValueAtTime(0.001, agora + indice * 0.22);
      ganho.gain.exponentialRampToValueAtTime(0.28 * volume, agora + indice * 0.22 + 0.04);
      ganho.gain.exponentialRampToValueAtTime(0.001, agora + indice * 0.22 + 0.19);
      osc.connect(ganho);
      ganho.connect(this.analisador);
      osc.start(agora + indice * 0.22);
      osc.stop(agora + indice * 0.22 + 0.2);
    });

    setTimeout(() => {
      this.tocandoAgora = false;
    }, 1100);
  }

  async _tocarSomAmbiente(volume = 0.5) {
    await this.desbloquearAudio();
    const agora = this.contextoAudio.currentTime;
    const notas = [261.63, 329.63, 392.0, 523.25];
    this.tocandoAgora = true;

    notas.forEach((freq) => {
      const osc = this.contextoAudio.createOscillator();
      const ganho = this.contextoAudio.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(freq, agora);
      ganho.gain.setValueAtTime(0.001, agora);
      ganho.gain.linearRampToValueAtTime(0.08 * volume, agora + 0.6);
      ganho.gain.linearRampToValueAtTime(0.001, agora + 3.6);
      osc.connect(ganho);
      ganho.connect(this.analisador);
      osc.start(agora);
      osc.stop(agora + 3.7);
    });

    setTimeout(() => {
      this.tocandoAgora = false;
    }, 3800);
  }

  async _buscarAudioTtsPtBr(texto) {
    if (!this.urlPonteHttp || !texto) return null;
    const url = `${this.urlPonteHttp}/tts?texto=${encodeURIComponent(texto)}`;
    const resp = await fetch(url);
    if (!resp.ok) {
      throw new Error(`HTTP ${resp.status} no /tts`);
    }
    return resp.arrayBuffer();
  }

  _falarTtsNavegador(texto, volume = 0.85, humor = "calmo") {
    if (!("speechSynthesis" in window) || !texto) return;
    window.speechSynthesis.cancel();
    if (this.vozesDisponiveis.length === 0) {
      this._carregarVozes();
    }

    const vozPtBr =
      this.vozesDisponiveis.find((v) => v.lang.toLowerCase() === "pt-br") ||
      this.vozesDisponiveis.find((v) => v.lang.toLowerCase().startsWith("pt"));

    const fala = new SpeechSynthesisUtterance(texto);
    fala.lang = "pt-BR";
    if (vozPtBr) {
      fala.voice = vozPtBr;
    }
    fala.volume = Math.max(0.1, Math.min(1.0, volume));
    fala.rate = humor === "urgente" ? 1.12 : humor === "festa" ? 1.06 : 0.98;
    fala.pitch = humor === "calmo" ? 1.0 : 1.05;

    this.falaAtivaAte = performance.now() + Math.max(2500, texto.length * 75);
    this.tocandoAgora = true;

    fala.onend = () => {
      this.falaAtivaAte = 0;
      this.tocandoAgora = false;
    };
    window.speechSynthesis.speak(fala);
  }

  async _tocarTts(texto, volume = 0.85, humor = "calmo", efeitoInterfone = true) {
    if (!texto) return;
    try {
      const buf = await this._buscarAudioTtsPtBr(texto);
      if (buf && buf.byteLength > 256) {
        await this._tocarBuffer(buf, volume, efeitoInterfone);
        return;
      }
    } catch (erroTts) {
      console.warn("[Caixa de Som] TTS da ponte indisponível, usando SpeechSynthesis:", erroTts);
    }
    await this.desbloquearAudio();
    this._falarTtsNavegador(texto, volume, humor);
  }

  async tocarEvento(evento) {
    const tipo = (evento?.tipo || "fala_tts").toLowerCase();
    const texto = evento?.texto || "";
    const humor = (evento?.humor || "calmo").toLowerCase();
    const volume = Number(evento?.volume ?? 0.85);
    const efeitoInterfone = evento?.efeito_interfone !== false;

    this.humorAtual = humor;
    this._notificarBalao(texto || `Reproduzindo (${tipo})`, humor);

    try {
      if (tipo === "alerta_critico") {
        await this._tocarBipeAlerta(volume);
        if (texto) {
          setTimeout(() => this._tocarTts(texto, volume, "urgente", efeitoInterfone), 900);
        }
        return;
      }

      if (tipo === "som_ambiente") {
        await this._tocarSomAmbiente(volume);
        return;
      }

      if (evento?.audio_base64) {
        const limpo = evento.audio_base64.includes(",")
          ? evento.audio_base64.split(",")[1]
          : evento.audio_base64;
        const binario = atob(limpo);
        const bytes = new Uint8Array(binario.length);
        for (let i = 0; i < binario.length; i += 1) {
          bytes[i] = binario.charCodeAt(i);
        }
        await this._tocarBuffer(bytes.buffer, volume, efeitoInterfone);
        return;
      }

      if (evento?.url_audio) {
        try {
          const resp = await fetch(evento.url_audio);
          if (resp.ok) {
            const buf = await resp.arrayBuffer();
            await this._tocarBuffer(buf, volume, efeitoInterfone);
            return;
          }
        } catch (errUrl) {
          console.warn("[Caixa de Som] Falha ao baixar URL de áudio, usando TTS:", errUrl);
        }
      }

      // Fallback elegante: fala sintetizada pt-BR do texto/transcrição
      if (texto) {
        await this._tocarTts(texto, volume, humor, efeitoInterfone);
      }
    } catch (erro) {
      console.warn("[Caixa de Som] Áudio aguardando interação ou formato incompatível:", erro);
      if (texto) {
        this._falarTtsNavegador(texto, volume, humor);
      }
    }
  }

  /**
   * Retorna nível de grave, médio e 8 bandas normalizadas (0..1) a 60 FPS.
   */
  obterNivelEspectro(tempoSegundos) {
    const bandas = new Array(8).fill(0.05);

    if (this.analisador && this.dadosFrequencia && this.tocandoAgora && performance.now() > this.falaAtivaAte) {
      this.analisador.getByteFrequencyData(this.dadosFrequencia);
      let soma = 0;
      const passo = Math.max(1, Math.floor(this.dadosFrequencia.length / 8));
      for (let b = 0; b < 8; b += 1) {
        let acum = 0;
        for (let i = 0; i < passo; i += 1) {
          acum += this.dadosFrequencia[b * passo + i] || 0;
        }
        const val = Math.min(1, acum / (passo * 210));
        bandas[b] = Math.max(0.08, val);
        soma += val;
      }
      return {
        ativo: soma > 0.7,
        grave: Math.min(1, (bandas[0] + bandas[1]) * 0.65),
        energia: soma / 8,
        bandas,
      };
    }

    // Envelope sintético suave durante SpeechSynthesis ou Modo Festa sem mídia externa
    if (performance.now() < this.falaAtivaAte || this.humorAtual === "festa") {
      const mult = this.humorAtual === "festa" ? 0.9 : 0.68;
      let soma = 0;
      for (let b = 0; b < 8; b += 1) {
        const onda = 0.45 + 0.45 * Math.sin(tempoSegundos * (6.5 + b * 1.4) + b);
        bandas[b] = Math.max(0.1, onda * mult);
        soma += bandas[b];
      }
      return {
        ativo: true,
        grave: bandas[0],
        energia: soma / 8,
        bandas,
      };
    }

    return {
      ativo: false,
      grave: 0,
      energia: 0,
      bandas,
    };
  }
}
