'use strict';

// The score view. The PyQt window drives it through window.player; every
// function returns plain data, so it can be called with runJavaScript.
(() => {
  const viewport = document.getElementById('viewport');
  const api = new alphaTab.AlphaTabApi(document.getElementById('score'), {
    core: { fontDirectory: 'vendor/font/' },
    player: {
      playerMode: alphaTab.PlayerMode.EnabledAutomatic,
      soundFont: 'vendor/soundfont/sonivox.sf2',
      scrollElement: viewport,
    },
  });

  let opened = false;  // false before the first song and after close()
  let ready = false, playing = false, time = 0, end = 0, error = '';
  api.playerReady.on(() => { ready = true; });
  api.playerStateChanged.on(e => { playing = e.state === 1; });
  api.playerPositionChanged.on(e => { time = e.currentTime; end = e.endTime; });
  api.error.on(e => { error = e.message; });

  // Practice metronome and timer sound; independent of the song.
  const audio = new AudioContext();
  const output = audio.createGain();
  output.connect(audio.destination);
  // step 0-7: even = beats 1-4, odd = the "and" after them, at `offbeat` of the beat.
  const clicks = { on: false, bpm: 120, offbeat: 0.5, step: 0, next: 0, played: [], bus: null };

  function tone(frequency, level, start, length, bus, wave = 'sine') {
    const source = audio.createOscillator(), envelope = audio.createGain();
    source.type = wave;
    source.frequency.value = frequency;
    envelope.gain.setValueAtTime(level, start);
    envelope.gain.exponentialRampToValueAtTime(0.001, start + length);
    source.connect(envelope).connect(bus);
    source.start(start);
    source.stop(start + length);
  }

  function scheduleClicks() {
    if (!clicks.on) return;
    const now = audio.currentTime;
    if (clicks.next < now) clicks.next = now + 0.05;
    // Timers of a hidden page run about once a second, so plan further ahead then.
    const until = now + (document.hidden ? 1.5 : 0.15);
    while (clicks.next < until) {
      const { step, next } = clicks, off = step % 2 === 1;
      // Square waves: they cut through a guitar better than sines of the same level.
      if (step === 0) tone(1700, 0.9, next, 0.08, clicks.bus, 'square');
      else if (off) tone(800, 0.35, next, 0.06, clicks.bus, 'square');
      else tone(1150, 0.7, next, 0.07, clicks.bus, 'square');
      clicks.played.push({ step, time: next });
      clicks.next += 60 / clicks.bpm * (off ? 1 - clicks.offbeat : clicks.offbeat);
      clicks.step = (step + 1) % 8;
    }
  }
  setInterval(scheduleClicks, 25);

  function soundingStep() {
    if (!clicks.on) return -1;
    while (clicks.played.length > 1 && clicks.played[1].time <= audio.currentTime) clicks.played.shift();
    const first = clicks.played[0];
    return first && first.time <= audio.currentTime ? first.step : -1;
  }

  const track = i => [api.score.tracks[i]];

  window.player = {
    load(base64, encoding) {
      api.stop();
      api.settings.importer.encoding = encoding;
      api.updateSettings();
      try {
        const bytes = Uint8Array.from(atob(base64), c => c.charCodeAt(0));
        if (!api.load(bytes)) throw new Error('unsupported file');
      } catch (e) {
        return { ok: false, error: e.message };
      }
      error = '';
      opened = true;
      viewport.style.visibility = '';
      const score = api.score;
      return {
        ok: true,
        title: score.title,
        artist: score.artist,
        tempo: score.tempo,
        tracks: score.tracks.map(t => ({
          name: t.name, mute: t.playbackInfo.isMute, solo: t.playbackInfo.isSolo,
        })),
      };
    },
    close() {
      api.stop();
      opened = false;
      time = end = 0;
      error = '';
      viewport.style.visibility = 'hidden';
      viewport.scrollTop = 0;
    },
    state: () => ({
      ready, playing, error, step: soundingStep(), time: opened ? time : 0, end: opened ? end : 0,
    }),
    playPause() { if (ready && opened) api.playPause(); },
    pause() { api.pause(); },
    stop() { api.stop(); },
    clicksOn(on) {
      if (clicks.bus) clicks.bus.disconnect();  // also silences clicks already planned
      clicks.bus = audio.createGain();
      clicks.bus.connect(output);
      Object.assign(clicks, { on, step: 0, played: [], next: audio.currentTime + 0.05 });
      audio.resume();
      scheduleClicks();
    },
    clicksSet(bpm, offbeat) { Object.assign(clicks, { bpm, offbeat }); },
    beep() {
      audio.resume();
      for (let i = 0; i < 3; i++) tone(880, 0.5, audio.currentTime + 0.05 + i * 0.3, 0.2, output);
    },
    speed(value) { api.playbackSpeed = value; },
    loop(on) { api.isLooping = on; },
    metronome(on) { api.metronomeVolume = on ? 1 : 0; },
    countIn(on) { api.countInVolume = on ? 1 : 0; },
    volume(value) { api.masterVolume = value; output.gain.value = value; },
    zoom(value) {
      api.settings.display.scale = value;
      api.updateSettings();
      if (api.score) api.render();
    },
    show(i) { api.renderTracks(track(i)); },
    mute(i, on) { api.changeTrackMute(track(i), on); },
    solo(i, on) { api.changeTrackSolo(track(i), on); },
    trackVolume(i, value) { api.changeTrackVolume(track(i), value); },
    shown: () => api.tracks.map(t => t.index),
  };
})();
