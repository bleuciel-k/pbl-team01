// @ts-check
import {
  OCC_CAST,
  STEP,
  SURF,
  Z,
  bakeOcclusion,
  bakeReflection,
  bakeScene,
  buildPalette,
  createApp,
  createField,
  createLife,
  createRoom,
  createWarp,
  createWind,
  formBevel,
  formFlat,
  formRound,
  hexToLinear,
  inkChain,
  layerStack,
  mixRamps,
  paintSurface,
  paletteBudget,
  patternOf,
  rampFrom,
  registerPalette,
  setFrame,
  shaftFan,
  shapeBlob,
  shapeEllipse,
  shapeOp,
  shapePoly,
  shapeRect,
} from './pixelcore/pixelcore.js';
import { keyLight } from './pixelcore/gfx/lightenv.js';

const W = 480;
const H = 270;
const LOOP_SECONDS = 8;

// Medieval dungeon albedo ramps (mid-tone unlit values; light operators model shade & highlights)
const STONE_FAR = rampFrom([0x16121f, 0x282236, 0x413852], 5);
const STONE_WALL = rampFrom([0x221d2b, 0x3d3549, 0x60546c], 6);
const STONE_FLOOR = rampFrom([0x201b28, 0x393144, 0x5a4e66], 6);
const STONE_PILLAR = rampFrom([0x282230, 0x4a4054, 0x70637d], 6);
const IRON = rampFrom([0x100e16, 0x24222e, 0x454456], 5);
const BANNER_RED = rampFrom([0x360d18, 0x6e1f30, 0xa83649], 5);
const GOLD_TRIM = rampFrom([0x593c14, 0xa67829, 0xe8bd5a], 4);
const FLAME = rampFrom([0xb83a14, 0xf28c28, 0xffd266, 0xfff4c2], 5);
const MOON_GLASS = rampFrom([0x33476b, 0x5c79ab, 0x9ab8e6], 4);

const TORCH_LIGHT_RGB = [1.0, 0.72, 0.4];
const MOON_LIGHT_RGB = [0.45, 0.58, 0.85];

const BANNER_L = { x: 112, y: 60, w: 28, h: 88 };
const BANNER_R = { x: 340, y: 60, w: 28, h: 88 };

const TORCHES = [
  { x: 54, y: 92, layer: 'surface', radius: 138, isMain: true, phase: 0 },
  { x: 425, y: 92, layer: 'surface', radius: 138, isMain: true, phase: 17 },
  { x: 110, y: 98, layer: 'surface', radius: 110, isMain: false, phase: 31 },
  { x: 369, y: 98, layer: 'surface', radius: 110, isMain: false, phase: 47 },
];

const MOOD_PROFILES = {
  title: { torchMul: 1.0, tint: [1.0, 1.0, 1.0], emberAlpha: 0.8 },
  battle: { torchMul: 1.08, tint: [1.0, 0.96, 0.92], emberAlpha: 0.9 },
  dodge: { torchMul: 1.35, tint: [1.18, 0.72, 0.48], emberAlpha: 1.0 },
  win: { torchMul: 1.28, tint: [1.12, 1.06, 0.8], emberAlpha: 0.95 },
  lose: { torchMul: 0.55, tint: [0.82, 0.58, 0.54], emberAlpha: 0.35 },
};

const FLICKER_STEPS = [0.92, 1.0, 1.07, 0.95, 1.04, 0.9];

function makeGothicArch(cx, topY, halfW, archH, bottomY) {
  const rx = halfW * 1.32;
  const ry = archH;
  const leftArc = shapeEllipse(cx - halfW * 0.32, topY + archH, rx, ry);
  const rightArc = shapeEllipse(cx + halfW * 0.32, topY + archH, rx, ry);
  const pointedTop = shapeOp(leftArc, rightArc, 'and');
  const lower = shapeRect(cx - halfW, topY + archH, halfW * 2, Math.max(1, bottomY - (topY + archH)));
  return shapeOp(pointedTop, lower, 'or');
}

