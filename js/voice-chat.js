(function () {
    "use strict";

    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    const synth = window.speechSynthesis || null;

    let recognition = null;
    let isListening = false;
    let isSpeaking = false;
    let isThinking = false;
    let overlayOpen = false;
    let autoListenMode = true;
    let isMuted = false;
    let holdActive = false;
    let pointerDownTime = 0;
    let holdTimer = null;
    let lastSpokenMessageEl = null;

    let audioCtx = null;
    let analyser = null;
    let micStream = null;
    let animFrameId = null;
    let currentVolume = 0;

    let launchVoiceBtn = null;
    let overlayEl = null;
    let orbEl = null;
    let orbRingEl = null;
    let statusTitleEl = null;
    let transcriptPreviewEl = null;
    let overlayMicBtn = null;
    let overlayAutoBtn = null;
    let overlayCloseBtn = null;

    const HOLD_THRESHOLD_MS = 280;

    const WAVEFORM_ICON_SVG = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><line x1="4" y1="10" x2="4" y2="14"></line><line x1="8" y1="6" x2="8" y2="18"></line><line x1="12" y1="3" x2="12" y2="21"></line><line x1="16" y1="6" x2="16" y2="18"></line><line x1="20" y1="10" x2="20" y2="14"></line></svg>`;
    const MIC_ICON_SVG = `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"></path><path d="M19 10v2a7 7 0 0 1-14 0v-2"></path><line x1="12" y1="19" x2="12" y2="23"></line><line x1="8" y1="23" x2="16" y2="23"></line></svg>`;
    const MIC_OFF_SVG = `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="1" y1="1" x2="23" y2="23"></line><path d="M9 9v3a3 3 0 0 0 5.12 2.12M15 9.34V4a3 3 0 0 0-5.94-.6"></path><path d="M17 16.95A7 7 0 0 1 5 12v-2m14 0v2a7 7 0 0 1-.11 1.23"></path><line x1="12" y1="19" x2="12" y2="23"></line><line x1="8" y1="23" x2="16" y2="23"></line></svg>`;
    const AUTO_LOOP_SVG = `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="17 1 21 5 17 9"></polyline><path d="M3 11V9a4 4 0 0 1 4-4h14"></path><polyline points="7 23 3 19 7 15"></polyline><path d="M21 13v2a4 4 0 0 1-4 4H3"></path></svg>`;
    const CLOSE_ICON_SVG = `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>`;
    const SPEAKER_SMALL_SVG = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"></polygon><path d="M15.54 8.46a5 5 0 0 1 0 7.07"></path><path d="M19.07 4.93a10 10 0 0 1 0 14.14"></path></svg>`;

    function injectOverlayStyles() {
        if (document.getElementById("kezlo-voice-overlay-styles")) return;
        const style = document.createElement("style");
        style.id = "kezlo-voice-overlay-styles";
        style.textContent = `
            .input-tools-right {
                display: flex;
                align-items: center;
                gap: 8px;
                margin-left: auto;
            }
            .input-tools-right .send-btn {
                margin-left: 0;
            }
            .voice-launch-btn {
                width: 36px;
                height: 36px;
                padding: 0;
                background-color: var(--bg-active, rgb(58, 58, 58));
                border: 1px solid var(--border-default, rgb(58, 58, 58));
                border-radius: 9999px;
                color: var(--text-bright, rgb(255, 255, 255));
                display: flex;
                align-items: center;
                justify-content: center;
                cursor: pointer;
                touch-action: manipulation;
                transition: background-color 0.15s ease, transform 0.12s ease, border-color 0.15s ease;
            }
            .voice-launch-btn:hover {
                background-color: var(--bg-hover, rgb(72, 72, 72));
                border-color: var(--accent-light, rgb(225, 225, 225));
            }
            .voice-launch-btn:active {
                transform: scale(0.95);
            }
            .message-action-btn.speaking {
                color: var(--success-text, rgb(110, 220, 150));
            }

            .kezlo-voice-overlay {
                position: fixed;
                inset: 0;
                z-index: 9999;
                background: radial-gradient(circle at 50% 42%, rgb(38, 42, 52) 0%, rgb(16, 17, 20) 75%);
                display: flex;
                flex-direction: column;
                align-items: center;
                justify-content: space-between;
                padding: max(24px, env(safe-area-inset-top)) 24px max(36px, env(safe-area-inset-bottom));
                opacity: 0;
                visibility: hidden;
                transform: scale(1.03);
                transition: opacity 0.25s ease, transform 0.25s ease, visibility 0.25s ease;
                user-select: none;
                -webkit-user-select: none;
            }
            .kezlo-voice-overlay.open {
                opacity: 1;
                visibility: visible;
                transform: scale(1);
            }

            .voice-overlay-header {
                width: 100%;
                max-width: 560px;
                display: flex;
                align-items: center;
                justify-content: space-between;
                color: var(--text-secondary, rgb(185, 185, 185));
                font-size: 13px;
                font-weight: 600;
                letter-spacing: 1.5px;
                text-transform: uppercase;
            }
            .voice-mode-badge {
                display: inline-flex;
                align-items: center;
                gap: 6px;
                padding: 5px 12px;
                border-radius: 9999px;
                background: rgba(255, 255, 255, 0.06);
                border: 1px solid rgba(255, 255, 255, 0.1);
                font-size: 11px;
                letter-spacing: 0.8px;
                color: rgb(210, 215, 225);
            }

            .voice-overlay-center {
                flex: 1;
                width: 100%;
                max-width: 520px;
                display: flex;
                flex-direction: column;
                align-items: center;
                justify-content: center;
                gap: 32px;
                text-align: center;
            }

            .voice-orb-stage {
                position: relative;
                width: 220px;
                height: 220px;
                display: flex;
                align-items: center;
                justify-content: center;
                cursor: pointer;
            }
            .voice-orb-ring {
                position: absolute;
                width: 175px;
                height: 175px;
                border-radius: 50%;
                border: 1.5px solid rgba(255, 255, 255, 0.14);
                transition: transform 0.12s ease-out, border-color 0.25s ease, opacity 0.25s ease;
                pointer-events: none;
            }
            .voice-orb {
                width: 156px;
                height: 156px;
                border-radius: 50%;
                background: radial-gradient(circle at 35% 30%, rgb(255, 255, 255) 0%, rgb(195, 215, 245) 45%, rgb(110, 145, 210) 100%);
                box-shadow: 0 0 50px rgba(155, 190, 255, 0.32), inset 0 -10px 24px rgba(40, 65, 120, 0.35);
                transition: transform 0.1s ease-out, background 0.35s ease, box-shadow 0.35s ease;
                animation: kezloOrbIdle 4s ease-in-out infinite;
            }

            .kezlo-voice-overlay.state-listening .voice-orb {
                background: radial-gradient(circle at 35% 30%, rgb(255, 255, 255) 0%, rgb(165, 220, 255) 45%, rgb(75, 155, 255) 100%);
                box-shadow: 0 0 65px rgba(95, 175, 255, 0.5), inset 0 -10px 24px rgba(20, 75, 160, 0.35);
                animation: none;
            }
            .kezlo-voice-overlay.state-listening .voice-orb-ring {
                border-color: rgba(120, 190, 255, 0.45);
            }

            .kezlo-voice-overlay.state-thinking .voice-orb {
                background: radial-gradient(circle at 35% 30%, rgb(255, 255, 255) 0%, rgb(215, 195, 255) 45%, rgb(140, 110, 230) 100%);
                box-shadow: 0 0 60px rgba(160, 130, 250, 0.45);
                animation: kezloOrbThinking 1.2s ease-in-out infinite;
            }

            .kezlo-voice-overlay.state-speaking .voice-orb {
                background: radial-gradient(circle at 35% 30%, rgb(255, 255, 255) 0%, rgb(175, 245, 215) 45%, rgb(75, 195, 145) 100%);
                box-shadow: 0 0 65px rgba(95, 215, 165, 0.48);
                animation: kezloOrbSpeaking 0.85s ease-in-out infinite;
            }

            .kezlo-voice-overlay.state-muted .voice-orb {
                background: radial-gradient(circle at 35% 30%, rgb(160, 165, 175) 0%, rgb(95, 100, 110) 60%, rgb(55, 58, 65) 100%);
                box-shadow: 0 0 25px rgba(0, 0, 0, 0.4);
                animation: none;
            }

            @keyframes kezloOrbIdle {
                0%, 100% { transform: scale(1); }
                50% { transform: scale(1.04); }
            }
            @keyframes kezloOrbThinking {
                0%, 100% { transform: scale(0.94); opacity: 0.85; }
                50% { transform: scale(1.05); opacity: 1; }
            }
            @keyframes kezloOrbSpeaking {
                0%, 100% { transform: scale(0.98); }
                50% { transform: scale(1.09); }
            }

            .voice-status-group {
                display: flex;
                flex-direction: column;
                align-items: center;
                gap: 10px;
                min-height: 76px;
            }
            .voice-status-title {
                font-size: 18px;
                font-weight: 600;
                color: rgb(245, 247, 250);
                letter-spacing: 0.2px;
            }
            .voice-transcript-preview {
                font-size: 14px;
                line-height: 1.45;
                color: rgb(165, 172, 185);
                max-width: 440px;
                max-height: 64px;
                overflow: hidden;
                display: -webkit-box;
                -webkit-line-clamp: 3;
                -webkit-box-orient: vertical;
            }

            .voice-overlay-controls {
                width: 100%;
                max-width: 420px;
                display: flex;
                align-items: center;
                justify-content: center;
                gap: 24px;
            }
            .voice-ctrl-circle {
                width: 56px;
                height: 56px;
                border-radius: 50%;
                border: 1px solid rgba(255, 255, 255, 0.14);
                background: rgba(255, 255, 255, 0.08);
                color: rgb(235, 240, 248);
                display: flex;
                align-items: center;
                justify-content: center;
                cursor: pointer;
                touch-action: manipulation;
                transition: background-color 0.15s ease, transform 0.12s ease, border-color 0.15s ease, color 0.15s ease;
            }
            .voice-ctrl-circle:hover {
                background: rgba(255, 255, 255, 0.15);
            }
            .voice-ctrl-circle:active {
                transform: scale(0.94);
            }
            .voice-ctrl-circle.primary-mic {
                width: 68px;
                height: 68px;
                background: rgb(245, 247, 250);
                color: rgb(18, 20, 24);
                border: none;
            }
            .voice-ctrl-circle.primary-mic:hover {
                background: rgb(255, 255, 255);
            }
            .voice-ctrl-circle.primary-mic.listening {
                background: rgb(95, 175, 255);
                color: rgb(12, 16, 24);
            }
            .voice-ctrl-circle.muted {
                background: rgba(240, 95, 95, 0.2);
                border-color: rgba(240, 95, 95, 0.55);
                color: rgb(245, 110, 110);
            }
            .voice-ctrl-circle.active-loop {
                background: rgba(135, 195, 255, 0.18);
                border-color: rgba(135, 195, 255, 0.55);
                color: rgb(150, 205, 255);
            }
            .voice-ctrl-circle.close-btn {
                background: rgba(240, 95, 95, 0.16);
                border-color: rgba(240, 95, 95, 0.35);
                color: rgb(245, 115, 115);
            }
            .voice-ctrl-circle.close-btn:hover {
                background: rgba(240, 95, 95, 0.28);
            }
        `;
        document.head.appendChild(style);
    }

    function buildOverlayDOM() {
        if (overlayEl) return;
        injectOverlayStyles();

        overlayEl = document.createElement("div");
        overlayEl.className = "kezlo-voice-overlay";
        overlayEl.setAttribute("role", "dialog");
        overlayEl.setAttribute("aria-modal", "true");
        overlayEl.setAttribute("aria-label", "Kezlo Voice Mode");

        overlayEl.innerHTML = `
            <div class="voice-overlay-header">
                <span>KEZLO VOICE</span>
                <span class="voice-mode-badge" id="voiceModeBadge">Hands-Free</span>
            </div>

            <div class="voice-overlay-center">
                <div class="voice-orb-stage" id="voiceOrbStage" title="Tap or hold to speak">
                    <div class="voice-orb-ring" id="voiceOrbRing"></div>
                    <div class="voice-orb" id="voiceOrb"></div>
                </div>

                <div class="voice-status-group">
                    <div class="voice-status-title" id="voiceStatusTitle">Listening...</div>
                    <div class="voice-transcript-preview" id="voiceTranscriptPreview">Speak now or hold the mic button</div>
                </div>
            </div>

            <div class="voice-overlay-controls">
                <button type="button" class="voice-ctrl-circle active-loop" id="overlayAutoBtn" title="Toggle Auto-Listening" aria-label="Toggle Auto-Listening">
                    ${AUTO_LOOP_SVG}
                </button>
                <button type="button" class="voice-ctrl-circle primary-mic" id="overlayMicBtn" title="Tap or hold to speak" aria-label="Tap or hold to speak">
                    ${MIC_ICON_SVG}
                </button>
                <button type="button" class="voice-ctrl-circle close-btn" id="overlayCloseBtn" title="End voice chat" aria-label="End voice chat">
                    ${CLOSE_ICON_SVG}
                </button>
            </div>
        `;

        document.body.appendChild(overlayEl);

        orbEl = overlayEl.querySelector("#voiceOrb");
        orbRingEl = overlayEl.querySelector("#voiceOrbRing");
        statusTitleEl = overlayEl.querySelector("#voiceStatusTitle");
        transcriptPreviewEl = overlayEl.querySelector("#voiceTranscriptPreview");
        overlayMicBtn = overlayEl.querySelector("#overlayMicBtn");
        overlayAutoBtn = overlayEl.querySelector("#overlayAutoBtn");
        overlayCloseBtn = overlayEl.querySelector("#overlayCloseBtn");

        const orbStage = overlayEl.querySelector("#voiceOrbStage");
        bindMicGestures(overlayMicBtn);
        bindMicGestures(orbStage);

        overlayAutoBtn.addEventListener("click", () => {
            autoListenMode = !autoListenMode;
            updateOverlayState();
            if (autoListenMode && !isListening && !isSpeaking && !isThinking && !isMuted) {
                startListening(false);
            }
        });

        overlayCloseBtn.addEventListener("click", closeVoiceOverlay);
    }

    function updateOverlayState() {
        if (!overlayEl) return;

        overlayEl.classList.remove("state-listening", "state-thinking", "state-speaking", "state-muted");

        const badge = overlayEl.querySelector("#voiceModeBadge");
        if (badge) {
            badge.textContent = autoListenMode ? "Auto-Listen" : "Push-to-Talk";
        }

        if (overlayAutoBtn) {
            overlayAutoBtn.classList.toggle("active-loop", autoListenMode);
        }

        if (overlayMicBtn) {
            overlayMicBtn.classList.toggle("listening", isListening);
            overlayMicBtn.classList.toggle("muted", isMuted && !isListening);
            overlayMicBtn.innerHTML = isMuted && !isListening ? MIC_OFF_SVG : MIC_ICON_SVG;
        }

        if (isListening) {
            overlayEl.classList.add("state-listening");
            if (statusTitleEl) {
                statusTitleEl.textContent = holdActive ? "Release to send..." : "Listening...";
            }
        } else if (isThinking) {
            overlayEl.classList.add("state-thinking");
            if (statusTitleEl) {
                statusTitleEl.textContent = "Thinking...";
            }
        } else if (isSpeaking) {
            overlayEl.classList.add("state-speaking");
            if (statusTitleEl) {
                statusTitleEl.textContent = "Kezlo is speaking (tap to interrupt)";
            }
        } else if (isMuted) {
            overlayEl.classList.add("state-muted");
            if (statusTitleEl) {
                statusTitleEl.textContent = "Mic paused";
            }
            if (transcriptPreviewEl) {
                transcriptPreviewEl.textContent = "Tap or hold the mic button to speak";
            }
        } else {
            if (statusTitleEl) {
                statusTitleEl.textContent = autoListenMode ? "Ready" : "Tap or hold to speak";
            }
        }
    }

    async function startAudioVisualizer() {
        if (animFrameId || !navigator.mediaDevices?.getUserMedia) return;
        try {
            micStream = await navigator.mediaDevices.getUserMedia({ audio: true });
            audioCtx = new (window.AudioContext || window.webkitAudioContext)();
            const source = audioCtx.createMediaStreamSource(micStream);
            analyser = audioCtx.createAnalyser();
            analyser.fftSize = 256;
            source.connect(analyser);

            const dataArray = new Uint8Array(analyser.frequencyBinCount);
            const renderFrame = () => {
                if (!overlayOpen) return;
                if (isListening && analyser) {
                    analyser.getByteFrequencyData(dataArray);
                    let sum = 0;
                    for (let i = 0; i < dataArray.length; i++) {
                        sum += dataArray[i];
                    }
                    const avg = sum / dataArray.length;
                    currentVolume = currentVolume * 0.65 + (avg / 128) * 0.35;
                    const scale = 1 + Math.min(0.28, currentVolume * 0.45);
                    const ringScale = 1 + Math.min(0.45, currentVolume * 0.7);
                    if (orbEl) orbEl.style.transform = `scale(${scale.toFixed(3)})`;
                    if (orbRingEl) orbRingEl.style.transform = `scale(${ringScale.toFixed(3)})`;
                } else {
                    if (orbEl) orbEl.style.transform = "";
                    if (orbRingEl) orbRingEl.style.transform = "";
                }
                animFrameId = requestAnimationFrame(renderFrame);
            };
            animFrameId = requestAnimationFrame(renderFrame);
        } catch (_) { }
    }

    function stopAudioVisualizer() {
        if (animFrameId) {
            cancelAnimationFrame(animFrameId);
            animFrameId = null;
        }
        if (micStream) {
            micStream.getTracks().forEach((t) => t.stop());
            micStream = null;
        }
        if (audioCtx) {
            audioCtx.close().catch(() => { });
            audioCtx = null;
        }
        analyser = null;
        if (orbEl) orbEl.style.transform = "";
        if (orbRingEl) orbRingEl.style.transform = "";
    }

    function cleanTextForSpeech(rawText) {
        if (!rawText) return "";
        return rawText
            .replace(/```[\s\S]*?```/g, " Code block omitted. ")
            .replace(/`([^`]+)`/g, "$1")
            .replace(/https?:\/\/\S+/g, "")
            .replace(/\([a-z0-9.-]+\.[a-z]{2,}\)/gi, "")
            .replace(/\(Note:[^)]+\)/gi, "")
            .replace(/[*#_~>]/g, "")
            .replace(/\s+/g, " ")
            .trim();
    }

    function stopSpeech() {
        if (synth && (synth.speaking || synth.pending)) {
            synth.cancel();
        }
        isSpeaking = false;
        document.querySelectorAll(".speak-message-btn.speaking").forEach((btn) => {
            btn.classList.remove("speaking");
        });
        updateOverlayState();
    }

    function pickBestVoice() {
        if (!synth) return null;
        const voices = synth.getVoices();
        if (!voices || voices.length === 0) return null;
        return (
            voices.find((v) => /en[-_]US/i.test(v.lang) && /(Samantha|Ava|Allison|Jenny|Aria|Google US English|Natural)/i.test(v.name)) ||
            voices.find((v) => /en[-_]US/i.test(v.lang)) ||
            voices.find((v) => /^en/i.test(v.lang)) ||
            voices[0]
        );
    }

    function speakText(text, triggerBtn = null, allowAutoFollowUp = false) {
        if (!synth) return;
        stopSpeech();

        const clean = cleanTextForSpeech(text);
        if (!clean || clean === "(Generation stopped)") {
            isThinking = false;
            updateOverlayState();
            return;
        }

        const utterance = new SpeechSynthesisUtterance(clean);
        const chosenVoice = pickBestVoice();
        if (chosenVoice) {
            utterance.voice = chosenVoice;
        }
        utterance.rate = 1.02;
        utterance.pitch = 1.0;

        isThinking = false;
        isSpeaking = true;
        if (triggerBtn) triggerBtn.classList.add("speaking");
        if (transcriptPreviewEl && overlayOpen) {
            transcriptPreviewEl.textContent = clean;
        }
        updateOverlayState();

        const onDone = () => {
            isSpeaking = false;
            if (triggerBtn) triggerBtn.classList.remove("speaking");
            updateOverlayState();

            if (overlayOpen && allowAutoFollowUp && autoListenMode && !isListening && !holdActive && !isMuted) {
                setTimeout(() => {
                    if (overlayOpen && autoListenMode && !isListening && !holdActive && !isMuted) {
                        startListening(false);
                    }
                }, 350);
            }
        };

        utterance.onend = onDone;
        utterance.onerror = onDone;
        synth.speak(utterance);
    }

    function stopListening() {
        if (recognition && isListening) {
            try {
                recognition.stop();
            } catch (_) { }
        }
        isListening = false;
        holdActive = false;
        updateOverlayState();
    }

    function startListening(isHoldGesture = false) {
        const promptInput = document.getElementById("promptInput");
        const sendBtn = document.getElementById("sendBtn");

        if (!SpeechRecognition) {
            alert("Voice input is not supported in this browser. Try Chrome, Edge, or Safari.");
            return;
        }

        if (isListening) {
            stopListening();
            return;
        }

        stopSpeech();
        isMuted = false;

        recognition = new SpeechRecognition();
        recognition.lang = "en-US";
        recognition.interimResults = true;
        recognition.continuous = isHoldGesture;
        recognition.maxAlternatives = 1;

        let finalTranscript = "";

        recognition.onstart = () => {
            isListening = true;
            isThinking = false;
            if (transcriptPreviewEl) {
                transcriptPreviewEl.textContent = isHoldGesture ? "Keep holding while speaking..." : "Listening...";
            }
            updateOverlayState();
        };

        recognition.onresult = (event) => {
            let interim = "";
            for (let i = event.resultIndex; i < event.results.length; i++) {
                const transcript = event.results[i][0].transcript;
                if (event.results[i].isFinal) {
                    finalTranscript += transcript + " ";
                } else {
                    interim += transcript;
                }
            }
            const combined = (finalTranscript + interim).trim();
            if (transcriptPreviewEl && combined) {
                transcriptPreviewEl.textContent = combined;
            }
            if (promptInput) {
                promptInput.value = combined;
                promptInput.dispatchEvent(new Event("input", { bubbles: true }));
            }
        };

        recognition.onerror = (event) => {
            isListening = false;
            holdActive = false;
            if (event.error === "not-allowed" || event.error === "service-not-allowed") {
                closeVoiceOverlay();
                alert("Microphone access was blocked. Allow microphone permissions in your browser settings.");
                return;
            }
            isMuted = true;
            updateOverlayState();
        };

        recognition.onend = () => {
            isListening = false;
            holdActive = false;
            const spokenText = promptInput ? promptInput.value.trim() : "";
            if (spokenText && sendBtn && !sendBtn.disabled) {
                isThinking = true;
                updateOverlayState();
                sendBtn.click();
            } else {
                isMuted = true;
                updateOverlayState();
            }
        };

        try {
            recognition.start();
        } catch (_) {
            isListening = false;
            holdActive = false;
            updateOverlayState();
        }
    }

    function bindMicGestures(element) {
        if (!element) return;

        element.addEventListener("pointerdown", (e) => {
            if (e.button !== 0 && e.pointerType === "mouse") return;
            e.preventDefault();

            if (isSpeaking) {
                stopSpeech();
                startListening(false);
                return;
            }

            if (isListening) {
                isMuted = true;
                stopListening();
                return;
            }

            pointerDownTime = performance.now();
            holdActive = false;

            holdTimer = setTimeout(() => {
                holdActive = true;
                startListening(true);
            }, HOLD_THRESHOLD_MS);
        });

        const releaseHold = () => {
            if (holdTimer) {
                clearTimeout(holdTimer);
                holdTimer = null;
            }

            const elapsed = performance.now() - pointerDownTime;
            if (holdActive) {
                stopListening();
            } else if (elapsed < HOLD_THRESHOLD_MS && pointerDownTime > 0 && !isListening && !isThinking) {
                startListening(false);
            }
            pointerDownTime = 0;
        };

        element.addEventListener("pointerup", releaseHold);
        element.addEventListener("pointercancel", releaseHold);
    }

    function openVoiceOverlay() {
        buildOverlayDOM();
        overlayOpen = true;
        isMuted = false;
        overlayEl.classList.add("open");
        startAudioVisualizer();
        startListening(false);
    }

    function closeVoiceOverlay() {
        overlayOpen = false;
        isThinking = false;
        stopListening();
        stopSpeech();
        stopAudioVisualizer();
        if (overlayEl) {
            overlayEl.classList.remove("open");
        }
    }

    function addSpeakButtonToActions(actionsEl) {
        if (!synth || !actionsEl || actionsEl.querySelector(".speak-message-btn")) return;

        let msgEl = actionsEl.previousElementSibling;
        if (msgEl && msgEl.classList.contains("message-sources")) {
            msgEl = msgEl.previousElementSibling;
        }
        if (!msgEl || !msgEl.classList.contains("kezlo")) return;

        const speakBtn = document.createElement("button");
        speakBtn.type = "button";
        speakBtn.className = "message-action-btn speak-message-btn";
        speakBtn.setAttribute("aria-label", "Read aloud");
        speakBtn.title = "Read aloud";
        speakBtn.innerHTML = SPEAKER_SMALL_SVG;

        speakBtn.addEventListener("click", () => {
            if (speakBtn.classList.contains("speaking")) {
                stopSpeech();
            } else {
                speakText(msgEl.textContent || "", speakBtn, false);
            }
        });

        actionsEl.insertBefore(speakBtn, actionsEl.firstChild);

        if (overlayOpen && msgEl !== lastSpokenMessageEl) {
            lastSpokenMessageEl = msgEl;
            speakText(msgEl.textContent || "", speakBtn, true);
        }
    }

    function observeChatMessages() {
        const chatArea = document.getElementById("chatArea");
        if (!chatArea) return;

        const observer = new MutationObserver((mutations) => {
            for (const mutation of mutations) {
                mutation.addedNodes.forEach((node) => {
                    if (!(node instanceof HTMLElement)) return;
                    if (node.classList.contains("message-actions")) {
                        addSpeakButtonToActions(node);
                    } else {
                        node.querySelectorAll?.(".message-actions").forEach(addSpeakButtonToActions);
                    }
                });
            }
        });

        observer.observe(chatArea, { childList: true, subtree: true });
        chatArea.querySelectorAll(".message-actions").forEach(addSpeakButtonToActions);
    }

    function mountControls() {
        const inputFooter = document.querySelector(".input-footer");
        const sendBtn = document.getElementById("sendBtn");
        if (!inputFooter || !sendBtn) return;

        injectOverlayStyles();

        let rightGroup = inputFooter.querySelector(".input-tools-right");
        if (!rightGroup) {
            rightGroup = document.createElement("div");
            rightGroup.className = "input-tools-right";
            inputFooter.appendChild(rightGroup);
        }

        launchVoiceBtn = document.createElement("button");
        launchVoiceBtn.type = "button";
        launchVoiceBtn.className = "voice-launch-btn";
        launchVoiceBtn.title = "Start Voice Chat";
        launchVoiceBtn.setAttribute("aria-label", "Start Voice Chat");
        launchVoiceBtn.innerHTML = WAVEFORM_ICON_SVG;
        launchVoiceBtn.addEventListener("click", openVoiceOverlay);

        rightGroup.appendChild(launchVoiceBtn);
        rightGroup.appendChild(sendBtn);

        document.addEventListener("keydown", (e) => {
            if (e.key === "Escape" && overlayOpen) {
                closeVoiceOverlay();
            }
        });

        if (synth && typeof synth.onvoiceschanged !== "undefined") {
            synth.onvoiceschanged = () => pickBestVoice();
        }

        observeChatMessages();
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", mountControls);
    } else {
        mountControls();
    }
})();