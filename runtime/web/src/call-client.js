export const captureDefaults = {
  echoCancellation: true,
  noiseSuppression: true,
  autoGainControl: true,
  channelCount: { ideal: 1 },
};

let mediaModule;

export function warmMedia() {
  mediaModule ??= import('livekit-client').catch(error => { mediaModule = undefined; throw error; });
  return mediaModule;
}

export async function api(path, { method = 'GET', access, body, keepalive = false } = {}) {
  const response = await fetch(`/api${path}`, {
    method, keepalive, credentials: 'same-origin',
    headers: {
      ...(access ? { Authorization: `Bearer ${access}` } : {}),
      ...(body ? { 'Content-Type': 'application/json' } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) throw new Error((await response.text()) || 'The call service is unavailable.');
  return response.status === 204 ? null : response.json();
}

export function traceBuffer(started) {
  let call;
  let events = [];
  let sending = false;
  return {
    authorize: value => { call = value; },
    event(name, details = {}) {
      events.push({ name, elapsedMs: Math.round(performance.now() - started), details });
      if (events.length > 120) events.shift();
    },
    async flush() {
      if (!call || sending || !events.length) return;
      const packet = events.splice(0, 20);
      sending = true;
      try {
        await api(`/calls/${call.callId}/events`, {
          access: call.access, method: 'POST', body: { events: packet }, keepalive: true,
        });
      } catch {
        events = [...packet, ...events].slice(-120);
      } finally {
        sending = false;
      }
    },
  };
}

export function createRoom(capture, { AudioPresets, Room }) {
  return new Room({
    audioCaptureDefaults: capture,
    publishDefaults: { audioPreset: AudioPresets.speech, dtx: true, red: true },
    disconnectOnPageLeave: true,
  });
}

export function microphone(room) {
  return room?.localParticipant.getTrackPublication('microphone')?.track;
}

export function captureSettings(room) {
  const settings = microphone(room)?.mediaStreamTrack.getSettings() ?? {};
  return Object.fromEntries([
    'echoCancellation', 'noiseSuppression', 'autoGainControl', 'channelCount', 'sampleRate',
  ].filter(key => settings[key] !== undefined).map(key => [key, settings[key]]));
}

export async function listDevices() {
  const devices = await navigator.mediaDevices?.enumerateDevices() ?? [];
  return {
    inputs: devices.filter(device => device.kind === 'audioinput' && device.deviceId),
    outputs: typeof HTMLMediaElement.prototype.setSinkId === 'function'
      ? devices.filter(device => device.kind === 'audiooutput' && device.deviceId) : [],
  };
}

export async function networkSample(room, previous) {
  const remote = [...room.remoteParticipants.values()]
    .flatMap(participant => [...participant.audioTrackPublications.values()])
    .find(publication => publication.track)?.track;
  const reports = await Promise.all([remote?.getRTCStatsReport(), microphone(room)?.getRTCStatsReport()]);
  const result = {};
  let received;
  for (const report of reports) {
    if (!report) continue;
    for (const item of report.values()) {
      if (item.type === 'inbound-rtp' && item.kind === 'audio') {
        if (Number.isFinite(item.jitter)) result.jitterMs = Math.round(item.jitter * 1000);
        received = { id: item.id, lost: item.packetsLost, count: item.packetsReceived };
        if (previous?.id === item.id) {
          const lost = Math.max(0, received.lost - previous.lost);
          const total = received.count - previous.count + lost;
          if (total > 0) result.lossPct = Math.round(lost * 1000 / total) / 10;
        }
      }
      if (!item.transportId || item.kind !== 'audio') continue;
      const codec = report.get(item.codecId)?.mimeType;
      const pair = report.get(report.get(item.transportId)?.selectedCandidatePairId);
      const candidate = report.get(pair?.localCandidateId);
      if (codec) result.codec = codec.toLowerCase();
      if (Number.isFinite(pair?.currentRoundTripTime)) result.rttMs = Math.round(pair.currentRoundTripTime * 1000);
      if (candidate?.candidateType) result.candidate = candidate.candidateType;
      if (candidate?.relayProtocol) result.relayProtocol = candidate.relayProtocol;
    }
  }
  return { result, received };
}


// Inbound bytes on the call's transport. This counts the SFU's RTCP and the agent's DTX packets,
// so it keeps moving while the agent is silent and stops when the media path is cut.
export async function transportBytes(room) {
  const report = await microphone(room)?.getRTCStatsReport();
  if (!report) return undefined;
  let total;
  for (const item of report.values()) {
    if (item.type === 'transport' && Number.isFinite(item.bytesReceived)) total = (total ?? 0) + item.bytesReceived;
  }
  return total;
}

export const mediaWatchdog = { intervalMs: 500, stallMs: 2500, giveUpMs: 20000 };
