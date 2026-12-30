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
      ready, playing, error, time: opened ? time : 0, end: opened ? end : 0,
    }),
    playPause() { if (ready && opened) api.playPause(); },
    stop() { api.stop(); },
    speed(value) { api.playbackSpeed = value; },
    loop(on) { api.isLooping = on; },
    metronome(on) { api.metronomeVolume = on ? 1 : 0; },
    countIn(on) { api.countInVolume = on ? 1 : 0; },
    volume(value) { api.masterVolume = value; },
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
