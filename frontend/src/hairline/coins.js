/**
 * Coins: a tray of coin stacks, each stack one order. The stack under the
 * pointer comes apart, coin by coin from the bottom. Only the bottom coin is
 * bright: it is the order itself, and every coin above it is a repeat that a
 * join added. At rest one stack is already a little open. The slider is the gap.
 */
const {
  Cam, circ, disposer, facing, fit, mk, pointer, poly, prism, proj, put, register,
  ringAt, rings, solid, tdone, tset, tval, tween, unproj,
} = HL;

// How many times each order was counted, from the far corner to the near one.
const TIMES = [
  [2, 1, 3, 1],
  [1, 4, 1, 2],
  [3, 1, 2, 1],
];
const PITCH = 30, R = 11, THICK = 4.6, EDGE = 20, BASE = 5, REST_OPEN = 0.5, STEP = 40;
const COLS = TIMES[0].length, ROWS = TIMES.length;
const X1 = (COLS - 1) * PITCH + EDGE, Y1 = (ROWS - 1) * PITCH + EDGE;
const RESTING = 8, TALLEST = 4;

function mount({ stage, svg, read }, value) {
  const bag = disposer();
  let gap = value;

  // Fitted with the tallest stack fully open, so nothing leaves the frame in any pose.
  const C = Cam(45, 0.5, 1.72);
  fit(C, [
    [-EDGE, -EDGE, 0], [X1, Y1, -BASE], [X1, -EDGE, 0], [-EDGE, Y1, 0],
    [PITCH, PITCH, TALLEST * THICK + (TALLEST - 1) * 15],
  ], 200, 166);
  const P = proj(C), front = facing(C);

  const g = mk("g", {}, svg);
  const [outer, inner] = rings(-EDGE, -EDGE, X1, Y1, 9, 1.6);
  put(solid(g), prism(P, front, outer, inner, -BASE, 0));
  // The recess the coins stand in.
  const [recess] = rings(-EDGE + 5, -EDGE + 5, X1 - 5, Y1 - 5, 6, 1);
  mk("path", { d: poly(ringAt(P, recess, 0)), class: "nf lo" }, g);

  const stacks = [];
  TIMES.forEach((row, j) => row.forEach((times, i) => stacks.push({ i, j, times, n: j * COLS + i + 1 })));
  // Back to front: a nearer stack covers a farther one.
  stacks.sort((a, b) => a.i + a.j - (b.i + b.j));
  for (const s of stacks) {
    s.x = s.i * PITCH;
    s.y = s.j * PITCH;
    const at = (r) => circ(r, 30).map((q) => ({ ...q, u: q.u + s.x, v: q.v + s.y }));
    s.ring = at(R);
    s.inner = at(R - 1.7);
    s.coins = Array.from({ length: s.times }, (_, k) => ({ el: solid(g), open: tween(0), k, drawn: null }));
    const face = at(R - 4.2);
    s.face = mk("path", { class: "nf lo" }, g);
    s.faceAt = (z) => poly(ringAt(P, face, z));
  }

  const goal = (s, act) => (act === s.n ? 1 : act === 0 && s.n === RESTING + 1 ? REST_OPEN : 0);

  function draw(s, now) {
    let moving = false, top = 0;
    for (const coin of s.coins) {
      const z = coin.k * (THICK + tval(coin.open, now) * gap);
      if (z !== coin.drawn) {
        put(coin.el, prism(P, front, s.ring, s.inner, z, z + THICK));
        coin.drawn = z;
        top = 1;
      }
      if (!tdone(coin.open, now)) moving = true;
    }
    if (top) s.face.setAttribute("d", s.faceAt(s.coins[s.times - 1].drawn + THICK));
    return moving;
  }

  const body = register(stage, (_dt, now) => {
    let moving = false;
    for (const s of stacks) if (draw(s, now)) moving = true;
    return moving;
  });
  bag.add(body.unregister);

  /** The stack whose resting top is under the point. Resting tops never move. */
  function hit([sx, sy]) {
    let found = 0, nearest = PITCH * 0.56;
    for (const s of stacks) {
      const [x, y] = unproj(C, sx, sy, s.times * THICK);
      const away = Math.hypot(x - s.x, y - s.y);
      if (away < nearest) { nearest = away; found = s.n; }
    }
    return found;
  }

  let act = -1;
  function choose(next) {
    if (next === act) return;
    act = next;
    const now = performance.now();
    for (const s of stacks) {
      const to = goal(s, act);
      for (const coin of s.coins) tset(coin.open, to, now, coin.k * STEP);
      s.coins[0].el.sil.classList.toggle("hi", to > 0);
    }
    const on = stacks.find((s) => s.n === act);
    read.textContent = on ? `×${on.times}` : "rest";
    body.wake();
  }
  choose(0);

  bag.add(pointer(stage, { move: (p) => choose(hit(p)), leave: () => choose(0) }));
  bag.add(() => svg.replaceChildren());
  return {
    set: (v) => { gap = v; body.wake(); },
    destroy: bag.dispose,
  };
}

hairline({
  name: "coins",
  means: "Coin stacks on a tray: the one under the pointer comes apart, and only its bottom coin was ever real.",
  rules: [1, 4, 5, 8],
  range: [5, 10, 15],
  tour: [[200, 150], [262, 166], [200, 110], null],
  mount,
});