export function createDungeonScene() {
  setFrame(W, H);

  const stack = layerStack({
    planes: 2,
    near: 1,
    haze: { color: 0x1b1526, from: 0.18, to: 0.5 },
  });

  const keyPatch = keyLight({
    azimuth: 122,
    elevation: 54,
    color: MOON_LIGHT_RGB,
    intensity: 0.62,
  });

  const baseEnv = {
    ...keyPatch,
    palette: 'dungeon',
    loop: LOOP_SECONDS,
    ambient: {
      near: [0.14, 0.12, 0.19],
      far: [0.16, 0.14, 0.23],
    },
    gi: {
      sky: [0, 0, 0],
      emissiveGain: 2.5,
    },
    bloom: {
      threshold: 0.9,
      intensity: 0.62,
      halo: 0,
    },
    lights: {
      dither: 0.02,
      wobble: 0.18,
    },
    grade: {
      exposure: 1.15,
      contrast: 1.08,
      saturation: 1.06,
      shoulder: 0.68,
      dither: 0.03,
    },
    occlusion: {
      fill: 0.65,
      key: 0.35,
    },
    litClamp: 0.85,
    toe: 0.025,
    fgLight: 0.12,
  };

  const env = stack.apply(baseEnv);

  const baseRamps = [
    STONE_FAR,
    STONE_WALL,
    STONE_FLOOR,
    STONE_PILLAR,
    IRON,
    BANNER_RED,
    GOLD_TRIM,
    FLAME,
    MOON_GLASS,
  ];
  const litRamps = mixRamps(
    [STONE_WALL, STONE_FLOOR, STONE_PILLAR, BANNER_RED],
    [TORCH_LIGHT_RGB, MOON_LIGHT_RGB],
    {
      fill: env.ambient.near,
      steps: 6,
      litClamp: env.litClamp,
      grade: env.grade,
    },
  );
  const paletteSpec = {
    ramps: [...baseRamps, ...litRamps],
    colors: [0x09070d, 0x110d17, 0x1a1524, 0x050408],
  };
  const budget = paletteBudget(paletteSpec);
  const palette = buildPalette(paletteSpec);
  registerPalette('dungeon', palette);

  const zBg2 = stack.planes.find((p) => p.name === 'bg2')?.z ?? 0.84;
  const zBg1 = stack.planes.find((p) => p.name === 'bg1')?.z ?? 0.66;

  const stages = [
    {
      name: 'crypt_far',
      paint(ctx) {
        const L = ctx.layers.bg2;
        if (!L) return;

        // Full stone back wall
        paintSurface(
          L,
          shapeRect(0, 0, W, H),
          formFlat(),
          {
            ramp: STONE_FAR,
            body: 2,
            pattern: patternOf('courses', { cell: [16, 8], jitter: 4, seed: 11 }),
            wear: 0.3,
            occ: 0,
          },
          { z: zBg2 },
        );

        // Deep inner crypt doorway (receding shadow steps)
        const innerArch = makeGothicArch(240, 88, 36, 28, 180);
        paintSurface(
          L,
          innerArch,
          formBevel(innerArch, { width: 6, profile: 'groove', depth: 3 }),
          { ramp: STONE_FAR, body: 0, occ: 0 },
          { z: zBg2 + 0.03 },
        );

        // High barred gothic moonlight window
        const winShape = makeGothicArch(240, 14, 24, 18, 56);
        paintSurface(
          L,
          winShape,
          formFlat(),
          {
            ramp: MOON_GLASS,
            body: 2,
            pattern: patternOf('panels', { cell: [12, 12], seed: 19 }),
            emis: 88,
            occ: 0,
          },
          { z: zBg2 + 0.01 },
        );
        // Wrought-iron window bars
        for (const bx of [227, 239, 251]) {
          paintSurface(
            L,
            shapeOp(winShape, shapeRect(bx, 14, 2, 42), 'and'),
            formFlat(),
            { ramp: IRON, body: 1, occ: 0 },
            { z: zBg2 - 0.01 },
          );
        }
        for (const by of [32, 44]) {
          paintSurface(
            L,
            shapeOp(winShape, shapeRect(216, by, 48, 2), 'and'),
            formFlat(),
            { ramp: IRON, body: 1, occ: 0 },
            { z: zBg2 - 0.01 },
          );
        }
      },
    },
    {
      name: 'gallery_mid',
      paint(ctx) {
        const L = ctx.layers.bg1;
        if (!L) return;

        const archVoid = makeGothicArch(240, 56, 74, 48, 184);
        const archOuter = makeGothicArch(240, 44, 86, 56, 184);
        const archRing = shapeOp(archOuter, archVoid, 'sub');
        const midWall = shapeOp(shapeRect(0, 0, W, 184), archVoid, 'sub');

        // Mid stone wall surrounding the gothic archway
        paintSurface(
          L,
          midWall,
          formFlat(),
          {
            ramp: STONE_WALL,
            body: 2,
            pattern: patternOf('courses', { cell: [18, 9], jitter: 4, seed: 23 }),
            wear: 0.35,
            occ: 0,
          },
          { z: zBg1 },
        );

        // Bevelled stone arch voussoirs
        paintSurface(
          L,
          archRing,
          formBevel(archRing, { width: 5, profile: 'round', depth: 3 }),
          {
            ramp: STONE_PILLAR,
            body: 3,
            pattern: patternOf('courses', { cell: [10, 8], jitter: 2, seed: 29 }),
            wear: 0.25,
            occ: 0,
          },
          { z: zBg1 - 0.02 },
        );

        // Partially lowered wrought-iron portcullis gate inside upper arch
        const gateArea = shapeOp(archVoid, shapeRect(166, 56, 148, 60), 'and');
        for (let gx = 178; gx <= 302; gx += 15) {
          const bar = shapeOp(gateArea, shapeRect(gx, 56, 3, 56), 'and');
          paintSurface(
            L,
            bar,
            formFlat(),
            { ramp: IRON, body: 2, occ: 0, light: { gloss: 0.25 } },
            { z: zBg1 + 0.01 },
          );
          // Pointed iron spike at bottom of each bar
          const spike = shapeOp(
            archVoid,
            shapePoly([gx, 112, gx + 3, 112, gx + 1, 118]),
            'and',
          );
          paintSurface(
            L,
            spike,
            formFlat(),
            { ramp: IRON, body: 3, occ: 0, light: { gloss: 0.3 } },
            { z: zBg1 + 0.01 },
          );
        }
        for (const gy of [82, 102]) {
          paintSurface(
            L,
            shapeOp(gateArea, shapeRect(166, gy, 148, 3), 'and'),
            formFlat(),
            { ramp: IRON, body: 1, occ: 0, light: { gloss: 0.22 } },
            { z: zBg1 + 0.005 },
          );
        }

        // Two crimson & gold swallowtail heraldic banners
        for (const b of [BANNER_L, BANNER_R]) {
          const cx = b.x + (b.w >> 1);
          const bot = b.y + b.h;
          const bannerShape = shapePoly([
            b.x,
            b.y + 4,
            b.x + b.w,
            b.y + 4,
            b.x + b.w,
            bot,
            cx,
            bot - 14,
            b.x,
            bot,
          ]);
          paintSurface(
            L,
            bannerShape,
            formFlat(),
            {
              ramp: BANNER_RED,
              body: 2,
              pattern: patternOf('weave', { cell: [4, 4], seed: 31 }),
              wear: 0.18,
              occ: 0,
            },
            { z: zBg1 - 0.03 },
          );
          // Gold trim bar & central diamond crest
          paintSurface(
            L,
            shapeRect(b.x + 2, b.y + 10, b.w - 4, 3),
            formFlat(),
            { ramp: GOLD_TRIM, body: 2, occ: 0, light: { gloss: 0.3 } },
            { z: zBg1 - 0.035 },
          );
          paintSurface(
            L,
            shapePoly([cx, b.y + 28, cx + 6, b.y + 38, cx, b.y + 48, cx - 6, b.y + 38]),
            formFlat(),
            { ramp: GOLD_TRIM, body: 2, occ: 0, light: { gloss: 0.35 } },
            { z: zBg1 - 0.035 },
          );
          // Iron mounting rod
          paintSurface(
            L,
            shapeRect(b.x - 3, b.y + 2, b.w + 6, 3),
            formFlat(),
            { ramp: IRON, body: 2, occ: 0 },
            { z: zBg1 - 0.04 },
          );
        }

        bakeOcclusion(L, { reach: 4, gap: 3, contact: 0.85, crevice: 0.6 });
      },
    },
    {
      name: 'hall_play',
      paint(ctx) {
        const P = ctx.layers.surface;
        if (!P) return;

        // One-point perspective dungeon chamber (open back revealing bg1/bg2 archway)
        const room = createRoom({
          view: [W, H],
          back: [104, 44, 376, 174],
          vp: [240, 114],
          focal: 340,
          backWall: false,
        });

        // Receding left & right stone walls
        for (const surf of [SURF.LEFT, SURF.RIGHT]) {
          paintSurface(
            P,
            room.shape(surf),
            room.form(surf, { yaw: 56 }),
            {
              ramp: STONE_WALL,
              body: 2,
              pattern: patternOf('courses', { cell: [22, 11], jitter: 4, seed: 37 }),
              wear: 0.35,
              occ: 0,
            },
            { z: Z.WALL },
          );
        }

        // Vaulted stone ceiling + two transverse arch ribs
        paintSurface(
          P,
          room.shape(SURF.CEIL),
          room.form(SURF.CEIL, { pitch: 58 }),
          {
            ramp: STONE_FAR,
            body: 3,
            pattern: patternOf('courses', { cell: [20, 10], jitter: 3, seed: 41 }),
            wear: 0.3,
            occ: 0,
          },
          { z: Z.WALL },
        );
        for (const [ry, rh] of [
          [12, 8],
          [32, 6],
        ]) {
          const rib = shapeOp(room.shape(SURF.CEIL), shapeRect(0, ry, W, rh), 'and');
          paintSurface(
            P,
            rib,
            formBevel(rib, { width: 2, profile: 'bevel', depth: 2 }),
            { ramp: STONE_PILLAR, body: 2, occ: 0 },
            { z: Z.WALL - 0.02 },
          );
        }

        // Receding flagstone floor
        paintSurface(
          P,
          room.shape(SURF.FLOOR),
          room.form(SURF.FLOOR, { pitch: 64 }),
          {
            ramp: STONE_FLOOR,
            body: 2,
            pattern: patternOf('tiles', { cell: [26, 22], jitter: 4, seed: 47 }),
            wear: 0.32,
            occ: 0,
            light: { gloss: 0.14 },
          },
          { z: Z.SURFACE },
        );

        // Raised stone dais step in front of the archway
        const dais = shapeRect(136, 170, 208, 11);
        paintSurface(
          P,
          dais,
          formBevel(dais, { width: 3, profile: 'bevel', depth: 2 }),
          {
            ramp: STONE_PILLAR,
            body: 2,
            pattern: patternOf('courses', { cell: [20, 6], jitter: 3, seed: 51 }),
            occ: 0,
          },
          { z: Z.SURFACE - 0.015 },
        );

        // Damp reflective dungeon water puddle on the flagstone floor
        const puddle = shapeBlob(240, 214, 92, 16, { amp: 0.28, lobes: 6, seed: 53 });
        paintSurface(
          P,
          puddle,
          formFlat(),
          {
            ramp: STONE_FAR,
            body: 0,
            occ: 0,
            light: { reflect: 0.58, gloss: 0.42, receive: 0.35 },
          },
          { z: Z.SURFACE - 0.005 },
        );
        if (ctx.layers.bg1) {
          bakeReflection(P, ctx.layers.bg1, {
            line: 174,
            x: 130,
            y: 194,
            w: 220,
            h: 44,
            stretch: 2.1,
            gap: 0.35,
            jitter: 2,
            onMat: true,
            seed: 59,
          });
        }

        // 4 heavy cylindrical carved dungeon pillars (mid pair + near framing pair)
        const pillars = [
          { box: [88, 30, 32, 158], z: Z.PROP },
          { box: [360, 30, 32, 158], z: Z.PROP },
          { box: [6, 0, 48, 250], z: Z.ACTOR },
          { box: [426, 0, 48, 250], z: Z.ACTOR },
        ];
        for (let i = 0; i < pillars.length; i++) {
          const [px, py, pw, ph] = pillars[i].box;
          const pz = pillars[i].z;
          const shaft = shapeRect(px, py + 10, pw, ph - 22);
          paintSurface(
            P,
            shaft,
            formRound({
              of: 'cylinder',
              box: [px, py + 10, pw, ph - 22],
              bands: 5,
              light: [-0.55, -0.75],
            }),
            {
              ramp: STONE_PILLAR,
              body: 2,
              pattern: patternOf('courses', { cell: [14, 10], jitter: 3, seed: 61 + i }),
              wear: 0.28,
              occ: OCC_CAST,
            },
            { z: pz },
          );
          // Carved stone capital & stepped plinth base
          const cap = shapeRect(px - 3, py, pw + 6, 12);
          paintSurface(
            P,
            cap,
            formBevel(cap, { width: 3, profile: 'bevel', depth: 2 }),
            { ramp: STONE_PILLAR, body: 3, occ: OCC_CAST },
            { z: pz - 0.01 },
          );
          const base = shapeRect(px - 4, py + ph - 14, pw + 8, 14);
          paintSurface(
            P,
            base,
            formBevel(base, { width: 3, profile: 'bevel', depth: 2 }),
            { ramp: STONE_PILLAR, body: 2, occ: OCC_CAST },
            { z: pz - 0.01 },
          );
        }

        // Hanging wrought-iron dungeon chains from ceiling ribs
        inkChain(P, 134, 14, 134, 62, {
          inks: [IRON[0], IRON[2], IRON[4]],
          link: 6,
          width: 4,
          light: -1,
        });
        inkChain(P, 346, 14, 346, 56, {
          inks: [IRON[0], IRON[2], IRON[4]],
          link: 6,
          width: 4,
          light: -1,
        });

        // 4 wrought-iron wall torch sconces on inner faces of pillars
        for (const t of TORCHES) {
          const leftSide = t.x < W / 2;
          const armX = leftSide ? t.x - 9 : t.x + 1;
          paintSurface(
            P,
            shapeRect(armX, t.y + 4, 8, 3),
            formFlat(),
            { ramp: IRON, body: 2, occ: 0 },
            { z: Z.PROP - 0.02 },
          );
          paintSurface(
            P,
            shapeRect(t.x - 4, t.y + 1, 8, 5),
            formFlat(),
            { ramp: IRON, body: 3, occ: 0 },
            { z: Z.PROP - 0.025 },
          );
          // Glowing coal bed
          paintSurface(
            P,
            shapeRect(t.x - 3, t.y - 1, 6, 3),
            formFlat(),
            { ramp: FLAME, body: 2, emis: 115, occ: 0 },
            { z: Z.PROP - 0.03 },
          );
        }

        bakeOcclusion(P, { reach: 4, gap: 4, contact: 0.9, crevice: 0.65 });
      },
    },
    {
      name: 'arch_fore',
      paint(ctx) {
        const F = ctx.layers.fore;
        if (!F) return;
        const leftCorner = shapePoly([0, 0, 84, 0, 56, 18, 12, 54, 0, 74]);
        const rightCorner = shapePoly([W, 0, W - 84, 0, W - 56, 18, W - 12, 54, W, 74]);
        for (const c of [leftCorner, rightCorner]) {
          paintSurface(
            F,
            c,
            formFlat(),
            { ramp: STONE_FAR, body: 0, occ: 0, light: { unlit: true } },
            { z: 0.2 },
          );
        }
      },
    },
  ];

  const lights = TORCHES.map((t, i) => ({
    name: `torch${i + 1}`,
    x: t.x,
    y: t.y - 4,
    baseY: t.y - 4,
    radius: t.isMain ? 165 : 132,
    baseColor: TORCH_LIGHT_RGB,
    color: [...TORCH_LIGHT_RGB],
    kind: 'point',
    intensity: t.isMain ? 1.45 : 1.05,
    baseIntensity: t.isMain ? 1.45 : 1.05,
    isTorch: true,
  }));

  lights.push({
    name: 'moon_grate',
    x: 240,
    y: 36,
    baseY: 36,
    radius: 130,
    baseColor: MOON_LIGHT_RGB,
    color: [...MOON_LIGHT_RGB],
    kind: 'point',
    soft: true,
    intensity: 0.42,
    baseIntensity: 0.42,
    isTorch: false,
  });

  // Precompute moonlight dust shaft fan from high barred window
  const shaftOut = new Float32Array(3 * 6);
  shaftFan(shaftOut, { x: 222, y: 38, w: 36, h: 24 }, [180, -110], 155, 3, {
    along: 'h',
    spread: 1.7,
    fill: 0.45,
  });

  return { W, H, stack, env, stages, lights, budget, shaftOut };
}

