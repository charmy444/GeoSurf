const tileSize = 48;

const rockColors = {
  weathered: '#a29b84',
  limestone: '#aeb8b7',
  schist: '#757a89',
  porousBasalt: '#626970',
  basalt: '#4d565d',
  granite: '#ad9d9f',
  diorite: '#738a8d',
  gravel: '#c4b498',
  metaSandstone: '#a79270',
  mixedSand: '#d8c49b',
  clayeySand: '#bdab83',
  siltySand: '#cabb96',
  fineSand: '#e5d4ae',
  metaSilt: '#7f8e98',
  silt: '#a2b3bd',
  clay: '#9f9787',
};

function rockPattern(name) {
  const rock = String(name ?? '').normalize('NFKC').toLowerCase().replaceAll('ё', 'е');
  if (/выветр/.test(rock)) return 'weathered';
  if (/гранодиорит/.test(rock)) return null;
  if (/известняк/.test(rock)) return 'limestone';
  if (/слан[ец]/.test(rock)) return 'schist';
  if (/базальт/.test(rock)) return /порист|пузыр|шлаков/.test(rock) ? 'porousBasalt' : 'basalt';
  if (/гранит/.test(rock)) return 'granite';
  if (/диорит/.test(rock)) return 'diorite';
  if (/грави|галеч/.test(rock)) return 'gravel';
  if (/песчаник/.test(rock)) return /метаморф/.test(rock) ? 'metaSandstone' : 'mixedSand';
  if (/пес(?:ки|ок|ков)/.test(rock)) {
    if (/глин/.test(rock)) return 'clayeySand';
    if (/алеврит|пылеват/.test(rock)) return 'siltySand';
    return /мелко/.test(rock) ? 'fineSand' : 'mixedSand';
  }
  if (/алеврит|алевролит/.test(rock)) return /метаморф|метаалевр/.test(rock) ? 'metaSilt' : 'silt';
  return /(?:^|[^а-я])глин/.test(rock) ? 'clay' : null;
}

export function rockColor(name) {
  return rockColors[rockPattern(name)] ?? '#a6a6a0';
}

function line(ctx, points) {
  ctx.beginPath();
  ctx.moveTo(...points[0]);
  for (const point of points.slice(1)) ctx.lineTo(...point);
  ctx.stroke();
}

function dot(ctx, x = 0, y = 0) {
  ctx.beginPath();
  ctx.arc(x, y, .65, 0, Math.PI * 2);
  ctx.fill();
}

function wave(ctx) {
  ctx.beginPath();
  ctx.moveTo(-4, 0);
  ctx.quadraticCurveTo(-2, -2.35, 0, 0);
  ctx.quadraticCurveTo(2, 2.35, 4, 0);
  ctx.stroke();
}

const flatDash = ctx => line(ctx, [[-3.1, 0], [3.1, 0]]);
const angledDash = ctx => line(ctx, [[-2.5, 2], [2.5, -2]]);
const basaltCorner = ctx => line(ctx, [[-2.6, -2.4], [-2.6, 2], [2.8, 2]]);

const motifs = {
  clay: [4, 4, wave],
  silt: [4, 6, flatDash],
  fineSand: [8, 8, dot],
  mixedSand: [4, 4, dot],
  clayeySand: [4, 4, ctx => { wave(ctx); dot(ctx, 1, -3.2); }],
  siltySand: [4, 4, ctx => { flatDash(ctx); dot(ctx, 1, -3.2); }],
  metaSandstone: [4, 4, ctx => { angledDash(ctx); dot(ctx, 3.2, 2); }],
  basalt: [4, 4, basaltCorner],
  porousBasalt: [4, 4, ctx => { basaltCorner(ctx); dot(ctx, 1.7, -2); }],
  granite: [4, 4, ctx => {
    line(ctx, [[-2.5, 0], [2.5, 0]]);
    line(ctx, [[0, -2.5], [0, 2.5]]);
  }],
  diorite: [4, 4, ctx => {
    angledDash(ctx);
    line(ctx, [[-2.5, -2], [2.5, 2]]);
  }],
  gravel: [4, 4, ctx => {
    ctx.beginPath();
    ctx.ellipse(0, 0, 3.05, 1.8, -.23, 0, Math.PI * 2);
    ctx.stroke();
  }],
  weathered: [4, 4, ctx => {
    ctx.beginPath();
    ctx.moveTo(1, -4.1);
    ctx.bezierCurveTo(-2.2, -3, -2.1, -1.6, -.2, 0);
    ctx.bezierCurveTo(1.7, 1.6, 2.1, 3, -1, 4.1);
    ctx.stroke();
  }],
  metaSilt: [4, 6, angledDash],
  schist: [4, 4, ctx => {
    wave(ctx);
    line(ctx, [[2.3, -2.6], [4.5, -4.6]]);
  }],
};

function repeatMotif(ctx, columns, rows, motif) {
  const dx = tileSize / columns;
  const dy = tileSize / rows;
  for (let row = -1; row <= rows; row++) {
    for (let column = -1; column <= columns; column++) {
      ctx.save();
      ctx.translate((column + .5 + (Math.abs(row) % 2) * .5) * dx, (row + .5) * dy);
      motif(ctx);
      ctx.restore();
    }
  }
}

function masonry(ctx) {
  for (let row = -3; row < 7; row++) {
    const base = row * 12;
    line(ctx, [[-8, base - 4], [56, base + 28]]);
    for (let column = -1; column < 5; column++) {
      const x = column * 16 + (Math.abs(row) % 2) * 8;
      const y = base + x * .5;
      line(ctx, [[x, y], [x - 4, y + 10]]);
    }
  }
}

/** Paint one repeatable lithology tile on an existing 2D canvas. */
export function paintRockTile(canvas, name, fill) {
  const ctx = canvas.getContext('2d');
  if (!ctx || !canvas.width || !canvas.height) return canvas;
  const pattern = rockPattern(name);
  ctx.save();
  ctx.setTransform(canvas.width / tileSize, 0, 0, canvas.height / tileSize, 0, 0);
  ctx.globalAlpha = 1;
  ctx.globalCompositeOperation = 'source-over';
  ctx.clearRect(0, 0, tileSize, tileSize);
  ctx.fillStyle = fill;
  ctx.fillRect(0, 0, tileSize, tileSize);
  ctx.fillStyle = ctx.strokeStyle = pattern === 'basalt' || pattern === 'porousBasalt'
    ? 'rgba(236, 241, 245, .36)' : 'rgba(24, 34, 39, .44)';
  ctx.lineWidth = Math.min(canvas.width, canvas.height) < 40 ? 1.15 : .84;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  ctx.setLineDash([]);
  if (pattern === 'limestone') masonry(ctx);
  else if (pattern !== null) repeatMotif(ctx, ...motifs[pattern]);
  ctx.restore();
  return canvas;
}
