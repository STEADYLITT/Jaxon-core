// Jarvis's world (ADR-266): the 3D scene behind the board. A touch of light opens his iris, the
// camera flies through it and comes out over a sea of light, where the real groups and builds hang
// around him as screens. Everything here is drawn in code: no pictures, models or outside files.
//
// It never decides anything. It draws what board() was given, says which screen was pressed, and
// steps aside (fail) for the plain core when the graphics card can't keep up.
import * as T from "/console/vendor/three.module.min.js";

const CY = 0x5fe3ff, GR = 0x46e0a0, AM = 0xffb640, LI = 0xc0a8ff, DEEP = 0x020c11;
const STATE = { building: CY, started: CY, waiting: AM, finished: GR, done: GR, not_started: LI, saved: LI, stopped: 0xff8a7a };
const MOOD = { idle: CY, listening: GR, thinking: CY, speaking: 0xbff3ff };
const TAU = Math.PI * 2, HOME = 7.4;  // seconds from the first frame to the settled world
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const ease = (x) => { const t = clamp(x); return t * t * t * (t * (t * 6 - 15) + 10); };
const part = (t, a, b) => ease((t - a) / (b - a));
const rnd = ((s) => () => { s = (s * 16807) % 2147483647; return s / 2147483647; })(20261231);

const NOISE = `
  vec3 h3(vec3 p){p=vec3(dot(p,vec3(127.1,311.7,74.7)),dot(p,vec3(269.5,183.3,246.1)),dot(p,vec3(113.5,271.9,124.6)));return -1.+2.*fract(sin(p)*43758.5453);}
  float noise(vec3 p){vec3 i=floor(p),f=fract(p),u=f*f*(3.-2.*f);
    return mix(mix(mix(dot(h3(i),f),dot(h3(i+vec3(1,0,0)),f-vec3(1,0,0)),u.x),mix(dot(h3(i+vec3(0,1,0)),f-vec3(0,1,0)),dot(h3(i+vec3(1,1,0)),f-vec3(1,1,0)),u.x),u.y),
      mix(mix(dot(h3(i+vec3(0,0,1)),f-vec3(0,0,1)),dot(h3(i+vec3(1,0,1)),f-vec3(1,0,1)),u.x),mix(dot(h3(i+vec3(0,1,1)),f-vec3(0,1,1)),dot(h3(i+vec3(1,1,1)),f-vec3(1,1,1)),u.x),u.y),u.z);}`;

