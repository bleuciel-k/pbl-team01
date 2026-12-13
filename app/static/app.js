(() => {
  const POSE_INFO = {
    peace: { name: "vサイン", skill: "一刀両断 (単体100% / MP0)" },
    punch: { name: "グーパンチ", skill: "正拳突き (単体140% / MP0)" },
    gun: { name: "右向き指差し", skill: "マジックショット (全体80% / MP15)" },
    heart: { name: "人差し指と親指交差", skill: "ラブ&ピース (HP+15・毒解除 / MP30)" },
    guard: { name: "手（パー）", skill: "ガードフォーム (DEF1.5倍 / MP10)" },
    phone: { name: "電話して", skill: "力だめ (次攻撃1.8倍・MP+10 / MP0)" },
    smash: { name: "前向き指差し", skill: "ヒーロースマッシュ (300%+70% / MP90)" },
    good: { name: "+1", skill: "回避専用ポーズ" },
    ok: { name: "okサイン", skill: "回避専用ポーズ" },
    point: { name: "上向き指差し", skill: "回避専用ポーズ" },
  };

  const STATUS_LABELS = {
    atk_up: "ATK↑",
    def_up: "DEF↑",
    spd_up: "SPD↑",
    atk_down: "ATK↓",
    def_down: "DEF↓",
    spd_down: "SPD↓",
    poison: "毒",
  };

  const DIFFICULTY_LABELS = {
    easy: "Easy",
    normal: "Normal",
    hard: "Hard",
  };

  const PHASE_LABELS = {
    player_turn: "自分のターン",
    player_action_wait: "行動結果表示中",
    enemy_turn_prepare: "敵のターン",
    enemy_attack_announce: "敵の攻撃宣言",
    enemy_dodge: "回避フェーズ",
    enemy_action_wait: "敵の行動",
    win: "勝利",
    lose: "敗北",
  };

  const monsterAnimCatalog = new Map();
  const animImageCache = new Map();
  const enemyAnimStates = new Map();
  const prevEnemyHpByInstance = new Map();
  let lastAttackPromptKey = "";
  let animRafId = null;
  let animLastFrameTs = 0;

  function getMonsterAnimConfig(monsterId) {
    return monsterId ? monsterAnimCatalog.get(monsterId) || null : null;
  }

  function preloadAnimImage(url) {
    if (!url) return null;
    if (animImageCache.has(url)) return animImageCache.get(url);
    const img = new Image();
    img.src = url;
    animImageCache.set(url, img);
    return img;
  }

  function preloadMonsterSheets(cfg) {
    if (!cfg || !cfg.motions) return;
    preloadAnimImage(cfg.portraitUrl);
    Object.values(cfg.motions).forEach((m) => {
      if (m && m.sheetUrl) preloadAnimImage(m.sheetUrl);
    });
  }

  async function loadMonsterAnimManifest() {
    try {
      const resp = await fetch("/assets/enemy/assets/anim/manifest.json", { cache: "no-cache" });
      if (!resp.ok) return;
      const data = await resp.json();
      if (data && data.monsters && typeof data.monsters === "object") {
        Object.entries(data.monsters).forEach(([mid, cfg]) => {
          monsterAnimCatalog.set(mid, cfg);
        });
        if (latestState && latestState.battle) {
          lastEnemyRosterKey = "";
          lastEnemiesSig = "";
          renderBattle(latestState);
        }
      }
    } catch (_) {
      // Fallback gracefully to static images if manifest unavailable
    }
  }

  function drawEnemyAnimFrame(animState, force = false) {
    if (!animState || !animState.canvas || !animState.canvas.isConnected) return;
    const cfg = getMonsterAnimConfig(animState.monsterId);
    if (!cfg || !cfg.motions) return;
    const motionCfg = cfg.motions[animState.motion] || cfg.motions.idle;
    if (!motionCfg) return;
    const img = preloadAnimImage(motionCfg.sheetUrl);
    if (!img || !img.complete || !img.naturalWidth) return;

    const frameIdx = Math.max(0, Math.min(motionCfg.frames - 1, animState.frameIndex));
    const drawKey = `${animState.motion}:${frameIdx}:${motionCfg.sheetUrl}`;
    if (!force && animState.lastDrawnKey === drawKey) return;
    animState.lastDrawnKey = drawKey;

    const fw = cfg.frameWidth;
    const fh = cfg.frameHeight;
    const ctx = animState.canvas.getContext("2d");
    if (!ctx) return;
    ctx.imageSmoothingEnabled = !cfg.pixelated;
    ctx.clearRect(0, 0, fw, fh);
    ctx.drawImage(img, frameIdx * fw, 0, fw, fh, 0, 0, fw, fh);

    if (animState.card && animState.card.isConnected) {
      animState.card.dataset.animMotion = animState.motion;
      animState.card.dataset.animFrame = String(frameIdx);
    }
  }

  function playEnemyMotion(instanceId, motionName, { queueIfHurt = false } = {}) {
    const animState = enemyAnimStates.get(instanceId);
    if (!animState) return;
    const cfg = getMonsterAnimConfig(animState.monsterId);
    if (!cfg || !cfg.motions || !cfg.motions[motionName]) return;
    if (queueIfHurt && animState.motion === "hurt" && motionName === "attack") {
      animState.queuedMotion = "attack";
      return;
    }
    if (motionName === "hurt" && animState.motion === "attack") {
      animState.queuedMotion = "attack";
    } else if (motionName !== "hurt") {
      animState.queuedMotion = null;
    }
    animState.motion = motionName;
    animState.frameIndex = 0;
    animState.elapsedMs = 0;
    animState.lastDrawnKey = "";
    drawEnemyAnimFrame(animState, true);
  }

  function stepEnemyAnimations(nowTs) {
    if (!animLastFrameTs) animLastFrameTs = nowTs;
    const dt = Math.min(100, Math.max(0, nowTs - animLastFrameTs));
    animLastFrameTs = nowTs;

    enemyAnimStates.forEach((animState, instanceId) => {
      if (!animState.canvas || !animState.canvas.isConnected) {
        enemyAnimStates.delete(instanceId);
        return;
      }
      const cfg = getMonsterAnimConfig(animState.monsterId);
      if (!cfg || !cfg.motions) return;
      const motionCfg = cfg.motions[animState.motion] || cfg.motions.idle;
      if (!motionCfg || motionCfg.frames <= 0) return;

      const durations = Array.isArray(motionCfg.durationsMs) ? motionCfg.durationsMs : [];
      const curDur = Math.max(40, Number(durations[animState.frameIndex] || 180));
      animState.elapsedMs += dt;

      if (animState.elapsedMs >= curDur) {
        animState.elapsedMs -= curDur;
        const nextIdx = animState.frameIndex + 1;
        if (nextIdx < motionCfg.frames) {
          animState.frameIndex = nextIdx;
        } else if (motionCfg.loop) {
          animState.frameIndex = 0;
        } else if (animState.queuedMotion && cfg.motions[animState.queuedMotion]) {
          // Chained one-shot (e.g. hurt -> queued enemy counter-attack) starts from frame 0
          animState.motion = animState.queuedMotion;
          animState.queuedMotion = null;
          animState.frameIndex = 0;
          animState.elapsedMs = 0;
        } else {
          // One-shot attack/hurt finished -> return cleanly to idle frame 0
          animState.motion = "idle";
          animState.queuedMotion = null;
          animState.frameIndex = 0;
          animState.elapsedMs = 0;
        }
      }
      drawEnemyAnimFrame(animState, false);
    });

    animRafId = requestAnimationFrame(stepEnemyAnimations);
  }

  function ensureAnimLoopStarted() {
    if (animRafId === null) {
      animLastFrameTs = 0;
      animRafId = requestAnimationFrame(stepEnemyAnimations);
    }
  }

  window.__victorySignAnim = {
    getStates() {
      const out = {};
      enemyAnimStates.forEach((st, id) => {
        out[id] = {
          monsterId: st.monsterId,
          motion: st.motion,
          frameIndex: st.frameIndex,
        };
      });
      return out;
    },
    getManifestCount() {
      return monsterAnimCatalog.size;
    },
  };

  let latestState = null;
  let lastPlayedSeId = 0;
  let lastPlayedVfxId = 0;
  let videoAttached = false;
  let lastLogsSig = "";
  let openEnemyInfoIndex = null;
  let lastEnemiesSig = "";
  let lastEnemyRosterKey = "";
  const activeVfxByEnemy = new Map();
  let deferredTransitionActive = false;
  let deferredState = null;
  let bgmAudio = null;
  let activeBgmFile = null;
  let pendingBgmRetry = false;

  const el = (id) => document.getElementById(id);

  function buildHelpGrid() {
    const grid = el("help-pose-grid");
    if (!grid || grid.childElementCount > 0) return;
    Object.entries(POSE_INFO).forEach(([poseId, info]) => {
      const card = document.createElement("div");
      card.className = "help-pose-item";
      card.innerHTML = `
        <img src="/assets/hand_sign/hand_${poseId}.jpg" alt="${info.name}">
        <div>
          <div class="pose-title">${info.name}</div>
          <div class="pose-sub">${info.skill}</div>
        </div>
      `;
      grid.appendChild(card);
    });
  }

  async function sendCommand(command, payload = {}) {
    try {
      const resp = await fetch("/api/command", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ command, payload }),
      });
      if (!resp.ok) return;
      const state = await resp.json();
      renderState(state);
    } catch (_) {
      // Ignore transient network errors during shutdown
    }
  }

  function playSoundEvents(state) {
    const events = Array.isArray(state.se_events) ? state.se_events : [];
    events.forEach((ev) => {
      if (ev.id > lastPlayedSeId) {
        lastPlayedSeId = ev.id;
        if (!state.muted && ev.name) {
          const audio = new Audio(`/assets/se/${ev.name}.wav`);
          audio.play().catch(() => {});
        }
      }
    });
  }

  function attemptBgmPlay() {
    if (!bgmAudio || !activeBgmFile) {
      pendingBgmRetry = false;
      return;
    }
    const playPromise = bgmAudio.play();
    if (playPromise && typeof playPromise.then === "function") {
      playPromise
        .then(() => {
          pendingBgmRetry = false;
        })
        .catch(() => {
          // Autoplay policy blocked playback; retry automatically on first user gesture
          pendingBgmRetry = true;
        });
    } else {
      pendingBgmRetry = false;
    }
  }

  function stopBgm() {
    pendingBgmRetry = false;
    activeBgmFile = null;
    if (bgmAudio) {
      bgmAudio.pause();
      bgmAudio.currentTime = 0;
      bgmAudio = null;
    }
  }

  function syncBgm(state) {
    const desired =
      state &&
      state.bgm_enabled !== false &&
      typeof state.current_bgm === "string" &&
      state.current_bgm
        ? state.current_bgm
        : null;

    if (!desired) {
      if (bgmAudio || activeBgmFile !== null) {
        stopBgm();
      }
      return;
    }

    if (desired !== activeBgmFile || !bgmAudio) {
      stopBgm();
      activeBgmFile = desired;
      const audio = new Audio(`/assets/bgm/${encodeURIComponent(desired)}`);
      audio.loop = true;
      audio.volume = 0.5;
      bgmAudio = audio;
      attemptBgmPlay();
    }
  }

  function consumeNewVfxEvents(state) {
    const events = Array.isArray(state.vfx_events) ? state.vfx_events : [];
    const fresh = [];
    events.forEach((ev) => {
      if (ev.id > lastPlayedVfxId) {
        lastPlayedVfxId = ev.id;
        fresh.push(ev);
      }
    });
    return fresh;
  }

  function runVfxBatch(events) {
    if (!window.VfxPlayer || typeof window.VfxPlayer.play !== "function") {
      return [];
    }
    const promises = [];
    let batchIdx = 0;
    events.forEach((ev) => {
      let targetEl = null;
      if (ev.target_type === "enemy" && ev.target_id) {
        targetEl = document.querySelector(`.enemy-card[data-instance-id="${ev.target_id}"]`);
      }
      if (!targetEl) {
        targetEl = el("region-game");
      }
      const yRatio = ev.target_type === "player" ? 0.74 : 0.42;
      const delayMs = batchIdx * 85;
      batchIdx += 1;

      const isEnemyTarget = ev.target_type === "enemy" && ev.target_id && targetEl.classList.contains("enemy-card");
      if (isEnemyTarget) {
        activeVfxByEnemy.set(ev.target_id, (activeVfxByEnemy.get(ev.target_id) || 0) + 1);
        if (ev.hit !== false && Number(ev.damage || 0) > 0) {
          if (delayMs > 0) {
            setTimeout(() => playEnemyMotion(ev.target_id, "hurt"), delayMs);
          } else {
            playEnemyMotion(ev.target_id, "hurt");
          }
        }
      }

      const p = Promise.resolve(
        window.VfxPlayer.play(ev.effect, targetEl, {
          yRatio,
          hit: ev.hit !== false,
          delayMs,
          damage: Number(ev.damage || 0),
          heal: Number(ev.heal || 0),
          killed: Boolean(ev.killed),
          heavy: Boolean(ev.heavy),
          targetType: ev.target_type,
        })
      ).then(async () => {
        if (isEnemyTarget && ev.killed && targetEl.isConnected && !deferredTransitionActive) {
          targetEl.classList.add("defeating");
          await new Promise((r) => setTimeout(r, 380));
        }
        if (isEnemyTarget) {
          const nextCount = Math.max(0, (activeVfxByEnemy.get(ev.target_id) || 1) - 1);
          if (nextCount === 0) {
            activeVfxByEnemy.delete(ev.target_id);
          } else {
            activeVfxByEnemy.set(ev.target_id, nextCount);
          }
          if (!deferredTransitionActive && latestState && latestState.battle) {
            lastEnemiesSig = "";
            renderBattle(latestState);
          }
        }
      });
      promises.push(p);
    });
    return promises;
  }

  function renderPoseIcon(imgEl, placeholderEl, labelEl, poseId, defaultLabel) {
    if (poseId && POSE_INFO[poseId]) {
      imgEl.src = `/assets/hand_sign/hand_${poseId}.jpg`;
      imgEl.classList.remove("hidden");
      placeholderEl.classList.add("hidden");
      labelEl.textContent = POSE_INFO[poseId].name;
    } else {
      imgEl.classList.add("hidden");
      placeholderEl.classList.remove("hidden");
      labelEl.textContent = defaultLabel;
    }
  }

  function renderBattle(state) {
    const battle = state.battle;
    if (!battle) return;

    // Region 1: Target dodge pose (hidden during enemy_attack_announce 1.5s wait; shown only in enemy_dodge)
    const dodgePrompt = battle.dodge_prompt;
    const isEnemyDodge = battle.phase === "enemy_dodge" && Boolean(dodgePrompt);
    const isEnemyAnnounce = battle.phase === "enemy_attack_announce";
    const targetPose = isEnemyDodge ? dodgePrompt.target_pose : null;
    const targetPlaceholderTitle = el("target-pose-placeholder-title");
    const targetPlaceholderSub = el("target-pose-placeholder-sub");
    if (targetPlaceholderTitle && targetPlaceholderSub) {
      if (isEnemyAnnounce) {
        targetPlaceholderTitle.textContent = "敵の攻撃宣言";
        targetPlaceholderSub.textContent = "まもなく回避見本を表示";
      } else if (battle.phase === "enemy_action_wait" || battle.phase === "enemy_turn_prepare") {
        targetPlaceholderTitle.textContent = "敵のターン";
        targetPlaceholderSub.textContent = "敵の行動を確認中";
      } else if (battle.phase === "player_action_wait") {
        targetPlaceholderTitle.textContent = "行動結果確認中";
        targetPlaceholderSub.textContent = "次のターンへ移行します";
      } else {
        targetPlaceholderTitle.textContent = "自分のターン";
        targetPlaceholderSub.textContent = "下のスキルポーズを2.5秒キープ";
      }
    }
    const targetDefaultLabel = isEnemyAnnounce
      ? "攻撃予告中..."
      : battle.phase === "enemy_action_wait" || battle.phase === "enemy_turn_prepare"
        ? "敵のターン"
        : battle.phase === "player_action_wait"
          ? "行動確認中..."
          : "自分のターン";
    renderPoseIcon(
      el("target-pose-img"),
      el("target-pose-placeholder"),
      el("target-pose-label"),
      targetPose,
      targetDefaultLabel
    );

    // Region 2: Recognized pose & 2.5s hold bar
    renderPoseIcon(
      el("recognized-pose-img"),
      el("recognized-pose-placeholder"),
      el("recognized-pose-label"),
      state.recognized_pose,
      state.hand_detected ? "未登録ポーズ" : "未検出"
    );
    const pct = Math.round((state.hold_progress || 0) * 100);
    el("hold-progress-bar").style.width = `${pct}%`;
    el("hold-progress-text").textContent = `${(state.hold_elapsed || 0).toFixed(1)}s / ${(state.hold_required || 2.5).toFixed(1)}s`;

    // Region 3: Camera stream & FPS
    el("camera-fps").textContent = `${(state.fps || 0).toFixed(1)} FPS`;
    const streamImg = el("camera-stream");
    if (!videoAttached) {
      streamImg.src = "/video_feed";
      videoAttached = true;
    }

    // Region 4: Game area
    const isBossWave = battle.wave_index === battle.total_waves;
    el("battle-wave").textContent = `Wave ${battle.wave_index}/${battle.total_waves}${isBossWave ? " (BOSS)" : ""}`;
    el("battle-difficulty").textContent = DIFFICULTY_LABELS[battle.difficulty] || battle.difficulty;
    el("battle-phase").textContent = PHASE_LABELS[battle.phase] || battle.phase;

    const arenaEl = el("enemy-arena");
    if (arenaEl) arenaEl.classList.toggle("boss-wave", isBossWave);

    const timerWrap = el("dodge-timer-wrap");
    if (battle.phase === "enemy_dodge" && dodgePrompt) {
      timerWrap.classList.remove("hidden");
      const hitText = dodgePrompt.total_hits > 1 ? ` (${dodgePrompt.hit_index}/${dodgePrompt.total_hits}撃目)` : "";
      el("dodge-prompt-text").textContent = `${dodgePrompt.enemy_name}の${dodgePrompt.skill_name}${hitText}！見本ポーズで回避！`;
      el("dodge-timer-seconds").textContent = `${dodgePrompt.remaining_seconds.toFixed(1)}s`;
      const timerPct = Math.max(0, Math.min(100, (dodgePrompt.remaining_seconds / dodgePrompt.time_limit_seconds) * 100));
      el("dodge-timer-bar").style.width = `${timerPct}%`;
      const inlinePose = dodgePrompt.target_pose;
      if (inlinePose && POSE_INFO[inlinePose]) {
        el("dodge-inline-pose-img").src = `/assets/hand_sign/hand_${inlinePose}.jpg`;
        el("dodge-inline-pose-name").textContent = POSE_INFO[inlinePose].name;
      }
    } else {
      timerWrap.classList.add("hidden");
    }

    // Enemy cards (in-place DOM patching for smooth slow HP drain & uninterrupted hit VFX)
    const arena = el("enemy-arena");
    const attackingId =
      battle.phase === "enemy_dodge" && dodgePrompt ? dodgePrompt.enemy_instance_id : "";
    const rosterKey = battle.enemies.map((e) => e.instance_id).join("|");
    const activeVfxKey = Array.from(activeVfxByEnemy.keys()).sort().join(",");
    const enemiesSig = JSON.stringify({
      selected: battle.selected_target_index,
      openInfo: openEnemyInfoIndex,
      phase: battle.phase,
      attackingId,
      activeVfxKey,
      enemies: battle.enemies.map((e) => [e.instance_id, e.hp, e.max_hp, e.alive, e.statuses]),
    });
    if (enemiesSig !== lastEnemiesSig) {
      lastEnemiesSig = enemiesSig;
      arena.dataset.count = String(battle.enemies.length);
      const needsRebuild = rosterKey !== lastEnemyRosterKey || arena.childElementCount !== battle.enemies.length;
      if (needsRebuild) {
        lastEnemyRosterKey = rosterKey;
        enemyAnimStates.clear();
        prevEnemyHpByInstance.clear();
        lastAttackPromptKey = "";
        arena.innerHTML = "";
        battle.enemies.forEach((enemy, idx) => {
          const animCfg = getMonsterAnimConfig(enemy.monster_id);
          if (animCfg) preloadMonsterSheets(animCfg);

          const card = document.createElement("div");
          card.className = animCfg && animCfg.pixelated
            ? "enemy-card is-pixel-monster"
            : "enemy-card";
          card.dataset.instanceId = enemy.instance_id;
          card.dataset.monsterId = enemy.monster_id;
          const spriteHtml = animCfg
            ? `<canvas class="enemy-img enemy-anim-canvas${animCfg.pixelated ? " pixel-monster-img" : ""}" width="${animCfg.frameWidth}" height="${animCfg.frameHeight}" role="img" aria-label="${enemy.name}"></canvas>`
            : `<img class="enemy-img" src="/assets/enemy/assets/${enemy.image_path}" alt="${enemy.name}">`;

          card.innerHTML = `
            <div class="enemy-motion-box">
              <div class="enemy-target-cursor"></div>
              <div class="enemy-sprite-wrap">
                ${spriteHtml}
              </div>
            </div>
            <div class="enemy-bar-row">
              <div class="enemy-hp-track">
                <div class="enemy-hp-ghost"></div>
                <div class="enemy-hp-fill"></div>
              </div>
              <div class="enemy-info-wrap">
                <button type="button" class="enemy-info-btn" data-enemy-idx="${idx}" aria-label="${enemy.name} 詳細情報">i</button>
                <div class="enemy-info-popover" role="tooltip">
                  <div class="pop-name"></div>
                  <div class="pop-hp"></div>
                  <div class="pop-status"></div>
                </div>
              </div>
            </div>
            <div class="status-badges"></div>
          `;

          if (animCfg) {
            const canvasEl = card.querySelector(".enemy-anim-canvas");
            const idleFrames = (animCfg.motions && animCfg.motions.idle && animCfg.motions.idle.frames) || 4;
            const animState = {
              monsterId: enemy.monster_id,
              motion: "idle",
              queuedMotion: null,
              frameIndex: idx % idleFrames,
              elapsedMs: (idx * 75) % 160,
              canvas: canvasEl,
              card,
              lastDrawnKey: "",
            };
            enemyAnimStates.set(enemy.instance_id, animState);
            const idleImg = preloadAnimImage(animCfg.motions.idle.sheetUrl);
            if (idleImg && !idleImg.complete) {
              idleImg.addEventListener("load", () => drawEnemyAnimFrame(animState, true), { once: true });
            } else {
              drawEnemyAnimFrame(animState, true);
            }
            ensureAnimLoopStarted();
          }

          prevEnemyHpByInstance.set(enemy.instance_id, enemy.hp);

          const infoBtn = card.querySelector(".enemy-info-btn");
          if (infoBtn) {
            infoBtn.addEventListener("click", (ev) => {
              ev.stopPropagation();
              openEnemyInfoIndex = openEnemyInfoIndex === idx ? null : idx;
              lastEnemiesSig = "";
              if (latestState) renderBattle(latestState);
            });
          }
          card.addEventListener("click", () => {
            if (!card.classList.contains("dead")) {
              sendCommand("select_target", { index: idx });
            }
          });
          arena.appendChild(card);
        });
      }

      // Trigger one-shot enemy attack animation on real enemy attack prompt onset
      if (battle.phase === "enemy_dodge" && dodgePrompt && dodgePrompt.enemy_instance_id) {
        const atkKey = `${battle.wave_index}|${dodgePrompt.enemy_instance_id}|${dodgePrompt.skill_name}|${dodgePrompt.hit_index}/${dodgePrompt.total_hits}`;
        if (atkKey !== lastAttackPromptKey) {
          lastAttackPromptKey = atkKey;
          playEnemyMotion(dodgePrompt.enemy_instance_id, "attack", { queueIfHurt: true });
        }
      } else {
        lastAttackPromptKey = "";
      }

      battle.enemies.forEach((enemy, idx) => {
        const card = arena.children[idx];
        if (!card) return;
        const holdAlive = !enemy.alive && (activeVfxByEnemy.get(enemy.instance_id) || 0) > 0;
        const visuallyAlive = enemy.alive || holdAlive;
        const isSelected = idx === battle.selected_target_index && visuallyAlive;
        const isAttacking = Boolean(attackingId && enemy.instance_id === attackingId && visuallyAlive);
        const isStandby = Boolean(attackingId && !isAttacking && visuallyAlive);
        const isInfoOpen = idx === openEnemyInfoIndex;

        card.classList.toggle("selected", isSelected);
        card.classList.toggle("attacking", isAttacking);
        card.classList.toggle("dodge-standby", isStandby);
        card.classList.toggle("dead", !visuallyAlive);
        if (visuallyAlive) {
          card.classList.remove("defeating");
        }

        const cursorEl = card.querySelector(".enemy-target-cursor");
        if (cursorEl) {
          cursorEl.textContent = isAttacking ? "⚔" : isSelected ? "▼" : "";
        }

        const hpPct = enemy.max_hp > 0 ? Math.max(0, Math.min(100, Math.round((enemy.hp / enemy.max_hp) * 100))) : 0;
        const fillEl = card.querySelector(".enemy-hp-fill");
        const ghostEl = card.querySelector(".enemy-hp-ghost");
        if (fillEl) fillEl.style.width = `${hpPct}%`;
        if (ghostEl) ghostEl.style.width = `${hpPct}%`;

        // Also trigger hurt animation on non-VFX real damage (e.g. poison tick or ally splash)
        const prevHp = prevEnemyHpByInstance.get(enemy.instance_id);
        if (typeof prevHp === "number" && enemy.hp < prevHp) {
          const animState = enemyAnimStates.get(enemy.instance_id);
          if (animState && animState.motion !== "hurt") {
            playEnemyMotion(enemy.instance_id, "hurt");
          }
        }
        prevEnemyHpByInstance.set(enemy.instance_id, enemy.hp);

        const infoWrap = card.querySelector(".enemy-info-wrap");
        if (infoWrap) infoWrap.classList.toggle("open", isInfoOpen);
        const infoBtn = card.querySelector(".enemy-info-btn");
        if (infoBtn) infoBtn.title = `${enemy.name} (${enemy.hp}/${enemy.max_hp})`;
        const popName = card.querySelector(".pop-name");
        if (popName) popName.textContent = `[${idx + 1}] ${enemy.name}`;
        const popHp = card.querySelector(".pop-hp");
        if (popHp) popHp.textContent = `HP ${enemy.hp} / ${enemy.max_hp}`;
        const statusText = (enemy.statuses || [])
          .map((s) => `${STATUS_LABELS[s.status_type] || s.status_type}(${s.remaining_turns})`)
          .join(" / ");
        const popStatus = card.querySelector(".pop-status");
        if (popStatus) {
          popStatus.textContent = statusText;
          popStatus.classList.toggle("hidden", !statusText);
        }

        const badgesEl = card.querySelector(".status-badges");
        if (badgesEl) {
          const statusHtml = (enemy.statuses || [])
            .map((s) => `<span class="status-badge">${STATUS_LABELS[s.status_type] || s.status_type}(${s.remaining_turns})</span>`)
            .join("");
          badgesEl.innerHTML = statusHtml;
          badgesEl.classList.toggle("hidden", !statusHtml);
        }
      });
    }

    // Region 5: Dedicated always-visible, scrollable dialog log panel
    const logs = Array.isArray(battle.logs) ? battle.logs : [];
    const logsEl = el("battle-logs");
    const logsSig = `${logs.length}|${logs.length > 0 ? logs[logs.length - 1] : ""}`;
    if (logsSig !== lastLogsSig) {
      lastLogsSig = logsSig;
      logsEl.innerHTML = "";
      if (logs.length === 0) {
        const emptyDiv = document.createElement("div");
        emptyDiv.className = "log-entry log-placeholder";
        emptyDiv.textContent = "戦闘ログがここに表示されます。";
        logsEl.appendChild(emptyDiv);
      } else {
        logs.forEach((line) => {
          const div = document.createElement("div");
          div.className = "log-entry";
          div.textContent = `▶ ${line}`;
          logsEl.appendChild(div);
        });
      }
      logsEl.scrollTop = logsEl.scrollHeight;
    }

    // Region 6: Player HP, MP, statuses, and skill strip state
    const p = battle.player;
    const pHpPct = p.max_hp > 0 ? Math.round((p.hp / p.max_hp) * 100) : 0;
    const pMpPct = p.max_mp > 0 ? Math.round((p.mp / p.max_mp) * 100) : 0;
    el("player-hp-bar").style.width = `${pHpPct}%`;
    el("player-hp-text").textContent = `${p.hp} / ${p.max_hp}`;
    el("player-mp-bar").style.width = `${pMpPct}%`;
    el("player-mp-text").textContent = `${p.mp} / ${p.max_mp}`;

    document.querySelectorAll(".skill-chip[data-pose]").forEach((btn) => {
      const cost = Number(btn.dataset.mp || 0);
      const isPlayerTurn = battle.phase === "player_turn";
      const canUse = isPlayerTurn && p.mp >= cost;
      const isMatched = canUse && state.recognized_pose === btn.dataset.pose;
      btn.classList.toggle("insufficient-mp", p.mp < cost);
      btn.classList.toggle("turn-locked", !isPlayerTurn);
      btn.classList.toggle("ready-cast", canUse);
      btn.classList.toggle("pose-matched", isMatched);
    });

    const pStatuses = el("player-statuses");
    pStatuses.innerHTML = "";
    if (p.is_charged) {
      const badge = document.createElement("span");
      badge.className = "status-badge charge";
      badge.textContent = "力だめ (次1.8倍)";
      pStatuses.appendChild(badge);
    }
    (p.statuses || []).forEach((s) => {
      const badge = document.createElement("span");
      badge.className = "status-badge";
      badge.textContent = `${STATUS_LABELS[s.status_type] || s.status_type} (${s.remaining_turns})`;
      pStatuses.appendChild(badge);
    });
    if (pStatuses.childElementCount === 0) {
      const badge = document.createElement("span");
      badge.className = "status-badge";
      badge.textContent = "通常";
      pStatuses.appendChild(badge);
    }
  }

  function renderState(state) {
    latestState = state;
    playSoundEvents(state);
    syncBgm(state);

    if (deferredTransitionActive) {
      deferredState = state;
      return;
    }

    const screen = state.screen;
    const inBattleScreen = [
      "battle",
      "battle_help",
      "battle_settings",
      "battle_camera_error",
      "result_win",
      "result_lose",
    ].includes(screen);

    const freshVfx = inBattleScreen ? consumeNewVfxEvents(state) : [];
    const nextRosterKey =
      state.battle && Array.isArray(state.battle.enemies)
        ? state.battle.enemies.map((e) => e.instance_id).join("|")
        : "";
    const hasLiveArenaTargets =
      lastEnemyRosterKey !== "" &&
      freshVfx.some(
        (ev) =>
          ev.target_type === "enemy" &&
          ev.target_id &&
          Boolean(document.querySelector(`.enemy-card[data-instance-id="${ev.target_id}"]`))
      );
    const isRosterTransition =
      hasLiveArenaTargets &&
      ((nextRosterKey !== "" && nextRosterKey !== lastEnemyRosterKey) || screen === "result_win");

    if (isRosterTransition) {
      deferredTransitionActive = true;
      deferredState = state;
      const killedIds = [];
      freshVfx.forEach((ev) => {
        if (ev.target_type === "enemy" && ev.target_id && ev.killed) {
          killedIds.push(ev.target_id);
          const card = document.querySelector(`.enemy-card[data-instance-id="${ev.target_id}"]`);
          if (card) {
            const fillEl = card.querySelector(".enemy-hp-fill");
            const ghostEl = card.querySelector(".enemy-hp-ghost");
            if (fillEl) fillEl.style.width = "0%";
            if (ghostEl) ghostEl.style.width = "0%";
          }
        }
      });

      const vfxPromises = runVfxBatch(freshVfx);
      Promise.all(vfxPromises).then(async () => {
        killedIds.forEach((eid) => {
          const card = document.querySelector(`.enemy-card[data-instance-id="${eid}"]`);
          if (card) card.classList.add("defeating");
        });
        if (killedIds.length > 0) {
          await new Promise((r) => setTimeout(r, 380));
        }
        const finalState = deferredState;
        deferredTransitionActive = false;
        deferredState = null;
        if (finalState) {
          renderState(finalState);
        }
      });
      return;
    }

    el("screen-startup-error").classList.toggle("hidden", screen !== "startup_error");
    el("screen-title").classList.toggle(
      "hidden",
      screen !== "title" && screen !== "title_help" && screen !== "title_settings"
    );
    el("screen-battle").classList.toggle("hidden", !inBattleScreen);

    if (!inBattleScreen) {
      lastLogsSig = "";
      openEnemyInfoIndex = null;
      lastEnemiesSig = "";
      lastEnemyRosterKey = "";
      lastAttackPromptKey = "";
      enemyAnimStates.clear();
      prevEnemyHpByInstance.clear();
      activeVfxByEnemy.clear();
      deferredTransitionActive = false;
      deferredState = null;
      if (videoAttached) {
        el("camera-stream").removeAttribute("src");
        videoAttached = false;
      }
    }

    const camIdx = typeof state.camera_index === "number" ? state.camera_index : 0;
    const camBtn = el("btn-switch-camera");
    if (camBtn) camBtn.textContent = `カメラ切替 #${camIdx}`;
    const settingsCamBtn = el("btn-settings-camera");
    if (settingsCamBtn) settingsCamBtn.textContent = `カメラ切替 (#${camIdx})`;

    if (screen === "startup_error") {
      el("startup-error-message").textContent = state.error_message || "不明な起動エラー";
    }

    // Difficulty display on Title
    document.querySelectorAll(".diff-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.difficulty === state.difficulty);
    });
    el("title-difficulty-display").textContent = `選択中: ${DIFFICULTY_LABELS[state.difficulty] || state.difficulty}`;

    // Modals & Overlays
    el("modal-help").classList.toggle("hidden", screen !== "title_help" && screen !== "battle_help");
    el("modal-settings").classList.toggle(
      "hidden",
      screen !== "title_settings" && screen !== "battle_settings"
    );
    const isTitleSettings = screen === "title_settings";
    el("btn-settings-camera").classList.toggle("hidden", isTitleSettings);
    el("btn-settings-title").classList.toggle("hidden", isTitleSettings);
    el("btn-settings-resume").textContent = isTitleSettings ? "閉じる" : "戦闘に戻る";

    el("overlay-camera-error").classList.toggle("hidden", screen !== "battle_camera_error");
    const resultOverlay = el("overlay-result");
    resultOverlay.classList.toggle("hidden", screen !== "result_win" && screen !== "result_lose");
    resultOverlay.classList.toggle("result-win", screen === "result_win");
    resultOverlay.classList.toggle("result-lose", screen === "result_lose");

    const bgmEnabled = state.bgm_enabled !== false;
    el("btn-toggle-bgm").textContent = bgmEnabled ? "BGM: ON" : "BGM: OFF";
    el("btn-toggle-mute").textContent = state.muted ? "効果音: OFF (ミュート)" : "効果音: ON";
    el("camera-error-message").textContent = state.error_message || "カメラ映像を取得できませんでした。";

    if (screen === "result_win") {
      el("result-title").textContent = "勝利！";
      el("result-subtitle").textContent = "すべての敵を倒しました！";
    } else if (screen === "result_lose") {
      el("result-title").textContent = "敗北…";
      el("result-subtitle").textContent = "HPが0になりました。";
    }

    if (inBattleScreen) {
      if (freshVfx.length > 0) {
        freshVfx.forEach((ev) => {
          if (ev.target_type === "enemy" && ev.target_id) {
            activeVfxByEnemy.set(ev.target_id, (activeVfxByEnemy.get(ev.target_id) || 0) + 1);
          }
        });
        renderBattle(state);
        runVfxBatch(freshVfx);
        freshVfx.forEach((ev) => {
          if (ev.target_type === "enemy" && ev.target_id) {
            const nextCount = Math.max(0, (activeVfxByEnemy.get(ev.target_id) || 1) - 1);
            if (nextCount === 0) activeVfxByEnemy.delete(ev.target_id);
            else activeVfxByEnemy.set(ev.target_id, nextCount);
          }
        });
      } else {
        renderBattle(state);
      }
    }

    const isDodge =
      screen === "battle" &&
      state.battle &&
      state.battle.phase === "enemy_dodge";
    el("region-target-pose").classList.toggle("dodge-active", Boolean(isDodge));
    el("region-game").classList.toggle("dodge-active", Boolean(isDodge));
  }

  function setupListeners() {
    document.querySelectorAll(".diff-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        sendCommand("set_difficulty", { difficulty: btn.dataset.difficulty });
      });
    });

    el("btn-start-game").addEventListener("click", () => sendCommand("start_game"));
    el("btn-title-help").addEventListener("click", () => sendCommand("open_help"));
    el("btn-title-settings").addEventListener("click", () => sendCommand("open_settings"));
    el("btn-battle-help").addEventListener("click", () => sendCommand("open_help"));
    el("btn-close-help").addEventListener("click", () => sendCommand("close_help"));
    el("btn-battle-settings").addEventListener("click", () => sendCommand("open_settings"));
    el("btn-close-settings").addEventListener("click", () => sendCommand("close_settings"));
    el("btn-settings-resume").addEventListener("click", () => sendCommand("close_settings"));
    el("btn-toggle-bgm").addEventListener("click", () => sendCommand("toggle_bgm"));
    el("btn-toggle-mute").addEventListener("click", () => sendCommand("toggle_mute"));
    el("btn-switch-camera").addEventListener("click", () => sendCommand("switch_camera"));
    el("btn-settings-camera").addEventListener("click", () => sendCommand("switch_camera"));
    el("btn-settings-title").addEventListener("click", () => sendCommand("return_title"));
    el("btn-retry-camera").addEventListener("click", () => sendCommand("retry_camera"));
    el("btn-camera-error-title").addEventListener("click", () => sendCommand("return_title"));
    el("btn-result-title").addEventListener("click", () => sendCommand("return_title"));

    function retryPendingBgmOnUserGesture() {
      if (pendingBgmRetry && bgmAudio && activeBgmFile) {
        attemptBgmPlay();
      }
    }
    document.addEventListener("pointerdown", retryPendingBgmOnUserGesture, { capture: true });
    document.addEventListener("click", retryPendingBgmOnUserGesture, { capture: true });
    document.addEventListener("keydown", retryPendingBgmOnUserGesture, { capture: true });

    document.addEventListener("click", () => {
      if (openEnemyInfoIndex !== null) {
        openEnemyInfoIndex = null;
        lastEnemiesSig = "";
        if (latestState) renderBattle(latestState);
      }
    });

    document.addEventListener("keydown", (event) => {
      if (!latestState) return;
      const screen = latestState.screen;
      const key = event.key;

      if (screen === "title") {
        const order = ["easy", "normal", "hard"];
        const idx = order.indexOf(latestState.difficulty);
        if (key === "ArrowLeft" || key === "ArrowUp") {
          event.preventDefault();
          const next = order[(idx + order.length - 1) % order.length];
          sendCommand("set_difficulty", { difficulty: next });
        } else if (key === "ArrowRight" || key === "ArrowDown") {
          event.preventDefault();
          const next = order[(idx + 1) % order.length];
          sendCommand("set_difficulty", { difficulty: next });
        } else if (key === "Enter") {
          event.preventDefault();
          sendCommand("start_game");
        } else if (key === "h" || key === "H") {
          event.preventDefault();
          sendCommand("open_help");
        } else if (key === "Escape") {
          event.preventDefault();
          sendCommand("open_settings");
        }
      } else if (screen === "title_help" || screen === "battle_help") {
        if (key === "Escape") {
          event.preventDefault();
          sendCommand("close_help");
        }
      } else if (screen === "battle") {
        if (key === "ArrowLeft") {
          event.preventDefault();
          sendCommand("select_target", { delta: -1 });
        } else if (key === "ArrowRight") {
          event.preventDefault();
          sendCommand("select_target", { delta: 1 });
        } else if (key >= "1" && key <= "9") {
          event.preventDefault();
          sendCommand("select_target", { index: Number(key) - 1 });
        } else if (key === "h" || key === "H") {
          event.preventDefault();
          sendCommand("open_help");
        } else if (key === "Escape") {
          event.preventDefault();
          sendCommand("open_settings");
        }
      } else if (screen === "title_settings" || screen === "battle_settings") {
        if (key === "Escape") {
          event.preventDefault();
          sendCommand("close_settings");
        }
      } else if (screen === "result_win" || screen === "result_lose") {
        if (key === "Enter") {
          event.preventDefault();
          sendCommand("return_title");
        }
      }
    });
  }

  async function pollState() {
    try {
      const resp = await fetch("/api/state", { cache: "no-store" });
      if (resp.ok) {
        const state = await resp.json();
        renderState(state);
      }
    } catch (_) {
      // Ignore transient poll error
    }
  }

  buildHelpGrid();
  loadMonsterAnimManifest();
  setupListeners();
  pollState();
  setInterval(pollState, 100);
})();
