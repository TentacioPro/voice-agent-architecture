const nativePeerConnection = window.RTCPeerConnection;
const peerConnections = new Set();
const workletSource = `
class ReplyMarker extends AudioWorkletProcessor {
    constructor() {
        super();
        this.windowSize = Math.round(sampleRate / 100);
        this.count = this.real = this.imaginary = this.streak = 0;
    }

    process(inputs) {
        const samples = inputs[0]?.[0];
        if (!samples) return true;

        for (const [index, sample] of samples.entries()) {
            const phase = 2 * Math.PI * 900 * this.count / sampleRate;
            this.real += sample * Math.cos(phase);
            this.imaginary += sample * Math.sin(phase);
            if (++this.count < this.windowSize) continue;

            const power = Math.hypot(this.real, this.imaginary) / this.windowSize;
            this.count = this.real = this.imaginary = 0;
            this.streak = power > 0.025 ? this.streak + 1 : 0;
            if (this.streak === 4) {
                this.port.postMessage((currentFrame + index + 1) / sampleRate);
                return false;
            }
        }
        return true;
    }
}
registerProcessor('reply-marker', ReplyMarker);
`;

function constrainIce(config, route) {
    const iceServers = (config.iceServers ?? []).flatMap(server => {
        const urls = [server.urls].flat().filter(url => route === 'relay-tls'
            ? url.startsWith('turns:')
            : !/^turns?:/.test(url));
        return urls.length ? [{ ...server, urls }] : [];
    });
    return { ...config, iceServers, iceTransportPolicy: route === 'relay-tls' ? 'relay' : 'all' };
}

async function audioRoutes() {
    const routes = {};
    for (const peer of peerConnections) {
        const configuration = peer.getConfiguration();
        const stats = await peer.getStats();
        for (const item of stats.values()) {
            if (item.kind !== 'audio' || !item.transportId) continue;
            const direction = item.type === 'outbound-rtp' && item.packetsSent > 0 ? 'outbound'
                : item.type === 'inbound-rtp' && item.packetsReceived > 0 ? 'inbound' : null;
            if (!direction) continue;

            const transport = stats.get(item.transportId);
            const pair = stats.get(transport?.selectedCandidatePairId);
            const local = stats.get(pair?.localCandidateId);
            const remote = stats.get(pair?.remoteCandidateId);
            if (!local || !remote) continue;

            routes[direction] = {
                local: local.candidateType,
                remote: remote.candidateType,
                protocol: local.protocol,
                relayProtocol: local.relayProtocol ?? null,
                usesTurnsUri: local.url?.startsWith('turns:') ?? false,
                icePolicy: configuration.iceTransportPolicy,
            };
        }
    }
    return routes;
}

window.runBrowserMediaProbe = async ({ url, token, route }) => {
    window.RTCPeerConnection = class extends nativePeerConnection {
        constructor(config = {}) {
            super(constrainIce(config, route));
            peerConnections.add(this);
        }

        setConfiguration(config) {
            super.setConfiguration(constrainIce(config, route));
        }
    };

    const sdk = window.LivekitClient;
    const room = new sdk.Room();
    const audio = new AudioContext();
    const source = URL.createObjectURL(new Blob([workletSource], { type: 'text/javascript' }));
    try {
        await audio.resume();
        await audio.audioWorklet.addModule(source);
        const remoteAudio = new Promise(resolve => {
            room.on(sdk.RoomEvent.TrackSubscribed, (track, _publication, participant) => {
                if (track.kind === 'audio' && participant.identity === 'probe-responder') resolve(track);
            });
        });
        const joinStart = performance.now();
        await room.connect(url, token, {
            rtcConfig: { iceTransportPolicy: route === 'relay-tls' ? 'relay' : 'all' },
        });
        const destination = audio.createMediaStreamDestination();
        await room.localParticipant.publishTrack(destination.stream.getAudioTracks()[0], {
            source: sdk.Track.Source.Microphone,
        });
        const remote = await remoteAudio;
        const playback = remote.attach();
        document.body.append(playback);
        await room.startAudio();
        const decoded = audio.createMediaStreamSource(new MediaStream([remote.mediaStreamTrack]));
        const detector = new AudioWorkletNode(audio, 'reply-marker');
        decoded.connect(detector).connect(audio.destination);
        const received = new Promise((resolve, reject) => {
            const deadline = setTimeout(() => reject(Error('Browser missed the 900 Hz marker')), 8000);
            detector.port.onmessage = event => {
                clearTimeout(deadline);
                resolve(event.data);
            };
        });

        const oscillator = audio.createOscillator();
        oscillator.frequency.value = 500;
        const gain = audio.createGain();
        gain.gain.value = 0.25;
        oscillator.connect(gain).connect(destination);
        const markerStart = audio.currentTime + 0.05;
        oscillator.start(markerStart);
        oscillator.stop(markerStart + 0.9);

        const markerEnd = await received;
        const joinToReplyMarkerMs = performance.now() - joinStart;
        return { markerRttMs: (markerEnd - markerStart) * 1000, joinToReplyMarkerMs, routes: await audioRoutes() };
    } finally {
        URL.revokeObjectURL(source);
        try {
            await room.disconnect();
        } finally {
            await audio.close();
        }
    }
};
