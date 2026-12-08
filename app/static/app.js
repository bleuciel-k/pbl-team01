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
    enemy_turn_prepare: "敵のターン",
    enemy_dodge: "回避フェーズ",
    win: "勝利",
    lose: "敗北",
  };

  let latestState = null;
  let lastPlayedSeId = 0;
  let lastPlayedVfxId = 0;
  let videoAttached = false;
  let seenLogCount = 0;
  let toastSeq = 0;
  let activeToasts = [];
  let lastToastsSig = "";
  let dialogExpanded = false;
  let openEnemyInfoIndex = null;
  let lastEnemiesSig = "";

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

  function playVfxEvents(state) {
    const events = Array.isArray(state.vfx_events) ? state.vfx_events : [];
    let batchIdx = 0;
    events.forEach((ev) => {
      if (ev.id > lastPlayedVfxId) {
        lastPlayedVfxId = ev.id;
        if (!window.VfxPlayer || typeof window.VfxPlayer.play !== "function") return;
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
        window.VfxPlayer.play(ev.effect, targetEl, {
          yRatio,
          hit: ev.hit !== false,
          delayMs,
        });
      }
    });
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

    // Region 1: Target dodge pose
    const dodgePrompt = battle.dodge_prompt;
    const targetPose = dodgePrompt ? dodgePrompt.target_pose : null;
    renderPoseIcon(
      el("target-pose-img"),
      el("target-pose-placeholder"),
      el("target-pose-label"),
      targetPose,
      "自分のターン"
    );

    // Region 2: Recognized pose & 3s hold bar
    renderPoseIcon(
      el("recognized-pose-img"),
      el("recognized-pose-placeholder"),
      el("recognized-pose-label"),
      state.recognized_pose,
      state.hand_detected ? "未登録ポーズ" : "未検出"
    );
    const pct = Math.round((state.hold_progress || 0) * 100);
    el("hold-progress-bar").style.width = `${pct}%`;
    el("hold-progress-text").textContent = `${(state.hold_elapsed || 0).toFixed(1)}s / ${(state.hold_required || 3).toFixed(1)}s`;

    // Region 3: Camera stream & FPS
    el("camera-fps").textContent = `${(state.fps || 0).toFixed(1)} FPS`;
    const streamImg = el("camera-stream");
    if (!videoAttached) {
      streamImg.src = "/video_feed";
      videoAttached = true;
    }

    // Region 4: Game area
    el("battle-wave").textContent = `Wave ${battle.wave_index}/${battle.total_waves}`;
    el("battle-difficulty").textContent = DIFFICULTY_LABELS[battle.difficulty] || battle.difficulty;
    el("battle-phase").textContent = PHASE_LABELS[battle.phase] || battle.phase;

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

    // Enemy cards (HP bar only + circular 'i' info popover + dodge attacker highlight)
    const arena = el("enemy-arena");
    const attackingId =
      battle.phase === "enemy_dodge" && dodgePrompt ? dodgePrompt.enemy_instance_id : "";
    const enemiesSig = JSON.stringify({
      selected: battle.selected_target_index,
      openInfo: openEnemyInfoIndex,
      phase: battle.phase,
      attackingId,
      enemies: battle.enemies.map((e) => [e.instance_id, e.hp, e.max_hp, e.alive, e.statuses]),
    });
    if (enemiesSig !== lastEnemiesSig) {
      lastEnemiesSig = enemiesSig;
      arena.dataset.count = String(battle.enemies.length);
      arena.innerHTML = "";
      battle.enemies.forEach((enemy, idx) => {
        const card = document.createElement("div");
        const isSelected = idx === battle.selected_target_index && enemy.alive;
        const isAttacking = Boolean(attackingId && enemy.instance_id === attackingId && enemy.alive);
        const isStandby = Boolean(attackingId && !isAttacking && enemy.alive);
        const isInfoOpen = idx === openEnemyInfoIndex;
        card.dataset.instanceId = enemy.instance_id;
        card.className = `enemy-card${isSelected ? " selected" : ""}${isAttacking ? " attacking" : ""}${isStandby ? " dodge-standby" : ""}${enemy.alive ? "" : " dead"}`;
        const hpPct = enemy.max_hp > 0 ? Math.round((enemy.hp / enemy.max_hp) * 100) : 0;
        const statusHtml = (enemy.statuses || [])
          .map((s) => `<span class="status-badge">${STATUS_LABELS[s.status_type] || s.status_type}(${s.remaining_turns})</span>`)
          .join("");
        const statusText = (enemy.statuses || [])
          .map((s) => `${STATUS_LABELS[s.status_type] || s.status_type}(${s.remaining_turns})`)
          .join(" / ");
        const cursorSymbol = isAttacking ? "⚔" : isSelected ? "▼" : "";
        card.innerHTML = `
          <div class="enemy-target-cursor">${cursorSymbol}</div>
          <div class="enemy-sprite-wrap">
            <img class="enemy-img" src="/assets/enemy/assets/${enemy.image_path}" alt="${enemy.name}">
          </div>
          <div class="enemy-bar-row">
            <div class="enemy-hp-track"><div class="enemy-hp-fill" style="width:${hpPct}%"></div></div>
            <div class="enemy-info-wrap${isInfoOpen ? " open" : ""}">
              <button type="button" class="enemy-info-btn" data-enemy-idx="${idx}" aria-label="${enemy.name} 詳細情報" title="${enemy.name} (${enemy.hp}/${enemy.max_hp})">i</button>
              <div class="enemy-info-popover" role="tooltip">
                <div class="pop-name">[${idx + 1}] ${enemy.name}</div>
                <div class="pop-hp">HP ${enemy.hp} / ${enemy.max_hp}</div>
                ${statusText ? `<div class="pop-status">${statusText}</div>` : ""}
              </div>
            </div>
          </div>
          ${statusHtml ? `<div class="status-badges">${statusHtml}</div>` : ""}
        `;
        const infoBtn = card.querySelector(".enemy-info-btn");
        if (infoBtn) {
          infoBtn.addEventListener("click", (ev) => {
            ev.stopPropagation();
            openEnemyInfoIndex = openEnemyInfoIndex === idx ? null : idx;
            lastEnemiesSig = "";
            if (latestState) renderBattle(latestState);
          });
        }
        if (enemy.alive) {
          card.addEventListener("click", () => sendCommand("select_target", { index: idx }));
        }
        arena.appendChild(card);
      });
    }

    // Region 5: Floating borderless chat-style announcements (12s fade) + expandable history
    const logs = Array.isArray(battle.logs) ? battle.logs : [];
    const nowMs = Date.now();
    if (logs.length < seenLogCount) {
      seenLogCount = 0;
      activeToasts = [];
    }
    if (logs.length > seenLogCount) {
      const newLines = logs.slice(seenLogCount);
      seenLogCount = logs.length;
      newLines.forEach((line) => {
        toastSeq += 1;
        activeToasts.push({
          id: toastSeq,
          text: line,
          expiresAt: nowMs + 12000,
        });
      });
      if (activeToasts.length > 6) {
        activeToasts = activeToasts.slice(-6);
      }
    }
    activeToasts = activeToasts.filter((t) => t.expiresAt > nowMs);

    const dialogEl = el("region-dialog");
    const logsEl = el("battle-logs");
    const toggleBtn = el("btn-toggle-dialog");
    if (toggleBtn) {
      toggleBtn.textContent = dialogExpanded ? "▼" : "▲";
      toggleBtn.setAttribute("aria-expanded", dialogExpanded ? "true" : "false");
    }

    if (dialogExpanded) {
      const histSig = `H:${logs.length}`;
      if (histSig !== lastToastsSig) {
        lastToastsSig = histSig;
        dialogEl.classList.add("dialog-expanded");
        dialogEl.classList.remove("dialog-empty");
        logsEl.innerHTML = "";
        logs.forEach((line) => {
          const div = document.createElement("div");
          div.className = "log-entry";
          div.textContent = `▶ ${line}`;
          logsEl.appendChild(div);
        });
        logsEl.scrollTop = logsEl.scrollHeight;
      }
    } else {
      dialogEl.classList.remove("dialog-expanded");
      const toastsSig =
        "T:" +
        activeToasts
          .map((t) => `${t.id}:${t.expiresAt - nowMs <= 1400 ? 1 : 0}`)
          .join("|");
      if (toastsSig !== lastToastsSig) {
        lastToastsSig = toastsSig;
        dialogEl.classList.toggle("dialog-empty", activeToasts.length === 0);
        logsEl.innerHTML = "";
        activeToasts.forEach((t) => {
          const div = document.createElement("div");
          const fading = t.expiresAt - nowMs <= 1400;
          div.className = `log-entry${fading ? " fading" : ""}`;
          div.textContent = `▶ ${t.text}`;
          logsEl.appendChild(div);
        });
        logsEl.scrollTop = logsEl.scrollHeight;
      }
    }

    // Region 6: Player HP, MP, statuses, and clickable skill state
    const p = battle.player;
    const pHpPct = p.max_hp > 0 ? Math.round((p.hp / p.max_hp) * 100) : 0;
    const pMpPct = p.max_mp > 0 ? Math.round((p.mp / p.max_mp) * 100) : 0;
    el("player-hp-bar").style.width = `${pHpPct}%`;
    el("player-hp-text").textContent = `${p.hp} / ${p.max_hp}`;
    el("player-mp-bar").style.width = `${pMpPct}%`;
    el("player-mp-text").textContent = `${p.mp} / ${p.max_mp}`;

    document.querySelectorAll(".skill-chip[data-pose]").forEach((btn) => {
      const cost = Number(btn.dataset.mp || 0);
      const canUse = battle.phase === "player_turn" && p.mp >= cost;
      btn.classList.toggle("insufficient-mp", p.mp < cost);
      btn.classList.toggle("ready-cast", canUse);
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

    const screen = state.screen;
    el("screen-startup-error").classList.toggle("hidden", screen !== "startup_error");
    el("screen-title").classList.toggle("hidden", screen !== "title" && screen !== "title_help");

    const inBattleScreen = [
      "battle",
      "battle_help",
      "battle_settings",
      "battle_camera_error",
      "result_win",
      "result_lose",
    ].includes(screen);
    el("screen-battle").classList.toggle("hidden", !inBattleScreen);

    if (!inBattleScreen) {
      seenLogCount = 0;
      activeToasts = [];
      lastToastsSig = "";
      dialogExpanded = false;
      openEnemyInfoIndex = null;
      lastEnemiesSig = "";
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
    el("modal-settings").classList.toggle("hidden", screen !== "battle_settings");
    el("overlay-camera-error").classList.toggle("hidden", screen !== "battle_camera_error");
    el("overlay-result").classList.toggle("hidden", screen !== "result_win" && screen !== "result_lose");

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
      renderBattle(state);
      playVfxEvents(state);
    }

    const isDodge =
      screen === "battle" &&
      state.battle &&
      state.battle.phase === "enemy_dodge";
    el("region-target-pose").classList.toggle("dodge-active", Boolean(isDodge));
    el("region-game").classList.toggle("dodge-active", Boolean(isDodge));

    if (window.DungeonBg && typeof window.DungeonBg.setMood === "function") {
      let mood = "title";
      if (screen === "result_win") mood = "win";
      else if (screen === "result_lose") mood = "lose";
      else if (isDodge) mood = "dodge";
      else if (inBattleScreen) mood = "battle";
      window.DungeonBg.setMood(mood);
    }
  }

  function setupListeners() {
    document.querySelectorAll(".diff-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        sendCommand("set_difficulty", { difficulty: btn.dataset.difficulty });
      });
    });

    el("btn-start-game").addEventListener("click", () => sendCommand("start_game"));
    el("btn-title-help").addEventListener("click", () => sendCommand("open_help"));
    el("btn-battle-help").addEventListener("click", () => sendCommand("open_help"));
    el("btn-close-help").addEventListener("click", () => sendCommand("close_help"));
    el("btn-battle-settings").addEventListener("click", () => sendCommand("open_settings"));
    el("btn-close-settings").addEventListener("click", () => sendCommand("close_settings"));
    el("btn-settings-resume").addEventListener("click", () => sendCommand("close_settings"));
    el("btn-toggle-mute").addEventListener("click", () => sendCommand("toggle_mute"));
    el("btn-switch-camera").addEventListener("click", () => sendCommand("switch_camera"));
    el("btn-settings-camera").addEventListener("click", () => sendCommand("switch_camera"));
    el("btn-settings-title").addEventListener("click", () => sendCommand("return_title"));
    el("btn-retry-camera").addEventListener("click", () => sendCommand("retry_camera"));
    el("btn-camera-error-title").addEventListener("click", () => sendCommand("return_title"));
    el("btn-result-title").addEventListener("click", () => sendCommand("return_title"));

    document.querySelectorAll(".skill-chip[data-pose]").forEach((btn) => {
      btn.addEventListener("click", () => {
        sendCommand("trigger_pose", { pose_id: btn.dataset.pose });
      });
    });

    el("region-target-pose").addEventListener("click", () => {
      const prompt = latestState && latestState.battle && latestState.battle.dodge_prompt;
      if (prompt && prompt.target_pose) {
        sendCommand("trigger_pose", { pose_id: prompt.target_pose });
      }
    });

    el("dodge-inline-card").addEventListener("click", () => {
      const prompt = latestState && latestState.battle && latestState.battle.dodge_prompt;
      if (prompt && prompt.target_pose) {
        sendCommand("trigger_pose", { pose_id: prompt.target_pose });
      }
    });

    el("btn-toggle-dialog").addEventListener("click", (ev) => {
      ev.stopPropagation();
      dialogExpanded = !dialogExpanded;
      lastToastsSig = "";
      if (latestState && latestState.battle) {
        renderBattle(latestState);
      }
    });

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
      } else if (screen === "battle_settings") {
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
  setupListeners();
  pollState();
  setInterval(pollState, 100);
})();
