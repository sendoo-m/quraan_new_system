/* مصمم وعارض الشهادات — رسم الإطارات، رمز QR، التصغير، وتعبئة الصيغ */
(function (g) {
  var NS = 'http://www.w3.org/2000/svg', uid = 0;

  function el(name, attrs, parent) {
    var e = document.createElementNS(NS, name);
    for (var k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }

  function star(cx, cy, r, points, inner) {
    var d = '', n = points * 2;
    for (var i = 0; i < n; i++) {
      var a = Math.PI * i / points - Math.PI / 2, rr = i % 2 ? r * inner : r;
      d += (i ? 'L' : 'M') + (cx + rr * Math.cos(a)).toFixed(2) + ',' + (cy + rr * Math.sin(a)).toFixed(2);
    }
    return d + 'Z';
  }

  function drawFrame(cert) {
    var svg = cert.querySelector('.cert-frame'); if (!svg) return;
    var frame = cert.dataset.frame, c = cert.dataset.accent || '#b8902a';
    var portrait = cert.dataset.orientation === 'portrait', W = portrait ? 210 : 297, H = portrait ? 297 : 210;
    svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    var id = 'p' + (++uid);
    var rect = function (i, sw, extra) { return el('rect', Object.assign({ x: i, y: i, width: W - 2 * i, height: H - 2 * i, fill: 'none', stroke: c, 'stroke-width': sw }, extra || {}), svg); };

    if (frame === 'islamic') {
      var defs = el('defs', {}, svg), pat = el('pattern', { id: id, width: 10, height: 10, patternUnits: 'userSpaceOnUse', x: 6, y: 6 }, defs);
      el('path', { d: star(5, 5, 4.6, 8, .62), fill: c }, pat);
      el('circle', { cx: 5, cy: 5, r: 1.4, fill: 'none', stroke: '#fff', 'stroke-width': .5, opacity: .8 }, pat);
      var o = 6, i2 = 16;
      el('path', { d: 'M' + o + ',' + o + 'H' + (W - o) + 'V' + (H - o) + 'H' + o + 'Z M' + i2 + ',' + i2 + 'V' + (H - i2) + 'H' + (W - i2) + 'V' + i2 + 'Z',
        fill: 'url(#' + id + ')', 'fill-rule': 'evenodd', opacity: .85 }, svg);
      rect(o, 1.1); rect(i2, .6); rect(i2 + 2.2, .25);
      [[o + 5, o + 5], [W - o - 5, o + 5], [o + 5, H - o - 5], [W - o - 5, H - o - 5]].forEach(function (p) {
        el('circle', { cx: p[0], cy: p[1], r: 7.5, fill: c }, svg);
        el('path', { d: star(p[0], p[1], 6, 8, .55), fill: '#fff', opacity: .9 }, svg);
        el('circle', { cx: p[0], cy: p[1], r: 2, fill: c }, svg);
      });
    } else if (frame === 'classic') {
      rect(8, 2.4); rect(11.5, .6);
      [[W / 2, 11.5], [W / 2, H - 11.5], [11.5, H / 2], [W - 11.5, H / 2]].forEach(function (p) {
        el('path', { d: 'M' + p[0] + ',' + (p[1] - 3.2) + 'l3.2,3.2l-3.2,3.2l-3.2,-3.2Z', fill: c }, svg);
      });
      [[8, 8], [W - 8, 8], [8, H - 8], [W - 8, H - 8]].forEach(function (p) {
        el('rect', { x: p[0] - 3.5, y: p[1] - 3.5, width: 7, height: 7, fill: c, transform: 'rotate(45 ' + p[0] + ' ' + p[1] + ')' }, svg);
      });
    } else if (frame === 'corners') {
      rect(10, .5); rect(13, .25);
      [[0, 0, 1, 1], [W, 0, -1, 1], [0, H, 1, -1], [W, H, -1, -1]].forEach(function (q) {
        var gEl = el('g', { transform: 'translate(' + q[0] + ',' + q[1] + ') scale(' + q[2] + ',' + q[3] + ')', fill: 'none', stroke: c, 'stroke-linecap': 'round' }, svg);
        el('path', { d: 'M6,48 V6 H48', 'stroke-width': 1.6 }, gEl);
        el('path', { d: 'M11,38 V11 H38', 'stroke-width': .7 }, gEl);
        el('path', { d: 'M16,30 q0,-14 14,-14', 'stroke-width': .9 }, gEl);
        el('path', { d: 'M20,44 q-4,-24 24,-24', 'stroke-width': .5 }, gEl);
        el('path', { d: star(19, 19, 5.5, 8, .5), fill: c, stroke: 'none' }, gEl);
        el('circle', { cx: 48, cy: 6, r: 1.6, fill: c, stroke: 'none' }, gEl);
        el('circle', { cx: 6, cy: 48, r: 1.6, fill: c, stroke: 'none' }, gEl);
      });
    } else if (frame === 'ribbon') {
      el('rect', { x: W - 30, y: 0, width: 18, height: H, fill: c }, svg);
      el('rect', { x: W - 33, y: 0, width: 1, height: H, fill: c, opacity: .6 }, svg);
      el('rect', { x: W - 10, y: 0, width: .8, height: H, fill: c, opacity: .6 }, svg);
      for (var y = 16; y < H; y += 22) el('path', { d: star(W - 21, y, 4.5, 8, .55), fill: '#fff', opacity: .55 }, svg);
      el('rect', { x: 8, y: 8, width: W - 44, height: H - 16, fill: 'none', stroke: c, 'stroke-width': .4 }, svg);
    } else if (frame === 'kids') {
      el('rect', { x: 9, y: 9, width: W - 18, height: H - 18, rx: 10, fill: 'none', stroke: c, 'stroke-width': 1.6, 'stroke-dasharray': '5 3' }, svg);
      var colors = [c, '#ec4899', '#3b82f6', '#22c55e', '#a855f7'], k = 0;
      var addStar = function (x, y) { el('path', { d: star(x, y, 3.6 + (k % 3), 5, .45), fill: colors[k++ % colors.length] }, svg); };
      for (var x = 18; x < W - 10; x += 19) { addStar(x, 4.8); addStar(W - x, H - 4.8); }
      for (var yy = 24; yy < H - 14; yy += 19) { addStar(4.8, yy); addStar(W - 4.8, H - yy); }
    }
  }

  function drawQR(cert) {
    var box = cert.querySelector('.qr-box'), url = cert.dataset.verify;
    if (!box || !url || typeof qrcode === 'undefined') return;
    var qr = qrcode(0, 'M'); qr.addData(url); qr.make();
    // صورة GIF بدل SVG: تُطبع بوضوح وتظهر أيضاً عند الحفظ كصورة
    var n = qr.getModuleCount(), cell = 8, cv = document.createElement('canvas');
    cv.width = cv.height = n * cell;
    var ctx = cv.getContext('2d'); ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, cv.width, cv.height);
    ctx.fillStyle = '#000';
    for (var r = 0; r < n; r++) for (var c = 0; c < n; c++) if (qr.isDark(r, c)) ctx.fillRect(c * cell, r * cell, cell, cell);
    var img = new Image(); img.alt = 'QR'; img.src = cv.toDataURL('image/png');
    box.innerHTML = ''; box.appendChild(img);
  }

  function fitText(cert) {
    cert.querySelectorAll('.ct-name, .ct-title').forEach(function (e) {
      e.style.fontSize = e.dataset.base || e.style.fontSize;
      e.dataset.base = e.style.fontSize;
      var size = parseFloat(e.style.fontSize), guard = 40;
      while (e.scrollWidth > e.clientWidth + 1 && size > 8 && guard--) { size -= 1; e.style.fontSize = size + 'pt'; }
    });
  }

  function scaleAll() {
    document.querySelectorAll('.cert-scale').forEach(function (w) {
      var cert = w.querySelector('.cert'); if (!cert) return;
      var par = w.parentElement, cs = getComputedStyle(par);
      var avail = par.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight), cw = cert.offsetWidth, ch = cert.offsetHeight;
      var max = +w.dataset.maxScale || 1, k = Math.min(max, avail / cw);
      cert.style.transform = 'scale(' + k + ')';
      w.style.width = cw * k + 'px'; w.style.height = ch * k + 'px';
    });
  }

  var PAIR = /\{([^{}|]*)\|([^{}|]*)\}/g;
  function fill(text, data, gender) {
    var out = (text || '').replace(PAIR, function (_, m, f) { return gender === 'f' ? f : m; });
    Object.keys(data).forEach(function (k) { out = out.split('{' + k + '}').join(data[k] || ''); });
    return out;
  }

  function render(cert) { drawFrame(cert); drawQR(cert); fitText(cert); }

  function initAll() {
    document.querySelectorAll('.cert').forEach(render);
    scaleAll();
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { document.querySelectorAll('.cert').forEach(fitText); scaleAll(); });
  }
  window.addEventListener('resize', scaleAll);
  g.Cert = { drawFrame: drawFrame, drawQR: drawQR, fitText: fitText, scaleAll: scaleAll, fill: fill, render: render, initAll: initAll };
})(window);
