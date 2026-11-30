// Init script for the React call console under impairment. It replaces the microphone with a
// scripted 500 Hz marker source, watches every remote <audio> element for the 900 Hz reply, and
// records peer connections and call-status changes. All times use the page's audio clock.
(() => {
    const NativePeerConnection = window.RTCPeerConnection;
    const peers = new Set();
    const iceStates = [];
    let peerCount = 0;
    window.RTCPeerConnection = class extends NativePeerConnection {
        constructor(...args) {
            super(...args);
            peers.add(this);
            const peer = ++peerCount;
            this.addEventListener('iceconnectionstatechange', () => {
                iceStates.push({ peer, state: this.iceConnectionState, time: context?.currentTime ?? null });
            });
            this.addEventListener('connectionstatechange', () => {
                if (this.connectionState === 'closed') peers.delete(this);
            });
        }
    };

    const workletSource = `
class MarkerWatch extends AudioWorkletProcessor {
    constructor(options) {
        super();
        this.frequency = options.processorOptions.frequency;
        this.windowSize = Math.round(sampleRate / 100);
        this.count = this.real = this.imaginary = 0;
        this.on = false;
        this.above = this.below = 0;
    }
    process(inputs) {
        const samples = inputs[0]?.[0];
        if (!samples) return true;
        for (const [index, sample] of samples.entries()) {
            const phase = 2 * Math.PI * this.frequency * this.count / sampleRate;
            this.real += sample * Math.cos(phase);
            this.imaginary += sample * Math.sin(phase);
            if (++this.count < this.windowSize) continue;
            const power = Math.hypot(this.real, this.imaginary) / this.windowSize;
            this.count = this.real = this.imaginary = 0;
            const time = (currentFrame + index + 1) / sampleRate;
            if (power > 0.025) { this.above++; this.below = 0; } else { this.below++; this.above = 0; }
            if (!this.on && this.above === 4) { this.on = true; this.port.postMessage({ state: 'on', time: time - 0.03 }); }
            if (this.on && this.below === 10) { this.on = false; this.port.postMessage({ state: 'off', time: time - 0.09 }); }
        }
        return true;
    }
}
registerProcessor('marker-watch', MarkerWatch);
`;

    let context;
    let destination;
    let ready;
    const replies = [];
    const statuses = [];
    let elementCount = 0;

    function audio() {
        if (!ready) {
            context = new AudioContext();
            destination = context.createMediaStreamDestination();
            const url = URL.createObjectURL(new Blob([workletSource], { type: 'text/javascript' }));
            ready = context.resume().then(() => context.audioWorklet.addModule(url));
        }
        return ready;
    }

    const nativeGetUserMedia = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
    navigator.mediaDevices.getUserMedia = async constraints => {
        if (!constraints?.audio) return nativeGetUserMedia(constraints);
        await audio();
        return new MediaStream([destination.stream.getAudioTracks()[0].clone()]);
    };

    async function watch(element) {
        await audio();
        for (let tries = 0; !element.srcObject && tries < 100; tries++) {
            await new Promise(resolve => setTimeout(resolve, 20));
        }
        if (!element.srcObject) return;
        const id = ++elementCount;
        const source = context.createMediaStreamSource(new MediaStream(element.srcObject.getAudioTracks()));
        const detector = new AudioWorkletNode(context, 'marker-watch', { processorOptions: { frequency: 900 } });
        detector.port.onmessage = event => replies.push({ element: id, ...event.data });
        source.connect(detector);
        // Keep the processor pulled without sending decoded audio to the speakers twice.
        const sink = context.createGain();
        sink.gain.value = 0;
        detector.connect(sink).connect(context.destination);
    }

    function observe() {
        let lastStatus = '';
        new MutationObserver(records => {
            for (const record of records) {
                for (const node of record.addedNodes) {
                    if (node.nodeName === 'AUDIO') void watch(node);
                    node.querySelectorAll?.('audio').forEach(element => void watch(element));
                }
            }
            const status = document.querySelector('.call-status')?.textContent ?? '';
            if (status !== lastStatus) {
                lastStatus = status;
                statuses.push({ status, time: context?.currentTime ?? null, wall: performance.now() });
            }
        }).observe(document.documentElement, { childList: true, subtree: true, characterData: true });
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', observe);
    else observe();

    async function paths() {
        const result = [];
        for (const peer of peers) {
            const stats = await peer.getStats();
            const directions = new Set();
            for (const item of stats.values()) {
                if (item.kind !== 'audio') continue;
                if (item.type === 'outbound-rtp' && item.packetsSent > 0) directions.add('outbound');
                if (item.type === 'inbound-rtp' && item.packetsReceived > 0) directions.add('inbound');
            }
            for (const item of stats.values()) {
                if (item.type !== 'transport' || !item.selectedCandidatePairId) continue;
                const pair = stats.get(item.selectedCandidatePairId);
                const local = stats.get(pair?.localCandidateId);
                const remote = stats.get(pair?.remoteCandidateId);
                if (!local || !remote) continue;
                result.push({
                    directions: [...directions], state: peer.connectionState,
                    local: local.candidateType, remote: remote.candidateType,
                    protocol: remote.protocol, remotePort: remote.port,
                    relayProtocol: local.relayProtocol ?? null,
                    rttMs: Number.isFinite(pair.currentRoundTripTime) ? Math.round(pair.currentRoundTripTime * 1000) : null,
                });
            }
        }
        return result;
    }

    window.callHarness = {
        now: () => context?.currentTime ?? null,
        // Host wall-clock ms for an audio-clock time, to line up with the responder's log.
        wallAt: time => Date.now() - (context.currentTime - time) * 1000,
        replies: () => replies.slice(),
        statuses: () => statuses.slice(),
        iceStates: () => iceStates.slice(),
        audioElements: () => document.querySelectorAll('audio').length,
        paths,
        async inbound() {
            // Counters that separate retransmitted (NACK) audio from late or concealed audio.
            const result = [];
            for (const peer of peers) {
                for (const item of (await peer.getStats()).values()) {
                    if (item.type !== 'inbound-rtp' || item.kind !== 'audio') continue;
                    result.push(Object.fromEntries([
                        'ssrc', 'packetsReceived', 'packetsLost', 'packetsDiscarded', 'nackCount',
                        'retransmittedPacketsReceived', 'retransmittedBytesReceived', 'concealedSamples',
                        'silentConcealedSamples', 'jitterBufferDelay', 'jitterBufferEmittedCount',
                        'jitterBufferFlushes', 'fecPacketsReceived',
                    ].filter(key => item[key] !== undefined).map(key => [key, item[key]])));
                }
            }
            return result;
        },
        async sendMarker(seconds = 0.9) {
            await audio();
            const oscillator = context.createOscillator();
            oscillator.frequency.value = 500;
            const gain = context.createGain();
            gain.gain.value = 0.25;
            oscillator.connect(gain).connect(destination);
            const start = context.currentTime + 0.05;
            oscillator.start(start);
            oscillator.stop(start + seconds);
            return start;
        },
    };
})();
