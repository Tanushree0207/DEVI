(() => {
  "use strict";

  // -------------------- DOM REFERENCES --------------------
  const welcomeView = document.getElementById("welcome-view");
  const voiceView = document.getElementById("voice-view");
  const startConversationBtn = document.getElementById("start-conversation-btn");
  const backToWelcomeBtn = document.getElementById("back-to-welcome-btn");
  const newSessionBtn = document.getElementById("new-session-btn");
  const langButtons = document.querySelectorAll(".lang-btn");

  const welcomeHealthPill = document.getElementById("welcome-health-pill");
  const voiceHealthPill = document.getElementById("voice-health-pill");

  const waveformStage = document.querySelector(".waveform-stage");
  const waveformCanvas = document.getElementById("waveform-canvas");
  const stateLabel = document.getElementById("state-label");
  const recordingTimerEl = document.getElementById("recording-timer");
  const recordingDurationEl = document.getElementById("recording-duration");

  const micBtn = document.getElementById("mic-btn");
  const micInstruction = document.getElementById("mic-instruction");
  const errorBanner = document.getElementById("error-banner");
  const errorMessageEl = document.getElementById("error-message");
  const dismissErrorBtn = document.getElementById("dismiss-error-btn");

  const sessionIdDisplay = document.getElementById("session-id-display");
  const timelineEmpty = document.getElementById("timeline-empty");
  const conversationTimeline = document.getElementById("conversation-timeline");

  const toggleToolsBtn = document.getElementById("toggle-tools-btn");
  const secondaryPanel = document.getElementById("secondary-panel");
  const textChatForm = document.getElementById("text-chat-form");
  const textChatInput = document.getElementById("text-chat-input");
  const textSendBtn = document.getElementById("text-send-btn");
  const audioFileInput = document.getElementById("audio-file-input");

  const audioPlayer = document.getElementById("devi-audio-player");

  // -------------------- APPLICATION STATE --------------------
  const state = {
    mode: "idle", // idle | listening | processing | speaking | error
    language: "en",
    sessionId: generateSessionId(),
    turns: [],
    activeReplayTurnId: null,
    errorTimer: null,
  };
  let activeRequestController = null;

  // -------------------- AUDIO CONTEXT & RECORDING --------------------
  let audioCtx = null;
  let micStream = null;
  let micSource = null;
  let micAnalyser = null;
  let micProcessor = null;
  let micZeroGain = null;
  let recordedChunks = [];
  let recordStartMs = 0;
  let recordTimerInterval = null;

  let playbackSource = null;
  let playbackAnalyser = null;
  let playbackFreqData = null;
  let micFreqData = null;

  function generateSessionId() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return `devi-demo-${window.crypto.randomUUID().slice(0, 8)}`;
    }
    return `devi-demo-${Math.random().toString(36).slice(2, 10)}`;
  }

  function ensureAudioContext() {
    if (!audioCtx) {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      audioCtx = new AudioCtx();
    }
    if (audioCtx.state === "suspended") {
      audioCtx.resume().catch(() => {});
    }
    return audioCtx;
  }

  function ensurePlaybackAnalyser() {
    const ctx = ensureAudioContext();
    if (!playbackSource) {
      playbackSource = ctx.createMediaElementSource(audioPlayer);
      playbackAnalyser = ctx.createAnalyser();
      playbackAnalyser.fftSize = 256;
      playbackAnalyser.smoothingTimeConstant = 0.78;
      playbackFreqData = new Uint8Array(playbackAnalyser.frequencyBinCount);

      playbackSource.connect(playbackAnalyser);
      playbackAnalyser.connect(ctx.destination);
    }
    return playbackAnalyser;
  }

  // -------------------- HEALTH CHECK --------------------
  async function checkBackendHealth() {
    const pills = [welcomeHealthPill, voiceHealthPill];
    try {
      const res = await fetch("/health", { cache: "no-store" });
      if (!res.ok) throw new Error("Health check failed");
      const data = await res.json();
      const ok = data && data.status === "OK";
      pills.forEach((pill) => {
        if (!pill) return;
        pill.classList.toggle("is-online", ok);
        pill.classList.toggle("is-offline", !ok);
        pill.querySelector(".health-label").textContent = ok ? "Backend online" : "Degraded";
      });
    } catch {
      pills.forEach((pill) => {
        if (!pill) return;
        pill.classList.remove("is-online");
        pill.classList.add("is-offline");
        pill.querySelector(".health-label").textContent = "Offline";
      });
    }
  }

  // -------------------- NAVIGATION & LANGUAGE --------------------
  function showVoiceView() {
    ensureAudioContext();
    welcomeView.classList.add("is-hidden");
    voiceView.classList.remove("is-hidden");
    resizeCanvas();
  }

  function abortActiveRequest() {
    if (activeRequestController) {
      activeRequestController.abort();
      activeRequestController = null;
    }
  }

  function showWelcomeView() {
    abortActiveRequest();
    stopSpeaking();
    if (state.mode === "listening") {
      cancelRecording();
    } else if (state.mode === "processing") {
      updateModeUI("idle");
    }
    voiceView.classList.add("is-hidden");
    welcomeView.classList.remove("is-hidden");
  }

  function setLanguage(lang) {
    if (lang !== "en" && lang !== "kn") return;
    state.language = lang;

    langButtons.forEach((btn) => {
      const active = btn.dataset.lang === lang;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", String(active));
    });

    if (textChatInput) {
      textChatInput.placeholder =
        lang === "kn"
          ? "ಕನ್ನಡದಲ್ಲಿ ಸಂದೇಶವನ್ನು ಟೈಪ್ ಮಾಡಿ…"
          : "Type a message to test text + Sarvam speech…";
      textChatInput.lang = lang;
    }

    if (state.mode === "idle") {
      updateModeUI("idle");
    }
  }

  function startNewSession() {
    abortActiveRequest();
    stopSpeaking();
    if (state.mode === "listening") {
      cancelRecording();
    }
    state.turns.forEach((t) => {
      if (t.audioUrl) URL.revokeObjectURL(t.audioUrl);
    });
    state.turns = [];
    state.sessionId = generateSessionId();
    sessionIdDisplay.textContent = state.sessionId;
    renderTimeline();
    clearError();
    updateModeUI("idle");
  }

  // -------------------- MODE & UI FEEDBACK --------------------
  function updateModeUI(mode, customLabel) {
    state.mode = mode;
    waveformStage.dataset.state = mode;

    const isListening = mode === "listening";
    const isProcessing = mode === "processing";

    micBtn.classList.toggle("is-recording", isListening);
    micBtn.disabled = isProcessing;
    if (textSendBtn) textSendBtn.disabled = isProcessing;
    if (audioFileInput) audioFileInput.disabled = isProcessing;
    micBtn.setAttribute(
      "aria-label",
      isListening
        ? "Stop recording and send to DEVI"
        : isProcessing
          ? "DEVI is processing your voice"
          : "Tap the microphone and speak naturally"
    );

    recordingTimerEl.classList.toggle("is-hidden", !isListening);

    switch (mode) {
      case "idle":
        stateLabel.textContent =
          customLabel || (state.language === "kn" ? "DEVI ಸಿದ್ಧವಾಗಿದೆ · ಕನ್ನಡ" : "DEVI is ready · English");
        micInstruction.textContent = "Tap the microphone and speak naturally.";
        break;
      case "listening":
        stateLabel.textContent = "Listening…";
        micInstruction.textContent = "Speak clearly, then tap again to send to DEVI.";
        break;
      case "processing":
        stateLabel.textContent = "DEVI is thinking…";
        micInstruction.textContent = "Transcribing speech and preparing DEVI's voice reply…";
        break;
      case "speaking":
        stateLabel.textContent = "DEVI is speaking";
        micInstruction.textContent = "Tap the microphone anytime to ask a follow-up.";
        break;
      case "error":
        stateLabel.textContent = customLabel || "Attention needed";
        micInstruction.textContent = "Tap the microphone to try again.";
        break;
    }
  }

  function showError(message) {
    errorMessageEl.textContent = message;
    errorBanner.classList.remove("is-hidden");
    updateModeUI("error", "Unable to complete turn");
  }

  function clearError() {
    errorBanner.classList.add("is-hidden");
    errorMessageEl.textContent = "";
    if (state.mode === "error") {
      updateModeUI("idle");
    }
  }

  function formatDuration(ms) {
    const totalSec = Math.max(0, Math.floor(ms / 1000));
    const mins = String(Math.floor(totalSec / 60)).padStart(2, "0");
    const secs = String(totalSec % 60).padStart(2, "0");
    return `${mins}:${secs}`;
  }

  // -------------------- WAV ENCODING (16kHz MONO PCM) --------------------
  function downsampleAndEncodeWav(chunks, inputSampleRate, targetSampleRate = 16000) {
    let totalLength = 0;
    for (let i = 0; i < chunks.length; i += 1) {
      totalLength += chunks[i].length;
    }
    const merged = new Float32Array(totalLength);
    let offset = 0;
    for (let i = 0; i < chunks.length; i += 1) {
      merged.set(chunks[i], offset);
      offset += chunks[i].length;
    }

    let samples = merged;
    let outRate = inputSampleRate;

    if (inputSampleRate > targetSampleRate) {
      const ratio = inputSampleRate / targetSampleRate;
      const newLength = Math.max(1, Math.round(merged.length / ratio));
      const resampled = new Float32Array(newLength);
      let pos = 0;
      for (let i = 0; i < newLength; i += 1) {
        const nextPos = Math.min(merged.length, Math.round((i + 1) * ratio));
        let sum = 0;
        let count = 0;
        for (let j = pos; j < nextPos; j += 1) {
          sum += merged[j];
          count += 1;
        }
        resampled[i] = count > 0 ? sum / count : 0;
        pos = nextPos;
      }
      samples = resampled;
      outRate = targetSampleRate;
    }

    const buffer = new ArrayBuffer(44 + samples.length * 2);
    const view = new DataView(buffer);

    const writeString = (idx, str) => {
      for (let i = 0; i < str.length; i += 1) {
        view.setUint8(idx + i, str.charCodeAt(i));
      }
    };

    writeString(0, "RIFF");
    view.setUint32(4, 36 + samples.length * 2, true);
    writeString(8, "WAVE");
    writeString(12, "fmt ");
    view.setUint32(16, 16, true); // PCM chunk size
    view.setUint16(20, 1, true); // PCM format
    view.setUint16(22, 1, true); // mono
    view.setUint32(24, outRate, true);
    view.setUint32(28, outRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeString(36, "data");
    view.setUint32(40, samples.length * 2, true);

    let byteOffset = 44;
    for (let i = 0; i < samples.length; i += 1) {
      const clamped = Math.max(-1, Math.min(1, samples[i]));
      view.setInt16(byteOffset, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true);
      byteOffset += 2;
    }

    return new Blob([buffer], { type: "audio/wav" });
  }

  // -------------------- MICROPHONE RECORDING FLOW --------------------
  async function startRecording() {
    clearError();
    stopSpeaking();

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      showError("Microphone access is not supported in this browser.");
      return;
    }

    try {
      const ctx = ensureAudioContext();
      micStream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });

      recordedChunks = [];
      micSource = ctx.createMediaStreamSource(micStream);
      micAnalyser = ctx.createAnalyser();
      micAnalyser.fftSize = 256;
      micAnalyser.smoothingTimeConstant = 0.78;
      micFreqData = new Uint8Array(micAnalyser.frequencyBinCount);

      micProcessor = ctx.createScriptProcessor(4096, 1, 1);
      micZeroGain = ctx.createGain();
      micZeroGain.gain.value = 0;

      micProcessor.onaudioprocess = (event) => {
        if (state.mode !== "listening") return;
        const channel = event.inputBuffer.getChannelData(0);
        recordedChunks.push(new Float32Array(channel));
      };

      micSource.connect(micAnalyser);
      micAnalyser.connect(micProcessor);
      micProcessor.connect(micZeroGain);
      micZeroGain.connect(ctx.destination);

      recordStartMs = Date.now();
      recordingDurationEl.textContent = "00:00";
      recordTimerInterval = window.setInterval(() => {
        recordingDurationEl.textContent = formatDuration(Date.now() - recordStartMs);
      }, 250);

      updateModeUI("listening");
    } catch (err) {
      cleanupMicResources();
      if (err && (err.name === "NotAllowedError" || err.name === "PermissionDeniedError")) {
        showError("Microphone permission was denied. Please allow access in your browser settings and try again.");
      } else if (err && err.name === "NotFoundError") {
        showError("No microphone was detected on this device.");
      } else {
        showError("Could not start microphone capture. Please check your audio device and try again.");
      }
    }
  }

  function cleanupMicResources() {
    if (recordTimerInterval) {
      clearInterval(recordTimerInterval);
      recordTimerInterval = null;
    }
    if (micProcessor) {
      micProcessor.disconnect();
      micProcessor.onaudioprocess = null;
      micProcessor = null;
    }
    if (micZeroGain) {
      micZeroGain.disconnect();
      micZeroGain = null;
    }
    if (micAnalyser) {
      micAnalyser.disconnect();
      micAnalyser = null;
    }
    if (micSource) {
      micSource.disconnect();
      micSource = null;
    }
    if (micStream) {
      micStream.getTracks().forEach((track) => track.stop());
      micStream = null;
    }
  }

  function cancelRecording() {
    cleanupMicResources();
    recordedChunks = [];
    updateModeUI("idle");
  }

  async function stopRecordingAndSubmit() {
    const elapsedMs = Date.now() - recordStartMs;
    const sampleRate = audioCtx ? audioCtx.sampleRate : 44100;
    const chunks = recordedChunks;
    recordedChunks = [];
    cleanupMicResources();

    if (!chunks.length || elapsedMs < 350) {
      showError("Recording was too short. Please tap the microphone and speak a full phrase.");
      return;
    }

    const wavBlob = downsampleAndEncodeWav(chunks, sampleRate, 16000);
    await sendAudioToVoiceReply(wavBlob, "patient_voice.wav");
  }

  // -------------------- /voice-reply INTEGRATION --------------------
  function decodeDeviHeader(rawValue, encodingMode) {
    if (!rawValue) return "";
    if (encodingMode === "uri-component" || rawValue.includes("%")) {
      try {
        return decodeURIComponent(rawValue);
      } catch {
        return rawValue;
      }
    }
    return rawValue;
  }

  async function sendAudioToVoiceReply(audioBlob, filename) {
    abortActiveRequest();
    const controller = new AbortController();
    activeRequestController = controller;
    const requestSessionId = state.sessionId;

    updateModeUI("processing");

    const formData = new FormData();
    formData.append("audio", audioBlob, filename || "recording.wav");

    const params = new URLSearchParams({
      session_id: requestSessionId,
      language: state.language,
    });
    const url = `/voice-reply?${params.toString()}`;

    try {
      const response = await fetch(url, {
        method: "POST",
        body: formData,
        signal: controller.signal,
      });

      if (!response.ok) {
        let detail = "DEVI could not process the audio.";
        try {
          const errJson = await response.json();
          if (errJson && errJson.detail) detail = errJson.detail;
        } catch {
          // keep fallback message
        }
        throw new Error(detail);
      }

      const encodingMode = response.headers.get("X-DEVI-Header-Encoding") || "";
      const transcript = decodeDeviHeader(response.headers.get("X-DEVI-Transcript"), encodingMode);
      const replyText = decodeDeviHeader(response.headers.get("X-DEVI-Reply"), encodingMode);
      const intent = decodeDeviHeader(response.headers.get("X-DEVI-Intent"), encodingMode);
      const replyLang = response.headers.get("X-DEVI-Language") || state.language;

      const replyBlob = await response.blob();
      if (state.sessionId !== requestSessionId || controller.signal.aborted) {
        return;
      }
      if (!replyBlob || replyBlob.size === 0) {
        throw new Error("DEVI returned an empty audio response.");
      }

      const audioUrl = URL.createObjectURL(replyBlob);
      const turn = addTurn({
        language: replyLang,
        transcript: transcript || "(Voice input)",
        replyText: replyText || "Audio response ready.",
        intent,
        audioUrl,
      });

      await playTurnAudio(turn.id);
    } catch (err) {
      if (err && err.name === "AbortError") return;
      showError(err && err.message ? err.message : "Failed to connect to DEVI.");
    } finally {
      if (activeRequestController === controller) {
        activeRequestController = null;
      }
    }
  }

  // -------------------- OPTIONAL TEXT + /speak FLOW --------------------
  async function handleTextChatSubmit(event) {
    event.preventDefault();
    const message = textChatInput.value.trim();
    if (!message || state.mode === "processing" || state.mode === "listening") return;

    ensureAudioContext();
    clearError();
    stopSpeaking();
    abortActiveRequest();
    const controller = new AbortController();
    activeRequestController = controller;
    const requestSessionId = state.sessionId;
    const requestLanguage = state.language;

    updateModeUI("processing");

    try {
      const chatRes = await fetch("/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message,
          session_id: requestSessionId,
          language: requestLanguage,
        }),
        signal: controller.signal,
      });

      if (!chatRes.ok) {
        const errData = await chatRes.json().catch(() => ({}));
        throw new Error(errData.detail || "Chat request failed.");
      }

      const chatData = await chatRes.json();
      const deviText = chatData.devi_response || "";
      let audioUrl = null;

      if (deviText) {
        const speakRes = await fetch("/speak", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            text: deviText,
            language: requestLanguage,
          }),
          signal: controller.signal,
        });

        if (speakRes.ok) {
          const wavBlob = await speakRes.blob();
          audioUrl = URL.createObjectURL(wavBlob);
        }
      }

      if (state.sessionId !== requestSessionId || controller.signal.aborted) {
        if (audioUrl) URL.revokeObjectURL(audioUrl);
        return;
      }

      textChatInput.value = "";
      const turn = addTurn({
        language: chatData.language || requestLanguage,
        transcript: chatData.user_message || message,
        replyText: deviText || "No response received.",
        intent: chatData.intent || "",
        audioUrl,
      });

      if (audioUrl) {
        await playTurnAudio(turn.id);
      } else {
        updateModeUI("idle");
      }
    } catch (err) {
      if (err && err.name === "AbortError") return;
      showError(err && err.message ? err.message : "Could not send text message.");
    } finally {
      if (activeRequestController === controller) {
        activeRequestController = null;
      }
    }
  }

  // -------------------- AUDIO PLAYBACK --------------------
  function stopSpeaking() {
    if (!audioPlayer.paused) {
      audioPlayer.pause();
    }
    audioPlayer.currentTime = 0;
    state.activeReplayTurnId = null;
    updateReplayButtons();
    if (state.mode === "speaking") {
      updateModeUI("idle");
    }
  }

  async function playTurnAudio(turnId) {
    const turn = state.turns.find((t) => t.id === turnId);
    if (!turn || !turn.audioUrl) {
      updateModeUI("idle");
      return;
    }

    try {
      ensurePlaybackAnalyser();
      if (audioPlayer.src !== turn.audioUrl) {
        audioPlayer.src = turn.audioUrl;
      } else {
        audioPlayer.currentTime = 0;
      }

      state.activeReplayTurnId = turnId;
      updateReplayButtons();
      updateModeUI("speaking");

      await audioPlayer.play();
    } catch {
      state.activeReplayTurnId = null;
      updateReplayButtons();
      updateModeUI("idle");
    }
  }

  audioPlayer.addEventListener("ended", () => {
    state.activeReplayTurnId = null;
    updateReplayButtons();
    if (state.mode === "speaking") {
      updateModeUI("idle");
    }
  });

  audioPlayer.addEventListener("error", () => {
    state.activeReplayTurnId = null;
    updateReplayButtons();
    if (state.mode === "speaking") {
      updateModeUI("idle");
    }
  });

  audioPlayer.addEventListener("loadedmetadata", () => {
    const turn = state.turns.find((t) => t.id === state.activeReplayTurnId);
    if (turn && Number.isFinite(audioPlayer.duration)) {
      turn.durationText = `${audioPlayer.duration.toFixed(1)}s`;
      const durEl = document.querySelector(`[data-turn-id="${turn.id}"] .replay-duration`);
      if (durEl) durEl.textContent = turn.durationText;
    }
  });

  function updateReplayButtons() {
    const buttons = conversationTimeline.querySelectorAll(".replay-btn");
    buttons.forEach((btn) => {
      const isPlaying = btn.dataset.turnId === state.activeReplayTurnId && !audioPlayer.paused;
      btn.classList.toggle("is-playing", isPlaying);
      btn.querySelector(".replay-label").textContent = isPlaying ? "Stop audio" : "Play DEVI's reply";
    });
  }

  // -------------------- CONVERSATION TIMELINE --------------------
  function addTurn({ language, transcript, replyText, intent, audioUrl }) {
    const turn = {
      id: `turn-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      language,
      transcript,
      replyText,
      intent,
      audioUrl,
      durationText: "",
      timestamp: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
    };
    state.turns.push(turn);
    renderTimeline();
    return turn;
  }

  function renderTimeline() {
    timelineEmpty.classList.toggle("is-hidden", state.turns.length > 0);
    conversationTimeline.innerHTML = "";

    state.turns.forEach((turn) => {
      const li = document.createElement("li");
      li.className = "turn-entry";
      li.dataset.turnId = turn.id;

      // Patient utterance
      const patientBlock = document.createElement("div");
      patientBlock.className = "turn-block";
      const patientMeta = document.createElement("div");
      patientMeta.className = "turn-meta";

      const patientRole = document.createElement("span");
      patientRole.className = "turn-role";
      patientRole.textContent = "Patient";

      const patientBadges = document.createElement("span");
      patientBadges.className = "turn-badges";
      patientBadges.textContent = `${turn.language === "kn" ? "ಕನ್ನಡ" : "English"} · ${turn.timestamp}`;

      patientMeta.append(patientRole, patientBadges);

      const patientText = document.createElement("p");
      patientText.className = "turn-text";
      patientText.lang = turn.language;
      patientText.textContent = turn.transcript;

      patientBlock.append(patientMeta, patientText);

      // DEVI guidance
      const deviBlock = document.createElement("div");
      deviBlock.className = "turn-block is-devi";
      const deviMeta = document.createElement("div");
      deviMeta.className = "turn-meta";

      const deviRole = document.createElement("span");
      deviRole.className = "turn-role";
      deviRole.textContent = "DEVI";

      const deviBadges = document.createElement("span");
      deviBadges.className = "turn-badges";
      if (turn.intent) {
        const intentSpan = document.createElement("span");
        intentSpan.className = "intent-tag";
        intentSpan.textContent = turn.intent;
        deviBadges.appendChild(intentSpan);
      }

      deviMeta.append(deviRole, deviBadges);

      const deviText = document.createElement("p");
      deviText.className = "turn-text";
      deviText.lang = turn.language;
      deviText.textContent = turn.replyText;

      deviBlock.append(deviMeta, deviText);

      if (turn.audioUrl) {
        const replayRow = document.createElement("div");
        replayRow.className = "audio-replay-row";

        const replayBtn = document.createElement("button");
        replayBtn.type = "button";
        replayBtn.className = "replay-btn";
        replayBtn.dataset.turnId = turn.id;
        replayBtn.innerHTML = `
          <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
            <polygon points="6 4 20 12 6 20 6 4"></polygon>
          </svg>
          <span class="replay-label">Play DEVI's reply</span>
        `;
        replayBtn.addEventListener("click", () => {
          if (state.activeReplayTurnId === turn.id && !audioPlayer.paused) {
            stopSpeaking();
          } else {
            playTurnAudio(turn.id);
          }
        });

        const durSpan = document.createElement("span");
        durSpan.className = "replay-duration";
        durSpan.textContent = turn.durationText || "";

        replayRow.append(replayBtn, durSpan);
        deviBlock.appendChild(replayRow);
      }

      li.append(patientBlock, deviBlock);
      conversationTimeline.appendChild(li);
    });

    updateReplayButtons();
  }

  // -------------------- ORGANIC WAVEFORM CANVAS --------------------
  const canvasCtx = waveformCanvas.getContext("2d");
  const prefersReducedMotion =
    window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  let canvasWidth = 800;
  let canvasHeight = 280;
  let animPhase = 0;
  let smoothEnergy = 0.05;
  let smoothBars = new Float32Array(32);

  function resizeCanvas() {
    const rect = waveformCanvas.parentElement.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvasWidth = rect.width;
    canvasHeight = rect.height;
    waveformCanvas.width = Math.round(rect.width * dpr);
    waveformCanvas.height = Math.round(rect.height * dpr);
    canvasCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  if (typeof ResizeObserver !== "undefined") {
    const ro = new ResizeObserver(resizeCanvas);
    ro.observe(waveformCanvas.parentElement);
  } else {
    window.addEventListener("resize", resizeCanvas);
  }

  function sampleActiveAudio(nowSec) {
    let analyser = null;
    let freqBuf = null;

    if (state.mode === "listening" && micAnalyser && micFreqData) {
      analyser = micAnalyser;
      freqBuf = micFreqData;
    } else if (state.mode === "speaking" && playbackAnalyser && playbackFreqData) {
      analyser = playbackAnalyser;
      freqBuf = playbackFreqData;
    }

    if (analyser && freqBuf) {
      analyser.getByteFrequencyData(freqBuf);
      // Focus on speech-relevant frequency bins (low-to-mid spectrum)
      const usableBins = Math.min(freqBuf.length, 48);
      let sum = 0;
      for (let i = 0; i < usableBins; i += 1) {
        sum += freqBuf[i] / 255;
      }
      const rawEnergy = sum / usableBins;
      const targetEnergy = Math.min(1, Math.max(0.08, rawEnergy * 2.15));
      smoothEnergy += (targetEnergy - smoothEnergy) * 0.22;

      for (let b = 0; b < smoothBars.length; b += 1) {
        const binIdx = Math.floor((b / smoothBars.length) * usableBins);
        const val = freqBuf[binIdx] / 255;
        smoothBars[b] += (val - smoothBars[b]) * 0.25;
      }
      return;
    }

    if (state.mode === "processing") {
      const pulse = 0.22 + 0.14 * Math.sin(nowSec * 3.4);
      smoothEnergy += (pulse - smoothEnergy) * 0.1;
      for (let b = 0; b < smoothBars.length; b += 1) {
        const wave = 0.18 + 0.12 * Math.sin(nowSec * 4 - b * 0.35);
        smoothBars[b] += (wave - smoothBars[b]) * 0.12;
      }
      return;
    }

    if (state.mode === "error") {
      smoothEnergy += (0.04 - smoothEnergy) * 0.12;
      for (let b = 0; b < smoothBars.length; b += 1) {
        smoothBars[b] += (0.04 - smoothBars[b]) * 0.12;
      }
      return;
    }

    // IDLE gentle breathing state
    const idleBreath = 0.09 + 0.03 * Math.sin(nowSec * 1.4);
    smoothEnergy += (idleBreath - smoothEnergy) * 0.08;
    for (let b = 0; b < smoothBars.length; b += 1) {
      const norm = 0.07 + 0.03 * Math.sin(nowSec * 1.6 + b * 0.28);
      smoothBars[b] += (norm - smoothBars[b]) * 0.08;
    }
  }

  function drawWaveformFrame(ts) {
    const nowSec = ts * 0.001;
    sampleActiveAudio(nowSec);

    const speed =
      prefersReducedMotion
        ? 0.008
        : state.mode === "listening" || state.mode === "speaking"
          ? 0.038 + smoothEnergy * 0.055
          : state.mode === "processing"
            ? 0.042
            : 0.015;
    animPhase += speed;

    const w = canvasWidth;
    const h = canvasHeight;
    const cx = w / 2;
    const cy = h / 2;

    canvasCtx.clearRect(0, 0, w, h);

    // 1. Concentric audio resonance rings
    const baseRadius = Math.min(w, h) * 0.22;
    const ringConfigs = [
      { scale: 1.0 + smoothEnergy * 0.34, color: "rgba(233, 130, 114, 0.24)", width: 1.5 },
      { scale: 1.32 + smoothEnergy * 0.48, color: "rgba(243, 176, 162, 0.22)", width: 1.2 },
      { scale: 1.66 + smoothEnergy * 0.56, color: "rgba(20, 36, 58, 0.09)", width: 1 },
    ];

    ringConfigs.forEach((ring, idx) => {
      const breath = Math.sin(animPhase * 0.9 + idx * 1.1) * (state.mode === "processing" ? 6 : 3);
      const r = Math.max(24, baseRadius * ring.scale + breath);
      canvasCtx.beginPath();
      canvasCtx.arc(cx, cy, r, 0, Math.PI * 2);
      canvasCtx.strokeStyle = ring.color;
      canvasCtx.lineWidth = ring.width;
      canvasCtx.stroke();
    });

    // Soft central radial glow
    const glowGrad = canvasCtx.createRadialGradient(cx, cy, 8, cx, cy, baseRadius * 1.85);
    const glowAlpha = state.mode === "listening" || state.mode === "speaking" ? 0.22 : 0.11;
    glowGrad.addColorStop(0, `rgba(233, 130, 114, ${glowAlpha})`);
    glowGrad.addColorStop(0.6, "rgba(243, 176, 162, 0.06)");
    glowGrad.addColorStop(1, "rgba(255, 253, 248, 0)");
    canvasCtx.fillStyle = glowGrad;
    canvasCtx.beginPath();
    canvasCtx.arc(cx, cy, baseRadius * 1.85, 0, Math.PI * 2);
    canvasCtx.fill();

    // 2. Symmetrical delicate harmonic bars behind the ribbons
    const barCount = smoothBars.length;
    const spanWidth = Math.min(w * 0.76, 680);
    const startX = cx - spanWidth / 2;
    const stepX = spanWidth / (barCount - 1);

    canvasCtx.lineCap = "round";
    for (let i = 0; i < barCount; i += 1) {
      const t = i / (barCount - 1);
      const envelope = Math.pow(Math.sin(Math.PI * t), 1.3);
      const mirrorIdx = i < barCount / 2 ? i : barCount - 1 - i;
      const barLevel = smoothBars[mirrorIdx * 2 % barCount];
      const barHalfH = (8 + barLevel * (h * 0.26)) * envelope;
      const x = startX + i * stepX;

      canvasCtx.beginPath();
      canvasCtx.moveTo(x, cy - barHalfH);
      canvasCtx.lineTo(x, cy + barHalfH);
      canvasCtx.strokeStyle =
        state.mode === "speaking"
          ? `rgba(20, 36, 58, ${0.08 + barLevel * 0.16})`
          : `rgba(233, 130, 114, ${0.12 + barLevel * 0.24})`;
      canvasCtx.lineWidth = 2.2;
      canvasCtx.stroke();
    }

    // 3. Organic flowing harmonic ribbons
    const layers = [
      {
        ampScale: 1.0,
        freq: 2.2,
        phaseShift: 0,
        stroke: state.mode === "error" ? "#8C929B" : "#E98272",
        width: 2.6,
        alpha: 0.92,
      },
      {
        ampScale: 0.74,
        freq: 3.1,
        phaseShift: 1.35,
        stroke: "#F3B0A2",
        width: 2.0,
        alpha: 0.78,
      },
      {
        ampScale: 0.56,
        freq: 1.7,
        phaseShift: 2.6,
        stroke: "#14243A",
        width: 1.5,
        alpha: state.mode === "speaking" ? 0.55 : 0.28,
      },
      {
        ampScale: 0.36,
        freq: 4.0,
        phaseShift: 4.1,
        stroke: "#14243A",
        width: 1.1,
        alpha: 0.15,
      },
    ];

    const maxAmp = h * 0.31;
    const sampleStep = 6;

    layers.forEach((layer) => {
      canvasCtx.save();
      canvasCtx.globalAlpha = layer.alpha;
      canvasCtx.strokeStyle = layer.stroke;
      canvasCtx.lineWidth = layer.width;
      canvasCtx.beginPath();

      for (let x = 0; x <= w; x += sampleStep) {
        const normX = x / w;
        const envelope = Math.pow(Math.sin(Math.PI * normX), 1.45);
        const barIdx = Math.min(barCount - 1, Math.floor(normX * barCount));
        const localEnergy = 0.65 * smoothEnergy + 0.55 * smoothBars[barIdx];

        const wave1 = Math.sin(normX * Math.PI * 2 * layer.freq + animPhase + layer.phaseShift);
        const wave2 = Math.sin(normX * Math.PI * 2 * (layer.freq * 1.65) - animPhase * 0.8 + layer.phaseShift);
        const yOffset = (wave1 * 0.68 + wave2 * 0.32) * maxAmp * layer.ampScale * localEnergy * envelope;

        const y = cy + yOffset;
        if (x === 0) {
          canvasCtx.moveTo(x, y);
        } else {
          canvasCtx.lineTo(x, y);
        }
      }
      canvasCtx.stroke();
      canvasCtx.restore();
    });

    window.requestAnimationFrame(drawWaveformFrame);
  }

  // -------------------- EVENT BINDINGS --------------------
  startConversationBtn.addEventListener("click", showVoiceView);
  backToWelcomeBtn.addEventListener("click", showWelcomeView);
  newSessionBtn.addEventListener("click", startNewSession);
  dismissErrorBtn.addEventListener("click", clearError);

  langButtons.forEach((btn) => {
    btn.addEventListener("click", () => setLanguage(btn.dataset.lang));
  });

  micBtn.addEventListener("click", () => {
    if (state.mode === "processing") return;
    if (state.mode === "listening") {
      stopRecordingAndSubmit();
    } else {
      startRecording();
    }
  });

  toggleToolsBtn.addEventListener("click", () => {
    const isHidden = secondaryPanel.classList.toggle("is-hidden");
    toggleToolsBtn.setAttribute("aria-expanded", String(!isHidden));
  });

  textChatForm.addEventListener("submit", handleTextChatSubmit);

  audioFileInput.addEventListener("change", async (event) => {
    const file = event.target.files && event.target.files[0];
    if (!file || state.mode === "processing" || state.mode === "listening") {
      audioFileInput.value = "";
      return;
    }
    ensureAudioContext();
    clearError();
    stopSpeaking();
    await sendAudioToVoiceReply(file, file.name);
    audioFileInput.value = "";
  });

  // -------------------- INITIALIZE --------------------
  sessionIdDisplay.textContent = state.sessionId;
  setLanguage("en");
  updateModeUI("idle");
  resizeCanvas();
  window.requestAnimationFrame(drawWaveformFrame);
  checkBackendHealth();
  window.setInterval(checkBackendHealth, 25000);
})();