export function make(canvas, { onPick, onGroup, onSettle, onFail, force = false, clock = null }) {
  const renderer = new T.WebGLRenderer({ canvas, antialias: false, alpha: false, powerPreference: "high-performance" });
  renderer.toneMapping = T.NoToneMapping; renderer.outputColorSpace = T.LinearSRGBColorSpace; renderer.autoClear = true;
  const scene = new T.Scene(), cam = new T.PerspectiveCamera(42, 1, 0.05, 260);
  scene.background = new T.Color(DEEP).multiplyScalar(0.55); scene.fog = new T.FogExp2(new T.Color(DEEP).multiplyScalar(0.55), 0.021);
  const glow = dot();

  // ---- light to be glossy in: a few long strips, seen only as reflections -------------------
  {
    const s = new T.Scene(), pm = new T.PMREMGenerator(renderer);
    const strip = (c, k, w, h, x, y, z) => { const m = new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshBasicMaterial({ color: new T.Color(c).multiplyScalar(k), side: T.DoubleSide })); m.position.set(x, y, z); m.lookAt(0, 0, 0); s.add(m); };
    strip(CY, 9, 1.2, 14, -9, 1, 2); strip(0x3aa0ff, 6, 0.8, 12, 9, 0, 1); strip(0xffffff, 7, 9, 0.5, 0, 8, 3); strip(CY, 2.4, 12, 1, 0, -7, 4); strip(AM, 2.2, 0.6, 5, 6, 3, -7); strip(0x0c4a5e, 1.6, 24, 12, 0, 0, -12); strip(0x2b7f9c, 1.1, 7, 3.4, 5.5, 5, 9); strip(0x16384a, 0.9, 20, 9, 0, 0, 14); strip(CY, 1.5, 0.7, 9, -5, -2, 9);
    scene.environment = pm.fromScene(s, 0.02).texture; pm.dispose();
  }
  const metal = (c = 0x3b4851, r = 0.2) => new T.MeshStandardMaterial({ color: c, metalness: 1, roughness: r, envMapIntensity: 1 });
  const lit = (c, k = 1, o = 1) => new T.MeshBasicMaterial({ color: new T.Color(c).multiplyScalar(k), transparent: true, opacity: o, blending: T.AdditiveBlending, depthWrite: false, fog: false });

  function dot() {  // kept in full precision: a soft edge drawn in 8 bits shows rings on a dark screen
    const n = 128, d = new Uint16Array(n * n * 4); for (let i = 0; i < n * n; i += 1) { const x = ((i % n) + 0.5) / n * 2 - 1, y = (((i / n) | 0) + 0.5) / n * 2 - 1, q = Math.max(0, 1 - Math.hypot(x, y)), v = T.DataUtils.toHalfFloat(q * q * q * 0.42 + q ** 9 * 0.9); d.set([v, v, v, 15360], i * 4); }
    const m = new T.DataTexture(d, n, n, T.RGBAFormat, T.HalfFloatType); m.minFilter = m.magFilter = T.LinearFilter; m.needsUpdate = true; return m;
  }
  const flare = (c, k, size) => { const s = new T.Sprite(new T.SpriteMaterial({ map: glow, color: new T.Color(c).multiplyScalar(k), blending: T.AdditiveBlending, depthWrite: false, transparent: true, fog: false })); s.scale.setScalar(size); return s; };

  // ---- Jarvis: an iris of black metal around a burning heart -----------------------------------
  const him = new T.Group(); scene.add(him);
  const arcShape = (r0, r1, a, b) => { const s = new T.Shape(); s.absarc(0, 0, r1, a, b, false); s.absarc(0, 0, r0, b, a, true); s.closePath(); return s; };
  const plate = (r0, r1, n, gap, d, mat, bevel = 0.02) => {
    const gs = new T.Group();
    for (let i = 0; i < n; i += 1) { const m = new T.Mesh(new T.ExtrudeGeometry(arcShape(r0, r1, (i / n) * TAU + gap / 2, ((i + 1) / n) * TAU - gap / 2), { depth: d, bevelEnabled: true, bevelSize: bevel, bevelThickness: bevel, bevelSegments: 2, curveSegments: Math.max(10, Math.round(96 / n)) }), mat); m.position.z = -d / 2; gs.add(m); }
    return gs;
  };
  const band = (r, w, c, k, a = 0, l = TAU) => new T.Mesh(new T.RingGeometry(r - w / 2, r + w / 2, 160, 1, a, l), lit(c, k));
  const black = metal(), dark = metal(0x56646e, 0.34);
  const house = plate(1.12, 1.5, 6, 0.03, 0.34, black, 0.035), inner = plate(1.0, 1.1, 24, 0.05, 0.42, dark, 0.012);
  const rim = band(1.11, 0.018, CY, 2.6), rim2 = band(1.525, 0.01, CY, 0.9); rim.position.z = 0.215; rim2.position.z = 0.1;
  const gyroA = plate(1.72, 1.82, 3, 0.5, 0.06, black, 0.015), gyroB = plate(1.95, 2.02, 2, 0.9, 0.05, dark, 0.012);
  gyroA.add(band(1.77, 0.02, CY, 1.6, 0.4, 1.3)); gyroB.add(band(1.985, 0.016, CY, 1.3, 2.2, 1.1));
  him.add(house, inner, rim, rim2, gyroA, gyroB);
  // eight blades that slide along each other's edges, the way a camera iris really opens
  const blades = [], N = 8, blade = new T.Shape(); blade.moveTo(0, 0); blade.lineTo(1.09, 0); blade.absarc(0, 0, 1.09, 0, TAU / N, false); blade.lineTo(0, 0);
  const bg = new T.ExtrudeGeometry(blade, { depth: 0.03, bevelEnabled: true, bevelSize: 0.006, bevelThickness: 0.008, bevelSegments: 2, curveSegments: 10 }), be = new T.EdgesGeometry(bg, 32), edge = new T.LineBasicMaterial({ color: new T.Color(CY).multiplyScalar(0.7), transparent: true, opacity: 0.55, blending: T.AdditiveBlending, depthWrite: false, fog: false });
  for (let i = 0; i < N; i += 1) { const h = new T.Group(), b = new T.Group(), m = new T.Mesh(bg, black); m.rotation.set(0.05, 0.24, 0); b.add(m); const l = new T.LineSegments(be, edge); l.rotation.set(0.05, 0.24, 0); b.add(l); h.rotation.z = (i / N) * TAU; h.add(b); him.add(h); blades.push({ h, b }); }
  const iris = (o) => { for (const { h, b } of blades) { b.position.set(o * 1.42, 0, -0.05 - o * 0.1); b.scale.setScalar(1 - 0.35 * o); h.visible = o < 0.97; } };
  const heart = new T.Mesh(new T.IcosahedronGeometry(0.62, 24), new T.ShaderMaterial({
    uniforms: { t: { value: 0 }, c: { value: new T.Color(CY) }, l: { value: 0 }, on: { value: 0 } }, transparent: true, depthWrite: false, blending: T.AdditiveBlending,
    vertexShader: `uniform float t,l;varying vec3 n,v,p;${NOISE} void main(){p=position;float d=noise(normalize(position)*2.6+t*.55)*(.05+l*.2);vec4 m=modelViewMatrix*vec4(position*(1.+d),1.);n=normalize(normalMatrix*normal);v=normalize(-m.xyz);gl_Position=projectionMatrix*m;}`,
    fragmentShader: `uniform float t,l,on;uniform vec3 c;varying vec3 n,v,p;${NOISE} void main(){float f=1.-abs(dot(n,v));vec3 q=normalize(p);vec3 w=q+.35*vec3(noise(q*2.+t*.3),noise(q*2.+7.-t*.25),noise(q*2.+13.));float a=noise(w*5.5+vec3(0,t*.5,0)),b=noise(w*12.-t*.7);float vein=pow(1.-abs(a),26.)+.55*pow(1.-abs(b),18.);float core=pow(1.-f,5.);vec3 o=c*(.05+vein*(.75+l*1.5)*(1.-.5*core)+pow(f,2.2)*1.25)+mix(c,vec3(1.),.6)*core*(.55+l*.9);gl_FragColor=vec4(o*on,1.);}` }));
  const hot = flare(CY, 1.1, 3.2); him.add(heart, hot);
  const lamp = new T.PointLight(0xc8f4ff, 0, 9, 1.6), fire = new T.PointLight(CY, 0, 7, 1.8); scene.add(lamp); him.add(fire);
  // one tick for every real piece of work, in the colour of where it stands
  let ticks = null; const tickGeo = new T.BoxGeometry(0.16, 1, 0.05), tickMat = new T.MeshBasicMaterial({ color: 0xffffff, fog: false });

  // ---- the touch, and the way through -----------------------------------------------------------
  const spark = flare(0xd8f8ff, 3, 0.7), tail = []; for (let i = 0; i < 14; i += 1) { const s = flare(CY, 1.5 * (1 - i / 14), 0.42 * (1 - i / 18)); tail.push(s); scene.add(s); } scene.add(spark);
  const ringWave = band(1, 0.05, CY, 3); ringWave.position.z = 0.24; him.add(ringWave);
  const tunnel = new T.Group(), LEN = 90; scene.add(tunnel);
  const tm = new T.ShaderMaterial({ uniforms: { go: { value: 0 }, a: { value: 0 }, sp: { value: 0 }, px: { value: 1 } }, transparent: true, depthWrite: false, blending: T.AdditiveBlending,
    vertexShader: `attribute vec3 seed;attribute float end;uniform float go,sp,px;varying float f;varying vec3 c;void main(){float z=-mod(seed.z*${LEN}.+go,${LEN}.);float tw=z*.035+seed.y*6.2832;float r=mix(1.5,6.5,seed.x*seed.x)+sin(z*.16+seed.y*9.)*.35;vec3 p=vec3(cos(tw)*r,sin(tw)*r,z+end*(.25+sp*5.*seed.y));vec4 m=modelViewMatrix*vec4(p,1.);f=smoothstep(${LEN}.,45.,-m.z)*smoothstep(0.,2.5,-m.z)*mix(1.,.15,end);c=mix(vec3(.2,.72,1.),vec3(.8,.97,1.),step(.72,fract(seed.y*17.)));c=mix(c,vec3(1.,.72,.3),step(.965,fract(seed.y*31.)));gl_Position=projectionMatrix*m;gl_PointSize=clamp(px*.075/-m.z,1.6,px*.016);}`,
    fragmentShader: "uniform float a;varying float f;varying vec3 c;void main(){gl_FragColor=vec4(c*f*a*1.5,1.);}" });
  const tp = tm.clone(); tp.uniforms = tm.uniforms; tp.fragmentShader = "uniform float a;varying float f;varying vec3 c;void main(){vec2 d=gl_PointCoord-.5;float r=dot(d,d)*4.;gl_FragColor=vec4(c*f*a*1.6*exp(-r*3.2)*step(r,1.),1.);}";
  const cloud = (n, line) => { const g = new T.BufferGeometry(), s = [], e = []; for (let i = 0; i < n; i += 1) { const q = [rnd(), rnd(), rnd()]; s.push(...q); e.push(0); if (line) { s.push(...q); e.push(1); } } g.setAttribute("position", new T.Float32BufferAttribute(new Float32Array(s.length), 3)); g.setAttribute("seed", new T.Float32BufferAttribute(s, 3)); g.setAttribute("end", new T.Float32BufferAttribute(e, 1)); const o = line ? new T.LineSegments(g, tm) : new T.Points(g, tp); o.frustumCulled = false; return o; };
  tunnel.add(cloud(2600, true), cloud(5200, false));
  const hoops = []; for (let i = 0; i < 9; i += 1) { const h = band(3.2 + (i % 3) * 0.7, 0.03, i % 4 ? CY : 0xffffff, 1.2, rnd() * TAU, 2 + rnd() * 3.4); h.position.z = -9 * (i + 1); h.rotation.z = rnd() * TAU; tunnel.add(h); hoops.push(h); }
  const exit = flare(0x7fdcff, 1.7, 1); scene.add(exit);

  // ---- the sea of light -----------------------------------------------------------------------------
  const world = new T.Group(); scene.add(world);
  const PULSES = 5, pulse = Array.from({ length: PULSES }, () => new T.Vector4(0, 0, 99, 0)), pcol = Array.from({ length: PULSES }, () => new T.Color(CY)); let pi = 0;
  const seaMat = new T.ShaderMaterial({ uniforms: { t: { value: 0 }, l: { value: 0 }, up: { value: 0 }, px: { value: 1 }, c: { value: new T.Color(CY) }, p: { value: pulse }, pc: { value: pcol } }, transparent: true, depthWrite: false, blending: T.AdditiveBlending,
    vertexShader: `uniform float t,l,up,px;uniform vec3 c;uniform vec4 p[${PULSES}];uniform vec3 pc[${PULSES}];varying vec3 col;varying float a;
      void main(){vec2 q=position.xz;float r=length(q);float s=position.y;
        float h=sin(q.x*.23+t*.5)*.32+sin(q.y*.31-t*.42+q.x*.11)*.27+sin((q.x+q.y)*.71+t*.9)*.09;
        h+=sin(r*1.5-t*3.2)*exp(-r*.13)*(.10+l*.62);
        vec3 k=mix(vec3(.012,.10,.17),vec3(.05,.42,.62),smoothstep(-.4,.7,h))+c*exp(-r*.32)*(.30+l*.7);
        for(int i=0;i<${PULSES};i++){float d=length(q-p[i].xy),w=d-p[i].z*9.;float g=exp(-w*w*.7)*p[i].w*exp(-p[i].z*.9);h+=g*.9;k+=pc[i]*g*2.2;}
        float tip=step(.985,s);k=mix(k,vec3(.75,.96,1.)*.9,tip*.7);
        vec4 m=modelViewMatrix*vec4(q.x,-1.55+h,q.y,1.);float z=-m.z;col=k*(.55+s*.9);a=up*smoothstep(70.,18.,z)*smoothstep(.4,3.,z);
        gl_Position=projectionMatrix*m;gl_PointSize=clamp(px*(tip>0.?.085:.052)/z,1.,18.*px/1000.);}`,
    fragmentShader: "varying vec3 col;varying float a;void main(){vec2 d=gl_PointCoord-.5;float r=dot(d,d)*4.;if(r>1.)discard;gl_FragColor=vec4(col*a*(1.-r),1.);}" });
  const SEA = 96000, sg = new T.BufferGeometry(), sp = new Float32Array(SEA * 3);
  for (let i = 0; i < SEA; i += 1) { const r = Math.sqrt(rnd()) ** 1.25 * 66, a = rnd() * TAU; sp[i * 3] = Math.cos(a) * r; sp[i * 3 + 1] = rnd(); sp[i * 3 + 2] = Math.sin(a) * r; }
  sg.setAttribute("position", new T.BufferAttribute(sp, 3)); const sea = new T.Points(sg, seaMat); sea.frustumCulled = false; world.add(sea);
  const dust = (() => { const g = new T.BufferGeometry(), p = []; for (let i = 0; i < 900; i += 1) p.push((rnd() - 0.5) * 46, rnd() * 15 - 1, (rnd() - 0.5) * 46); g.setAttribute("position", new T.Float32BufferAttribute(p, 3)); return new T.Points(g, new T.PointsMaterial({ map: glow, size: 0.09, color: new T.Color(CY).multiplyScalar(0.8), transparent: true, opacity: 0.7, blending: T.AdditiveBlending, depthWrite: false })); })(); world.add(dust);
  const dawn = flare(0x1b7fb0, 0.5, 60); dawn.scale.set(95, 26, 1); dawn.position.set(0, 1.5, -46); world.add(dawn);

  // ---- the screens ---------------------------------------------------------------------------------
  const ring = new T.Group(); world.add(ring);
  let screens = [], spin = 0, over = null; const quad = new T.PlaneGeometry(1, 1);
  const face = "'Saira Semi Condensed','Segoe UI',system-ui,sans-serif", hex = (n) => `#${n.toString(16).padStart(6, "0")}`;
  function fit(g, text, w, lines) {
    const out = []; let line = "";
    for (const word of String(text).split(/\s+/)) { const next = line ? `${line} ${word}` : word; if (g.measureText(next).width <= w || !line) line = next; else { out.push(line); line = word; if (out.length === lines) break; } }
    if (out.length < lines && line) out.push(line);
    const last = out.length - 1, whole = out.join(" ").length >= String(text).trim().replace(/\s+/g, " ").length; let s = out[last];
    if (!whole || g.measureText(s).width > w) { while (s.length > 1 && g.measureText(`${s}...`).width > w) s = s.slice(0, -1); out[last] = `${s.trimEnd()}...`; }
    return out;
  }
  function paper(s) {
    const big = s.kind === "group", W = big ? 1024 : 640, H = big ? 600 : 300, c = s.canvas || (s.canvas = document.createElement("canvas")); if (c.width !== W) { c.width = W; c.height = H; }
    const g = c.getContext("2d"), col = hex(s.color), L = big ? 54 : 36; g.clearRect(0, 0, W, H);
    const back = g.createLinearGradient(0, 0, 0, H); back.addColorStop(0, "#0b3444"); back.addColorStop(1, "#04161f"); g.fillStyle = back; g.fillRect(0, 0, W, H);
    g.strokeStyle = col; g.lineWidth = big ? 6 : 5; g.strokeRect(3, 3, W - 6, H - 6); g.fillStyle = big && s.waiting ? hex(AM) : col; g.fillRect(0, 0, big ? 18 : 12, H);
    g.textBaseline = "alphabetic"; g.fillStyle = "#f2fdff";
    if (big) {
      g.font = `700 92px ${face}`; g.fillText(fit(g, s.name, W - L * 2, 1)[0], L, 118);
      g.font = `500 42px ${face}`; let x = L;
      for (const [n, t, k] of [[s.waiting, "waiting on you", AM], [s.building, "being built", CY], [s.finished, "finished", GR], [s.saved, "saved", LI]]) { if (!n) continue; const w = `${n} ${t}`; if (x + g.measureText(w).width > W - L) break; g.fillStyle = hex(k); g.fillText(w, x, 184); x += g.measureText(w).width + 34; }
      if (x === L) { g.fillStyle = "#9cc3d1"; g.fillText("Nothing here yet", L, 184); }
      s.rows.slice(0, 4).forEach((r, i) => {
        const y = 262 + i * 82; g.fillStyle = "#ffffff12"; g.fillRect(L, y - 48, W - L * 2, 68); g.fillStyle = hex(STATE[r.state] || CY); g.fillRect(L, y - 48, 9, 68);
        const bw = r.steps ? 170 : 0; g.fillStyle = "#e6f8fd"; g.font = `500 42px ${face}`; g.fillText(fit(g, r.title, W - L * 2 - 50 - bw, 1)[0], L + 30, y);
        if (r.steps) { g.fillStyle = "#17404e"; g.fillRect(W - L - 164, y - 22, 144, 14); g.fillStyle = hex(STATE[r.state] || CY); g.fillRect(W - L - 164, y - 22, 144 * clamp(r.steps[0] / r.steps[1]), 14); }
      });
    } else {
      g.font = `600 56px ${face}`; fit(g, s.name, W - L * 2, 2).forEach((l, i) => g.fillText(l, L, 82 + i * 62));
      g.font = `500 40px ${face}`; g.fillStyle = col; g.fillText(window.JSTATE?.[s.state]?.word || "", L, 226);
      if (s.steps) { g.fillStyle = "#17404e"; g.fillRect(L, 250, W - L * 2, 14); g.fillStyle = col; g.fillRect(L, 250, (W - L * 2) * clamp(s.steps[0] / s.steps[1]), 14); }
    }
    if (!s.map) { s.map = new T.CanvasTexture(c); s.map.colorSpace = T.SRGBColorSpace; s.map.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy()); s.map.minFilter = T.LinearMipmapLinearFilter; }
    s.map.needsUpdate = true;
  }
  function hang(d) {
    const s = { ...d, sig: "", heat: 0 }; paper(s);
    s.at = new T.Group(); s.size = d.kind === "group" ? [3.1, 1.816] : [1.7, 0.797];
    s.mat = new T.MeshBasicMaterial({ map: s.map, transparent: true, opacity: 0, side: T.DoubleSide, fog: true });
    s.mesh = new T.Mesh(quad, s.mat); s.mesh.scale.set(...s.size, 1); s.mesh.userData.s = s;
    s.halo = new T.Mesh(quad, new T.MeshBasicMaterial({ map: glow, color: d.color, transparent: true, opacity: 0, blending: T.AdditiveBlending, depthWrite: false })); s.halo.scale.set(s.size[0] * 1.9, s.size[1] * 2.1, 1); s.halo.position.z = -0.06;
    s.at.add(s.halo, s.mesh); ring.add(s.at); return s;
  }
  function drop(s) { ring.remove(s.at); s.map.dispose(); s.mat.dispose(); s.halo.material.dispose(); }

  let first = true, was = new Map();
  function board(b, hasSkip) {
    const inOf = (g) => b.work.filter((w) => (g.kind === "work" ? w.work_group : w.company_group) === g.key);
    const rank = { waiting: 0, building: 1, not_started: 2, finished: 3 }, byRank = (x, y) => rank[x.state] - rank[y.state];
    const want = b.groups.map((g) => { const rows = inOf(g).sort(byRank); return { id: `g:${g.key}`, kind: "group", key: g.key, name: g.name, color: CY, waiting: g.waiting, building: g.building - g.waiting, finished: g.finished, saved: g.not_started + (g.asks || 0), rows: rows.slice(0, 4) }; }).slice(0, 14);
    want.push(...[...b.work].filter((w) => w.state !== "finished").sort(byRank).slice(0, 14).map((w) => ({ id: `w:${w.id}`, kind: "work", key: w.id, name: w.title, state: w.state, steps: w.steps, color: STATE[w.state] })));
    const have = new Map(screens.map((s) => [s.id, s])); let changed = false;
    screens = want.map((d) => {
      const sig = JSON.stringify(d); let s = have.get(d.id); have.delete(d.id);
      if (!s) { s = hang(d); s.sig = sig; changed = true; } else if (s.sig !== sig) { Object.assign(s, d); s.sig = sig; paper(s); s.halo.material.color.set(d.color); }
      return s;
    });
    for (const s of have.values()) { drop(s); changed = true; }
    if (changed) lay();
    // the ring of ticks around him: every piece, sorted by where it stands
    const all = [...b.work].sort(byRank), n = Math.min(400, all.length); if (ticks) { him.remove(ticks); ticks.dispose(); ticks = null; }
    if (n) { ticks = new T.InstancedMesh(tickGeo, tickMat, n); const m = new T.Matrix4(), q = new T.Quaternion(), z = new T.Vector3(0, 0, 1), w = (TAU * 1.61) / n; for (let i = 0; i < n; i += 1) { const a = Math.PI / 2 - ((i + 0.5) / n) * TAU; q.setFromAxisAngle(z, a); m.compose(new T.Vector3(Math.cos(a) * 1.61, Math.sin(a) * 1.61, 0), q, new T.Vector3(0.62, Math.min(0.3, w * 0.7), 1)); ticks.setMatrixAt(i, m); ticks.setColorAt(i, new T.Color(STATE[all[i].state]).multiplyScalar(all[i].state === "finished" ? 0.75 : 1.25)); } him.add(ticks); }
    // what moved since last time lights up: started leaves him, finished comes home
    const next = new Map([...b.work.map((w) => [w.id, [w.state, w.company_group || w.work_group]]), ...b.asks.map((a) => [`a${a.id}`, [a.state, b.groups.find((g) => g.id === a.company_group_id || g.id === a.work_group_id)?.key]])]);
    if (!first && !hasSkip) for (const [id, [st, key]] of next) { const old = was.get(id)?.[0]; if (old === st) continue; if (["finished", "done"].includes(st) && old) event("finished", id, key); else if (["building", "started"].includes(st)) event("started", id, key); }
    was = next; first = false;
  }
  function lay() {
    const gs = screens.filter((s) => s.kind === "group"), ws = screens.filter((s) => s.kind === "work");
    gs.forEach((s, i) => { s.a = (i / gs.length) * TAU; s.r = Math.max(5.6, gs.length * 0.62); s.y = 0; });
    ws.forEach((s, i) => { s.a = ((i + 0.5) / ws.length) * TAU; s.r = Math.max(7.3, ws.length * 0.5 + 0.6); s.y = 2.35 + (i % 2) * 0.95; });
  }
  const find = (id, key) => screens.find((s) => s.kind === "work" && s.key === id) || screens.find((s) => s.key === key);

  // ---- things that happen ------------------------------------------------------------------------------
  const comets = [], P = new T.Vector3(), Q = new T.Vector3(), HIM = new T.Vector3(0, 2.05, 0);
  function ripple(x, z, c, k = 1) { pulse[pi].set(x, z, 0, k); pcol[pi].set(c); pi = (pi + 1) % PULSES; }
  function event(kind, id, key) {
    const s = find(id, key), c = kind === "finished" ? GR : CY; if (comets.length > 5) return;
    const m = flare(c, 2.4, 0.8), trail = Array.from({ length: 9 }, (_, i) => flare(c, 1.3 * (1 - i / 9), 0.5 * (1 - i / 11))); world.add(m, ...trail);
    comets.push({ s, c, m, trail, t: 0, home: kind === "finished" }); events.push(kind);
  }
  const events = [];

  // ---- the picture: soft light bleeding from the bright parts ----------------------------------------
  const tri = new T.BufferGeometry(); tri.setAttribute("position", new T.Float32BufferAttribute([-1, -1, 0, 3, -1, 0, -1, 3, 0], 3)); const flat = new T.Camera(), fs = new T.Mesh(tri); fs.frustumCulled = false; const fsScene = new T.Scene(); fsScene.add(fs);
  const pass = (u, f) => new T.ShaderMaterial({ uniforms: Object.fromEntries(Object.entries(u).map(([k, v]) => [k, { value: v }])), depthTest: false, depthWrite: false, vertexShader: "varying vec2 v;void main(){v=position.xy*.5+.5;gl_Position=vec4(position.xy,0.,1.);}", fragmentShader: `varying vec2 v;${f}` });
  const pBright = pass({ m: null }, "uniform sampler2D m;void main(){vec3 c=texture2D(m,v).rgb;float b=max(c.r,max(c.g,c.b));gl_FragColor=vec4(min(c*smoothstep(.55,1.5,b),vec3(6.)),1.);}");
  const pBlur = pass({ m: null, d: new T.Vector2() }, "uniform sampler2D m;uniform vec2 d;void main(){vec3 c=texture2D(m,v).rgb*.2270;c+=(texture2D(m,v+d*1.3846).rgb+texture2D(m,v-d*1.3846).rgb)*.3162;c+=(texture2D(m,v+d*3.2308).rgb+texture2D(m,v-d*3.2308).rgb)*.0703;gl_FragColor=vec4(c,1.);}");
  const pOut = pass({ m: null, a: null, b: null, c: null, k: 1, fade: 0, asp: 1 }, "uniform sampler2D m,a,b,c;uniform float k,fade,asp;vec3 s(vec3 x){return mix(x*12.92,1.055*pow(max(x,vec3(0.)),vec3(1./2.4))-.055,step(.0031308,x));}void main(){vec3 o=texture2D(m,v).rgb+k*(texture2D(a,v).rgb*.55+texture2D(b,v).rgb*.6+texture2D(c,v).rgb*.7);vec3 e=max(o-.75,0.);o=min(o,.75)+.25*(1.-exp(-e*2.2));vec2 q=(v-.5)*vec2(min(asp,1.6),1.);o*=1.-.42*smoothstep(.35,1.05,length(q));o=s(clamp(o,0.,1.))*(1.-fade);float n=fract(sin(dot(gl_FragCoord.xy,vec2(12.9898,78.233)))*43758.5453);gl_FragColor=vec4(o+(n-.5)/255.,1.);}");
  let rt = null, chain = [], W = 0, H = 0, tier = 0, scale = 1; const gpu = (() => { const g = renderer.getContext(), d = g.getExtension("WEBGL_debug_renderer_info"); return d ? String(g.getParameter(d.UNMASKED_RENDERER_WEBGL)) : ""; })(), budget = /intel|uhd|iris|radeon\(tm\) graphics/i.test(gpu) ? 2.1e6 : 3.7e6;
  const half = (w, h, s = 0) => new T.WebGLRenderTarget(Math.max(2, w | 0), Math.max(2, h | 0), { type: T.HalfFloatType, samples: s, depthBuffer: s > 0 || s === -1 });
  function size() {
    W = canvas.clientWidth || innerWidth; H = canvas.clientHeight || innerHeight;
    const r = Math.min(devicePixelRatio || 1, Math.sqrt(budget / (W * H)), 2) * scale; renderer.setPixelRatio(1); renderer.setSize(Math.round(W * r), Math.round(H * r), false);
    const w = Math.round(W * r), h = Math.round(H * r); rt?.dispose(); chain.flat().forEach((x) => x.dispose());
    rt = new T.WebGLRenderTarget(w, h, { type: T.HalfFloatType, samples: tier < 2 ? 4 : 0, depthBuffer: true }); chain = tier < 3 ? [4, 10, 26].map((d) => [half(w / d, h / d), half(w / d, h / d)]) : [];
    seaMat.uniforms.px.value = tm.uniforms.px.value = h; pOut.uniforms.asp.value = w / h; cam.aspect = W / H; frame();
  }
  // Jarvis stands in the middle of the space the panels leave, not the middle of the glass
  let hole = null;
  const room = () => { const b = hole || { w: W, h: H }; return clamp(Math.max((H / b.h) * 0.8, (1.56 * H) / b.w), 0.92, 2.4); };
  function frame(k = 1) { const b = hole || { x: 0, y: 0, w: W, h: H }; cam.setViewOffset(W, H, (W / 2 - (b.x + b.w / 2)) * k, (H / 2 - (b.y + b.h * 0.52)) * k, W, H); }
  const draw = (mat, to) => { fs.material = mat; renderer.setRenderTarget(to); renderer.render(fsScene, flat); };
  function picture() {
    renderer.setRenderTarget(rt); renderer.render(scene, cam);
    let src = rt.texture;
    for (const [a, b] of chain) { if (src === rt.texture) { pBright.uniforms.m.value = src; draw(pBright, a); } else { pBlur.uniforms.m.value = src; pBlur.uniforms.d.value.set(0, 0); draw(pBlur, a); } for (let i = 0; i < 2; i += 1) { pBlur.uniforms.m.value = a.texture; pBlur.uniforms.d.value.set((1 + i) / a.width, 0); draw(pBlur, b); pBlur.uniforms.m.value = b.texture; pBlur.uniforms.d.value.set(0, (1 + i) / a.height); draw(pBlur, a); } src = a.texture; }
    pOut.uniforms.m.value = rt.texture; pOut.uniforms.k.value = chain.length ? 1 : 0; ["a", "b", "c"].forEach((n, i) => { pOut.uniforms[n].value = chain.length ? chain[i][0].texture : rt.texture; }); draw(pOut, null);
  }

  // ---- time ---------------------------------------------------------------------------------------------
  let t = 0, T0 = HOME, mood = "idle", lvl = 0, real = null, settled = false, resting = false, dead = false, fly = null, away = 0, gentle = 1, held = false, slow = false;
  const colour = new T.Color(CY), eye = new T.Vector3(), look = new T.Vector3();
  const REST = { eye: new T.Vector3(0, 3.5, 13.2), look: new T.Vector3(0, 1.45, 0) };
  function step(dt) {
    t += dt; const intro = T0 < HOME; if (intro) T0 = Math.min(HOME, T0 + dt); const s = T0;
    const to = mood === "speaking" ? 0.5 + 0.5 * Math.abs(Math.sin(t * 5.3) * Math.sin(t * 2.1)) : mood === "listening" ? 0.3 : mood === "thinking" ? 0.22 : 0.07; lvl += ((real ?? to) - lvl) * Math.min(1, dt * 9);
    colour.lerp(P0.set(MOOD[mood] || CY), Math.min(1, dt * 4));
    const land = 4.55, out = s >= land; world.visible = out; tunnel.visible = s > 1.9 && s < land + 0.1; exit.visible = s > 2.6 && s < 5.4;
    // the touch
    const touch = part(s, 0.15, 1.35), pre = s < 1.45; spark.visible = pre && s > 0.05; const path = (k, v) => { const a = 1 - k; return v.set(2.6 * a + Math.sin(a * 5) * 0.35 * a, 1.9 * a - Math.sin(a * 3.4) * 0.5 * a, 0.35 + a * 1.4); };
    if (spark.visible) { path(touch, spark.position); spark.scale.setScalar(0.35 + 0.05 * Math.sin(t * 20) + touch * 0.3); lamp.position.copy(spark.position); lamp.position.z += 0.25; }
    lamp.intensity = spark.visible ? 5 * part(s, 0.05, 0.5) : 0;
    tail.forEach((m, i) => { m.visible = pre && s > 0.05; if (m.visible) path(Math.max(0, touch - (i + 1) * 0.016), m.position); });
    const wave = clamp((s - 1.3) / 0.75); ringWave.visible = s > 1.3 && s < 2.1; ringWave.scale.setScalar(0.05 + ease(wave) * 1.5); ringWave.material.opacity = (1 - wave) ** 1.4;
    // the iris: shut in the dark, open once touched
    iris(out ? 1 : part(s, 1.45, 2.55)); const wakeUp = part(s, 1.25, 1.8);
    edge.opacity = 0.12 + 0.5 * part(s, 0, 0.9) + 0.4 * wakeUp; const rimK = out ? 1 : 0.16 + 0.35 * part(s, 0, 1) + wakeUp * 0.9;
    rim.material.opacity = Math.min(1, rimK * (0.72 + lvl * 0.5)); rim2.material.opacity = Math.min(1, rimK * 0.8); renderer_env(out ? 0.85 : 0.18 + 0.5 * part(s, 0, 1.2) + 0.5 * wakeUp);
    const burn = out ? part(s, 5.1, 6.1) : part(s, 1.4, 2) * (1 - part(s, 2.1, 2.5)); heart.material.uniforms.on.value = burn; heart.visible = burn > 0.001; heart.material.uniforms.t.value = t; heart.material.uniforms.l.value = lvl; heart.material.uniforms.c.value.copy(colour);
    hot.material.color.copy(colour).multiplyScalar(0.55 + lvl * 0.9); hot.material.opacity = burn; hot.scale.setScalar(2.9 + lvl * 1.7); fire.color.copy(colour); fire.intensity = burn * (5 + lvl * 9);
    const busy = mood === "thinking" ? 5 : 1; gy += dt * busy; gyroA.rotation.set(0.5 + Math.sin(gy * 0.13) * 0.25, gy * 0.21, gy * 0.12); gyroB.rotation.set(1.2 + gy * 0.09, -0.4 + Math.sin(gy * 0.17) * 0.3, -gy * 0.16); house.rotation.z = gy * 0.03; inner.rotation.z = -gy * 0.07; gyroA.visible = gyroB.visible = out; if (ticks) ticks.visible = out;
    him.position.copy(out ? HIM : O); him.rotation.set(out ? -0.08 + Math.sin(t * 0.4) * 0.02 : 0, out ? Math.sin(t * 0.31) * 0.07 : 0, 0); him.scale.setScalar(out ? 1.38 + lvl * 0.04 : 1);
    // the flight
    const run = part(s, 1.75, 4.9); tm.uniforms.go.value = run * 210 + t * 1.5; tm.uniforms.sp.value = Math.sin(clamp((s - 1.8) / 3) * Math.PI); tm.uniforms.a.value = part(s, 1.9, 2.6) * (1 - part(s, 4.1, land + 0.05)); hoops.forEach((h, i) => { h.position.z = -(((i + 1) * 10 - run * 210) % LEN + LEN) % LEN; h.rotation.z += dt * (i % 2 ? 0.8 : -0.6); h.material.opacity = tm.uniforms.a.value * 0.8; });
    exit.material.opacity = part(s, 2.7, 4.5) * (1 - part(s, 4.55, 5.35)); exit.material.fog = false; if (out) { exit.position.set(0, 1.7, -10); exit.scale.setScalar(70 - 40 * part(s, 4.55, 5.35)); } else { exit.position.set(0, 0, -60 + 25 * run); exit.scale.setScalar(4 + 46 * part(s, 3.2, 4.55)); }
    if (!out) { const push = part(s, 1.55, 2.75); eye.set(Math.sin(s * 0.9) * 0.16 * (1 - push), 0.05 * (1 - push), 4.5 - s * 0.16 - push * 6.4 - run * 2); look.set(0, 0, eye.z - 6); }
    else { const a = part(s, land - 0.9, HOME), b = part(s, land - 0.3, HOME); const far = room(); eye.set(Math.sin((1 - a) * 1.1) * 6, 0.1 + (REST.eye.y * (0.7 + 0.3 * far) - 0.1) * b, 38 - (38 - REST.eye.z * far) * a); look.set(0, 0.9 + (REST.look.y - 0.9) * b, 0); if (settled || s >= HOME) { eye.x += Math.sin(t * 0.11) * 0.35 * gentle; eye.y += Math.sin(t * 0.17) * 0.12 * gentle; } }
    // flying to a screen, or back from one
    if (fly) { fly.t += dt; const k = ease(fly.t / fly.for); fly.s.at.getWorldPosition(P); fly.s.mesh.getWorldDirection(Q); eye.lerp(Q.multiplyScalar(2.6).add(P), k); look.lerp(P, k); if (fly.t >= fly.for) { const f = fly; fly = null; f.then(); away = 1; } }
    else if (away > 0.001) { away = Math.max(0, away - dt * 1.6); eye.multiplyScalar(1 - 0.22 * ease(away)); }
    cam.position.copy(eye); cam.lookAt(look); frame(out ? part(s, 5, HOME) : 0);
    // the sea and what crosses it
    const u = seaMat.uniforms; u.t.value = t; u.l.value = lvl; u.up.value = part(s, land - 0.2, 5.4); u.c.value.copy(colour); for (const p of pulse) p.z += dt; dawn.material.opacity = 0.75 + lvl * 0.25; dust.rotation.y = t * 0.012;
    if (mood === "speaking" && !slow) { say0 += dt; if (say0 > 0.55) { say0 = 0; ripple(0, 0, 0x3fc6ea, 0.35 + lvl * 0.4); } }
    // the screens: unfold from him, then turn slowly around him, never facing backwards
    if (out) {
      if (!held && !fly) spin += dt * 0.052 * gentle * (over ? 0 : 1);
      screens.forEach((q, i) => {
        const o = intro || s < HOME ? part(s, 5.35 + (i % 14) * 0.045, 6.75 + (i % 14) * 0.045) : 1, a = q.a + spin * (q.kind === "group" ? 1 : -0.62) - (1 - o) * 1.6, r = q.r * (0.15 + 0.85 * o), z = Math.cos(a) * r, x = Math.sin(a) * r;
        const grp = q.kind === "group", front = (z / q.r + 1) / 2, y = grp ? 2.05 - z * 0.27 : 1.75 + q.y + Math.sin(t * 0.5 + i) * 0.05 - z * 0.1; q.at.position.set(x, HIM.y + (y - HIM.y) * o + (grp ? Math.sin(t * 0.6 + i * 1.7) * 0.05 : 0), z);
        q.at.rotation.set(grp ? 0.04 - front * 0.1 : 0, Math.sin(a) * (0.35 + 0.35 * front) - Math.atan2(x, REST.eye.z - z) * 0.25, 0); q.heat = Math.max(0, q.heat - dt * 0.7); const big = 1 + (over === q ? 0.07 : 0) + q.heat * 0.06; q.big = (q.big || 1) + (big - (q.big || 1)) * Math.min(1, dt * 10); q.at.scale.setScalar(q.big * (0.2 + 0.8 * o));
        const seen = grp ? 1 : 1 - ease((front - 0.42) / 0.16); q.at.visible = o > 0 && seen > 0.01; q.mat.opacity = o * (grp ? 0.7 + 0.28 * front : 0.9 * seen) * (fly && fly.s !== q ? 1 - ease(fly.t / fly.for) : 1); q.mat.color.setScalar(0.62 + 0.38 * front + q.heat * 0.8 + (over === q ? 0.25 : 0)); q.halo.material.opacity = o * seen * (0.07 + q.heat * 0.9); q.at.renderOrder = z;
      });
    }
    for (let i = comets.length - 1; i >= 0; i -= 1) { const c = comets[i]; c.t += dt * 0.95; const here = (k, v) => { const e = ease(k), g = c.home ? 1 - e : e; if (c.s) c.s.at.position && v.copy(c.s.at.position); else v.set(5, 1, 3); v.lerp(HIM, 1 - g); v.y += Math.sin(g * Math.PI) * 1.5; return v; }; here(c.t, c.m.position); c.trail.forEach((m, j) => here(Math.max(0, c.t - (j + 1) * 0.028), m.position)); if (c.t >= 1) { world.remove(c.m, ...c.trail); [c.m, ...c.trail].forEach((m) => m.material.dispose()); comets.splice(i, 1); if (c.s) c.s.heat = 1; if (c.home) { ripple(0, 0, c.c, 1.5); ripple(c.s ? c.s.at.position.x : 0, c.s ? c.s.at.position.z : 0, c.c, 1); } else ripple(c.s ? c.s.at.position.x : 0, c.s ? c.s.at.position.z : 0, c.c, 1.2); } }
    pOut.uniforms.fade.value = Math.max(1 - part(s, 0, 0.5), dim); dim = Math.max(0, dim - dt * 1.8);
    if (!settled && s >= 6.2) { settled = true; onSettle?.(); }
  }
  let gy = 0, say0 = 0, dim = 0; const O = new T.Vector3(), P0 = new T.Color(); let envK = -1;
  const renderer_env = (k) => { if (Math.abs(k - envK) > 0.004) { envK = k; black.envMapIntensity = k; dark.envMapIntensity = k; } };

  // ---- keeping up: fewer pixels first, then less light, then the plain core ------------------------------
  let last = 0, sum = 0, n = 0, skip = false, raf = 0, before = 0, target = 48; const stats = { fps: 0, tier: 0, scale: 1 };
  function watch(ms) {
    if (ms > 250) { sum = n = 0; return; } sum += ms; n += 1; if (sum < 1200) return;
    stats.fps = Math.round((1000 * n) / sum); sum = n = 0; const f = slow && T0 >= HOME ? stats.fps * 2 : stats.fps; if (f >= target) { before = 0; return; }
    // a TV on a 30-a-second cable stays at 30 however little is drawn: give the picture back
    if (before && f >= 27 && f < before * 1.08) { target = 26; scale = stats.scale = 1; tier = stats.tier = 0; size(); return; }
    before = f; if (scale > 0.62) scale *= 0.8; else if (tier < 2) tier = 2; else if (tier < 3) { tier = 3; sg.setDrawRange(0, 34000); } else if (f < 24) { fail("this computer couldn't keep up"); return; } else return;
    stats.tier = tier; stats.scale = scale; size();
  }
  function fail(why) { if (dead) return; stop(); onFail?.(why); }
  function loop(now) {
    if (dead) return; raf = requestAnimationFrame(loop); if (resting || document.hidden) { last = 0; return; }
    if (slow && T0 >= HOME && (skip = !skip)) return;  // his four browsers are up: leave them the graphics card
    const ms = last ? now - last : 16; last = now; step(Math.min(0.05, ms / 1000)); picture(); if (!force) watch(ms);
  }
  function stop() { dead = true; cancelAnimationFrame(raf); ro.disconnect(); removeEventListener("pointermove", move); rt?.dispose(); chain.flat().forEach((x) => x.dispose()); screens.forEach(drop); renderer.dispose(); renderer.forceContextLoss(); }
  canvas.addEventListener("webglcontextlost", (e) => { e.preventDefault(); if (!dead) fail("the graphics card stopped"); });

  // ---- hands ----------------------------------------------------------------------------------------------
  const ray = new T.Raycaster(), at = new T.Vector2();
  function hit(e) { if (T0 < HOME || resting) return null; const b = canvas.getBoundingClientRect(); at.set(((e.clientX - b.left) / b.width) * 2 - 1, 1 - ((e.clientY - b.top) / b.height) * 2); ray.setFromCamera(at, cam); return ray.intersectObjects(screens.filter((s) => s.at.visible).map((s) => s.mesh), false)[0]?.object.userData.s || null; }
  const free = (e) => !e.target.closest("button,input,a,form,ul,nav,select,#lists,#talk,#src");
  function move(e) { over = free(e) ? hit(e) : null; document.documentElement.style.cursor = over ? "pointer" : ""; }
  addEventListener("pointermove", move, { passive: true });
  function press(e) { if (!free(e) || fly) return false; const s = hit(e); if (!s) return false; open(s); return true; }
  function open(s) { over = null; document.documentElement.style.cursor = ""; s.heat = 1; fly = { s, t: 0, for: 0.62, then: () => (s.kind === "group" ? onGroup(s.key) : onPick(s.key)) }; }
  function to(kind, key) { const s = screens.find((q) => q.kind === kind && q.key === key); if (!s || fly || resting || T0 < HOME || !s.at.visible) return false; open(s); return true; }
  const ro = new ResizeObserver(() => size()); ro.observe(canvas); size();
  // Everything is drawn once, unseen, before the opening: a first look at each material would stutter.
  let warmed = false;
  function warm() { if (warmed) return; warmed = true; const hid = []; scene.traverse((o) => { if (!o.visible) { hid.push(o); o.visible = true; } if (o.isMesh || o.isPoints || o.isLine) { o.userData.fc = o.frustumCulled; o.frustumCulled = false; } }); const f = pOut.uniforms.fade; f.value = 1; picture(); for (const o of hid) o.visible = false; scene.traverse((o) => { if ("fc" in o.userData) o.frustumCulled = o.userData.fc; }); }
  if (!clock) raf = requestAnimationFrame(loop);

  return {
    board, press, to, stats, events, sim: step, step(dt) { step(dt); picture(); },
    wake() { warm(); T0 = 0; settled = false; first = first && true; dim = 0; },
    skip() { if (T0 >= HOME) return false; T0 = HOME; dim = 0.9; return true; },
    get gpu() { return gpu; }, get waking() { return T0 < 6.2; },
    mood(m) { mood = m; }, level(v) { real = v; }, hole(b) { hole = b; frame(); },
    rest(on) { if (resting === on) return; resting = on; last = 0; over = null; document.documentElement.style.cursor = ""; if (on) fly = null; else { away = 1; dim = 0.6; } },
    easy(on) { slow = on; }, hold(on) { held = on; }, turn(a) { spin = a; },
    redraw() { screens.forEach(paper); }, stop,
  };
}
