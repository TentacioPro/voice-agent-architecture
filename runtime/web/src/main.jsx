import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import '@fontsource/barlow/latin-400.css';
import '@fontsource/barlow/latin-700.css';
import { api } from './call-client.js';
import { useCall } from './use-call.js';
import './styles.css';

const captureLabels = {
  echoCancellation: 'Echo cancellation',
  noiseSuppression: 'Noise suppression',
  autoGainControl: 'Auto gain control',
};

const phaseLabels = {
  idle: 'Ready to call', connecting: 'Connecting', connected: 'Connected',
  reconnecting: 'Reconnecting audio', ending: 'Ending call', ended: 'Call ended',
};

function Signal({ meter, active }) {
  return (
    <div className="signal" data-live={active} aria-hidden="true" ref={meter}>
      {[0.13, 0.25, 0.45, 0.63, 0.82, 1, 0.72, 0.53, 0.35, 0.18].map((height, index) =>
        <span key={height} style={{ '--height': height, '--index': index }} />)}
    </div>
  );
}

function Network({ network }) {
  const route = network.relayProtocol ? `Relay / ${network.relayProtocol.toUpperCase()}`
    : network.candidate === 'relay' ? 'Relay' : network.candidate ? `Direct / ${network.candidate}` : '—';
  return (
    <dl className="metrics">
      <div><dt>Route</dt><dd>{route}</dd></div>
      <div><dt>ICE round trip</dt><dd>{network.rttMs == null ? '—' : `${network.rttMs} ms`}</dd></div>
      <div><dt>Incoming jitter</dt><dd>{network.jitterMs == null ? '—' : `${network.jitterMs} ms`}</dd></div>
      <div><dt>Incoming loss</dt><dd>{network.lossPct == null ? '—' : `${network.lossPct}%`}</dd></div>
      <div><dt>Codec</dt><dd>{network.codec?.replace('audio/', '').toUpperCase() ?? '—'}</dd></div>
    </dl>
  );
}

function AudioSettings({ control, live }) {
  return (
    <details className="audio-settings">
      <summary>Audio settings</summary>
      <fieldset disabled={control.changing || control.phase === 'connecting' || control.phase === 'reconnecting'}>
        {Object.entries(captureLabels).map(([key, label]) => (
          <label className="capture-option" key={key}>
            <input type="checkbox" checked={control.capture[key]} onChange={() => control.toggleCapture(key)} />
            <span>{label}</span>
            {live && <small>{control.actual[key] === undefined ? 'Browser not reporting' : control.actual[key] ? 'Active' : 'Off at capture'}</small>}
          </label>
        ))}
        {live && control.devices.inputs.length > 0 && (
          <label className="field">Microphone
            <select value={control.input || 'default'} onChange={event => control.selectDevice('audioinput', event.target.value)}>
              <option value="default">System default</option>
              {control.devices.inputs.filter(device => device.deviceId !== 'default').map((device, index) =>
                <option key={device.deviceId} value={device.deviceId}>{device.label || `Microphone ${index + 1}`}</option>)}
            </select>
          </label>
        )}
        {live && control.devices.outputs.length > 0 && (
          <label className="field">Speaker
            <select value={control.output || 'default'} onChange={event => control.selectDevice('audiooutput', event.target.value)}>
              <option value="default">System default</option>
              {control.devices.outputs.filter(device => device.deviceId !== 'default').map((device, index) =>
                <option key={device.deviceId} value={device.deviceId}>{device.label || `Speaker ${index + 1}`}</option>)}
            </select>
          </label>
        )}
      </fieldset>
      <p className="hint">The browser applies these settings to your microphone.</p>
    </details>
  );
}

function Trace({ call, onEnded, showCallerNetwork }) {
  const [trace, setTrace] = useState(null);
  const [error, setError] = useState('');
  const { callId, access } = call;
  const callerNetwork = trace?.events.findLast(event => event.source === 'caller' && event.name === 'network_sample');
  useEffect(() => {
    let open = true;
    let timer;
    async function refresh() {
      try {
        const snapshot = await api(`/calls/${callId}`, { access });
        if (open) {
          setTrace(snapshot);
          setError('');
          if (snapshot.ended) onEnded(callId);
        }
      } catch (problem) {
        if (open) setError(problem.message);
      } finally {
        if (open) timer = setTimeout(refresh, 3000);
      }
    }
    void refresh();
    return () => { open = false; clearTimeout(timer); };
  }, [callId, access, onEnded]);

  function download() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(trace, null, 2)], { type: 'application/json' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = `voice-call-${callId}.json`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return (
    <section className="trace" aria-label="Call trace">
      <header><div><h3>Call trace</h3><p className="hint">Event receipt time and elapsed time at the source.</p></div>
        <button className="secondary small" onClick={download} disabled={!trace}>Export JSON</button></header>
      {error && <p className="error" role="status">{error}</p>}
      {showCallerNetwork && callerNetwork && <div className="trace-network"><h4>Caller connection</h4><Network network={callerNetwork.details} /></div>}
      {trace && <div className="trace-table" tabIndex={0} aria-label="Scrollable trace events">
        <table><thead><tr><th>Source</th><th>Event</th><th>Elapsed</th><th>Detail</th></tr></thead><tbody>
          {[...trace.events].reverse().map((event, index) => (
            <tr key={`${event.at}-${event.name}-${index}`}>
              <td>{event.source}</td><td>{event.name.replaceAll('_', ' ')}</td>
              <td>{event.elapsedMs == null ? '—' : `${event.elapsedMs} ms`}</td>
              <td>{event.details.durationMs != null ? `${event.details.durationMs} ms` : event.details.rttMs != null ? `RTT ${event.details.rttMs} ms` : event.at.slice(11, 23)}</td>
            </tr>
          ))}
        </tbody></table>
      </div>}
    </section>
  );
}

