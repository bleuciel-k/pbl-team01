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
  let videoAttached = false;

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

  function classifyChatMessage(line) {
    if (line.includes("Wave") || line.includes("勝利") || line.includes("敗北")) {
      return { cls: "chat-msg--system", sender: "戦況" };
    }
    if (line.startsWith("主人公") || line.includes("力をためた") || line.includes("HPが") || line.includes("回避した")) {
      return { cls: "chat-msg--player", sender: "勇者" };
    }
    return { cls: "chat-msg--enemy", sender: "敵" };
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
    } else {
      timerWrap.classList.add("hidden");
    }

    // Enemy cards
    const arena = el("enemy-arena");
    arena.innerHTML = "";
    battle.enemies.forEach((enemy, idx) => {
      const card = document.createElement("div");
      const isSelected = idx === battle.selected_target_index && enemy.alive;
      card.className = `enemy-card${isSelected ? " selected" : ""}${enemy.alive ? "" : " dead"}`;
      const hpPct = enemy.max_hp > 0 ? Math.round((enemy.hp / enemy.max_hp) * 100) : 0;
      const statusHtml = (enemy.statuses || [])
        .map((s) => `<span class="status-badge">${STATUS_LABELS[s.status_type] || s.status_type}(${s.remaining_turns})</span>`)
        .join("");
      card.innerHTML = `
        <img class="enemy-img" src="/assets/enemy/assets/${enemy.image_path}" alt="${enemy.name}">
        <div class="enemy-name">[${idx + 1}] ${enemy.name}</div>
        <div class="enemy-hp-track"><div class="enemy-hp-fill" style="width:${hpPct}%"></div></div>
        <div class="enemy-hp-text">HP ${enemy.hp} / ${enemy.max_hp}</div>
        <div class="status-badges">${statusHtml}</div>
      `;
      if (enemy.alive) {
        card.addEventListener("click", () => sendCommand("select_target", { index: idx }));
      }
      arena.appendChild(card);
    });

    // Region 5 (Inside Game Screen): Chat-style dark fantasy dialogue scroll
    const logsEl = el("battle-logs");
    logsEl.innerHTML = "";
    (battle.logs || []).slice(-30).forEach((line) => {
      const meta = classifyChatMessage(line);
      const bubble = document.createElement("div");
      bubble.className = `chat-msg ${meta.cls}`;
      const tag = document.createElement("span");
      tag.className = "chat-sender";
      tag.textContent = meta.sender;
      bubble.appendChild(tag);
      bubble.appendChild(document.createTextNode(line));
      logsEl.appendChild(bubble);
    });
    logsEl.scrollTop = logsEl.scrollHeight;

    // Region 6: Player HP, MP, Mana Orb, statuses & Inventory Grid
    const p = battle.player;
    const pHpPct = p.max_hp > 0 ? Math.round((p.hp / p.max_hp) * 100) : 0;
    const pMpPct = p.max_mp > 0 ? Math.round((p.mp / p.max_mp) * 100) : 0;
    el("player-hp-bar").style.width = `${pHpPct}%`;
    el("player-hp-text").textContent = `${p.hp} / ${p.max_hp}`;
    el("player-mp-bar").style.width = `${pMpPct}%`;
    el("player-mp-text").textContent = `${p.mp} / ${p.max_mp}`;
    el("mana-orb-fill").style.height = `${pMpPct}%`;
    el("mana-orb-value").textContent = `${p.mp}`;

    document.querySelectorAll("#skill-inventory-grid .inv-slot").forEach((slot) => {
      const cost = Number(slot.dataset.mpCost || "0");
      const affordable = p.mp >= cost;
      slot.classList.toggle("ready", affordable);
      slot.classList.toggle("insufficient", !affordable);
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

    if (!inBattleScreen && videoAttached) {
      el("camera-stream").removeAttribute("src");
      videoAttached = false;
    }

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
    el("btn-settings-title").addEventListener("click", () => sendCommand("return_title"));
    el("btn-retry-camera").addEventListener("click", () => sendCommand("retry_camera"));
    el("btn-camera-error-title").addEventListener("click", () => sendCommand("return_title"));
    el("btn-result-title").addEventListener("click", () => sendCommand("return_title"));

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
