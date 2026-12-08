/**
 * Cena 3D interativa da Sala Inteligente (Three.js).
 * Simula visualmente o ventilador, lâmpada inteligente, bomba d'água com planta,
 * sensor DHT22 com display em tempo real e a Caixa de Som Reativa.
 */

import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

const CORES_HUMOR = {
  calmo: 0x38bdf8,
  animado: 0xa855f7,
  urgente: 0xef4444,
  festa: 0xec4899,
};

export class CenaSala3D {
  constructor(container, motorAudio) {
    this.container = container;
    this.motorAudio = motorAudio;
    this.relogio = new THREE.Clock();

    this.estado = {
      temperatura: 24.5,
      umidade: 55.0,
      ruido: 33.0,
      cenario: "normal",
      status_sensor: "online",
      dispositivos: {
        ventilador: { ligado: false, estilo: "normal" },
        lampada: { ligado: true, estilo: "quente" },
        bomba_agua: { ligado: false, estilo: "normal" },
        caixa_som: { ligado: true, estilo: "calmo" },
      },
    };

    this.ondasSonoras = [];
    this.ultimoPulsoOnda = 0;

    this._iniciarRenderer();
    this._construirAmbiente();
    this._construirVentilador();
    this._construirLampada();
    this._construirBombaEPlanta();
    this._construirSensorParede();
    this._construirCaixaSom();
    this._configurarResize();
    this._animar();
  }

  _iniciarRenderer() {
    const largura = this.container.clientWidth || window.innerWidth;
    const altura = this.container.clientHeight || window.innerHeight;

    this.cena = new THREE.Scene();
    this.cena.background = new THREE.Color(0x0b101b);
    this.cena.fog = new THREE.Fog(0x0b101b, 14, 28);

    this.camera = new THREE.PerspectiveCamera(45, largura / altura, 0.1, 100);
    this.camera.position.set(8.8, 7.0, 9.5);

    this.renderer = new THREE.WebGLRenderer({ antialias: true });
    this.renderer.setSize(largura, altura);
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.container.appendChild(this.renderer.domElement);

    this.controles = new OrbitControls(this.camera, this.renderer.domElement);
    this.controles.enableDamping = true;
    this.controles.target.set(0, 1.1, 0);
    this.controles.maxPolarAngle = Math.PI / 2 - 0.05;
    this.controles.minDistance = 4;
    this.controles.maxDistance = 13;

    // Iluminação base
    this.luzAmbiente = new THREE.AmbientLight(0x94a3b8, 1.15);
    this.cena.add(this.luzAmbiente);

    this.luzJanela = new THREE.DirectionalLight(0xe0f2fe, 0.9);
    this.luzJanela.position.set(-5, 6, 4);
    this.luzJanela.castShadow = true;
    this.luzJanela.shadow.mapSize.set(1024, 1024);
    this.cena.add(this.luzJanela);
  }

