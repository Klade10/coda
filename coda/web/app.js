/* Coda — page logic. Talks to Python only through window.pywebview.api. */
(function () {
  'use strict';

  var $ = function (id) { return document.getElementById(id); };
  var api = null;

  var state = {
    view: 'loading',
    tab: 'search',
    results: [],          // [{kind:'result'|'song', id, title, channel, duration}]
    sel: 0,
    fileSong: null,       // {id, name} picked in the Open dialog
    busy: false,
    downloadsOff: false,
    modes: [
      { name: 'ringtone', label: 'Ringtone', seconds: 29 },
      { name: 'alarm', label: 'Alarm', seconds: 29 },
      { name: 'text', label: 'Text tone', seconds: 5 }
    ],
    mode: 'ringtone',
    song: null,           // {id, name, ext, duration, levels}
    start: 0,
    length: 29,
    playing: false,
    playAnim: null,
    saved: null,
    jobs: {}              // job id -> handler
  };

  var MODE_NOTES = { ringtone: '29 s', alarm: '29 s, gentle fade-in', text: '5 s' };

  /* ------------------------------------------------------------ helpers */
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function errText(e) {
    if (!e) return 'Something went wrong.';
    if (typeof e === 'string') return e;
    return e.message || String(e);
  }
  function clock(s) {
    s = Math.max(0, Math.round(s));
    return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
  }
  function lufs(x) { return (x < 0 ? '−' : '') + Math.abs(x).toFixed(1) + ' LUFS'; }
  function modeInfo(name) {
    for (var i = 0; i < state.modes.length; i++) if (state.modes[i].name === name) return state.modes[i];
    return state.modes[0];
  }
  function typing() {
    var a = document.activeElement;
    return a && (a.tagName === 'INPUT' && a.type !== 'radio');
  }
  function call(name) {
    var args = Array.prototype.slice.call(arguments, 1);
    return Promise.resolve().then(function () { return api[name].apply(api, args); });
  }
  /* start a background job; resolve when Python reports back */
  function job(name, args, onDone) {
    return call.apply(null, [name].concat(args)).then(function (id) {
      if (early[id]) { var p = early[id]; delete early[id]; onDone(p); }
      else state.jobs[id] = onDone;
      return id;
    });
  }
  var early = {};   // results that arrived before their job id came back

  /* Python → page events */
  window.Coda = {
    event: function (p) {
      if (p.type === 'progress') return onProgress(p);
      if (p.type === 'play-start') return onPlayStart(p);
      if (p.type === 'yt-progress') return ytMsg(p.message);
      var handler = state.jobs[p.job];
      if (!handler) { if (p.job) early[p.job] = p; return; }
      delete state.jobs[p.job];
      handler(p);
    }
  };

  function show(view) {
    if (view === 'colophon' && state.view !== 'colophon') state.backTo = state.view;
    ['loading', 'landing', 'source', 'cut', 'send', 'colophon'].forEach(function (v) {
      $('v-' + v).hidden = v !== view;
    });
    state.view = view;
    if (view === 'source') focusTab();
  }

  /* decorative bars on the landing page (same curve as the approved design) */
  function landingBars() {
    var box = $('landing-bars'), n = 110, s = Math.round(0.36 * n), e = Math.round(0.505 * n);
    function lvl(i) {
      var t = i / n, v = 0.35 + 0.25 * Math.sin(t * 9) + 0.45 * Math.exp(-Math.pow((t - 0.43) / 0.09, 2)) + 0.2 * Math.exp(-Math.pow((t - 0.78) / 0.07, 2));
      var h = Math.max(6, Math.min(100, Math.round((v + 0.1 * Math.sin(i * 2.7)) * 90)));
      return (t < 0.03 || t > 0.97) ? 5 : h;
    }
    for (var i = 0; i < n; i++) {
      var d = el('div', i >= s && i < e ? 'in-window' : '');
      d.style.height = lvl(i) + '%';
      box.appendChild(d);
    }
  }

  /* ------------------------------------------------------------ 0. loading */
  function boot() {
    show('loading');
    $('trouble').hidden = true;
    $('meter').hidden = false;
    var p = 0, checked = null, bar = $('load-bar'), cap = $('load-cap'), pct = $('load-pct');
    call('check_tools').then(function (r) { checked = r; }, function (e) { checked = { error: errText(e) }; });
    var t = setInterval(function () {
      if (p >= 70 && checked === null) return;            // wait for the real check
      p = Math.min(100, p + 2);
      bar.style.width = p + '%';
      pct.textContent = p + '%';
      cap.textContent = p < 35 ? 'Setting the type…' : p < 70 ? 'Checking ffmpeg, yt-dlp and deno…' : 'Warming up the press…';
      if (p >= 100) { clearInterval(t); afterCheck(checked); }
    }, 55);
  }

  function afterCheck(r) {
    if (r.error) return trouble('The press wouldn’t start: ' + r.error, false);
    ytStatus();
    if (r.modes && r.modes.length) state.modes = r.modes;
    buildEditions();
    if (r.missing.length) {
      var lines = r.missing.map(function (m) { return m.tool; }).join(', ');
      var fixes = Array.from(new Set(r.missing.map(function (m) { return m.fix; })));
      var msg = (r.blocking
        ? 'Coda needs ' + lines + ' to cut songs. '
        : 'Downloads are off for now: ' + lines + (r.missing.length > 1 ? ' are' : ' is') + ' missing. ');
      trouble(msg, !r.blocking, fixes);
      state.downloadsOff = !r.blocking;
      return;
    }
    show('landing');
  }

  function trouble(msg, canContinue, fixes) {
    $('meter').hidden = true;
    $('trouble').hidden = false;
    var t = $('trouble-text');
    t.textContent = msg;
    if (fixes && fixes.length) {
      t.appendChild(document.createTextNode('In Terminal, run '));
      fixes.forEach(function (f, i) {
        if (i) t.appendChild(document.createTextNode(' and '));
        t.appendChild(el('code', '', f));
      });
      t.appendChild(document.createTextNode(', then check again.'));
    }
    $('continue-anyway').hidden = !canContinue;
  }

  /* ------------------------------------------------------------ 1. source */
  var TABS = ['link', 'search', 'file'];

  function setTab(tab) {
    state.tab = tab;
    document.querySelectorAll('.tab').forEach(function (b) {
      b.classList.toggle('on', b.dataset.tab === tab);
      b.setAttribute('aria-selected', b.dataset.tab === tab);
    });
    document.querySelectorAll('[data-pane]').forEach(function (p) { p.hidden = p.dataset.pane !== tab; });
    var file = tab === 'file';
    $('go').textContent = file ? 'Trim this song' : 'Download and trim';
    $('dl-only').hidden = file;
    if (!(state.results.length && state.results[0].kind === 'song')) setResults(tab === 'search' ? state.lastSearch || [] : []);
    note('');
    focusTab();
  }

  function focusTab() {
    if (state.tab === 'search') $('q').focus();
    else if (state.tab === 'link') $('link').focus();
    else $('choose-file').focus();
  }

  function setResults(list) {
    state.results = list;
    state.sel = 0;
    var ol = $('results');
    ol.textContent = '';
    list.slice(0, 50).forEach(function (r, i) {
      var li = el('li');
      li.tabIndex = -1;
      li.appendChild(el('span', 'no', 'No. ' + (i + 1)));
      li.appendChild(el('span', 't', r.title));
      li.appendChild(el('span', 'c', r.channel || ''));
      li.appendChild(el('span', 'dur', r.duration || ''));
      li.addEventListener('click', function () { select(i); });
      li.addEventListener('dblclick', function () { select(i); go(false); });
      ol.appendChild(li);
    });
    // keep the list inside the page: show at most what fits
    var max = list.length && list[0].kind === 'song' ? 5 : 5;
    Array.prototype.forEach.call(ol.children, function (li, i) { li.hidden = i >= max; });
    paintSel();
  }

  function select(i) {
    if (!state.results.length) return;
    state.sel = Math.max(0, Math.min(state.results.length - 1, i));
    var ol = $('results');
    // scroll the 5-row window so the choice is visible
    var first = Math.max(0, Math.min(state.sel - 2, state.results.length - 5));
    Array.prototype.forEach.call(ol.children, function (li, j) { li.hidden = j < first || j >= first + 5; });
    paintSel();
  }

  function paintSel() {
    Array.prototype.forEach.call($('results').children, function (li, i) {
      li.classList.toggle('sel', i === state.sel);
    });
  }

  function note(msg, kind, percent) {
    var box = $('src-status');
    box.textContent = '';
    if (!msg) {
      box.appendChild(el('span', 'foot-note', '* Videos under 15 minutes and 50 MB only.'));
      return;
    }
    if (percent !== undefined) {
      var hair = el('div', 'hair'), fill = el('div', 'fill');
      fill.style.width = percent + '%';
      hair.appendChild(fill);
      box.appendChild(hair);
    }
    box.appendChild(el('span', kind === 'error' ? 'error' : 'foot-note', msg));
  }

  function setBusy(b) {
    state.busy = b;
    ['go', 'dl-only', 'search-btn', 'choose-file'].forEach(function (id) { $(id).disabled = b; });
  }

  function doSearch() {
    var q = $('q').value.trim();
    if (!q) return note('Type a song and artist first.', 'error');
    if (state.busy) return;
    setBusy(true);
    note('Searching YouTube…');
    state.searched = q;
    job('search', [q], function (p) {
      setBusy(false);
      if (!p.ok) { setResults([]); return note(p.error, 'error'); }
      state.lastSearch = p.data.map(function (r) {
        return { kind: 'result', id: r.id, title: r.title, channel: r.channel, duration: r.duration };
      });
      setResults(state.lastSearch);
      note('');
    }).catch(function (e) { setBusy(false); note(errText(e), 'error'); });
  }

  function checkLink() {
    var url = $('link').value.trim();
    if (!url) { $('playlist-choice').hidden = true; return; }
    call('link_has_playlist', url).then(function (r) {
      $('playlist-choice').hidden = !(r.valid && r.playlist && !r.playlist_only);
    }, function () { $('playlist-choice').hidden = true; });
  }

  /* Enter / "Download and trim" (trim=true) and "Download only" (trim=false) */
  function go(downloadOnly) {
    if (state.busy) return;
    var chosen = state.results[state.sel];
    if (chosen && chosen.kind === 'song') {
      if (downloadOnly) return;
      return loadSong(chosen.id);
    }
    if (state.tab === 'file') {
      if (!state.fileSong) return pickFile();
      return loadSong(state.fileSong.id);
    }
    if (state.downloadsOff) return note('Downloads are off until yt-dlp and deno are installed.', 'error');
    var args;
    if (state.tab === 'search') {
      if (!chosen || $('q').value.trim() !== state.searched) return doSearch();
      args = ['result', chosen.id, null];
    } else {
      var url = $('link').value.trim();
      if (!url) return note('Paste a YouTube link first.', 'error');
      var pl = $('playlist-choice').hidden ? null
        : document.querySelector('input[name=pl]:checked').value === 'all';
      args = ['link', url, pl];
    }
    setBusy(true);
    note('Downloading…', null, 0);
    job('download', args, function (p) {
      setBusy(false);
      if (!p.ok) return note(p.error, 'error');
      var songs = p.data.songs;
      if (downloadOnly) {
        note('Saved ' + songs.length + (songs.length === 1 ? ' song' : ' songs') + ' to ' + p.data.folder + '.');
        var b = el('button', 'lnk', 'Show in Finder');
        b.addEventListener('click', function () { call('show_downloads'); });
        $('src-status').appendChild(b);
        return;
      }
      if (songs.length === 1) return loadSong(songs[0].id);
      setResults(songs.map(function (s) { return { kind: 'song', id: s.id, title: s.name, channel: '', duration: '' }; }));
      note('Downloaded ' + songs.length + ' songs. Choose one to trim.');
    }).catch(function (e) { setBusy(false); note(errText(e), 'error'); });
  }

  function onProgress(p) {
    var label = p.items > 1 ? 'Downloading ' + p.item + ' of ' + p.items + ' — ' : 'Downloading — ';
    var overall = p.items > 1 ? ((p.item - 1) + p.percent / 100) / p.items * 100 : p.percent;
    note(label + Math.round(p.percent) + '%', null, overall);
  }

  function pickFile() {
    if (state.busy) return;
    call('open_file').then(function (s) {
      if (!s) return;
      state.fileSong = s;
      $('picked').textContent = s.name;
      $('picked').classList.remove('empty');
      setTab('file');
      loadSong(s.id);
    }, function (e) { note(errText(e), 'error'); });
  }

  function loadSong(id) {
    setBusy(true);
    note('Reading the song…');
    return job('load_song', [id, state.mode], function (p) {
      setBusy(false);
      if (!p.ok) return note(p.error, 'error');
      note('');
      state.song = p.data;
      state.start = p.data.start;
      state.length = p.data.length;
      renderSong();
      chorusNote(p.data.start, p.data.lufs);
      show('cut');
    }).catch(function (e) { setBusy(false); note(errText(e), 'error'); });
  }

  /* ------------------------------------------------------------ 2. the cut */
  var BARS = 90;

  function buildEditions() {
    var fs = $('edition');
    Array.prototype.slice.call(fs.querySelectorAll('label')).forEach(function (l) { l.remove(); });
    state.modes.forEach(function (m) {
      var l = el('label'), r = el('input');
      r.type = 'radio'; r.name = 'mode'; r.value = m.name; r.checked = m.name === state.mode;
      r.addEventListener('change', function () { setMode(m.name); });
      l.appendChild(r);
      l.appendChild(el('span', 'n', m.label));
      l.appendChild(el('span', 's', MODE_NOTES[m.name] || (m.seconds + ' s')));
      fs.appendChild(l);
    });
  }

  function splitTitle(name) {
    var i = name.indexOf(' - ');
    if (i > 0) return { title: name.slice(i + 3), artist: name.slice(0, i) };
    return { title: name, artist: '' };
  }

  function renderSong() {
    var s = state.song, t = splitTitle(s.name), title = $('song-title');
    title.textContent = t.title + (t.artist ? ', ' : '');
    if (t.artist) title.appendChild(el('span', '', 'by ' + t.artist));
    title.title = s.name;
    var d = Math.round(s.duration);
    $('song-meta').textContent = Math.floor(d / 60) + ' MIN ' + (d % 60) + ' S · ' + s.ext;

    // bars: average energy over each slice of the song
    var map = $('map'), levels = s.levels.length ? s.levels : [-70];
    Array.prototype.slice.call(map.querySelectorAll('div:not(.playhead)')).forEach(function (b) { b.remove(); });
    var n = Math.min(BARS, Math.max(levels.length, 1)), dbs = [];
    for (var i = 0; i < n; i++) {
      var a = Math.floor(i * levels.length / n), b = Math.max(a + 1, Math.floor((i + 1) * levels.length / n)), e = 0;
      for (var j = a; j < b; j++) e += Math.pow(10, levels[j] / 10);
      dbs.push(10 * Math.log10(e / (b - a)));
    }
    var hi = Math.max.apply(null, dbs), lo = Math.max(-60, Math.min.apply(null, dbs), hi - 40);
    dbs.forEach(function (db, i) {
      var bar = el('div');
      bar.style.height = Math.round(6 + 94 * Math.max(0, Math.min(1, (db - lo) / Math.max(1, hi - lo)))) + '%';
      bar.dataset.t0 = (i * s.duration / n).toFixed(3);
      bar.dataset.t1 = ((i + 1) * s.duration / n).toFixed(3);
      map.insertBefore(bar, $('playhead'));
    });
    var axis = $('axis');
    axis.textContent = '';
    for (var k = 0; k <= 5; k++) axis.appendChild(el('span', '', clock(s.duration * k / 5)));
    paintWindow();
  }

  function paintWindow() {
    var s = state.song;
    if (!s) return;
    var a = state.start, b = state.start + state.length;
    $('map').querySelectorAll('div:not(.playhead)').forEach(function (bar) {
      var mid = (+bar.dataset.t0 + +bar.dataset.t1) / 2;
      bar.classList.toggle('in-window', mid >= a && mid < b);
    });
    var times = $('clip-times');
    times.textContent = '';
    times.appendChild(document.createTextNode(clock(a) + ' '));
    times.appendChild(el('i', '', 'to'));
    times.appendChild(document.createTextNode(' ' + clock(b)));
    $('clip-len').textContent = state.length.toFixed(1) + ' SECONDS';
    $('map').setAttribute('aria-valuetext', clock(a) + ' to ' + clock(b));
    var label = modeInfo(state.mode).label.toLowerCase();
    $('fig-cap').textContent = 'Fig. 1 — Loudness across the song. The passage in plum becomes your ' + label + '.';
  }

  function clampLocal(start) {
    var len = Math.min(modeInfo(state.mode).seconds, state.song.duration);
    return Math.max(0, Math.min(start, state.song.duration - len));
  }

  function moveTo(start) {
    if (!state.song) return;
    stopPlay();
    state.start = Math.round(clampLocal(start) * 100) / 100;
    paintWindow();
    return call('place', state.start, state.mode).then(function (r) {
      state.start = r.start; state.length = r.length; paintWindow();
    }, function (e) { cutNote(errText(e), true); });
  }

  function nudge(sec) { moveTo(state.start + sec); }

  function setMode(name) {
    state.mode = name;
    document.querySelectorAll('input[name=mode]').forEach(function (r) { r.checked = r.value === name; });
    $('ready-kind').textContent = modeInfo(name).label.toLowerCase();
    if (state.song) moveTo(state.start);
  }

  function cycleMode() {
    var i = state.modes.findIndex(function (m) { return m.name === state.mode; });
    setMode(state.modes[(i + 1) % state.modes.length].name);
  }

  function cutNote(msg, isError) {
    var n = $('cut-note');
    n.className = isError ? 'error' : 'foot-note';
    n.textContent = msg;
  }

  function chorusNote(start, value) {
    cutNote('† Loudest passage found at ' + clock(start) + ', ' + lufs(value) + '.');
  }

  function findChorus() {
    if (!state.song) return;
    call('find_chorus', state.mode).then(function (r) {
      state.start = r.start; state.length = r.length;
      paintWindow();
      chorusNote(r.start, r.lufs);
      listen(true);
    }, function (e) { cutNote(errText(e), true); });
  }

  /* map: click or drag to move the window (centred on the pointer) */
  function mapEvents() {
    var map = $('map'), dragging = false;
    function at(ev) {
      var r = map.getBoundingClientRect();
      var t = (ev.clientX - r.left) / r.width * state.song.duration;
      return t - state.length / 2;
    }
    map.addEventListener('pointerdown', function (ev) {
      if (!state.song) return;
      dragging = true;
      map.setPointerCapture(ev.pointerId);
      stopPlay();
      state.start = clampLocal(at(ev));
      paintWindow();
    });
    map.addEventListener('pointermove', function (ev) {
      if (!dragging) return;
      state.start = clampLocal(at(ev));
      paintWindow();
    });
    function end() {
      if (!dragging) return;
      dragging = false;
      moveTo(state.start);
    }
    map.addEventListener('pointerup', end);
    map.addEventListener('pointercancel', end);
  }

  /* listening */
  function listen(fromChorus) {
    if (!state.song) return;
    if (state.playing && !fromChorus) return stopPlay();
    setPlaying(true, 'listen');
    job('listen', [state.start, state.mode], onPlayEnd).catch(function (e) {
      setPlaying(false); cutNote(errText(e), true);
    });
  }

  function setPlaying(on, which) {
    state.playing = on ? which : false;
    $('listen').textContent = on && which === 'listen' ? '■ Stop' : '▶ Listen';
    $('listen-saved').textContent = on && which === 'saved' ? '■ Stop' : '▶ Listen once more';
    if (!on) {
      $('playhead').hidden = true;
      if (state.playAnim) cancelAnimationFrame(state.playAnim);
      state.playAnim = null;
    }
  }

  function onPlayStart(p) {
    if (!state.playing || state.playing !== 'listen' || !state.song) return;
    var head = $('playhead'), t0 = performance.now(), map = $('map');
    head.hidden = false;
    (function frame() {
      var t = Math.min(p.length, (performance.now() - t0) / 1000);
      head.style.left = ((p.start + t) / state.song.duration * map.clientWidth) + 'px';
      if (t < p.length && state.playing) state.playAnim = requestAnimationFrame(frame);
    })();
  }

  function onPlayEnd(p) {
    if (!p.ok) cutNote(p.error, true);
    if (p.ok && p.data && p.data.stopped) return;   // a newer play took over
    setPlaying(false);
  }

  function stopPlay() {
    if (!state.playing) return;
    setPlaying(false);
    call('stop');
  }

  function save() {
    if (!state.song || state.busy) return;
    stopPlay();
    state.busy = true;
    $('save').disabled = true;
    $('save').textContent = 'Saving…';
    job('save', [state.start, state.mode], function (p) {
      state.busy = false;
      $('save').disabled = false;
      $('save').textContent = 'Save the cut';
      if (!p.ok) return cutNote(p.error, true);
      state.saved = p.data;
      renderSend();
      show('send');
    }).catch(function (e) {
      state.busy = false; $('save').disabled = false; $('save').textContent = 'Save the cut';
      cutNote(errText(e), true);
    });
  }

  /* ------------------------------------------------------------ 3. send */
  var PICK = {
    ringtone: '',
    alarm: ' Then choose it in <b>Clock › Alarm › Sound</b>.',
    text: ' Then choose it in <b>Settings › Sounds &amp; Haptics › Text Tone</b>.'
  };

  function setSteps(how) {
    var m = state.saved ? state.saved.mode : 'ringtone';
    if (how === 'usb') {
      $('step-1').innerHTML = 'Plug in your iPhone and click it in the <b>Finder</b> sidebar.';
      $('step-2').innerHTML = 'Drag the <b>.m4r</b> file onto the iPhone window.' + PICK[m];
    } else {
      $('step-1').innerHTML = 'Open <b>Files</b> › iCloud Drive › Ringtones.';
      $('step-2').innerHTML = 'Press and hold the file, then <b>Share › Use as Ringtone</b>.' + PICK[m];
    }
  }

  function renderSend() {
    var s = state.saved;
    $('ready-kind').textContent = s.label.toLowerCase();
    $('ready-sub').textContent = s.file + ' — ' + s.length.toFixed(1) + ' seconds, from ' + clock(s.start) + ' to ' + clock(s.end) + '.';
    ['icloud', 'usb', 'finder'].forEach(function (k) { $('done-' + k).textContent = ''; });
    $('send-note').className = 'foot-note';
    $('send-note').textContent = 'Your original song was not changed.';
    setSteps('icloud');
  }

  function sendErr(e) {
    $('send-note').className = 'error';
    $('send-note').textContent = errText(e);
  }

  function sendICloud() {
    call('send_icloud').then(function (r) {
      $('done-icloud').textContent = 'Sent: iCloud Drive › Ringtones › ' + r.file;
      setSteps('icloud');
    }, sendErr);
  }
  function sendUSB() {
    call('send_usb').then(function (r) {
      $('done-usb').textContent = 'Made ' + r.file + ' — shown in Finder.';
      setSteps('usb');
    }, sendErr);
  }
  function sendFinder() {
    call('show_in_finder').then(function () { $('done-finder').textContent = 'Shown in Finder.'; }, sendErr);
  }

  function listenSaved() {
    if (state.playing === 'saved') return stopPlay();
    stopPlay();
    setPlaying(true, 'saved');
    job('listen_saved', [], onPlayEnd).catch(function (e) { setPlaying(false); sendErr(e); });
  }

  function again() {
    stopPlay();
    show('source');
  }

  function quit() { stopPlay(); call('quit'); }

  /* ------------------------------------------------------------ keyboard */
  document.addEventListener('keydown', function (e) {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    var k = e.key, v = state.view;

    if (v === 'colophon') {
      if (k === 'Escape' || k === 'b' || k === 'B') show(state.backTo || 'landing');
      else if (k === 'q' || k === 'Q') quit();
      return;
    }

    if (v === 'landing') {
      if (k === 'Enter') { e.preventDefault(); show('source'); }
      else if (k === 'q' || k === 'Q') quit();
      return;
    }

    if (v === 'source') {
      if (k === 'Tab') {
        e.preventDefault();
        var i = TABS.indexOf(state.tab);
        setTab(TABS[(i + (e.shiftKey ? 2 : 1)) % 3]);
        return;
      }
      if (k === 'ArrowDown' || k === 'ArrowUp') {
        if (!state.results.length) return;
        e.preventDefault();
        select(state.sel + (k === 'ArrowDown' ? 1 : -1));
        return;
      }
      if (k === 'Enter') {
        e.preventDefault();
        if (document.activeElement === $('q') && $('q').value.trim() !== state.searched) return doSearch();
        return go(false);
      }
      if (k === 'Escape') { document.activeElement.blur(); return; }
      if (typing()) return;
      if (k === 'd' || k === 'D') go(true);
      else if (k === 'q' || k === 'Q') quit();
      return;
    }

    if (v === 'cut') {
      if (k === 'ArrowLeft' || k === 'ArrowRight') {
        e.preventDefault();
        nudge((k === 'ArrowLeft' ? -1 : 1) * (e.shiftKey ? 5 : 1));
        return;
      }
      if (k === 'Escape') { stopPlay(); return; }
      var lk = k.toLowerCase();
      if (lk === 'p') listen(false);
      else if (lk === 's') save();
      else if (lk === 'a') findChorus();
      else if (lk === 'm') cycleMode();
      else if (lk === 'q') quit();
      return;
    }

    if (v === 'send') {
      if (k === '1') sendICloud();
      else if (k === '2') sendUSB();
      else if (k === '3') sendFinder();
      else if (k === 'n' || k === 'N') again();
      else if (k === 'q' || k === 'Q') quit();
      else if (k === 'p' || k === 'P') listenSaved();
    }
  });

  /* ------------------------------------------------------------ colophon */
  function link(href, text) {
    var a = el('a', '', text || href);
    a.href = href; a.target = '_blank'; a.rel = 'noopener';
    return a;
  }

  function openColophon() {
    show('colophon');
    call('credits').then(renderCredits, function (e) { $('col-version').textContent = errText(e); });
  }

  function renderCredits(c) {
    $('col-version').textContent = 'Coda ' + c.version + '. ' + (c.copyright || '') +
      (c.built ? '' : ' (Running from source: the full credits are generated when the app is built.)');
    var tbody = $('credits-table').querySelector('tbody');
    tbody.textContent = '';
    (c.components || []).forEach(function (comp) {
      var tr = el('tr');
      tr.appendChild(el('td', '', comp.name));
      tr.appendChild(el('td', '', comp.version || ''));
      var lic = el('td');
      if (comp.licence_file) {
        var b = el('button', 'inline-link', comp.licence);
        b.addEventListener('click', function () { showLicence(comp); });
        lic.appendChild(b);
      } else lic.textContent = comp.licence;
      tr.appendChild(lic);
      var src = el('td');
      if (comp.source) src.appendChild(link(comp.source, comp.source_label || 'source'));
      tr.appendChild(src);
      tbody.appendChild(tr);
    });
    var f = c.ffmpeg;
    $('ffmpeg-note').hidden = !f;
    if (f) {
      $('ffmpeg-text').textContent = 'Coda includes FFmpeg ' + f.version + ' (ffmpeg and ffprobe), built by ' + f.builder +
        '. This build is licensed under the GNU General Public License, version 3 or later. Coda runs it as a separate program. ' +
        'You may get the complete corresponding source code for the exact version shipped from the links below.';
      var ul = $('ffmpeg-links');
      ul.textContent = '';
      [['FFmpeg ' + f.version + ' source code', f.source],
       ['Build scripts used for this binary (commit ' + f.build_scripts_commit.slice(0, 12) + ')', f.build_scripts],
       ['Library versions in this build', f.build_info],
       ['Full GNU GPL v3 text', f.gpl_url]].forEach(function (pair) {
        if (!pair[1]) return;
        var li = el('li');
        li.appendChild(document.createTextNode(pair[0] + ': '));
        li.appendChild(link(pair[1]));
        ul.appendChild(li);
      });
      $('ffmpeg-L').textContent = f.licence_output;
    }
  }

  function showLicence(comp) {
    call('licence_text', comp.id).then(function (t) {
      $('licence-box').hidden = false;
      $('licence-title').textContent = comp.name + ' — ' + comp.licence;
      $('licence-text').textContent = t;
      $('licence-box').scrollIntoView({ block: 'start' });
    }, function (e) { $('col-version').textContent = errText(e); });
  }

  /* ------------------------------------------------------------ YouTube support (yt-dlp) */
  function ytStatus() {
    job('youtube_support', [], function (p) {
      if (!p.ok) { $('yt-version').textContent = 'unknown'; return; }
      var s = p.data;
      $('yt-version').textContent = s.version
        ? 'yt-dlp ' + s.version + ' (' + ({ bundled: 'bundled', updated: 'updated', system: 'system' }[s.source] || s.source) + ')'
        : 'not available';
      $('yt-reset').hidden = !s.has_update;
    }).catch(function () { $('yt-version').textContent = 'unknown'; });
  }

  function ytMsg(text, isError) {
    $('yt-msg').className = isError ? 'error' : 'foot-note';
    $('yt-msg').style.fontSize = '13px';
    $('yt-msg').textContent = text;
  }

  function ytUpdate() {
    if (state.ytBusy) return;
    state.ytBusy = true;
    $('yt-update').disabled = true;
    ytMsg('Checking…');
    job('update_youtube_support', [], function (p) {
      state.ytBusy = false;
      $('yt-update').disabled = false;
      if (!p.ok) return ytMsg(p.error, true);
      ytMsg(p.data.status === 'current'
        ? 'Already up to date.'
        : 'Updated to ' + p.data.version + ' (signature and checksum verified).');
      ytStatus();
    }).catch(function (e) { state.ytBusy = false; $('yt-update').disabled = false; ytMsg(errText(e), true); });
  }

  function ytReset() {
    job('reset_youtube_support', [], function (p) {
      if (!p.ok) return ytMsg(p.error, true);
      ytMsg('Back to the bundled version.');
      ytStatus();
    });
  }

  /* scale the 1200×800 page to fit the window, whatever its size */
  function fit() {
    var s = Math.min(window.innerWidth / 1200, window.innerHeight / 800);
    $('page').style.transform = 'scale(' + s + ')';
  }

  /* ------------------------------------------------------------ wiring */
  function wire() {
    fit();
    window.addEventListener('resize', fit);
    landingBars();
    $('retry').addEventListener('click', boot);
    $('continue-anyway').addEventListener('click', function () { show('landing'); });
    $('begin').addEventListener('click', function () { setTab('search'); show('source'); });
    $('begin-file').addEventListener('click', function () { setTab('file'); show('source'); pickFile(); });
    document.querySelectorAll('.tab').forEach(function (b) {
      b.addEventListener('click', function () { setTab(b.dataset.tab); });
    });
    $('search-btn').addEventListener('click', doSearch);
    $('link').addEventListener('input', checkLink);
    $('choose-file').addEventListener('click', pickFile);
    $('go').addEventListener('click', function () { go(false); });
    $('dl-only').addEventListener('click', function () { go(true); });
    document.querySelectorAll('[data-nudge]').forEach(function (b) {
      b.addEventListener('click', function () { nudge(+b.dataset.nudge); });
    });
    $('chorus').addEventListener('click', findChorus);
    $('listen').addEventListener('click', function () { listen(false); });
    $('save').addEventListener('click', save);
    $('back-source').addEventListener('click', again);
    $('send-icloud').addEventListener('click', sendICloud);
    $('send-usb').addEventListener('click', sendUSB);
    $('send-finder').addEventListener('click', sendFinder);
    $('listen-saved').addEventListener('click', listenSaved);
    $('again').addEventListener('click', again);
    $('open-colophon').addEventListener('click', openColophon);
    $('colophon-back').addEventListener('click', function () { show(state.backTo || 'landing'); });
    $('yt-update').addEventListener('click', ytUpdate);
    $('yt-reset').addEventListener('click', ytReset);
    mapEvents();
    buildEditions();
    setTab('search');
    show('loading');
  }

  function start() {
    if (api) return;
    api = window.pywebview.api;
    boot();
  }

  wire();
  function ready() { return window.pywebview && window.pywebview.api && window.pywebview.api.check_tools; }
  if (ready()) start();
  else {
    window.addEventListener('pywebviewready', start);
    // fallback in case the ready event fired before this script ran
    var tries = 0, poll = setInterval(function () {
      if (api || ++tries > 100) return clearInterval(poll);
      if (ready()) { clearInterval(poll); start(); }
    }, 100);
  }
})();