async function initDungeonBackdrop() {
  if (typeof document === 'undefined') return;
  const canvas = /** @type {HTMLCanvasElement | null} */ (
    document.getElementById('dungeon-bg-canvas')
  );
  if (!canvas) return;
  canvas.width = W;
  canvas.height = H;

  let currentMood = 'title';
  if (typeof window !== 'undefined') {
    window.DungeonBg = {
      setMood(mood) {
        if (MOOD_PROFILES[mood]) {
          currentMood = mood;
        }
      },
    };
  }

  try {
    const { stack, env, stages, lights, shaftOut } = createDungeonScene();
    let life = null;
    let tick = 0;

    const scene = (app) => ({
      camera: { x: 0, y: 0 },
      enter() {
        const baked = bakeScene({
          layers: stack.layers,
          stages,
          view: [W, H],
          size: [W, H],
          seed: 77,
        });
        app.renderer.setEnvironment(env);
        app.renderer.preloadPalette('dungeon');
        app.setLayers(baked);

        const wind = createWind({ x: 8, gust: 12, seed: 77, loop: LOOP_SECONDS });
        life = createLife({
          wind,
          events: app.events,
          view: [W, H],
          seed: 77,
          loop: LOOP_SECONDS,
          layers: stack,
        });
        const air = life.add(createField('wind', { amp: 2.5 }));
        const bg1Layer = baked.buffers.bg1;
        const bg1Plane = stack.planes.find((p) => p.name === 'bg1');
        if (bg1Layer && bg1Plane) {
          for (const b of [BANNER_L, BANNER_R]) {
            life.add(
              createWarp({
                layer: bg1Layer,
                name: 'bg1',
                plane: bg1Plane,
                x: b.x,
                y: b.y,
                w: b.w,
                h: b.h,
                field: air,
                pin: 'top',
                amp: 2,
              }),
            );
          }
        }
        life.update(0, { x: 0, y: 0 });
        if (typeof window !== 'undefined') {
          window.__dungeonReady = true;
        }
      },
      update() {
        tick++;
        if (life) life.update(STEP, { x: 0, y: 0 });
        const profile = MOOD_PROFILES[currentMood] || MOOD_PROFILES.title;
        for (let i = 0; i < lights.length; i++) {
          const l = lights[i];
          if (!l.isTorch) continue;
          const stepIdx = Math.floor((tick + i * 5) / 8) % FLICKER_STEPS.length;
          const flicker = FLICKER_STEPS[stepIdx];
          l.y = l.baseY + ((Math.floor((tick + i * 3) / 10) % 3) - 1);
          l.intensity = l.baseIntensity * flicker * profile.torchMul;
          l.color = [
            l.baseColor[0] * profile.tint[0],
            l.baseColor[1] * profile.tint[1],
            l.baseColor[2] * profile.tint[2],
          ];
        }
      },
      render(r) {
        if (life) {
          life.draw(r.batch, 0, r.camera);
          life.draw(r.batch, 1);
          life.drawFx(r.fx);
          life.lights(r);
        }
        for (const l of lights) r.addLight(l);

        // Soft diagonal moonlight dust shafts from barred window
        r.fx.style({ blend: 'add', lit: false });
        r.fx.veilStyle({ levels: 2, cell: [12, 32], dither: 0.25, edge: 0.55 });
        for (let k = 0; k < 3; k++) {
          const idx = k * 6;
          r.fx.plume(
            shaftOut[idx],
            shaftOut[idx + 1],
            shaftOut[idx + 2],
            shaftOut[idx + 3],
            shaftOut[idx + 4],
            shaftOut[idx + 5],
            0x7aa0e0,
            0.075,
          );
        }

        // Animated stepped pixel flames & rising embers at all 4 torches
        const profile = MOOD_PROFILES[currentMood] || MOOD_PROFILES.title;
        r.fx.style({ blend: 'add', lit: false });
        for (let tIdx = 0; tIdx < TORCHES.length; tIdx++) {
          const t = TORCHES[tIdx];
          const fStep = Math.floor((tick + t.phase) / 10) % 4;
          const sway = fStep === 1 ? -1 : fStep === 3 ? 1 : 0;
          const tipH = fStep % 2 === 0 ? 7 : 9;
          r.fx.rect(t.x - 3, t.y - 5, 6, 5, 0xf28c28, 0.95);
          r.fx.rect(t.x - 2 + sway, t.y - tipH, 4, tipH - 2, 0xffd266, 0.95);
          r.fx.rect(t.x - 1, t.y - 4, 2, 3, 0xfff4c2, 1.0);

          for (let e = 0; e < 3; e++) {
            const age = Math.floor((tick + t.phase + e * 24) / 3) % 24;
            const px = t.x + ((age % 4) - 1) * (e % 2 === 0 ? 1 : -1);
            const py = t.y - 6 - age;
            const col = e === 0 ? 0xffd266 : 0xf28c28;
            r.fx.point(px, py, age < 12 ? 2 : 1, col, profile.emberAlpha * (1 - age / 24));
          }
        }
      },
    });

    const app = await createApp({
      canvas,
      width: W,
      height: H,
      seed: 77,
      rendererOptions: { depth: stack.depth, autoResize: false },
      scenes: { main: scene },
      initial: 'main',
    });
    app.start();
  } catch (err) {
    console.warn('DungeonBg fallback:', err);
  }
}

initDungeonBackdrop();
