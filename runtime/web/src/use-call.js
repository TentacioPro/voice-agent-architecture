import { useCallback, useEffect, useRef, useState } from 'react';
import {
  api, captureDefaults, captureSettings, createRoom, listDevices, microphone, networkSample,
  traceBuffer, warmMedia,
} from './call-client.js';

const emptyDevices = { inputs: [], outputs: [] };

export function useCall() {
  const [phase, setPhase] = useState('idle');
  const [error, setError] = useState('');
  const [call, setCall] = useState(null);
  const [devices, setDevices] = useState(emptyDevices);
  const [input, setInput] = useState('');
  const [output, setOutput] = useState('');
  const [micMuted, setMicMuted] = useState(false);
  const [speakerMuted, setSpeakerMuted] = useState(false);
  const [playbackBlocked, setPlaybackBlocked] = useState(false);
  const [peer, setPeer] = useState(false);
  const [network, setNetwork] = useState({});
  const [capture, setCapture] = useState(captureDefaults);
  const [actual, setActual] = useState({});
  const [changing, setChanging] = useState(false);
  const [mediaReady, setMediaReady] = useState(false);
  const [mediaError, setMediaError] = useState('');
  const sdk = useRef(null);
  const active = useRef(null);
  const audioHost = useRef(null);
  const meter = useRef(null);
  const speaker = useRef(false);
  const deviceBusy = useRef(false);
  const pending = useRef(false);

  async function refreshDevices() {
    try { setDevices(await listDevices()); } catch { setDevices(emptyDevices); }
  }

  useEffect(() => {
    let mounted = true;
    warmMedia().then(module => {
      if (mounted) { sdk.current = module; setMediaReady(true); }
    }).catch(() => { if (mounted) setMediaError('The audio client could not load. Reload to retry.'); });
    const flush = () => { void active.current?.trace.flush(); };
    const timer = setInterval(flush, 1500);
    window.addEventListener('pagehide', flush);
    return () => {
      mounted = false;
      clearInterval(timer);
      window.removeEventListener('pagehide', flush);
      void active.current?.room.disconnect();
    };
  }, []);

  function reportCapture(current) {
    const settings = captureSettings(current.room);
    setActual(settings);
    current.trace.event('capture_settings', settings);
  }

  function wireRoom(current, { RoomEvent, Track }) {
    const { room, trace } = current;
    const audio = new Map();
    const refreshPeer = () => setPeer(room.remoteParticipants.size > 0);
    function attach(track) {
      if (track.kind !== Track.Kind.Audio || audio.has(track)) return;
      const node = track.attach();
      node.autoplay = true;
      node.muted = speaker.current;
      node.addEventListener('playing', () => trace.event('remote_audio_playing'), { once: true });
      audioHost.current?.appendChild(node);
      audio.set(track, node);
      trace.event('remote_audio_subscribed');
    }
    function detach(track) {
      const node = audio.get(track);
      if (!node) return;
      track.detach(node);
      node.remove();
      audio.delete(track);
    }
    room.on(RoomEvent.TrackSubscribed, attach);
    room.on(RoomEvent.TrackUnsubscribed, detach);
    room.on(RoomEvent.ParticipantConnected, () => { refreshPeer(); trace.event('peer_connected'); });
    room.on(RoomEvent.ParticipantDisconnected, refreshPeer);
    room.on(RoomEvent.MediaDevicesChanged, () => void refreshDevices());
    room.on(RoomEvent.ActiveDeviceChanged, (kind, id) => {
      if (kind === 'audioinput') setInput(id);
      if (kind === 'audiooutput') setOutput(id);
    });
    room.on(RoomEvent.AudioPlaybackStatusChanged, () => {
      setPlaybackBlocked(!room.canPlaybackAudio);
      if (!room.canPlaybackAudio) trace.event('playback_blocked');
    });
    room.on(RoomEvent.Reconnecting, () => {
      trace.event('room_reconnecting');
      setPhase('reconnecting');
    });
    room.on(RoomEvent.Reconnected, () => {
      trace.event('room_reconnected');
      setPhase('connected');
      refreshPeer();
    });
    room.on(RoomEvent.Disconnected, () => {
      trace.event('room_disconnected');
      void trace.flush();
      clearInterval(current.meterTimer);
      clearInterval(current.networkTimer);
      for (const track of audio.keys()) detach(track);
      if (active.current !== current) return;
      meter.current?.style.setProperty('--level', 0);
      setPeer(false);
      setPlaybackBlocked(false);
      setPhase(stage => stage === 'connecting' ? stage : 'ended');
    });
    current.refreshPeer = refreshPeer;
    current.audio = audio;
  }

  function createSession() {
    const started = performance.now();
    const room = createRoom(capture, sdk.current);
    const current = { room, trace: traceBuffer(started) };
    active.current = current;
    wireRoom(current, sdk.current);
    current.trace.event('tap');
    void room.startAudio().catch(() => {});
    return current;
  }

  function startSamplers(current) {
    const { room, trace } = current;
    let previous;
    let sampling = false;
    const sample = async () => {
      if (sampling || active.current !== current) return;
      sampling = true;
      try {
        const { result, received } = await networkSample(room, previous);
        if (active.current !== current || room.state !== 'connected') return;
        previous = received;
        setNetwork(result);
        if (Object.keys(result).length) trace.event('network_sample', result);
      } catch {
        // Browsers may stop reporting stats while replacing an ICE transport.
      } finally { sampling = false; }
    };
    current.networkTimer = setInterval(sample, 5000);
    current.meterTimer = setInterval(() => {
      const level = room.localParticipant.isMicrophoneEnabled ? room.localParticipant.audioLevel : 0;
      meter.current?.style.setProperty('--level', Math.min(1, level * 2.8));
    }, 125);
    void sample();
  }

  async function connect(request, ownsCall) {
    if (!sdk.current || pending.current || active.current?.room.state === 'connected') return;
    if (!navigator.mediaDevices?.getUserMedia) {
      setError('Microphone access requires HTTPS or localhost. Open the secure call console.');
      return;
    }
    pending.current = true;
    setError('');
    setPhase('connecting');
    setNetwork({});
    setActual({});
    setMicMuted(false);
    const current = createSession();
    try {
      const credentials = await request();
      current.credentials = credentials;
      current.trace.authorize(credentials);
      current.trace.event('token_received');
      setCall(credentials);
      await current.room.connect(credentials.url, credentials.token);
      current.trace.event('room_connected');
      await current.room.localParticipant.setMicrophoneEnabled(true);
      current.trace.event('microphone_published');
      reportCapture(current);
      current.refreshPeer();
      setPhase('connected');
      void refreshDevices();
      startSamplers(current);
    } catch (problem) {
      current.trace.event('client_error');
      await current.room.disconnect().catch(() => {});
      if (ownsCall && current.credentials) {
        const { callId, access } = current.credentials;
        void api(`/calls/${callId}`, { access, method: 'DELETE' }).catch(() => {});
      }
      void current.trace.flush();
      setPhase('ended');
      setError(problem.name === 'NotAllowedError'
        ? 'Microphone permission was denied. Allow it in your browser to start a call.'
        : problem.message || 'Could not start audio. Please try again.');
    } finally { pending.current = false; }
  }

  async function inspect(callId, code) {
    setError('');
    try {
      setCall(await api(`/calls/${encodeURIComponent(callId)}/operator`, { method: 'POST', body: { code } }));
    } catch (problem) { setError(problem.message); }
  }

  async function leave(endRoom) {
    if (pending.current) return;
    pending.current = true;
    setError('');
    setPhase('ending');
    try {
      await active.current?.room.disconnect();
      if (endRoom && call) {
        const snapshot = await api(`/calls/${call.callId}`, { access: call.access, method: 'DELETE' });
        setCall(current => ({ ...current, ...snapshot }));
      }
    } catch (problem) { setError(problem.message); }
    finally {
      void active.current?.trace.flush();
      setPhase('ended');
      pending.current = false;
    }
  }

  async function deviceChange(action) {
    if (deviceBusy.current || pending.current) return;
    deviceBusy.current = true;
    setChanging(true);
    setError('');
    try { await action(); }
    catch { setError('The browser could not change this audio setting. Check the device and try again.'); }
    finally { deviceBusy.current = false; setChanging(false); }
  }

  const markEnded = useCallback(callId => {
    setCall(current => current?.callId === callId && !current.ended ? { ...current, ended: true } : current);
  }, []);

  return {
    phase, error, call, devices, input, output, micMuted, speakerMuted, playbackBlocked, peer,
    network, actual, capture, changing, audioHost, meter, mediaReady, mediaError,
    start: code => connect(() => api('/calls', { method: 'POST', body: { code } }), true),
    inspect, markEnded,
    join: (callId, code) => connect(() => api(`/calls/${encodeURIComponent(callId)}/operator`, {
      method: 'POST', body: { code, join: true },
    }), false),
    leave,
    clear() { setCall(null); setError(''); setPhase('idle'); },
    unlockAudio() { void active.current?.room.startAudio().catch(() => setError('Tap Enable audio again to allow playback.')); },
    toggleSpeaker() {
      speaker.current = !speaker.current;
      setSpeakerMuted(speaker.current);
      for (const node of active.current?.audio.values() ?? []) node.muted = speaker.current;
    },
    toggleMic: () => deviceChange(async () => {
      const current = active.current;
      const enabled = !current.room.localParticipant.isMicrophoneEnabled;
      await current.room.localParticipant.setMicrophoneEnabled(enabled);
      setMicMuted(!enabled);
      current.trace.event(enabled ? 'microphone_unmuted' : 'microphone_muted');
    }),
    selectDevice: (kind, id) => deviceChange(async () => {
      const current = active.current;
      if (!await current.room.switchActiveDevice(kind, id || 'default')) throw new Error('Device not available');
      if (kind === 'audioinput') reportCapture(current);
      current.trace.event(kind === 'audioinput' ? 'microphone_changed' : 'speaker_changed');
    }),
    toggleCapture: key => deviceChange(async () => {
      const next = { ...capture, [key]: !capture[key] };
      const current = active.current;
      const track = current?.room.state === 'connected' && microphone(current.room);
      if (track) {
        await track.restartTrack({ ...next, ...(input ? { deviceId: input } : {}) });
        if (current.room.state === 'connected') reportCapture(current);
        else track.stop();
      }
      setCapture(next);
    }),
  };
}
