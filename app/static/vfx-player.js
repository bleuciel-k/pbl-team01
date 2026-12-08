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
    const stageRect = stage.getBoundingClientRect();
    const targetRect = targetEl.getBoundingClientRect();

    const defaultScale =
      effectName === "heavy-cleave"
        ? 1.75
        : effectName === "heal" || effectName === "spell-charge" || effectName === "shield-block"
          ? 1.55
          : 1.35;
    const scale = options.scale || defaultScale;
    const drawW = Math.round(fw * scale);
    const drawH = Math.round(fh * scale);

    const canvas = document.createElement("canvas");
    canvas.width = fw;
    canvas.height = fh;
    canvas.className = "vfx-overlay-canvas";
    canvas.style.width = `${drawW}px`;
    canvas.style.height = `${drawH}px`;
    const isHit = options.hit !== false;
    if (!isHit) {
      canvas.style.opacity = "0.55";
    }

    const centerX = targetRect.left - stageRect.left + targetRect.width / 2;
    const centerY = targetRect.top - stageRect.top + targetRect.height * (options.yRatio ?? 0.45);
    canvas.style.left = `${Math.round(centerX - drawW / 2)}px`;
    canvas.style.top = `${Math.round(centerY - drawH / 2)}px`;

    stage.appendChild(canvas);
    const ctx = canvas.getContext("2d");
    if (ctx) {
      ctx.imageSmoothingEnabled = false;
    }

    if (
      isHit &&
      (effectName === "sword-slash" ||
        effectName === "heavy-cleave" ||
        effectName === "blunt-hit" ||
        effectName === "arcane-missiles")
    ) {
      targetEl.classList.add("vfx-hit-flash");
      setTimeout(() => targetEl.classList.remove("vfx-hit-flash"), 260);
    } else if (effectName === "shield-block") {
      stage.classList.add("vfx-guard-flash");
      setTimeout(() => stage.classList.remove("vfx-guard-flash"), 320);
    } else if (effectName === "heal") {
      stage.classList.add("vfx-heal-flash");
      setTimeout(() => stage.classList.remove("vfx-heal-flash"), 360);
    } else if (effectName === "spell-charge") {
      stage.classList.add("vfx-charge-flash");
      setTimeout(() => stage.classList.remove("vfx-charge-flash"), 360);
    }

    let idx = 0;
    let frameStart = performance.now();

    function step(now) {
      if (!canvas.isConnected) return;
      const f = data.frames[idx];
      const dur = Math.max(24, Number(f.duration || 40));
      if (ctx) {
        ctx.clearRect(0, 0, fw, fh);
        const r = f.frame;
        const sx = (f.spriteSourceSize && f.spriteSourceSize.x) || 0;
        const sy = (f.spriteSourceSize && f.spriteSourceSize.y) || 0;
        ctx.drawImage(data.img, r.x, r.y, r.w, r.h, sx, sy, r.w, r.h);
      }
      if (now - frameStart >= dur) {
        idx += 1;
        frameStart = now;
      }
      if (idx < data.frames.length) {
        requestAnimationFrame(step);
      } else {
        canvas.remove();
      }
    }

    requestAnimationFrame(step);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", preloadAll);
  } else {
    preloadAll();
  }

  window.VfxPlayer = { EFFECTS, play, preloadAll };
})();
