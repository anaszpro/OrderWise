"use strict";

function recordingTime(seconds) {
  const wholeSeconds = Math.floor(seconds);
  const hours = Math.floor(wholeSeconds / 3600);
  const minutes = Math.floor((wholeSeconds % 3600) / 60);
  const remainder = String(wholeSeconds % 60).padStart(2, "0");
  return hours ? hours + ":" + String(minutes).padStart(2, "0") + ":" + remainder : minutes + ":" + remainder;
}

function waveformPeaks(buffer) {
  const bucketCount = Math.min(84, buffer.length);
  return Array.from({ length: Math.min(2, buffer.numberOfChannels) }, (_, channel) => {
    const samples = buffer.getChannelData(channel);
    return Array.from({ length: bucketCount }, (_, bucket) => {
      const start = Math.floor(bucket * samples.length / bucketCount);
      const end = Math.floor((bucket + 1) * samples.length / bucketCount);
      let peak = 0;
      for (let i = start; i < end; i++) {
        peak = Math.max(peak, Math.abs(samples[i]));
      }
      return peak;
    });
  });
}

function createDraftAudioPlayer(player) {
  const audio = player.querySelector("#draft-audio-media");
  const play = player.querySelector("#draft-audio-play");
  const playIcon = play.querySelector("span");
  const seek = player.querySelector("#draft-audio-seek");
  const canvas = player.querySelector("#draft-audio-wave");
  const drawing = canvas.getContext("2d");
  const waveStatus = player.querySelector("#draft-audio-wave-status");
  const name = player.querySelector("#draft-audio-name");
  const current = player.querySelector("#draft-audio-current");
  const duration = player.querySelector("#draft-audio-duration");
  const error = player.querySelector("#draft-audio-error");

  let sourceUrl = null;
  let fallbackDuration = 0;
  let peaks = [];
  let progress = 0;

  function drawWaveform() {
    if (!peaks.length) return;
    const { width, height } = canvas.getBoundingClientRect();
    if (!width || !height) return;
    const pixelWidth = Math.round(width * window.devicePixelRatio);
    const pixelHeight = Math.round(height * window.devicePixelRatio);
    if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
      canvas.width = pixelWidth;
      canvas.height = pixelHeight;
    }
    drawing.setTransform(pixelWidth / width, 0, 0, pixelHeight / height, 0, 0);
    drawing.clearRect(0, 0, width, height);
    drawing.lineCap = "round";

    const laneHeight = height / peaks.length;
    const stereo = peaks.length === 2;
    const inset = stereo ? 13 : 0;
    const count = Math.min(peaks[0].length, Math.max(1, Math.floor((width - inset) / 3)));
    const spacing = (width - inset) / count;
    drawing.lineWidth = Math.min(2, spacing * 0.55);

    for (const [channel, bars] of peaks.entries()) {
      const center = laneHeight * (channel + 0.5);
      if (stereo) {
        drawing.font = "9px system-ui";
        drawing.textBaseline = "middle";
        drawing.fillStyle = "#6e5e53";
        drawing.fillText(channel === 0 ? "L" : "R", 0, center);
      }
      for (let index = 0; index < count; index++) {
        const start = Math.floor(index * bars.length / count);
        const end = Math.floor((index + 1) * bars.length / count);
        const peak = Math.min(1, Math.max(...bars.slice(start, end)));
        const radius = 0.4 + Math.sqrt(peak) * (laneHeight / 2 - 2);
        const x = inset + (index + 0.5) * spacing;
        drawing.strokeStyle = (index + 0.5) / count <= progress ? "#9e412d" : "#b6967f";
        drawing.beginPath();
        drawing.moveTo(x, center - radius);
        drawing.lineTo(x, center + radius);
        drawing.stroke();
      }
    }
  }

  function syncPlayer() {
    const mediaDuration = Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : 0;
    const total = sourceUrl ? mediaDuration || fallbackDuration : 0;
    const position = sourceUrl ? Math.min(audio.currentTime, total) : 0;
    const playing = Boolean(sourceUrl && !audio.paused && !audio.ended);
    progress = total ? position / total : 0;
    play.dataset.playing = String(playing);
    playIcon.textContent = playing ? "Ⅱ" : "▶";
    play.setAttribute("aria-label", playing ? "Pause recording" : "Play recording");
    play.disabled = !sourceUrl || Boolean(audio.error);
    seek.disabled = !sourceUrl || !mediaDuration || Boolean(audio.error);
    seek.max = String(total);
    seek.value = String(position);
    seek.style.setProperty("--played", (progress * 100) + "%");
    current.textContent = recordingTime(position);
    duration.textContent = total ? recordingTime(total) : "—";
    seek.setAttribute("aria-valuetext", current.textContent + " of " + duration.textContent);
    drawWaveform();
  }

  async function loadWaveform(file, url) {
    if (!drawing) {
      waveStatus.textContent = "Waveform unavailable.";
      return;
    }
    try {
      const data = await file.arrayBuffer();
      if (sourceUrl !== url) return;
      const context = new OfflineAudioContext(1, 1, 44100);
      const buffer = await context.decodeAudioData(data);
      if (sourceUrl !== url) return;
      peaks = waveformPeaks(buffer);
      canvas.hidden = false;
      waveStatus.hidden = true;
      syncPlayer();
    } catch {
      if (sourceUrl !== url) return;
      waveStatus.textContent = "Waveform unavailable.";
    }
  }

  function clear() {
    if (sourceUrl) {
      const oldUrl = sourceUrl;
      sourceUrl = null;
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
      URL.revokeObjectURL(oldUrl);
    }
    fallbackDuration = 0;
    peaks = [];
    name.textContent = "";
    name.removeAttribute("title");
    canvas.hidden = true;
    waveStatus.textContent = "";
    waveStatus.hidden = false;
    showStatus(error);
    syncPlayer();
  }

  function setRecording(file, length) {
    clear();
    fallbackDuration = Number.isFinite(length) && length > 0 ? length : 0;
    name.textContent = file.name;
    name.title = file.name;
    waveStatus.textContent = "Loading waveform…";
    sourceUrl = URL.createObjectURL(file);
    audio.src = sourceUrl;
    syncPlayer();
    void loadWaveform(file, sourceUrl);
  }

  play.addEventListener("click", async () => {
    if (!audio.paused && !audio.ended) {
      audio.pause();
      return;
    }
    const url = sourceUrl;
    showStatus(error);
    try {
      await audio.play();
    } catch (failure) {
      if (sourceUrl === url && failure.name !== "AbortError" && !audio.error) {
        showStatus(error, "Could not play the recording. Try again or download the original audio.", "error");
      }
    }
  });

  seek.addEventListener("input", () => {
    audio.currentTime = seek.valueAsNumber;
    syncPlayer();
  });
  if (typeof ResizeObserver === "function") {
    new ResizeObserver(drawWaveform).observe(canvas);
  } else {
    window.addEventListener("resize", drawWaveform);
  }
  for (const event of ["loadedmetadata", "durationchange", "timeupdate", "play", "pause", "ended"]) {
    audio.addEventListener(event, syncPlayer);
  }
  audio.addEventListener("error", () => {
    if (sourceUrl && audio.error) {
      showStatus(error, "This browser could not play the recording. Use Download original audio.", "error");
      syncPlayer();
    }
  });

  return { clear, setRecording };
}