function Console() {
  const [control, { audioHost: audioHostRef, meter: meterRef }] = useCall();
  const { call, phase } = control;
  const [view, setView] = useState('caller');
  const [mode, setMode] = useState(null);
  const [setupError, setSetupError] = useState('');
  const [code, setCode] = useState('');
  const [callId, setCallId] = useState('');
  const [showTrace, setShowTrace] = useState(false);
  const [copied, setCopied] = useState(false);
  const live = phase === 'connected' || phase === 'reconnecting';
  const busy = live || phase === 'connecting' || phase === 'ending';
  const agentView = view === 'agent';

  useEffect(() => {
    api('/config').then(data => setMode(data.mode)).catch(() => setSetupError('Call service unavailable. Reload to retry.'));
  }, []);

  function switchView(next) {
    if (next === view) return;
    setView(next);
    setCode('');
    setCallId(call?.callId ?? '');
    setShowTrace(false);
    control.clear();
  }

  async function copyReference() {
    try {
      await navigator.clipboard.writeText(call.callId);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch { document.getElementById('call-reference')?.select(); }
  }

  const title = agentView ? 'Agent console' : 'Voice call';
  const description = agentView ? 'Inspect a call, or join a manual audio test.'
    : mode === 'manual' ? 'Start a call to test two-way audio with an operator.' : 'Talk to the voice assistant from this browser.';

  return (
    <>
      <header className="masthead"><div className="page-width masthead-inner">
        <a href="/" className="wordmark" aria-label="Voice Call Console home"><span aria-hidden="true" className="mark"><i /><i /><i /></span>Voice Call Console</a>
        <nav aria-label="Console view">
          <button aria-pressed={!agentView} disabled={busy} onClick={() => switchView('caller')}>Caller</button>
          <button aria-pressed={agentView} disabled={busy} onClick={() => switchView('agent')}>Agent</button>
        </nav>
      </div></header>
      <main className="page-width workspace">
        <div className="call-layout">
          <section className="call-panel" aria-labelledby="title">
            <div className="call-heading"><h1 id="title">{title}</h1><p>{description}</p></div>
            <div className="signal-panel">
              <Signal meter={meterRef} active={live && !control.micMuted} />
              <p className="call-status" role="status"><span data-phase={phase} />{phaseLabels[phase]}</p>
              {live && !control.peer && <p className="waiting">{agentView ? 'Waiting for caller' : call?.mode === 'manual' ? 'Waiting for test agent' : 'Waiting for voice agent'}</p>}
            </div>
            {control.error || setupError || control.mediaError ? <p className="error" role="alert">{control.error || setupError || control.mediaError}</p> : null}

            {!busy && (
              <form className="access-form" onSubmit={event => {
                event.preventDefault();
                if (agentView) void control.inspect(callId.trim(), code);
                else void control.start(code);
              }}>
                {agentView && <label className="field">Call ID<input value={callId} onChange={event => setCallId(event.target.value)} required autoCapitalize="none" spellCheck={false} /></label>}
                <label className="field">{agentView ? 'Operator access code' : 'Access code'}<input type="password" autoComplete="off" value={code} onChange={event => setCode(event.target.value)} required /></label>
                <button className="primary" disabled={!mode || (!agentView && !control.mediaReady)}>{agentView ? 'Open trace' : 'Call'}</button>
              </form>
            )}
            {live && <div className="call-actions">
              <button className="secondary" disabled={control.changing || phase === 'reconnecting'} aria-pressed={control.micMuted} onClick={control.toggleMic}>{control.micMuted ? 'Unmute mic' : 'Mute mic'}</button>
              <button className="secondary" aria-pressed={control.speakerMuted} onClick={control.toggleSpeaker}>{control.speakerMuted ? 'Unmute speaker' : 'Mute speaker'}</button>
              <button className="primary" onClick={() => control.leave(!agentView)}>{agentView ? 'Leave audio' : 'End call'}</button>
            </div>}
            {control.playbackBlocked && <button className="secondary" onClick={control.unlockAudio}>Enable audio</button>}
            {agentView && call && !call.ended && <div className="operator-actions">
              {!busy && call.mode === 'manual' && <button className="primary" disabled={!control.mediaReady} onClick={() => control.join(call.callId, code)}>Join test audio</button>}
              <button className="secondary" disabled={phase === 'connecting' || phase === 'ending'} onClick={() => control.leave(true)}>End room</button>
            </div>}
            <div ref={audioHostRef} aria-hidden="true" />
          </section>
          <aside className="diagnostics" aria-label="Call diagnostics">
            <div className="section-heading"><h2>Connection</h2><span className="connection-dot" data-live={live} /></div>
            <Network network={control.network} />
            <AudioSettings control={control} live={live} />
            {call && <div className="call-reference"><label htmlFor="call-reference">Call ID</label>
              <div><input id="call-reference" readOnly value={call.callId} /><button className="secondary small" onClick={copyReference}>{copied ? 'Copied' : 'Copy'}</button></div>
              {!agentView && <button className="text-button" aria-expanded={showTrace} onClick={() => setShowTrace(value => !value)}>{showTrace ? 'Hide call trace' : 'View call trace'}</button>}
            </div>}
          </aside>
        </div>
        {call && (agentView || showTrace) && <Trace key={call.callId} call={call} onEnded={control.markEnded} showCallerNetwork={agentView} />}
      </main>
    </>
  );
}

createRoot(document.getElementById('root')).render(<Console />);