  _construirAmbiente() {
    // Chão de madeira estilizado
    const chao = new THREE.Mesh(
      new THREE.BoxGeometry(7.2, 0.2, 6.2),
      new THREE.MeshStandardMaterial({ color: 0x5c4033, roughness: 0.78 })
    );
    chao.position.y = -0.1;
    chao.receiveShadow = true;
    this.cena.add(chao);

    // Tapete central
    const tapete = new THREE.Mesh(
      new THREE.BoxGeometry(3.8, 0.03, 2.8),
      new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.95 })
    );
    tapete.position.set(0.1, 0.015, 0.3);
    tapete.receiveShadow = true;
    this.cena.add(tapete);

    // Paredes em L
    const matParede = new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.9 });
    const paredeFundo = new THREE.Mesh(new THREE.BoxGeometry(7.2, 3.6, 0.18), matParede);
    paredeFundo.position.set(0, 1.8, -3.0);
    paredeFundo.receiveShadow = true;
    this.cena.add(paredeFundo);

    const paredeEsquerda = new THREE.Mesh(new THREE.BoxGeometry(0.18, 3.6, 6.2), matParede);
    paredeEsquerda.position.set(-3.5, 1.8, 0);
    paredeEsquerda.receiveShadow = true;
    this.cena.add(paredeEsquerda);

    // Janela luminosa na parede esquerda
    this.matVidroJanela = new THREE.MeshStandardMaterial({
      color: 0x7dd3fc,
      emissive: 0x0284c7,
      emissiveIntensity: 0.45,
    });
    const janela = new THREE.Mesh(new THREE.BoxGeometry(0.08, 1.5, 2.2), this.matVidroJanela);
    janela.position.set(-3.39, 1.9, -0.3);
    this.cena.add(janela);

    // Sofá estilizado
    const matSofa = new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.85 });
    const baseSofa = new THREE.Mesh(new THREE.BoxGeometry(2.6, 0.45, 1.0), matSofa);
    baseSofa.position.set(-1.3, 0.25, -1.9);
    baseSofa.castShadow = true;
    baseSofa.receiveShadow = true;
    this.cena.add(baseSofa);

    const encostoSofa = new THREE.Mesh(new THREE.BoxGeometry(2.6, 0.65, 0.24), matSofa);
    encostoSofa.position.set(-1.3, 0.72, -2.28);
    encostoSofa.castShadow = true;
    this.cena.add(encostoSofa);

    // Mesa de centro
    const matMesa = new THREE.MeshStandardMaterial({ color: 0x78350f, roughness: 0.65 });
    const tampoMesa = new THREE.Mesh(new THREE.BoxGeometry(1.5, 0.08, 0.9), matMesa);
    tampoMesa.position.set(-0.2, 0.45, 0.2);
    tampoMesa.castShadow = true;
    this.cena.add(tampoMesa);

    // Estante para a caixa de som
    const estante = new THREE.Mesh(
      new THREE.BoxGeometry(1.6, 0.95, 0.65),
      new THREE.MeshStandardMaterial({ color: 0x292524, roughness: 0.7 })
    );
    estante.position.set(1.7, 0.475, -2.25);
    estante.castShadow = true;
    estante.receiveShadow = true;
    this.cena.add(estante);
  }

  _construirVentilador() {
    this.grupoVentilador = new THREE.Group();
    this.grupoVentilador.position.set(-2.3, 0, 1.8);

    const matMetal = new THREE.MeshStandardMaterial({ color: 0x64748b, metalness: 0.5, roughness: 0.4 });
    const base = new THREE.Mesh(new THREE.CylinderGeometry(0.32, 0.36, 0.08, 24), matMetal);
    base.position.y = 0.04;
    base.castShadow = true;
    this.grupoVentilador.add(base);

    const haste = new THREE.Mesh(new THREE.CylinderGeometry(0.04, 0.05, 1.25, 16), matMetal);
    haste.position.y = 0.66;
    haste.castShadow = true;
    this.grupoVentilador.add(haste);

    const aro = new THREE.Mesh(
      new THREE.TorusGeometry(0.36, 0.025, 12, 32),
      new THREE.MeshStandardMaterial({ color: 0x94a3b8 })
    );
    aro.position.set(0, 1.32, 0.05);
    this.grupoVentilador.add(aro);

    // Rotor com 4 pás
    this.rotorVentilador = new THREE.Group();
    this.rotorVentilador.position.set(0, 1.32, 0.07);
    const matPa = new THREE.MeshStandardMaterial({ color: 0x38bdf8, roughness: 0.35 });
    for (let i = 0; i < 4; i += 1) {
      const pa = new THREE.Mesh(new THREE.BoxGeometry(0.09, 0.3, 0.02), matPa);
      const ang = (i * Math.PI) / 2;
      pa.position.set(Math.cos(ang) * 0.16, Math.sin(ang) * 0.16, 0);
      pa.rotation.z = ang + Math.PI / 2;
      this.rotorVentilador.add(pa);
    }
    this.grupoVentilador.add(this.rotorVentilador);

    // Partículas visuais de vento
    this.particulasVento = [];
    const matVento = new THREE.MeshBasicMaterial({ color: 0xbae6fd, transparent: true, opacity: 0.55 });
    for (let i = 0; i < 12; i += 1) {
      const p = new THREE.Mesh(new THREE.SphereGeometry(0.025, 8, 8), matVento);
      p.position.set((Math.random() - 0.5) * 0.4, 1.15 + Math.random() * 0.35, 0.2 + Math.random() * 1.4);
      p.visible = false;
      this.grupoVentilador.add(p);
      this.particulasVento.push(p);
    }

    this.cena.add(this.grupoVentilador);
  }

  _construirLampada() {
    this.grupoLampada = new THREE.Group();
    this.grupoLampada.position.set(0, 3.3, 0);

    const cabo = new THREE.Mesh(
      new THREE.CylinderGeometry(0.015, 0.015, 0.65, 8),
      new THREE.MeshStandardMaterial({ color: 0x0f172a })
    );
    cabo.position.y = -0.32;
    this.grupoLampada.add(cabo);

    const cupula = new THREE.Mesh(
      new THREE.ConeGeometry(0.32, 0.26, 24, 1, true),
      new THREE.MeshStandardMaterial({ color: 0x334155, side: THREE.DoubleSide })
    );
    cupula.position.y = -0.68;
    this.grupoLampada.add(cupula);

    this.matBulboLampada = new THREE.MeshStandardMaterial({
      color: 0xfef08a,
      emissive: 0xfacc15,
      emissiveIntensity: 1.4,
    });
    const bulbo = new THREE.Mesh(new THREE.SphereGeometry(0.11, 16, 16), this.matBulboLampada);
    bulbo.position.y = -0.78;
    this.grupoLampada.add(bulbo);

    this.luzLampada = new THREE.PointLight(0xfde047, 2.2, 12);
    this.luzLampada.position.y = -0.88;
    this.luzLampada.castShadow = true;
    this.grupoLampada.add(this.luzLampada);

    this.cena.add(this.grupoLampada);
  }

  _construirBombaEPlanta() {
    this.grupoPlanta = new THREE.Group();
    this.grupoPlanta.position.set(2.35, 0, 1.55);

    // Vaso
    const vaso = new THREE.Mesh(
      new THREE.CylinderGeometry(0.32, 0.24, 0.45, 20),
      new THREE.MeshStandardMaterial({ color: 0xb45309, roughness: 0.75 })
    );
    vaso.position.y = 0.225;
    vaso.castShadow = true;
    this.grupoPlanta.add(vaso);

    // Copa de folhas que vibra com o grave da caixa de som
    this.copaPlanta = new THREE.Group();
    this.copaPlanta.position.y = 0.48;
    const matFolha = new THREE.MeshStandardMaterial({ color: 0x22c55e, roughness: 0.6 });
    for (let i = 0; i < 6; i += 1) {
      const folha = new THREE.Mesh(new THREE.ConeGeometry(0.14, 0.42, 8), matFolha);
      const ang = (i * Math.PI) / 3;
      folha.position.set(Math.cos(ang) * 0.14, 0.16, Math.sin(ang) * 0.14);
      folha.rotation.z = -Math.cos(ang) * 0.45;
      folha.rotation.x = Math.sin(ang) * 0.45;
      folha.castShadow = true;
      this.copaPlanta.add(folha);
    }
    this.grupoPlanta.add(this.copaPlanta);

    // Mini bomba azul ao lado do vaso
    const bomba = new THREE.Mesh(
      new THREE.BoxGeometry(0.26, 0.22, 0.24),
      new THREE.MeshStandardMaterial({ color: 0x0284c7, roughness: 0.4 })
    );
    bomba.position.set(-0.48, 0.11, 0);
    bomba.castShadow = true;
    this.grupoPlanta.add(bomba);

    this.matLedBomba = new THREE.MeshBasicMaterial({ color: 0x334155 });
    const ledBomba = new THREE.Mesh(new THREE.SphereGeometry(0.035, 10, 10), this.matLedBomba);
    ledBomba.position.set(-0.48, 0.24, 0.08);
    this.grupoPlanta.add(ledBomba);

    // Gotas d'água animadas
    this.gotasAgua = [];
    const matGota = new THREE.MeshBasicMaterial({ color: 0x38bdf8, transparent: true, opacity: 0.85 });
    for (let i = 0; i < 10; i += 1) {
      const gota = new THREE.Mesh(new THREE.SphereGeometry(0.025, 8, 8), matGota);
      gota.position.set((Math.random() - 0.5) * 0.28, 0.95 - i * 0.06, (Math.random() - 0.5) * 0.28);
      gota.visible = false;
      this.grupoPlanta.add(gota);
      this.gotasAgua.push(gota);
    }

    this.cena.add(this.grupoPlanta);
  }

  _construirSensorParede() {
    this.canvasSensor = document.createElement("canvas");
    this.canvasSensor.width = 256;
    this.canvasSensor.height = 128;
    this.ctxSensor = this.canvasSensor.getContext("2d");
    this.texturaSensor = new THREE.CanvasTexture(this.canvasSensor);

    const corpo = new THREE.Mesh(
      new THREE.BoxGeometry(0.75, 0.42, 0.08),
      new THREE.MeshStandardMaterial({ color: 0x0f172a, roughness: 0.4 })
    );
    corpo.position.set(-1.3, 2.05, -2.86);
    this.cena.add(corpo);

    const tela = new THREE.Mesh(
      new THREE.PlaneGeometry(0.64, 0.32),
      new THREE.MeshBasicMaterial({ map: this.texturaSensor })
    );
    tela.position.set(-1.3, 2.05, -2.815);
    this.cena.add(tela);

    this._atualizarTelaSensor();
  }

  _atualizarTelaSensor() {
    const ctx = this.ctxSensor;
    ctx.fillStyle = this.estado.status_sensor === "falha_sensor" ? "#450a0a" : "#082f49";
    ctx.fillRect(0, 0, 256, 128);

    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 4;
    ctx.strokeRect(4, 4, 248, 120);

    ctx.fillStyle = "#f8fafc";
    ctx.font = "bold 22px monospace";
    if (this.estado.status_sensor === "falha_sensor") {
      ctx.fillStyle = "#fca5a5";
      ctx.fillText("SENSOR FALHA!", 24, 58);
      ctx.font = "16px monospace";
      ctx.fillText("Sem telemetria", 48, 92);
    } else {
      const t = this.estado.temperatura != null ? `${Number(this.estado.temperatura).toFixed(1)} C` : "--";
      const u = this.estado.umidade != null ? `${Number(this.estado.umidade).toFixed(1)} %` : "--";
      ctx.fillText(`TEMP: ${t}`, 24, 52);
      ctx.fillText(`UMID: ${u}`, 24, 92);
    }
    this.texturaSensor.needsUpdate = true;
  }

  _construirCaixaSom() {
    this.grupoCaixa = new THREE.Group();
    this.grupoCaixa.position.set(1.7, 0.95, -2.2);

    // Gabinete principal
    const gabinete = new THREE.Mesh(
      new THREE.BoxGeometry(0.55, 0.72, 0.36),
      new THREE.MeshStandardMaterial({ color: 0x0f172a, roughness: 0.35, metalness: 0.3 })
    );
    gabinete.position.y = 0.36;
    gabinete.castShadow = true;
    this.grupoCaixa.add(gabinete);

    // Woofer 3D animado
    this.woofer = new THREE.Mesh(
      new THREE.CylinderGeometry(0.16, 0.12, 0.05, 24),
      new THREE.MeshStandardMaterial({ color: 0x334155, metalness: 0.6, roughness: 0.3 })
    );
    this.woofer.rotation.x = Math.PI / 2;
    this.woofer.position.set(0, 0.28, 0.18);
    this.grupoCaixa.add(this.woofer);

    // Anel LED RGB
    this.matLedCaixa = new THREE.MeshStandardMaterial({
      color: 0x38bdf8,
      emissive: 0x38bdf8,
      emissiveIntensity: 1.3,
    });
    const anelLed = new THREE.Mesh(new THREE.TorusGeometry(0.19, 0.018, 12, 32), this.matLedCaixa);
    anelLed.position.set(0, 0.28, 0.185);
    this.grupoCaixa.add(anelLed);

    // 8 barras de equalizador flutuantes acima da caixa
    this.barrasEq = [];
    for (let i = 0; i < 8; i += 1) {
      const matBarra = new THREE.MeshStandardMaterial({
        color: 0x38bdf8,
        emissive: 0x38bdf8,
        emissiveIntensity: 0.8,
      });
      const barra = new THREE.Mesh(new THREE.BoxGeometry(0.045, 0.18, 0.045), matBarra);
      barra.position.set(-0.21 + i * 0.06, 0.88, 0);
      this.grupoCaixa.add(barra);
      this.barrasEq.push(barra);
    }

    this.cena.add(this.grupoCaixa);
  }

  _criarOndaSonora(corHex) {
    const mat = new THREE.MeshBasicMaterial({
      color: corHex,
      transparent: true,
      opacity: 0.75,
      side: THREE.DoubleSide,
    });
    const anel = new THREE.Mesh(new THREE.RingGeometry(0.18, 0.22, 32), mat);
    anel.position.set(1.7, 1.25, -1.98);
    this.cena.add(anel);
    this.ondasSonoras.push({ malha: anel, idade: 0 });
  }

  atualizarEstado(novoEstado) {
    if (novoEstado.temperatura !== undefined) this.estado.temperatura = novoEstado.temperatura;
    if (novoEstado.umidade !== undefined) this.estado.umidade = novoEstado.umidade;
    if (novoEstado.ruido !== undefined) this.estado.ruido = novoEstado.ruido;
    if (novoEstado.cenario !== undefined) this.estado.cenario = novoEstado.cenario;
    if (novoEstado.status_sensor !== undefined) this.estado.status_sensor = novoEstado.status_sensor;
    if (novoEstado.dispositivos) {
      this.estado.dispositivos = {
        ...this.estado.dispositivos,
        ...novoEstado.dispositivos,
      };
    }
    this._atualizarTelaSensor();
  }

  _configurarResize() {
    window.addEventListener("resize", () => {
      const largura = this.container.clientWidth || window.innerWidth;
      const altura = this.container.clientHeight || window.innerHeight;
      this.camera.aspect = largura / altura;
      this.camera.updateProjectionMatrix();
      this.renderer.setSize(largura, altura);
    });
  }

  _animar() {
    requestAnimationFrame(() => this._animar());
    const dt = this.relogio.getDelta();
    const tempo = this.relogio.elapsedTime;
    const disps = this.estado.dispositivos;

    // 1. Ventilador
    const ventLigado = Boolean(disps.ventilador?.ligado);
    if (ventLigado) {
      this.rotorVentilador.rotation.z -= dt * 15.0;
    }
    this.particulasVento.forEach((p, idx) => {
      p.visible = ventLigado;
      if (ventLigado) {
        p.position.z += dt * (1.8 + idx * 0.08);
        if (p.position.z > 2.0) p.position.z = 0.15;
      }
    });

    // 2. Bomba d'água + gotas
    const bombaLigada = Boolean(disps.bomba_agua?.ligado);
    this.matLedBomba.color.setHex(bombaLigada ? 0x22c55e : 0x334155);
    this.gotasAgua.forEach((g) => {
      g.visible = bombaLigada;
      if (bombaLigada) {
        g.position.y -= dt * 1.1;
        if (g.position.y < 0.42) g.position.y = 1.05;
      }
    });

    // 3. Janela responde ao calor ou cenário
    if (this.estado.cenario === "onda_calor" || (this.estado.temperatura ?? 24) >= 30) {
      this.matVidroJanela.color.setHex(0xfb923c);
      this.matVidroJanela.emissive.setHex(0xea580c);
    } else {
      this.matVidroJanela.color.setHex(0x7dd3fc);
      this.matVidroJanela.emissive.setHex(0x0284c7);
    }

    // 4. Espectro de áudio da Caixa de Som 3D
    const caixaLigada = Boolean(disps.caixa_som?.ligado);
    const espectro = caixaLigada
      ? this.motorAudio.obterNivelEspectro(tempo)
      : { ativo: false, grave: 0, energia: 0, bandas: new Array(8).fill(0.05) };

    const corHumor = CORES_HUMOR[this.motorAudio.humorAtual] || CORES_HUMOR.calmo;
    this.matLedCaixa.color.setHex(corHumor);
    this.matLedCaixa.emissive.setHex(corHumor);
    this.matLedCaixa.emissiveIntensity = caixaLigada ? 0.7 + espectro.energia * 2.2 : 0.05;

    // Woofer pulsa com os graves
    const escalaWoofer = 1 + espectro.grave * 0.25;
    this.woofer.scale.set(escalaWoofer, 1, escalaWoofer);
    this.woofer.position.z = 0.18 + espectro.grave * 0.035;

    // Barras 3D do equalizador
    this.barrasEq.forEach((barra, i) => {
      const nivel = caixaLigada ? espectro.bandas[i] : 0.05;
      barra.scale.y = Math.max(0.15, nivel * 3.2);
      barra.position.y = 0.78 + barra.scale.y * 0.09;
      barra.material.color.setHex(corHumor);
      barra.material.emissive.setHex(corHumor);
    });

    // Ondas sonoras expansivas
    if (espectro.ativo && tempo - this.ultimoPulsoOnda > 0.42) {
      this.ultimoPulsoOnda = tempo;
      this._criarOndaSonora(corHumor);
    }

    for (let i = this.ondasSonoras.length - 1; i >= 0; i -= 1) {
      const onda = this.ondasSonoras[i];
      onda.idade += dt;
      const escala = 1 + onda.idade * 5.2;
      onda.malha.scale.set(escala, escala, 1);
      onda.malha.position.z += dt * 1.4;
      onda.malha.material.opacity = Math.max(0, 0.7 - onda.idade * 0.9);
      if (onda.idade > 0.85) {
        this.cena.remove(onda.malha);
        this.ondasSonoras.splice(i, 1);
      }
    }

    // Folhas da planta dançam sutilmente com os graves!
    this.copaPlanta.rotation.z = Math.sin(tempo * 12) * espectro.grave * 0.09;

    // 5. Lâmpada Inteligente (inclui modo reativo ao áudio e alerta >= 30°C)
    const lampLigada = Boolean(disps.lampada?.ligado);
    const estiloLamp = disps.lampada?.estilo || "quente";
    if (!lampLigada) {
      this.luzLampada.intensity = 0;
      this.matBulboLampada.emissiveIntensity = 0.05;
    } else if ((this.estado.temperatura ?? 24) >= 30 || this.motorAudio.humorAtual === "urgente") {
      const pulso = 0.6 + 0.4 * Math.sin(tempo * 7);
      this.luzLampada.color.setHex(0xef4444);
      this.luzLampada.intensity = 2.6 * pulso;
      this.matBulboLampada.emissive.setHex(0xef4444);
      this.matBulboLampada.emissiveIntensity = 1.6 * pulso;
    } else if (estiloLamp === "modo_reativo" || this.estado.cenario === "modo_festa") {
      const corReativa = new THREE.Color().setHSL((tempo * 0.25 + espectro.energia * 0.4) % 1, 0.9, 0.58);
      this.luzLampada.color.copy(corReativa);
      this.luzLampada.intensity = 1.6 + espectro.energia * 2.4;
      this.matBulboLampada.emissive.copy(corReativa);
      this.matBulboLampada.emissiveIntensity = 1.4 + espectro.energia;
    } else {
      this.luzLampada.color.setHex(0xfde047);
      this.luzLampada.intensity = 2.2;
      this.matBulboLampada.emissive.setHex(0xfacc15);
      this.matBulboLampada.emissiveIntensity = 1.4;
    }

    this.controles.update();
    this.renderer.render(this.cena, this.camera);
  }
}
