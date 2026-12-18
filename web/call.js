// Call mode: microphone -> Amazon Transcribe (straight from the browser) -> finished sentences ->
// our /calls WebSocket -> labels. Audio is never recorded or sent to our servers.
(function () {
  "use strict";

  const cfg = window.REDFLAGGED || {};
  const $ = (id) => document.getElementById(id);
  const TARGET_RATE = 16000;
  const CHUNK_MS = 100;
  const ADVICE = {
    en: "Hang up and call back on the number you already have.",
    hi: "फ़ोन काटें और उसी नंबर पर वापस कॉल करें जो आपके पास पहले से है।",
    hinglish: "Phone kaatiye aur us number par call back kijiye jo aapke paas pehle se hai.",
    pa: "ਫ਼ੋਨ ਕੱਟੋ ਅਤੇ ਉਸ ਨੰਬਰ ਤੇ ਵਾਪਸ ਕਾਲ ਕਰੋ ਜੋ ਤੁਹਾਡੇ ਕੋਲ ਪਹਿਲਾਂ ਤੋਂ ਹੈ।",
  };
  const SPEECH_LANG = { en: "en-IN", hi: "hi-IN", hinglish: "hi-IN", pa: "pa-IN" };

  let state = null; // everything that must be closed on stop

  $("agree").addEventListener("change", (e) => { $("start").disabled = !e.target.checked; });
  $("start").addEventListener("click", () => start().catch(fail));
  $("stop").addEventListener("click", stop);

  function fail(err) {
    console.error(err);
    stop();
    const box = $("error");
    box.textContent = "Call mode stopped: " + (err && err.message ? err.message : "unknown error");
    box.hidden = false;
  }

  async function start() {
    $("error").hidden = true;
    const language = $("language").value;
    const resp = await fetch((cfg.apiBase || "") + "/v1/calls/session", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ language }),
    });
    if (!resp.ok) throw new Error("could not start a session (" + resp.status + ")");
    const session = await resp.json();
    state = { language, token: session.token, sockets: [], stream: null, ctx: null, recognition: null };

    $("consent").hidden = true;
    $("live").hidden = false;
    show({ level: "OK" });

    state.send = await openLabels(session.token);
    if (session.transcribe_url) {
      $("mode").textContent = "Speech to text: Amazon Transcribe.";
      await startTranscribe(session.transcribe_url);
    } else {
      $("mode").textContent = "Speech to text: this browser (local demo mode).";
      startBrowserSpeech();
    }
  }

  function stop() {
    if (!state) return;
    for (const ws of state.sockets) { try { ws.close(); } catch (_) { /* already closed */ } }
    if (state.recognition) { state.recognition.onend = null; state.recognition.stop(); }
    if (state.stream) state.stream.getTracks().forEach((t) => t.stop());
    if (state.ctx) state.ctx.close();
    state = null;
    $("live").hidden = true;
    $("consent").hidden = false;
    $("transcript").textContent = "";
  }

  // ---- labels: our WebSocket on AWS, or the local HTTP stand-in -------------------------------

  async function openLabels(token) {
    if (cfg.callsUrl) {
      const ws = new WebSocket(cfg.callsUrl + "?token=" + encodeURIComponent(token));
      state.sockets.push(ws);
      ws.onmessage = (e) => show(JSON.parse(e.data));
      ws.onerror = () => fail(new Error("connection to Red Flagged lost"));
      await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onclose = () => reject(new Error("refused")); });
      ws.onclose = null;
      return (sentence) => ws.send(JSON.stringify({ sentence, ts: Date.now() / 1000, lang: state.language }));
    }
    return async (sentence) => {
      const r = await fetch((cfg.apiBase || "") + "/local/calls/sentence", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token, sentence, ts: Date.now() / 1000, lang: state.language }),
      });
      if (r.ok) show(await r.json());
    };
  }

  function sentenceHeard(text) {
    const line = document.createElement("div");
    line.textContent = text;
    const box = $("transcript");
    box.appendChild(line);
    while (box.childElementCount > 20) box.removeChild(box.firstChild);
    box.scrollTop = box.scrollHeight;
    if (state && state.send) state.send(text);
  }

  function show(alert) {
    const banner = $("banner");
    const level = (alert.level || "OK").toUpperCase();
    banner.className = "banner " + level.toLowerCase();
    banner.textContent = "";
    if (level === "WARN") {
      banner.append("🚩 " + (alert.reason || "This sounds like a scam."));
      const advice = document.createElement("span");
      advice.className = "advice";
      advice.textContent = alert.advice || ADVICE[state ? state.language : "en"];
      banner.appendChild(advice);
      if (navigator.vibrate) navigator.vibrate([300, 150, 300]);
    } else if (level === "WATCH") {
      banner.append("⚠️ " + (alert.reason || "Be careful."));
    } else {
      banner.append("Listening… / सुन रहे हैं…");
    }
  }

  // ---- Amazon Transcribe Streaming ----------------------------------------------------------

  async function startTranscribe(url) {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
    });
    state.stream = stream;
    const ctx = new AudioContext();
    state.ctx = ctx;
    await ctx.audioWorklet.addModule("pcm-worklet.js");
    const source = ctx.createMediaStreamSource(stream);
    const node = new AudioWorkletNode(ctx, "pcm-capture");
    source.connect(node);

    const ws = new WebSocket(url);
    ws.binaryType = "arraybuffer";
    state.sockets.push(ws);
    await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = () => reject(new Error("Transcribe refused the connection")); });
    ws.onerror = () => fail(new Error("Transcribe connection lost"));

    ws.onmessage = (e) => {
      const { headers, payload } = EventStream.decodeMessage(e.data);
      const body = JSON.parse(EventStream.decoder.decode(payload) || "{}");
      if (headers[":message-type"] === "exception") {
        fail(new Error(headers[":exception-type"] + ": " + (body.Message || "")));
        return;
      }
      if (headers[":event-type"] !== "TranscriptEvent") return;
      for (const result of (body.Transcript && body.Transcript.Results) || []) {
        if (result.IsPartial) continue;
        const alt = result.Alternatives && result.Alternatives[0];
        if (alt && alt.Transcript && alt.Transcript.trim()) sentenceHeard(alt.Transcript.trim());
      }
    };

    const ratio = ctx.sampleRate / TARGET_RATE;
    const samplesPerChunk = (TARGET_RATE * CHUNK_MS) / 1000;
    let pending = [];
    node.port.onmessage = (e) => {
      const down = downsample(e.data, ratio);
      for (let i = 0; i < down.length; i++) pending.push(down[i]);
      while (pending.length >= samplesPerChunk) {
        const chunk = pending.slice(0, samplesPerChunk);
        pending = pending.slice(samplesPerChunk);
        if (ws.readyState === WebSocket.OPEN) ws.send(EventStream.audioEvent(toPcm16(chunk)));
      }
    };
  }

  function downsample(input, ratio) {
    if (ratio <= 1) return input;
    const length = Math.floor(input.length / ratio);
    const out = new Float32Array(length);
    for (let i = 0; i < length; i++) {
      const start = Math.floor(i * ratio);
      const end = Math.min(input.length, Math.floor((i + 1) * ratio));
      let sum = 0;
      for (let j = start; j < end; j++) sum += input[j];
      out[i] = sum / Math.max(1, end - start);
    }
    return out;
  }

  function toPcm16(samples) {
    const out = new Uint8Array(samples.length * 2);
    const view = new DataView(out.buffer);
    for (let i = 0; i < samples.length; i++) {
      const s = Math.max(-1, Math.min(1, samples[i]));
      view.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true); // little-endian
    }
    return out;
  }

  // ---- local demo: the browser's own speech recognition --------------------------------------

  function startBrowserSpeech() {
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Recognition) throw new Error("this browser has no speech recognition; use Chrome, or deploy to AWS");
    const rec = new Recognition();
    rec.lang = SPEECH_LANG[state.language] || "en-IN";
    rec.continuous = true;
    rec.interimResults = false;
    rec.onresult = (e) => {
      for (let i = e.resultIndex; i < e.results.length; i++) {
        if (e.results[i].isFinal) sentenceHeard(e.results[i][0].transcript.trim());
      }
    };
    rec.onend = () => { if (state) rec.start(); };
    rec.onerror = (e) => { if (e.error === "not-allowed") fail(new Error("microphone permission refused")); };
    state.recognition = rec;
    rec.start();
  }
})();
