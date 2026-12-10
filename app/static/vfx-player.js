(() => {
  const EFFECTS = [
    "sword-slash",
    "heavy-cleave",
    "blunt-hit",
    "shield-block",
    "arcane-missiles",
    "spell-charge",
    "heal",
  ];
  const cache = new Map();

  const PARTICLE_PALETTES = {
    "sword-slash": ["#fff8e1", "#ffd54f", "#ff8f00", "#e0e0e0"],
    "heavy-cleave": ["#ffffff", "#ffeb3b", "#ff5722", "#d50000"],
    "blunt-hit": ["#fff3e0", "#ffb74d", "#ff7043", "#8d6e63"],
    "arcane-missiles": ["#e0f7fa", "#80deea", "#b388ff", "#7c4dff"],
    heal: ["#e8f5e9", "#a5d6a7", "#69f0ae", "#00e676"],
    "spell-charge": ["#f3e5f5", "#ce93d8", "#ab47bc", "#ffd54f"],
    "shield-block": ["#fff8e1", "#ffe082", "#b0bec5", "#ffffff"],
  };

  function loadEffect(name) {
    if (cache.has(name)) return cache.get(name);
    const promise = (async () => {
      try {
        const resp = await fetch(`/static/vfx/${name}.json`, { cache: "force-cache" });
        if (!resp.ok) return null;
        const meta = await resp.json();
        const img = new Image();
        img.src = `/static/vfx/${name}.png`;
        await new Promise((resolve, reject) => {
          img.onload = resolve;
          img.onerror = reject;
        });
        return { img, frames: Array.isArray(meta.frames) ? meta.frames : [] };
      } catch (_) {
        return null;
      }
    })();
    cache.set(name, promise);
    return promise;
  }

  function preloadAll() {
    EFFECTS.forEach((name) => {
      loadEffect(name);
    });
  }

  function triggerTransientClass(el, className, durationMs) {
    if (!el || !el.isConnected) return;
    el.classList.remove(className);
    void el.offsetWidth;
    el.classList.add(className);
    setTimeout(() => {
      if (el.isConnected) el.classList.remove(className);
    }, durationMs);
  }

  function spawnImpactFlare(stage, centerX, centerY, isHeavy) {
    const flare = document.createElement("div");
    flare.className = `vfx-impact-flare${isHeavy ? " heavy" : ""}`;
    flare.style.left = `${Math.round(centerX)}px`;
    flare.style.top = `${Math.round(centerY)}px`;
    stage.appendChild(flare);
    setTimeout(() => flare.remove(), isHeavy ? 280 : 210);
  }

  function spawnShockwaveRing(stage, centerX, centerY, isHeavy) {
    const ring = document.createElement("div");
    ring.className = `vfx-shockwave-ring${isHeavy ? " heavy" : ""}`;
    ring.style.left = `${Math.round(centerX)}px`;
    ring.style.top = `${Math.round(centerY)}px`;
    stage.appendChild(ring);
    setTimeout(() => ring.remove(), isHeavy ? 420 : 320);
  }

  function spawnDamagePopup(stage, centerX, centerY, options) {
    const { hit, damage, heal, heavy, killed } = options;
    let text = "";
    let cls = "vfx-damage-popup";

    if (heal > 0) {
      text = `+${heal}`;
      cls += " heal";
    } else if (!hit) {
      text = "MISS";
      cls += " miss";
    } else if (damage > 0) {
      text = `-${damage}`;
      if (heavy) cls += " heavy";
      if (killed) cls += " lethal";
    } else {
      return;
    }

    const popup = document.createElement("div");
    popup.className = cls;
    popup.textContent = text;
    const jitterX = Math.round((Math.random() - 0.5) * 20);
    popup.style.left = `${Math.round(centerX + jitterX)}px`;
    popup.style.top = `${Math.round(centerY - 14)}px`;
    stage.appendChild(popup);
    setTimeout(() => popup.remove(), 1500);
  }

  function spawnAfterimages(stage, stageRect, targetEl, isHeavy, hitstopMs) {
    const spriteImg = targetEl.querySelector(".enemy-img");
    if (!spriteImg || !spriteImg.complete || !spriteImg.naturalWidth) return;
    const imgRect = spriteImg.getBoundingClientRect();
    if (!imgRect.width || !imgRect.height) return;

    const baseLeft = imgRect.left - stageRect.left;
    const baseTop = imgRect.top - stageRect.top;
    const dx = isHeavy ? 28 : 19;
    const dy = isHeavy ? -11 : -7;

    [0.35, 0.7, 1.0].forEach((ratio, idx) => {
      setTimeout(() => {
        if (!stage.isConnected) return;
        const ghost = document.createElement("img");
        ghost.src = spriteImg.src;
        ghost.alt = "";
        ghost.className = "vfx-afterimage";
        ghost.style.left = `${Math.round(baseLeft + dx * ratio)}px`;
        ghost.style.top = `${Math.round(baseTop + dy * ratio)}px`;
        ghost.style.width = `${Math.round(imgRect.width)}px`;
        ghost.style.height = `${Math.round(imgRect.height)}px`;
        ghost.style.opacity = String(0.62 - idx * 0.14);
        stage.appendChild(ghost);
        setTimeout(() => ghost.remove(), 340);
      }, hitstopMs + idx * 34);
    });
  }

  function animateKnockbackSquash(targetEl, isHeavy, hitstopMs) {
    const wrap = targetEl.querySelector(".enemy-sprite-wrap") || targetEl;
    if (!wrap || typeof wrap.animate !== "function") return;
    const kx = isHeavy ? 46 : 34;
    const ky = isHeavy ? -22 : -16;
    const totalMs = hitstopMs + (isHeavy ? 450 : 350);
    const hitRatio = Math.min(0.45, hitstopMs / totalMs);

    wrap.animate(
      [
        { transform: "translate(0px, 0px) scale(1, 1)" },
        {
          transform: `translate(${Math.round(kx * 0.45)}px, ${Math.round(ky * 0.4)}px) scale(1.36, 0.68)`,
          offset: Math.max(0.06, hitRatio * 0.5),
        },
        {
          transform: `translate(${kx}px, ${ky}px) scale(1.22, 0.78)`,
          offset: Math.max(0.14, hitRatio),
        },
        {
          transform: `translate(${Math.round(kx * 0.5)}px, ${Math.round(ky * 0.18)}px) scale(0.86, 1.15)`,
          offset: Math.min(0.75, hitRatio + 0.28),
        },
        { transform: "translate(0px, 0px) scale(1, 1)" },
      ],
      {
        duration: totalMs,
        easing: "cubic-bezier(0.22, 1, 0.36, 1)",
      }
    );
  }

  function createParticles(effectName, centerX, centerY, count, isHeavy) {
    const palette = PARTICLE_PALETTES[effectName] || PARTICLE_PALETTES["sword-slash"];
    const particles = [];
    for (let i = 0; i < count; i += 1) {
      const angle = Math.random() * Math.PI * 2;
      const speed = (isHeavy ? 140 : 95) + Math.random() * (isHeavy ? 210 : 145);
      const size = (isHeavy ? 4 : 3) + Math.floor(Math.random() * 4);
      particles.push({
        x: centerX + (Math.random() - 0.5) * 14,
        y: centerY + (Math.random() - 0.5) * 14,
        vx: Math.cos(angle) * speed + (isHeavy ? 45 : 22),
        vy: Math.sin(angle) * speed - 65,
        size,
        color: palette[i % palette.length],
        life: 0,
        maxLife: 0.42 + Math.random() * 0.34,
      });
    }
    return particles;
  }

  async function play(effectName, targetEl, options = {}) {
    if (!targetEl || !EFFECTS.includes(effectName)) return;
    const delayMs = Math.max(0, Number(options.delayMs || 0));
    if (delayMs > 0) {
      await new Promise((resolve) => setTimeout(resolve, delayMs));
    }

    const data = await loadEffect(effectName);
    if (!data || !data.frames.length || !targetEl.isConnected) return;

    const first = data.frames[0];
    const fw = (first.sourceSize && first.sourceSize.w) || first.frame.w;
    const fh = (first.sourceSize && first.sourceSize.h) || first.frame.h;

    const stage = document.getElementById("region-game") || document.body;
    const arena = document.getElementById("enemy-arena");
    const stageRect = stage.getBoundingClientRect();
    const targetRect = targetEl.getBoundingClientRect();

    const defaultScale = effectName === "heavy-cleave" ? 6.3 : 2.55;
    const scale = options.scale || defaultScale;
    const drawW = Math.round(fw * scale);
    const drawH = Math.round(fh * scale);

    const isHit = options.hit !== false;
    const isEnemyAttack =
      effectName === "sword-slash" ||
      effectName === "heavy-cleave" ||
      effectName === "blunt-hit" ||
      effectName === "arcane-missiles";
    const isHeavy = Boolean(options.heavy || options.killed || effectName === "heavy-cleave");
    const damage = Number(options.damage || 0);
    const heal = Number(options.heal || 0);

    const canvas = document.createElement("canvas");
    canvas.width = fw;
    canvas.height = fh;
    canvas.className = "vfx-overlay-canvas";
    canvas.style.width = `${drawW}px`;
    canvas.style.height = `${drawH}px`;
    if (!isHit) {
      canvas.style.opacity = "0.55";
    }

    const centerX = targetRect.left - stageRect.left + targetRect.width / 2;
    const centerY = targetRect.top - stageRect.top + targetRect.height * (options.yRatio ?? 0.42);
    canvas.style.left = `${Math.round(centerX - drawW / 2)}px`;
    canvas.style.top = `${Math.round(centerY - drawH / 2)}px`;
    stage.appendChild(canvas);

    const ctx = canvas.getContext("2d");
    if (ctx) ctx.imageSmoothingEnabled = false;

    const particleCanvas = document.createElement("canvas");
    particleCanvas.width = Math.max(1, Math.round(stageRect.width));
    particleCanvas.height = Math.max(1, Math.round(stageRect.height));
    particleCanvas.className = "vfx-particle-canvas";
    stage.appendChild(particleCanvas);
    const pCtx = particleCanvas.getContext("2d");
    if (pCtx) pCtx.imageSmoothingEnabled = false;

    let hitstopMs = 0;
    let slowDurationMs = 0;
    let slowScale = 1.0;
    let particles = [];

    if (isEnemyAttack && isHit && targetEl.classList.contains("enemy-card")) {
      hitstopMs = isHeavy ? 140 : 90;
      slowDurationMs = isHeavy ? 320 : 230;
      slowScale = isHeavy ? 0.26 : 0.36;

      triggerTransientClass(targetEl, "vfx-hit-flash", hitstopMs + 65);
      triggerTransientClass(targetEl, isHeavy ? "vfx-enemy-shake-heavy" : "vfx-enemy-shake", hitstopMs + 300);
      triggerTransientClass(targetEl, isHeavy ? "vfx-zoom-punch-heavy" : "vfx-zoom-punch", hitstopMs + 320);
      triggerTransientClass(stage, isHeavy ? "vfx-stage-shake-heavy" : "vfx-stage-shake", hitstopMs + 240);
      spawnImpactFlare(stage, centerX, centerY, isHeavy);
      spawnShockwaveRing(stage, centerX, centerY, isHeavy);
      animateKnockbackSquash(targetEl, isHeavy, hitstopMs);
      spawnAfterimages(stage, stageRect, targetEl, isHeavy, hitstopMs);
      particles = createParticles(effectName, centerX, centerY, isHeavy ? 36 : 24, isHeavy);
      spawnDamagePopup(stage, centerX, centerY - 34, {
        hit: true,
        damage,
        heal: 0,
        heavy: isHeavy,
        killed: Boolean(options.killed),
      });
    } else if (isEnemyAttack && !isHit && targetEl.classList.contains("enemy-card")) {
      spawnDamagePopup(stage, centerX, centerY - 20, { hit: false, damage: 0, heal: 0 });
    } else if (effectName === "shield-block") {
      triggerTransientClass(stage, "vfx-guard-flash", 340);
      particles = createParticles("shield-block", centerX, centerY, 12, false);
    } else if (effectName === "heal") {
      triggerTransientClass(stage, "vfx-heal-flash", 380);
      particles = createParticles("heal", centerX, centerY, 18, false);
      if (heal > 0) {
        spawnDamagePopup(stage, centerX, centerY - 28, { hit: true, damage: 0, heal });
      }
    } else if (effectName === "spell-charge") {
      triggerTransientClass(stage, "vfx-charge-flash", 380);
      particles = createParticles("spell-charge", centerX, centerY, 16, false);
    } else if (effectName === "blunt-hit" && options.targetType === "player") {
      triggerTransientClass(stage, "vfx-stage-shake", 260);
      particles = createParticles("blunt-hit", centerX, centerY, 14, false);
    }

    await new Promise((resolve) => {
      let idx = 0;
      let frameAccMs = 0;
      let elapsedMs = 0;
      let lastNow = performance.now();

      function step(now) {
        if (!canvas.isConnected) {
          particleCanvas.remove();
          resolve();
          return;
        }
        const rawDt = Math.min(50, Math.max(0, now - lastNow));
        lastNow = now;
        elapsedMs += rawDt;

        let timeScale = 1.0;
        if (elapsedMs < hitstopMs) {
          timeScale = 0.0;
        } else if (slowDurationMs > 0 && elapsedMs < hitstopMs + slowDurationMs) {
          const t = (elapsedMs - hitstopMs) / slowDurationMs;
          timeScale = slowScale + (1.0 - slowScale) * (t * t);
        }

        const simDtMs = rawDt * timeScale;
        const simDtSec = simDtMs / 1000;

        if (idx < data.frames.length) {
          const f = data.frames[idx];
          const dur = Math.max(26, Number(f.duration || 42));
          if (ctx) {
            ctx.clearRect(0, 0, fw, fh);
            const r = f.frame;
            const sx = (f.spriteSourceSize && f.spriteSourceSize.x) || 0;
            const sy = (f.spriteSourceSize && f.spriteSourceSize.y) || 0;
            ctx.drawImage(data.img, r.x, r.y, r.w, r.h, sx, sy, r.w, r.h);
          }
          frameAccMs += simDtMs;
          if (frameAccMs >= dur) {
            idx += 1;
            frameAccMs = 0;
          }
        } else if (ctx) {
          ctx.clearRect(0, 0, fw, fh);
        }

        if (pCtx) {
          pCtx.clearRect(0, 0, particleCanvas.width, particleCanvas.height);
          for (let i = particles.length - 1; i >= 0; i -= 1) {
            const p = particles[i];
            if (simDtSec > 0) {
              p.life += simDtSec;
              p.vy += 420 * simDtSec;
              p.vx *= Math.pow(0.96, simDtSec * 60);
              p.x += p.vx * simDtSec;
              p.y += p.vy * simDtSec;
            }
            if (p.life >= p.maxLife) {
              particles.splice(i, 1);
              continue;
            }
            pCtx.globalAlpha = Math.max(0, 1 - p.life / p.maxLife);
            pCtx.fillStyle = p.color;
            pCtx.fillRect(Math.round(p.x - p.size / 2), Math.round(p.y - p.size / 2), p.size, p.size);
          }
          pCtx.globalAlpha = 1;
        }

        if (idx < data.frames.length || particles.length > 0) {
          requestAnimationFrame(step);
        } else {
          canvas.remove();
          particleCanvas.remove();
          resolve();
        }
      }

      requestAnimationFrame(step);
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", preloadAll);
  } else {
    preloadAll();
  }

  window.VfxPlayer = { EFFECTS, play, preloadAll };
})();
