/* Cloud AI Chess Coach — Take Take Take Frontend Controller
 * Safe DOM APIs only (no innerHTML with untrusted data).
 * Supports:
 *   - Interactive 8x8 chessboard (click-to-move, SVG arrows, flip, promotion)
 *   - Local Sandbox vs Personalized Bot (ONNX + Stockfish guard) with live AI Coach
 *   - Lichess Board API Live Stream (SSE) with strict Fair Play enforcement
 *   - Post-Game Recap Feed + Step-by-step 3-Tier AI Coach Review + Eval Curve
 */

(() => {
  'use strict';

  const body = document.body;
  const BOT_USERNAME = body.dataset.botUsername || 'vas_ai_bot1';
  const START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
  const FILES = ['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h'];

  // True vector SVG Staunton chess pieces (45x45 viewBox) — NEVER renders as OS emoji on iOS/Android!
  const PIECE_SHAPES = {
    p: [
      { d: 'M22.5 9c-2.21 0-4 1.79-4 4 0 .89.29 1.71.78 2.38C17.33 16.5 16 18.59 16 21c0 2.03.94 3.84 2.41 5.03-3 1.06-7.41 5.55-7.41 13.47h23c0-7.92-4.41-12.41-7.41-13.47 1.47-1.19 2.41-3 2.41-5.03 0-2.41-1.33-4.5-3.28-5.62.49-.67.78-1.49.78-2.38 0-2.21-1.79-4-4-4z' },
    ],
    r: [
      { d: 'M9 39h27v-3H9v3zM12 36v-4h21v4H12zM11 14V9h4v2h5V9h5v2h5V9h4v5' },
      { d: 'M34 14l-3 3H14l-3-3' },
      { d: 'M31 17v12.5H14V17' },
      { d: 'M31 29.5l1.5 2.5h-20l1.5-2.5' },
      { d: 'M11 14h23', detail: true },
      { d: 'M14 17h17', detail: true },
      { d: 'M14 29.5h17', detail: true },
    ],
    n: [
      { d: 'M22 10c10.5 1 16.5 8 16 29H15c0-9 10-6.5 8-21' },
      { d: 'M24 18c.38 2.91-5.55 7.37-8 9-3 2-2.82 4.34-5 4-1.042-.94 1.41-3.04 0-3-1 0 .19 1.23-1 2-1 0-4.003 1-4-4 0-2 6-12 6-12s1.89-1.9 2-3.5c-.73-.994-.5-2-.5-3 1-1 3 2.5 3 2.5h2s.78-1.992 2.5-3c1 0 1 3 1 3' },
      { d: 'M9.5 25.5a.5.5 0 1 1-1 0 .5.5 0 1 1 1 0z', eye: true },
      { d: 'M14.933 15.75a.5 1.5 30 1 1-.866-.5.5 1.5 30 1 1 .866.5z', eye: true },
    ],
    b: [
      { d: 'M9 36c3.39-.97 10.11.43 13.5-2 3.39 2.43 10.11 1.03 13.5 2 0 0 1.65.54 3 2-.68.97-1.65.99-3 .5-3.39-.97-10.11.46-13.5-1-3.39 1.46-10.11.03-13.5 1-1.35.49-2.32.47-3-.5 1.35-1.94 3-2 3-2z' },
      { d: 'M15 32c2.5 2.5 12.5 2.5 15 0 .5-1.5 0-2 0-2 0-2.5-2.5-4-2.5-4 5.5-1.5 6-11.5-5-15.5-11 4-10.5 14-5 15.5 0 0-2.5 1.5-2.5 4 0 0-.5.5 0 2z' },
      { d: 'M25 8a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0z' },
      { d: 'M17.5 26h10M15 30h15m-7.5-14.5v5M20 18h5', detail: true },
    ],
    q: [
      { d: 'M9 26c8.5-1.5 21-1.5 27 0l2.5-12.5L31 25l-.3-14.1-5.2 13.6-3-14.5-3 14.5-5.2-13.6L14 25 6.5 13.5 9 26z' },
      { d: 'M9 26c0 2 1.5 2 2.5 4 1 1.5 1 1 .5 3.5-1.5 1-1.5 2.5-1.5 2.5-1.5 1.5.5 2.5.5 2.5 6.5 1 16.5 1 23 0 0 0 1.5-1 0-2.5 0 0 .5-1.5-1-2.5-.5-2.5-.5-2 .5-3.5 1-2 2.5-2 2.5-4-8.5-1.5-18.5-1.5-27 0z' },
      { d: 'M6 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0z' },
      { d: 'M14 9a2 2 0 1 1-4 0 2 2 0 1 1 4 0z' },
      { d: 'M24.5 8a2 2 0 1 1-4 0 2 2 0 1 1 4 0z' },
      { d: 'M35 9a2 2 0 1 1-4 0 2 2 0 1 1 4 0z' },
      { d: 'M43 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0z' },
      { d: 'M11.5 30c3.5-1 18.5-1 22 0M12 33.5c6-1 15-1 21 0M11 38.5a35 35 1 0 0 23 0', detail: true },
    ],
    k: [
      { d: 'M22.5 11.63V6M20 8h5', detail: true },
      { d: 'M22.5 25s4.5-7.5 3-10.5c0 0-1-2.5-3-2.5s-3 2.5-3 2.5c-1.5 3 3 10.5 3 10.5' },
      { d: 'M11.5 37c5.5 3.5 15.5 3.5 21 0v-7s9-4.5 6-10.5c-4-6.5-13.5-3.5-16 4V27v-3.5c-3.5-7.5-13-10.5-16-4-3 6 5 10 5 10V37z' },
      { d: 'M11.5 30c5.5-3 15.5-3 21 0M11.5 33.5c5.5-3 15.5-3 21 0M11.5 37c5.5-3 15.5-3 21 0', detail: true },
    ],
  };

  function appendPiecePaths(container, symbol, strokeScale = 1) {
    const isWhite = symbol === symbol.toUpperCase();
    const shapes = PIECE_SHAPES[symbol.toLowerCase()] || [];
    const ns = 'http://www.w3.org/2000/svg';
    const fill = isWhite ? '#ffffff' : '#1b2028';
    const stroke = isWhite ? '#1b2028' : '#1b2028';
    const detailStroke = isWhite ? '#1b2028' : '#e2e8f0';

    for (const s of shapes) {
      const p = document.createElementNS(ns, 'path');
      p.setAttribute('d', s.d);
      p.setAttribute('stroke-linecap', 'round');
      p.setAttribute('stroke-linejoin', 'round');
      if (s.detail) {
        p.setAttribute('fill', 'none');
        p.setAttribute('stroke', detailStroke);
        p.setAttribute('stroke-width', String(1.6 * strokeScale));
      } else if (s.eye) {
        p.setAttribute('fill', isWhite ? '#1b2028' : '#e2e8f0');
        p.setAttribute('stroke', isWhite ? '#1b2028' : '#e2e8f0');
        p.setAttribute('stroke-width', String(0.8 * strokeScale));
      } else {
        p.setAttribute('fill', fill);
        p.setAttribute('stroke', stroke);
        p.setAttribute('stroke-width', String(1.5 * strokeScale));
      }
      container.appendChild(p);
    }
  }

  function createPieceSvg(symbol) {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 45 45');
    svg.setAttribute('class', 'piece-svg');
    svg.setAttribute('aria-hidden', 'true');
    appendPiecePaths(svg, symbol, 1);
    return svg;
  }

  // Application State
  const state = {
    mode: 'idle', // 'idle' | 'review' | 'sandbox' | 'live_lichess'
    fen: START_FEN,
    orientation: 'white',
    selectedSq: null,
    legalMoves: {},
    lastMove: null, // { from, to }
    bestMoveUci: null,
    inCheck: false,
    fairPlayLocked: false,
    steps: [],
    currentPly: 0,
    evalWhiteCp: 0,
    mateWhite: null,
    playerColor: 'white',
    liveGameId: null,
    liveOpponent: null,
    liveRated: false,
    liveInitialFen: 'startpos',
    liveLastPgn: '',
    liveMovesStr: '',
    eventSource: null,
    globalEventSource: null,
    waitingBot: false,
    pendingPromo: null,
    botDelayTimer: null,
    botDelayInterval: null,
    botDelayToken: 0,
    skipBotDelay: null,
    lastUserStep: null,
    quotaAlertShown: false,
  };

  // DOM References
  const boardEl = document.getElementById('chessboard');
  const arrowsEl = document.getElementById('board-arrows');
  const evalRailEl = document.getElementById('eval-rail');
  const evalFillEl = document.getElementById('eval-fill');
  const evalLabelEl = document.getElementById('eval-label');
  const boardShellEl = document.querySelector('.board-shell');
  const fairPlayBadgeEl = document.getElementById('fair-play-badge');
  const fairPlayIconEl = document.getElementById('fair-play-icon');
  const fairPlayTextEl = document.getElementById('fair-play-text');
  const engineStatusPill = document.getElementById('engine-status-pill');
  const fairPlayLockCard = document.getElementById('fair-play-lock-card');
  const coachContentEl = document.getElementById('coach-content');
  const moveClassPill = document.getElementById('move-class-pill');
  const moveSanTitle = document.getElementById('move-san-title');
  const commentSourceTag = document.getElementById('comment-source-tag');
  const coachCommentEl = document.getElementById('coach-comment');
  const factsGridEl = document.getElementById('facts-grid');
  const mobileCoachStrip = document.getElementById('mobile-coach-strip');
  const mobClassPill = document.getElementById('mob-class-pill');
  const mobSanTitle = document.getElementById('mob-san-title');
  const mobCoachText = document.getElementById('mob-coach-text');
  const mobLastUserCritique = document.getElementById('mob-last-user-critique');
  const mobBotCountdown = document.getElementById('mob-bot-countdown');
  const mobBotCountdownText = document.getElementById('mob-bot-countdown-text');
  const mobCountdownFill = document.getElementById('mob-countdown-fill');
  const botCountdownBar = document.getElementById('bot-countdown-bar');
  const botCountdownText = document.getElementById('bot-countdown-text');
  const botCountdownFill = document.getElementById('bot-countdown-fill');
  const btnSkipBotDelay = document.getElementById('btn-skip-bot-delay');
  const critiqueFeedWrap = document.getElementById('critique-feed-wrap');
  const critiqueFeedEl = document.getElementById('critique-feed');
  const critiqueFeedCount = document.getElementById('critique-feed-count');
  const quotaGuardBanner = document.getElementById('quota-guard-banner');
  const quotaGuardText = document.getElementById('quota-guard-text');
  const aiUpgradeBanner = document.getElementById('ai-upgrade-banner');
  const btnUpgradeDismiss = document.getElementById('btn-upgrade-dismiss');
  const movesListEl = document.getElementById('moves-list');
  const movesCountEl = document.getElementById('moves-count');
  const evalChartEl = document.getElementById('eval-chart');
  const summaryStripEl = document.getElementById('review-summary-strip');
  const whiteAccEl = document.getElementById('white-accuracy');
  const blackAccEl = document.getElementById('black-accuracy');
  const whiteAcplEl = document.getElementById('white-acpl');
  const blackAcplEl = document.getElementById('black-acpl');
  const topPlayerName = document.getElementById('top-player-name');
  const topPlayerRating = document.getElementById('top-player-rating');
  const bottomPlayerName = document.getElementById('bottom-player-name');
  const bottomPlayerRating = document.getElementById('bottom-player-rating');
  const btnResign = document.getElementById('btn-resign');
  const toastEl = document.getElementById('toast');

  // Web Audio API Sound Synthesizer (works 100% offline, zero external MP3s)
  let soundEnabled = localStorage.getItem('chess_sound') !== '0';
  let audioCtx = null;
  const soundBtn = document.getElementById('btn-sound-toggle');
  const soundIcon = document.getElementById('sound-icon');

  function updateSoundIcon() {
    if (soundIcon) soundIcon.textContent = soundEnabled ? '🔊' : '🔇';
    if (soundBtn) soundBtn.setAttribute('aria-pressed', String(!soundEnabled));
  }
  updateSoundIcon();

  if (soundBtn) {
    soundBtn.addEventListener('click', () => {
      soundEnabled = !soundEnabled;
      localStorage.setItem('chess_sound', soundEnabled ? '1' : '0');
      updateSoundIcon();
      if (soundEnabled) playSound('move');
    });
  }

  function ensureAudio() {
    if (!audioCtx && (window.AudioContext || window.webkitAudioContext)) {
      audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    }
    if (audioCtx && audioCtx.state === 'suspended') {
      audioCtx.resume().catch(() => {});
    }
    return audioCtx;
  }

  function tone(ctx, freq, startOffset, duration, type = 'triangle', gainVal = 0.14, endFreq = null) {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = type;
    const t0 = ctx.currentTime + startOffset;
    osc.frequency.setValueAtTime(freq, t0);
    if (endFreq !== null) osc.frequency.exponentialRampToValueAtTime(endFreq, t0 + duration);
    gain.gain.setValueAtTime(0.0001, t0);
    gain.gain.linearRampToValueAtTime(gainVal, t0 + 0.008);
    gain.gain.exponentialRampToValueAtTime(0.0001, t0 + duration);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(t0);
    osc.stop(t0 + duration + 0.02);
  }

  function playSound(kind) {
    if (!soundEnabled) return;
    const ctx = ensureAudio();
    if (!ctx) return;
    try {
      switch (kind) {
        case 'capture':
          tone(ctx, 260, 0, 0.09, 'square', 0.1, 85);
          tone(ctx, 150, 0.02, 0.11, 'triangle', 0.18, 60);
          break;
        case 'castle':
          tone(ctx, 220, 0, 0.06, 'triangle', 0.15, 110);
          tone(ctx, 290, 0.09, 0.07, 'triangle', 0.15, 140);
          break;
        case 'check':
          tone(ctx, 660, 0, 0.14, 'sine', 0.12, 520);
          tone(ctx, 880, 0.05, 0.16, 'triangle', 0.07, 660);
          break;
        case 'mate':
          tone(ctx, 440, 0, 0.25, 'triangle', 0.14);
          tone(ctx, 554.37, 0.11, 0.28, 'triangle', 0.14);
          tone(ctx, 659.25, 0.22, 0.42, 'sine', 0.16);
          break;
        case 'blunder':
          tone(ctx, 210, 0, 0.16, 'sawtooth', 0.08, 120);
          tone(ctx, 145, 0.1, 0.22, 'sawtooth', 0.07, 92);
          break;
        case 'good':
          tone(ctx, 523.25, 0, 0.11, 'sine', 0.09);
          tone(ctx, 659.25, 0.07, 0.14, 'sine', 0.08);
          break;
        default: // normal move wood-clack
          tone(ctx, 290, 0, 0.065, 'triangle', 0.16, 115);
          break;
      }
    } catch { /* audio blocked before gesture */ }
  }

  function playStepSound(step) {
    if (!step || !step.facts) {
      playSound('move');
      return;
    }
    const f = step.facts;
    if (f.is_checkmate) return playSound('mate');
    if (f.gives_check) return playSound('check');
    if (!state.fairPlayLocked && f.classification === 'blunder') return playSound('blunder');
    if (f.is_castle) return playSound('castle');
    if (f.captured_piece) return playSound('capture');
    if (!state.fairPlayLocked && (f.classification === 'brilliant' || f.classification === 'best')) {
      playSound('move');
      setTimeout(() => playSound('good'), 55);
      return;
    }
    playSound('move');
  }

  // Smooth tactile piece-lift & slide animation via Web Animations API (respects prefers-reduced-motion)
  const prefersReducedMotion = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
  const boardFrameEl = document.querySelector('.board-frame');

  function animatePieceMove(fromSq, toSq, pieceSymbol) {
    if (!fromSq || !toSq || !pieceSymbol || prefersReducedMotion()) return;
    const fromBtn = boardEl.querySelector(`[data-square="${fromSq}"]`);
    const toBtn = boardEl.querySelector(`[data-square="${toSq}"]`);
    if (!fromBtn || !toBtn) return;
    const rFrom = fromBtn.getBoundingClientRect();
    const rTo = toBtn.getBoundingClientRect();
    const dx = rFrom.left - rTo.left;
    const dy = rFrom.top - rTo.top;
    if (Math.abs(dx) < 2 && Math.abs(dy) < 2) return;

    const targetSvg = toBtn.querySelector('.piece-svg');
    if (targetSvg && typeof targetSvg.animate === 'function') {
      targetSvg.animate(
        [
          { transform: `translate(${dx}px, ${dy}px) scale(1.16)`, filter: 'drop-shadow(0 12px 10px rgba(0,0,0,0.45))' },
          { transform: `translate(${dx * 0.25}px, ${dy * 0.25 - 6}px) scale(1.08)`, offset: 0.68 },
          { transform: 'translate(0px, 0px) scale(1)', filter: 'drop-shadow(0 2px 2px rgba(0,0,0,0.28))' },
        ],
        { duration: 240, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
      );
    }
  }

  function triggerSquareRipple(sq, variant) {
    if (!sq || prefersReducedMotion()) return;
    const btn = boardEl.querySelector(`[data-square="${sq}"]`);
    if (!btn) return;
    const rip = document.createElement('span');
    rip.className = `fx-ripple ripple-${variant}`;
    btn.appendChild(rip);
    setTimeout(() => rip.remove(), 820);
  }

  function triggerCaptureVanish(sq, capturedSymbol, attackerFromSq = null) {
    if (!sq || !capturedSymbol || prefersReducedMotion() || !boardFrameEl) return;
    const btn = boardEl.querySelector(`[data-square="${sq}"]`);
    if (!btn) return;
    const frameRect = boardFrameEl.getBoundingClientRect();
    const toRect = btn.getBoundingClientRect();
    const sqW = toRect.width;
    const sqH = toRect.height;

    // Direction of knockback: opposite to attacker's travel vector (feels physically real!)
    let dirX = 1;
    let dirY = -0.8;
    if (attackerFromSq) {
      const fromEl = boardEl.querySelector(`[data-square="${attackerFromSq}"]`);
      if (fromEl) {
        const fr = fromEl.getBoundingClientRect();
        const vx = toRect.left - fr.left;
        const vy = toRect.top - fr.top;
        const len = Math.hypot(vx, vy) || 1;
        dirX = vx / len;
        dirY = vy / len;
      }
    }

    const baseLeft = toRect.left - frameRect.left;
    const baseTop = toRect.top - frameRect.top;

    // 1. Detached ground shadow beneath knocked-away captured piece
    const sh = document.createElement('span');
    sh.className = 'ttt-flying-shadow';
    sh.style.left = `${baseLeft}px`;
    sh.style.top = `${baseTop}px`;
    sh.style.width = `${sqW}px`;
    sh.style.height = `${sqH}px`;
    sh.appendChild(createPieceSvg(capturedSymbol));
    boardFrameEl.appendChild(sh);
    sh.animate(
      [
        { transform: 'translate(4px, 6px) scale(0.96)', opacity: 0.38 },
        { transform: `translate(${(dirX * sqW * 0.95 + 16).toFixed(0)}px, ${(dirY * sqH * 0.65 + 22).toFixed(0)}px) scale(0.65)`, opacity: 0.2 },
        { transform: `translate(${(dirX * sqW * 1.45 + 24).toFixed(0)}px, ${(dirY * sqH * 0.9 + 28).toFixed(0)}px) scale(0.28)`, opacity: 0 },
      ],
      { duration: 760, easing: 'cubic-bezier(0.22, 0.61, 0.36, 1)', fill: 'forwards' }
    );
    setTimeout(() => sh.remove(), 800);

    // 2. Knocked-away piece tumbles/spins through the air in a crisp arc!
    const ghost = document.createElement('span');
    ghost.className = 'ttt-flying-piece';
    ghost.style.left = `${baseLeft}px`;
    ghost.style.top = `${baseTop}px`;
    ghost.style.width = `${sqW}px`;
    ghost.style.height = `${sqH}px`;
    ghost.appendChild(createPieceSvg(capturedSymbol));
    boardFrameEl.appendChild(ghost);
    const spinDeg = (dirX >= 0 ? 1 : -1) * 195;
    ghost.animate(
      [
        { transform: 'translate(0px, 0px) scale(1.06) rotate(0deg)', opacity: 1, offset: 0 },
        { transform: `translate(${(dirX * sqW * 0.65).toFixed(0)}px, ${(dirY * sqH * 0.45 - 22).toFixed(0)}px) scale(1.22) rotate(${(spinDeg * 0.45).toFixed(0)}deg)`, opacity: 0.96, offset: 0.35 },
        { transform: `translate(${(dirX * sqW * 1.45).toFixed(0)}px, ${(dirY * sqH * 0.85 - 6).toFixed(0)}px) scale(0.26) rotate(${spinDeg}deg)`, opacity: 0, offset: 1 },
      ],
      { duration: 760, easing: 'cubic-bezier(0.22, 0.61, 0.36, 1)', fill: 'forwards' }
    );
    setTimeout(() => ghost.remove(), 800);

    // 3. Crisp shockwave dust ring & outward shards
    const ring = document.createElement('span');
    ring.className = 'fx-dust-ring';
    btn.appendChild(ring);
    ring.animate(
      [
        { transform: 'scale(0.35)', opacity: 0.92 },
        { transform: 'scale(1.55)', opacity: 0 },
      ],
      { duration: 460, easing: 'cubic-bezier(0.16, 1, 0.3, 1)', fill: 'forwards' }
    );
    setTimeout(() => ring.remove(), 500);

    const isWhite = capturedSymbol === capturedSymbol.toUpperCase();
    const shardColor = isWhite ? '#f8fafc' : '#2e2a45';
    for (let i = 0; i < 12; i++) {
      const s = document.createElement('span');
      s.className = 'fx-capture-shard';
      s.style.background = shardColor;
      s.style.insetInlineStart = '50%';
      s.style.insetBlockStart = '50%';
      s.style.border = '1.5px solid #3fc4c1';
      btn.appendChild(s);
      const ang = (Math.PI * 2 * i) / 12 + (Math.random() - 0.5) * 0.28;
      const dist = 28 + Math.random() * 38;
      s.animate(
        [
          { transform: 'translate(-50%, -50%) scale(1.1)', opacity: 1, offset: 0 },
          { transform: `translate(calc(-50% + ${(Math.cos(ang) * dist * 0.65).toFixed(0)}px), calc(-50% + ${(Math.sin(ang) * dist * 0.65).toFixed(0)}px)) scale(0.85)`, opacity: 0.82, offset: 0.48 },
          { transform: `translate(calc(-50% + ${(Math.cos(ang) * dist).toFixed(0)}px), calc(-50% + ${(Math.sin(ang) * dist).toFixed(0)}px)) scale(0.12)`, opacity: 0, offset: 1 },
        ],
        { duration: 680 + Math.random() * 180, easing: 'cubic-bezier(0.16, 1, 0.3, 1)', fill: 'forwards' }
      );
      setTimeout(() => s.remove(), 900);
    }
  }

  // Board spotlight dim overlay + flying/spinning 3D piece slam + floating Take Take Take pill banner!
  function triggerTttSpotlight(mode, fromSq, toSq, pieceSymbol, pillLabel, pillIcon) {
    if (!boardFrameEl || prefersReducedMotion()) return;
    const frameRect = boardFrameEl.getBoundingClientRect();
    const toEl = boardEl.querySelector(`[data-square="${toSq}"]`);
    const fromEl = fromSq ? boardEl.querySelector(`[data-square="${fromSq}"]`) : null;
    if (!toEl) return;
    const toRect = toEl.getBoundingClientRect();
    const fromRect = fromEl ? fromEl.getBoundingClientRect() : toRect;
    const dur = mode === 'checkmate' ? 1450 : (mode === 'brilliant' ? 1250 : 520);

    // 1. Spotlight dim / diagonal teal sweep across entire board
    const dim = document.createElement('div');
    dim.className = `ttt-dim-overlay dim-${mode}`;
    boardFrameEl.appendChild(dim);
    dim.animate(
      [
        { opacity: 0, offset: 0 },
        { opacity: 1, offset: 0.14 },
        { opacity: 1, offset: 0.72 },
        { opacity: 0, offset: 1 },
      ],
      { duration: dur, easing: 'ease-out', fill: 'forwards' }
    );
    setTimeout(() => dim.remove(), dur + 50);

    // 2. Highlight golden winning squares on checkmate (exact mate_09 / mate_10!) or focus square
    if (mode === 'checkmate') {
      toEl.classList.add('ttt-sq-gold');
      if (fromEl) fromEl.classList.add('ttt-sq-gold');
      setTimeout(() => {
        toEl.classList.remove('ttt-sq-gold');
        if (fromEl) fromEl.classList.remove('ttt-sq-gold');
      }, dur);
    } else if (mode === 'brilliant' || mode === 'capture') {
      toEl.classList.add('ttt-sq-spotlight');
      setTimeout(() => toEl.classList.remove('ttt-sq-spotlight'), dur);
    }

    // 3. Dramatic 3D lift, mid-air spin & detached ground shadow for checkmate / brilliant attacker!
    if ((mode === 'checkmate' || mode === 'brilliant') && pieceSymbol) {
      const targetPieceSvg = toEl.querySelector('.piece-svg');
      if (targetPieceSvg) {
        targetPieceSvg.style.visibility = 'hidden';
        setTimeout(() => { targetPieceSvg.style.visibility = ''; }, 920);
      }

      const startX = fromRect.left - frameRect.left;
      const startY = fromRect.top - frameRect.top;
      const endX = toRect.left - frameRect.left;
      const endY = toRect.top - frameRect.top;

      // Soft blurred detached shadow offset diagonally across board (exact mate_09 / mate_10 look!)
      const sh = document.createElement('span');
      sh.className = 'ttt-flying-shadow';
      sh.style.left = `${startX}px`;
      sh.style.top = `${startY}px`;
      sh.style.width = `${toRect.width}px`;
      sh.style.height = `${toRect.height}px`;
      sh.appendChild(createPieceSvg(pieceSymbol));
      boardFrameEl.appendChild(sh);
      sh.animate(
        [
          { transform: 'translate(2px, 4px) scale(1)', opacity: 0.3, offset: 0 },
          { transform: `translate(${((endX - startX) * 0.55 + 28).toFixed(0)}px, ${((endY - startY) * 0.55 + 32).toFixed(0)}px) scale(1.25) rotate(-18deg)`, opacity: 0.44, offset: 0.42 },
          { transform: `translate(${(endX - startX + 20).toFixed(0)}px, ${(endY - startY + 26).toFixed(0)}px) scale(1.18) rotate(12deg)`, opacity: 0.36, offset: 0.72 },
          { transform: `translate(${(endX - startX).toFixed(0)}px, ${(endY - startY + 3).toFixed(0)}px) scale(1) rotate(0deg)`, opacity: 0.12, offset: 1 },
        ],
        { duration: 900, easing: 'cubic-bezier(0.22, 1, 0.36, 1)', fill: 'forwards' }
      );
      setTimeout(() => sh.remove(), 940);

      // Lifted spinning 3D hero piece!
      const flyer = document.createElement('span');
      flyer.className = 'ttt-flying-piece';
      flyer.style.left = `${startX}px`;
      flyer.style.top = `${startY}px`;
      flyer.style.width = `${toRect.width}px`;
      flyer.style.height = `${toRect.height}px`;
      flyer.appendChild(createPieceSvg(pieceSymbol));
      boardFrameEl.appendChild(flyer);
      const isMate = mode === 'checkmate';
      flyer.animate(
        [
          { transform: 'translate(0px, 0px) scale(1) rotate(0deg)', offset: 0 },
          { transform: `translate(${((endX - startX) * 0.5).toFixed(0)}px, ${((endY - startY) * 0.5 - 26).toFixed(0)}px) scale(${isMate ? 1.82 : 1.48}) rotate(${isMate ? -28 : -16}deg)`, offset: 0.38 },
          { transform: `translate(${((endX - startX) * 0.92).toFixed(0)}px, ${((endY - startY) * 0.92 - 14).toFixed(0)}px) scale(${isMate ? 1.42 : 1.24}) rotate(${isMate ? 18 : 10}deg)`, offset: 0.72 },
          { transform: `translate(${(endX - startX).toFixed(0)}px, ${(endY - startY).toFixed(0)}px) scale(1.06) rotate(-4deg)`, offset: 0.88 },
          { transform: `translate(${(endX - startX).toFixed(0)}px, ${(endY - startY).toFixed(0)}px) scale(1) rotate(0deg)`, offset: 1 },
        ],
        { duration: 900, easing: 'cubic-bezier(0.22, 1, 0.36, 1)', fill: 'forwards' }
      );
      setTimeout(() => flyer.remove(), 940);
    }

    // 4. Floating Take Take Take Pill Banner: [!!] BRILLIANT / [👑] CHECKMATE / [??] BLUNDER
    if (pillLabel) {
      const pill = document.createElement('div');
      pill.className = `ttt-fx-pill pill-${mode}`;
      const ico = document.createElement('span');
      ico.className = 'pill-ico';
      ico.textContent = pillIcon || '!';
      const txt = document.createElement('span');
      txt.textContent = pillLabel;
      pill.append(ico, txt);

      const centerX = toRect.left - frameRect.left + toRect.width / 2;
      const topY = toRect.top - frameRect.top - 10;
      const clampedX = Math.max(82, Math.min(frameRect.width - 82, centerX));
      const clampedY = Math.max(24, topY);
      pill.style.left = `${clampedX}px`;
      pill.style.top = `${clampedY}px`;
      pill.style.transform = 'translate(-50%, -100%)';
      boardFrameEl.appendChild(pill);

      pill.animate(
        [
          { transform: 'translate(-50%, -70%) scale(0.45)', opacity: 0, offset: 0 },
          { transform: 'translate(-50%, -108%) scale(1.08)', opacity: 1, offset: 0.18 },
          { transform: 'translate(-50%, -102%) scale(1)', opacity: 1, offset: 0.78 },
          { transform: 'translate(-50%, -132%) scale(0.92)', opacity: 0, offset: 1 },
        ],
        { duration: Math.max(950, dur), easing: 'cubic-bezier(0.22, 1, 0.36, 1)', fill: 'forwards' }
      );
      setTimeout(() => pill.remove(), Math.max(1000, dur + 60));
    }
  }

  function triggerBlunderShake() {
    if (!boardFrameEl || prefersReducedMotion()) return;
    boardFrameEl.classList.remove('fx-blunder-shake');
    void boardFrameEl.offsetWidth;
    boardFrameEl.classList.add('fx-blunder-shake');
    setTimeout(() => boardFrameEl.classList.remove('fx-blunder-shake'), 320);
  }

  function triggerVictoryConfetti() {
    if (!boardFrameEl || prefersReducedMotion()) return;
    const colors = ['#1ee3a0', '#4ade80', '#facc15', '#38bdf8', '#f472b6', '#ffffff'];
    for (let i = 0; i < 22; i++) {
      const dot = document.createElement('span');
      dot.className = 'fx-confetti-dot';
      dot.style.background = colors[i % colors.length];
      dot.style.insetInlineStart = '50%';
      dot.style.insetBlockStart = '46%';
      boardFrameEl.appendChild(dot);
      const angle = (Math.PI * 2 * i) / 22 + (Math.random() - 0.5) * 0.25;
      const dist = 90 + Math.random() * 140;
      const tx = Math.cos(angle) * dist;
      const ty = Math.sin(angle) * dist - 40;
      dot.animate(
        [
          { transform: 'translate(-50%, -50%) scale(1) rotate(0deg)', opacity: 1 },
          { transform: `translate(calc(-50% + ${tx.toFixed(0)}px), calc(-50% + ${ty.toFixed(0)}px)) scale(0.4) rotate(${240 + i * 18}deg)`, opacity: 0 },
        ],
        { duration: 850 + Math.random() * 250, easing: 'cubic-bezier(0.16, 1, 0.3, 1)', fill: 'forwards' }
      );
      setTimeout(() => dot.remove(), 1150);
    }
  }

  function pulseCoachCard() {
    if (prefersReducedMotion()) return;
    for (const el of [document.getElementById('coach-card'), mobileCoachStrip]) {
      if (!el) continue;
      el.classList.remove('fx-slide-in');
      void el.offsetWidth;
      el.classList.add('fx-slide-in');
    }
  }

  // Mini SVG chessboard thumbnail generator for Recap Feed cards (respects viewer's color!)
  function createMiniBoardSvg(fen, lastMoveUci, orientation = 'white') {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 160 160');
    svg.setAttribute('class', 'recap-thumb');
    svg.setAttribute('role', 'img');
    svg.setAttribute('aria-label', 'Τελική θέση παρτίδας');

    const { board } = parseFen(fen || START_FEN);
    const lmFrom = lastMoveUci ? lastMoveUci.slice(0, 2) : null;
    const lmTo = lastMoveUci ? lastMoveUci.slice(2, 4) : null;

    for (let r = 0; r < 8; r++) {
      for (let c = 0; c < 8; c++) {
        const fileIdx = orientation === 'black' ? 7 - c : c;
        const rankNum = orientation === 'black' ? r + 1 : 8 - r;
        const sq = `${FILES[fileIdx]}${rankNum}`;
        const isLight = (fileIdx + rankNum) % 2 === 1;
        const rect = document.createElementNS(ns, 'rect');
        rect.setAttribute('x', String(c * 20));
        rect.setAttribute('y', String(r * 20));
        rect.setAttribute('width', '20');
        rect.setAttribute('height', '20');
        let fill = isLight ? '#e1e3fa' : '#7f77ea';
        if (sq === lmFrom || sq === lmTo) fill = isLight ? '#f5a6e6' : '#d27fd1';
        rect.setAttribute('fill', fill);
        svg.appendChild(rect);

        const piece = board[sq];
        if (piece) {
          const g = document.createElementNS(ns, 'g');
          g.setAttribute('transform', `translate(${c * 20}, ${r * 20}) scale(${20 / 45})`);
          appendPiecePaths(g, piece, 1.15);
          svg.appendChild(g);
        }
      }
    }
    return svg;
  }

  // Take Take Take "Your play" rounded-square classification badge row (Frame 02!)
  function renderBreakdown(barEl, legendEl, counts) {
    if (!barEl || !legendEl || !counts) return;
    while (barEl.firstChild) barEl.removeChild(barEl.firstChild);
    while (legendEl.firstChild) legendEl.removeChild(legendEl.firstChild);

    const brilliant = counts.brilliant || 0;
    const great = counts.excellent || 0;
    const good = (counts.best || 0) + (counts.good || 0);
    const inacc = counts.inaccuracy || 0;
    const mistake = counts.mistake || 0;
    const blunder = counts.blunder || 0;
    const total = brilliant + great + good + inacc + mistake + blunder || 1;

    const addSeg = (cls, val, title) => {
      if (val <= 0) return;
      const seg = document.createElement('span');
      seg.className = `class-seg ${cls}`;
      seg.style.inlineSize = `${(val / total) * 100}%`;
      seg.title = `${title}: ${val}`;
      barEl.appendChild(seg);
    };
    addSeg('seg-brilliant', brilliant, 'Λαμπρές (!!)');
    addSeg('seg-great', great, 'Εξαιρετικές (!)');
    addSeg('seg-good', good, 'Καλύτερες / Καλές (★ / ✓)');
    addSeg('seg-inacc', inacc, 'Ανακρίβειες (?!)');
    addSeg('seg-mistake', mistake, 'Λάθη (?)');
    addSeg('seg-blunder', blunder, 'Χοντρά λάθη (??)');

    legendEl.className = 'ttt-badges-grid';
    const items = [
      ['bg-brilliant', '!!', brilliant, 'Brilliant'],
      ['bg-great', '!', great, 'Great'],
      ['bg-good', '✓', good, 'Good / Best'],
      ['bg-inacc', '?!', inacc, 'Inaccuracy'],
      ['bg-mistake', '?', mistake, 'Mistake'],
      ['bg-blunder', '??', blunder, 'Blunder'],
    ];
    for (const [bgCls, sym, val, title] of items) {
      const tile = document.createElement('div');
      tile.className = 'ttt-badge-tile';
      tile.title = `${title}: ${val}`;
      const ico = document.createElement('span');
      ico.className = `ttt-badge-icon ${bgCls}`;
      ico.textContent = sym;
      const cnt = document.createElement('span');
      cnt.className = 'ttt-badge-cnt';
      cnt.textContent = String(val);
      tile.append(ico, cnt);
      legendEl.appendChild(tile);
    }
  }

  // --- Bilingual I18N (Greek 'el' / English 'en') ---
  const I18N = {
    el: {
      menu_play_bot: 'Παίξε με Bot',
      menu_pair: 'Pair with real player',
      menu_pgn: 'PGN Review',
      menu_train: 'Εκπαίδευση Bot',
      menu_install: 'Εγκατάσταση App',
      menu_sound: 'Ήχοι Παρτίδας',
      menu_theme: 'Εναλλαγή Θέματος',
      menu_settings: 'Κατάσταση & Ρυθμίσεις',
      menu_logout: 'Έξοδος',
      menu_login: 'Login with Lichess',
      btn_flip: '↕️ Περιστροφή',
      btn_resign: 'Παραίτηση',
      tab_coach: 'Coach',
      tab_recap: 'Recap',
      tab_puzzles: 'Γρίφοι',
      tab_profile: 'Προφίλ',
      menu_puzzles: 'Γρίφοι από Παρτίδες',
      menu_medals: 'Μετάλλια (Treasure Chest)',
      medals_title: '🏆 Treasure Chest · Μετάλλια',
      pz_solved: 'Λυμένοι',
      pz_streak: 'Σερί 🔥',
      pz_acc: 'Ακρίβεια',
      pz_progress: 'Πρόοδος',
      pz_empty_title: 'Γρίφοι από τις Παρτίδες σου',
      pz_empty_desc: 'Βρες τις χαμένες ευκαιρίες και διόρθωσε τα κρίσιμα λάθη από τις παρτίδες που έχεις παίξει και εκπαιδεύσει το bot (100% τοπικά με Stockfish, 0 tokens).',
      pz_start_btn: '🚀 Έναρξη Session Γρίφων',
      pz_hint: '💡 Υπόδειξη',
      pz_solution: '👁 Λύση',
      pz_next: 'Επόμενος →',
      pz_done_title: 'Ολοκλήρωσες το Session!',
      pz_replay_missed: 'Επανάληψη λαθών',
      pz_restart: 'Νέος γύρος',
      pz_refresh: '🔄 Νέοι γρίφοι από παρτίδες',
      fp_title: 'Fair Play Ενεργό',
      fp_desc: 'Σε ζωντανές παρτίδες εναντίον πραγματικών παικτών (ή rated), η μπάρα αξιολόγησης, τα βελάκια best move και ο AI προπονητής αποκρύπτονται πλήρως. Μόλις ολοκληρωθεί η παρτίδα, θα ξεκλειδωθεί η πλήρης ανάλυση!',
      ready: 'Έτοιμο',
      choose_game: 'Επίλεξε παρτίδα ή ξεκίνησε αγώνα',
      btn_symbols: 'Σύμβολα',
      white_acc: '⚪ Ακρίβεια Λευκών',
      black_acc: '⚫ Ακρίβεια Μαύρων',
      eval_curve: 'Καμπύλη Αξιολόγησης',
      chart_hint: 'Κλικ σε κίνηση για άλμα',
      game_moves: 'Κινήσεις Παρτίδας',
      btn_load: 'Φόρτωση',
      btn_load_more: '↓ Περισσότερες παρτίδες',
      btn_clear: 'Καθαρισμός',
      btn_train_selected: 'Εκπαίδευση Bot από επιλεγμένες',
      pairing_title: 'Pair with real player',
      pairing_lead: 'Σε ζωντανές παρτίδες εναντίον πραγματικών παικτών ενεργοποιείται αυτόματα το Fair Play (απόκρυψη eval bar, βελακίων και AI).',
      seek_title: '🎲 Τυχαίο Ζευγάρωμα (Board API)',
      seek_hint: 'Υποστηρίζει Rapid & Classical χρόνους.',
      chal_title: '🎯 Άμεση Πρόκληση',
      chal_hint: 'Όλοι οι χρόνοι (Bullet, Blitz, Rapid, Classical).',
      lbl_time: 'Χρόνος (λεπτά)',
      lbl_inc: 'Προσαύξηση (δευτ.)',
      lbl_rated: 'Αξιολογημένη παρτίδα (Rated)',
      lbl_color: 'Χρώμα',
      btn_seek: 'Αναζήτηση Αντιπάλου',
      btn_send_challenge: 'Αποστολή Πρόκλησης',
      lang_toggle: 'English',
      recap_ph: 'Lichess username (ή κενό για demo)',
      review_btn: 'AI Review',
      select_lbl: 'Επιλογή',
      mode_demo: 'Λειτουργία Ανάλυσης & Demo',
      moves_unit: 'ημικινήσεις',
      quota_title: 'Δικλείδα ασφαλείας Tokens (1/3)',
      btn_add_own_key: '🔑 Δικό μου Gemini Key',
      btn_play_now: 'Παίξε τώρα',
      critique_history: '📜 Ιστορικό Κριτικής (Scroll)',
      btn_manage_gemini_key: '🔑 Προσωπικό Gemini API Key',
      gemini_dlg_title: '🔑 Προσωπικό Gemini API Key',
      gemini_dlg_desc: 'Η εφαρμογή ξεκινά χωρίς χρήση tokens (Stockfish + βάση PGN). Αν θέλεις πιο πλούσια, φυσική ανάλυση παρτίδας και κινήσεων, μπορείς να συνδέσεις το δικό σου δωρεάν Gemini API Key.',
      upgrade_title: 'Λειτουργία χωρίς tokens',
      upgrade_desc: 'Ξεκινάς δωρεάν με Stockfish + βάση PGN (0 tokens). Θέλεις να εισάγεις τον δικό σου λογαριασμό AI (Gemini API Key) για αναβαθμισμένη κριτική παρτίδας και κινήσεων;',
      btn_upgrade_connect: '🔑 Εισαγωγή AI',
      btn_not_now: 'Όχι τώρα',
      pgn_llm_chk: 'Αναβάθμιση κριτικής με το δικό σου AI / Gemini Key (0 server tokens)',
      btn_remove_key: 'Αφαίρεση Key',
      btn_continue_free: 'Συνέχεια δωρεάν (0 tokens)',
      btn_save_key: 'Ενεργοποίηση Key',
      welcome_headline: 'Μάθε από τα λάθη σου.',
      welcome_tagline: 'Παίξε απέναντι στην καλύτερη εκδοχή του εαυτού σου, εκπαιδεύοντας ένα AI bot με τις παιγμένες παρτίδες σου στο Lichess.',
    },
    en: {
      menu_play_bot: 'Play vs Bot',
      menu_pair: 'Pair with real player',
      menu_pgn: 'PGN Review',
      menu_train: 'Train Bot',
      menu_install: 'Install App',
      menu_sound: 'Game Sounds',
      menu_theme: 'Toggle Theme',
      menu_settings: 'Status & Settings',
      menu_logout: 'Sign out',
      menu_login: 'Login with Lichess',
      btn_flip: '↕️ Flip',
      btn_resign: 'Resign',
      tab_coach: 'Coach',
      tab_recap: 'Recap',
      tab_puzzles: 'Puzzles',
      tab_profile: 'Profile',
      menu_puzzles: 'Puzzles from My Games',
      menu_medals: 'Medals (Treasure Chest)',
      medals_title: '🏆 Treasure Chest · Medals',
      pz_solved: 'Solved',
      pz_streak: 'Streak 🔥',
      pz_acc: 'Accuracy',
      pz_progress: 'Progress',
      pz_empty_title: 'Puzzles from Your Games',
      pz_empty_desc: 'Find missed tactics and fix critical mistakes from the exact games you trained your bot on (100% local Stockfish, 0 tokens).',
      pz_start_btn: '🚀 Start Puzzle Session',
      pz_hint: '💡 Hint',
      pz_solution: '👁 Solution',
      pz_next: 'Next →',
      pz_done_title: 'Session Complete!',
      pz_replay_missed: 'Replay missed',
      pz_restart: 'New round',
      pz_refresh: '🔄 Refresh puzzles from games',
      fp_title: 'Fair Play Active',
      fp_desc: 'During live games against real players (or rated games), the evaluation bar, best-move arrows, and AI Coach are completely hidden. Full analysis unlocks automatically once the game finishes!',
      ready: 'Ready',
      choose_game: 'Choose a game or start playing',
      btn_symbols: 'Symbols',
      white_acc: '⚪ White Accuracy',
      black_acc: '⚫ Black Accuracy',
      eval_curve: 'Evaluation Curve',
      chart_hint: 'Click to jump to move',
      game_moves: 'Game Moves',
      btn_load: 'Load',
      btn_load_more: '↓ Load more games',
      btn_clear: 'Clear',
      btn_train_selected: 'Train Bot from selected',
      pairing_title: 'Pair with real player',
      pairing_lead: 'Fair Play automatically locks the evaluation bar, arrows, and AI Coach during live games against real players.',
      seek_title: '🎲 Random Seek (Board API)',
      seek_hint: 'Supports Rapid & Classical time controls.',
      chal_title: '🎯 Direct Challenge',
      chal_hint: 'All time controls (Bullet, Blitz, Rapid, Classical).',
      lbl_time: 'Time (min)',
      lbl_inc: 'Increment (sec)',
      lbl_rated: 'Rated game',
      lbl_color: 'Color',
      btn_seek: 'Find Opponent',
      btn_send_challenge: 'Send Challenge',
      lang_toggle: 'Ελληνικά',
      recap_ph: 'Lichess username (blank for demo)',
      review_btn: 'AI Review',
      select_lbl: 'Select',
      mode_demo: 'Analysis & Demo Mode',
      moves_unit: 'plies',
      quota_title: 'Token Safety Guard (1/3)',
      btn_add_own_key: '🔑 Use my Gemini Key',
      btn_play_now: 'Play now',
      critique_history: '📜 Critique History (Scroll)',
      btn_manage_gemini_key: '🔑 Personal Gemini API Key',
      gemini_dlg_title: '🔑 Personal Gemini API Key',
      gemini_dlg_desc: 'The app starts with zero token usage (Stockfish + PGN database). Connect your own free Gemini API Key anytime for richer, upgraded game and move commentary.',
      upgrade_title: 'Token-free mode',
      upgrade_desc: 'You are running free with Stockfish + PGN database (0 tokens). Want to connect your own AI account (Gemini API Key) for upgraded game and move commentary?',
      btn_upgrade_connect: '🔑 Add AI Key',
      btn_not_now: 'Not now',
      pgn_llm_chk: 'Upgrade review with your own AI / Gemini Key (0 server tokens)',
      btn_remove_key: 'Remove Key',
      btn_continue_free: 'Continue free (0 tokens)',
      btn_save_key: 'Activate Key',
      welcome_headline: 'Learn from your mistakes.',
      welcome_tagline: 'Play against the best version of yourself by training an AI bot on your own Lichess games.',
    },
  };

  let currentLang = localStorage.getItem('chess_lang') === 'en' ? 'en' : 'el';
  const t = (key) => (I18N[currentLang] && I18N[currentLang][key]) || I18N.el[key] || key;

  function applyLanguage(lang) {
    currentLang = lang === 'en' ? 'en' : 'el';
    localStorage.setItem('chess_lang', currentLang);
    document.documentElement.lang = currentLang;

    for (const el of document.querySelectorAll('[data-i18n]')) {
      const k = el.dataset.i18n;
      if (I18N[currentLang][k]) el.textContent = I18N[currentLang][k];
    }
    const langLabel = document.getElementById('lang-label');
    if (langLabel) langLabel.textContent = t('lang_toggle');
    const recapInput = document.getElementById('recap-username-input');
    if (recapInput) recapInput.placeholder = t('recap_ph');
    if (state.mode === 'idle' && fairPlayTextEl) {
      fairPlayTextEl.textContent = t('mode_demo');
    }
    if (movesCountEl) {
      const n = Math.max(0, state.steps.length - 1);
      movesCountEl.textContent = `${n} ${t('moves_unit')}`;
    }
  }

  const langBtn = document.getElementById('btn-lang-toggle');
  if (langBtn) {
    langBtn.addEventListener('click', () => {
      applyLanguage(currentLang === 'el' ? 'en' : 'el');
      loadRecapFeed(document.getElementById('recap-username-input')?.value.trim() || body.dataset.username || '');
    });
  }
  applyLanguage(currentLang);

  // Auto-close hamburger menu popover whenever an action inside it is clicked
  const navMenuPopover = document.getElementById('nav-menu-popover');
  function closeNavMenu() {
    if (!navMenuPopover) return;
    try {
      if (typeof navMenuPopover.hidePopover === 'function' && navMenuPopover.matches(':popover-open')) {
        navMenuPopover.hidePopover();
      }
    } catch { /* ignore */ }
  }
  if (navMenuPopover) {
    navMenuPopover.addEventListener('click', (e) => {
      const action = e.target.closest('button, a');
      if (action && action.id !== 'btn-sound-toggle' && action.id !== 'btn-theme-toggle' && action.id !== 'btn-lang-toggle') {
        closeNavMenu();
      }
    });
  }

  // Fallback for browsers without Popover API
  if (!Object.hasOwn(HTMLElement.prototype, 'popover') && navMenuPopover) {
    const menuBtn = document.getElementById('btn-menu-toggle');
    if (menuBtn) {
      menuBtn.addEventListener('click', () => navMenuPopover.classList.toggle('hidden'));
    }
  }

  // Toast helper (supports Popover API with safe fallback)
  let toastTimer = null;
  function showToast(msg) {
    toastEl.textContent = msg;
    try {
      if (typeof toastEl.showPopover === 'function') {
        toastEl.showPopover();
      } else {
        toastEl.classList.remove('hidden');
      }
    } catch {
      // already open
    }
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      try {
        if (typeof toastEl.hidePopover === 'function') toastEl.hidePopover();
      } catch { /* ignore */ }
    }, 3400);
  }

  // Light-dismiss fallback for browsers without <dialog closedby="any"> (e.g. Safari)
  if (!('closedBy' in HTMLDialogElement.prototype)) {
    const isOutside = (e, dialog) => {
      const r = dialog.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    for (const dialog of document.querySelectorAll('dialog[closedby="any"]')) {
      let downOutside = false;
      dialog.addEventListener('pointerdown', (e) => { downOutside = isOutside(e, dialog); });
      dialog.addEventListener('pointerup', (e) => { if (downOutside && isOutside(e, dialog)) dialog.close(); });
    }
  }

  // Invoker command fallback if commandfor isn't supported
  if (!('commandForElement' in HTMLButtonElement.prototype)) {
    for (const btn of document.querySelectorAll('button[command="show-modal"][commandfor]')) {
      btn.addEventListener('click', () => {
        const dlg = document.getElementById(btn.getAttribute('commandfor'));
        if (dlg && typeof dlg.showModal === 'function') dlg.showModal();
      });
    }
  }

  // Theme Toggle
  const themeBtn = document.getElementById('btn-theme-toggle');
  const savedTheme = localStorage.getItem('chess_theme');
  if (savedTheme === 'light' || savedTheme === 'dark') {
    document.documentElement.setAttribute('data-theme', savedTheme);
  }
  themeBtn.addEventListener('click', () => {
    const cur = document.documentElement.getAttribute('data-theme');
    const prefersDark = matchMedia('(prefers-color-scheme: dark)').matches;
    const effective = cur || (prefersDark ? 'dark' : 'light');
    const next = effective === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    localStorage.setItem('chess_theme', next);
  });

  // Parse FEN into 8x8 map
  function parseFen(fen) {
    const [placement, turn] = fen.split(' ');
    const ranks = placement.split('/');
    const board = {};
    for (let r = 0; r < 8; r++) {
      let fileIdx = 0;
      for (const ch of ranks[r]) {
        if (ch >= '1' && ch <= '8') {
          fileIdx += Number(ch);
        } else {
          const sq = `${FILES[fileIdx]}${8 - r}`;
          board[sq] = ch;
          fileIdx += 1;
        }
      }
    }
    return { board, turn: turn === 'b' ? 'black' : 'white' };
  }

  function sqToCoords(sq) {
    const file = FILES.indexOf(sq[0]);
    const rank = Number(sq[1]) - 1;
    const col = state.orientation === 'white' ? file : 7 - file;
    const row = state.orientation === 'white' ? 7 - rank : rank;
    return { x: col * 100 + 50, y: row * 100 + 50 };
  }

  function renderArrows() {
    while (arrowsEl.firstChild) arrowsEl.removeChild(arrowsEl.firstChild);
    if (state.fairPlayLocked) return;

    const ns = 'http://www.w3.org/2000/svg';
    const defs = document.createElementNS(ns, 'defs');
    const addMarker = (id, color) => {
      const m = document.createElementNS(ns, 'marker');
      m.setAttribute('id', id);
      m.setAttribute('markerWidth', '4');
      m.setAttribute('markerHeight', '4');
      m.setAttribute('refX', '2.5');
      m.setAttribute('refY', '2');
      m.setAttribute('orient', 'auto');
      const p = document.createElementNS(ns, 'polygon');
      p.setAttribute('points', '0 0, 4 2, 0 4');
      p.setAttribute('fill', color);
      m.appendChild(p);
      defs.appendChild(m);
    };
    addMarker('arrow-best', 'rgba(92, 158, 49, 0.88)');
    addMarker('arrow-brilliant', 'rgba(27, 172, 166, 0.9)');
    addMarker('arrow-great', 'rgba(74, 144, 226, 0.88)');
    addMarker('arrow-inacc', 'rgba(229, 179, 23, 0.9)');
    addMarker('arrow-mistake', 'rgba(230, 126, 34, 0.88)');
    addMarker('arrow-played', 'rgba(202, 52, 49, 0.88)');
    arrowsEl.appendChild(defs);

    const drawArrow = (uci, color, markerId, width) => {
      if (!uci || uci.length < 4) return;
      const from = uci.slice(0, 2);
      const to = uci.slice(2, 4);
      const p1 = sqToCoords(from);
      const p2 = sqToCoords(to);
      const dx = p2.x - p1.x;
      const dy = p2.y - p1.y;
      const len = Math.hypot(dx, dy) || 1;
      const endX = p2.x - (dx / len) * 20;
      const endY = p2.y - (dy / len) * 20;

      const line = document.createElementNS(ns, 'line');
      line.setAttribute('x1', String(p1.x));
      line.setAttribute('y1', String(p1.y));
      line.setAttribute('x2', String(endX));
      line.setAttribute('y2', String(endY));
      line.setAttribute('stroke', color);
      line.setAttribute('stroke-width', String(width));
      line.setAttribute('stroke-linecap', 'round');
      line.setAttribute('marker-end', `url(#${markerId})`);
      arrowsEl.appendChild(line);
    };

    if (state.inCheck && state.lastMove && state.lastMove.to) {
      const { board: curB, turn: curT } = parseFen(state.fen);
      const targetKing = curT === 'white' ? 'K' : 'k';
      const kingSq = Object.keys(curB).find((k) => curB[k] === targetKing);
      if (kingSq && kingSq !== state.lastMove.to) {
        const p1 = sqToCoords(state.lastMove.to);
        const p2 = sqToCoords(kingSq);
        const dx = p2.x - p1.x;
        const dy = p2.y - p1.y;
        const len = Math.hypot(dx, dy) || 1;
        const endX = p2.x - (dx / len) * 26;
        const endY = p2.y - (dy / len) * 26;

        const wLine = document.createElementNS(ns, 'line');
        wLine.setAttribute('x1', String(p1.x));
        wLine.setAttribute('y1', String(p1.y));
        wLine.setAttribute('x2', String(endX));
        wLine.setAttribute('y2', String(endY));
        wLine.setAttribute('stroke', 'rgba(255, 255, 255, 0.92)');
        wLine.setAttribute('stroke-width', '14');
        wLine.setAttribute('stroke-linecap', 'round');
        arrowsEl.appendChild(wLine);

        const midX = (p1.x + endX) / 2;
        const midY = (p1.y + endY) / 2;
        const badgeC = document.createElementNS(ns, 'circle');
        badgeC.setAttribute('cx', String(midX));
        badgeC.setAttribute('cy', String(midY));
        badgeC.setAttribute('r', '18');
        badgeC.setAttribute('fill', '#ffffff');
        badgeC.setAttribute('stroke', '#eb6647');
        badgeC.setAttribute('stroke-width', '3');
        arrowsEl.appendChild(badgeC);
        const boltT = document.createElementNS(ns, 'text');
        boltT.setAttribute('x', String(midX));
        boltT.setAttribute('y', String(midY + 6));
        boltT.setAttribute('text-anchor', 'middle');
        boltT.setAttribute('font-size', '19');
        boltT.textContent = '⚡';
        arrowsEl.appendChild(boltT);
      }
    }

    if (state.bestMoveUci) {
      drawArrow(state.bestMoveUci, 'rgba(92, 158, 49, 0.84)', 'arrow-best', 13);
    }
    const step = state.steps[state.currentPly];
    if (step && step.facts && step.uci) {
      const cls = step.facts.classification;
      if (cls === 'blunder') drawArrow(step.uci, 'rgba(202, 52, 49, 0.86)', 'arrow-played', 10);
      else if (cls === 'mistake') drawArrow(step.uci, 'rgba(230, 126, 34, 0.86)', 'arrow-mistake', 9);
      else if (cls === 'inaccuracy') drawArrow(step.uci, 'rgba(229, 179, 23, 0.86)', 'arrow-inacc', 8);
      else if (cls === 'brilliant') drawArrow(step.uci, 'rgba(27, 172, 166, 0.86)', 'arrow-brilliant', 10);
      else if (cls === 'excellent') drawArrow(step.uci, 'rgba(74, 144, 226, 0.84)', 'arrow-great', 9);
    }
  }

  function renderBoard(anim = null) {
    const { board, turn } = parseFen(state.fen);
    while (boardEl.firstChild) boardEl.removeChild(boardEl.firstChild);

    const legalTargets = state.selectedSq ? (state.legalMoves[state.selectedSq] || []) : [];
    const curStep = state.steps[state.currentPly];
    const badgeFacts = (!state.fairPlayLocked && curStep && curStep.facts && state.lastMove) ? curStep.facts : null;

    for (let row = 0; row < 8; row++) {
      for (let col = 0; col < 8; col++) {
        const fileIdx = state.orientation === 'white' ? col : 7 - col;
        const rankNum = state.orientation === 'white' ? 8 - row : row + 1;
        const sq = `${FILES[fileIdx]}${rankNum}`;
        const isLight = (fileIdx + rankNum) % 2 === 1;

        const btn = document.createElement('button');
        btn.type = 'button';
        btn.dataset.square = sq;
        btn.className = `sq ${isLight ? 'light' : 'dark'}`;
        btn.setAttribute('role', 'gridcell');
        const piece = board[sq];
        btn.setAttribute('aria-label', piece ? `${sq} ${piece}` : sq);

        if (state.lastMove && (state.lastMove.from === sq || state.lastMove.to === sq)) {
          btn.classList.add('last-move');
        }
        if (badgeFacts && state.lastMove.to === sq) {
          btn.classList.add(`sq-cls-${badgeFacts.classification}`);
          if (badgeFacts.captured_piece) btn.classList.add('capture-pulse');
        }
        if (state.selectedSq === sq) {
          btn.classList.add('selected');
        }
        if (state.inCheck && piece && ((turn === 'white' && piece === 'K') || (turn === 'black' && piece === 'k'))) {
          btn.classList.add('in-check');
        }
        if (legalTargets.includes(sq)) {
          btn.classList.add(piece ? 'legal-capture' : 'legal-dot');
        }

        if (col === 0) {
          const rLbl = document.createElement('span');
          rLbl.className = 'coord-rank';
          rLbl.textContent = String(rankNum);
          btn.appendChild(rLbl);
        }
        if (row === 7) {
          const fLbl = document.createElement('span');
          fLbl.className = 'coord-file';
          fLbl.textContent = FILES[fileIdx];
          btn.appendChild(fLbl);
        }
        if (piece) {
          btn.appendChild(createPieceSvg(piece));
        }

        // On-board move classification badge + signature Take Take Take square tint (Frames 03 & 12)
        if (badgeFacts && state.lastMove.to === sq) {
          if (badgeFacts.classification === 'brilliant') btn.classList.add('ttt-sq-brilliant');
          else if (badgeFacts.classification === 'blunder') btn.classList.add('ttt-sq-blunder');
          else if (badgeFacts.classification === 'best') btn.classList.add('ttt-sq-best');
          const badge = document.createElement('span');
          badge.className = `move-badge-sq badge-${badgeFacts.classification}`;
          badge.textContent = badgeFacts.classification_symbol;
          badge.title = `${badgeFacts.classification_label_el}: ${badgeFacts.san}`;
          badge.setAttribute('aria-label', badgeFacts.classification_label_el);
          btn.appendChild(badge);
        }
        // Check / checkmate lightning marker (Frame 03 Ka7!)
        if (state.inCheck && piece && ((turn === 'white' && piece === 'K') || (turn === 'black' && piece === 'k'))) {
          const bolt = document.createElement('span');
          bolt.className = 'ttt-check-bolt';
          bolt.textContent = '⚡';
          bolt.setAttribute('aria-hidden', 'true');
          btn.appendChild(bolt);
        }

        btn.addEventListener('click', () => handleSquareClick(sq));
        boardEl.appendChild(btn);
      }
    }
    renderArrows();

    if (anim && anim.from && anim.to) {
      const movedPiece = board[anim.to];
      const isMate = Boolean(badgeFacts && badgeFacts.is_checkmate);
      const isBrilliant = Boolean(badgeFacts && badgeFacts.classification === 'brilliant');

      if (!isMate && !isBrilliant) {
        animatePieceMove(anim.from, anim.to, movedPiece);
      }
      if (anim.captured) {
        triggerCaptureVanish(anim.to, anim.captured, anim.from);
        if (!isMate && !isBrilliant) {
          triggerTttSpotlight('capture', anim.from, anim.to, movedPiece, null, null);
        }
      }
      if (badgeFacts) {
        if (isMate) {
          triggerTttSpotlight('checkmate', anim.from, anim.to, movedPiece, 'CHECKMATE', '👑');
          triggerVictoryConfetti();
        } else if (isBrilliant) {
          triggerTttSpotlight('brilliant', anim.from, anim.to, movedPiece, 'BRILLIANT', '!!');
          triggerSquareRipple(anim.to, 'brilliant');
        } else if (badgeFacts.classification === 'blunder') {
          triggerTttSpotlight('blunder', anim.from, anim.to, movedPiece, 'BLUNDER', '??');
          triggerSquareRipple(anim.to, 'blunder');
          triggerBlunderShake();
        } else if (badgeFacts.classification === 'best') {
          triggerSquareRipple(anim.to, 'best');
        } else if (badgeFacts.captured_piece) {
          triggerSquareRipple(anim.to, 'capture');
        }
      }
    }

    if (boardFrameEl) {
      boardFrameEl.classList.toggle('fx-check-glow', Boolean(state.inCheck));
      boardFrameEl.classList.toggle(
        'fx-brilliant-glow',
        Boolean(badgeFacts && badgeFacts.classification === 'brilliant' && !state.inCheck)
      );
    }
  }

  function updateEvalBar() {
    if (state.fairPlayLocked) {
      evalRailEl.classList.add('hidden');
      boardShellEl.classList.add('no-eval');
      return;
    }
    evalRailEl.classList.remove('hidden');
    boardShellEl.classList.remove('no-eval');

    let pct = 50;
    let label = '0.0';
    if (state.mateWhite !== null && state.mateWhite !== undefined) {
      pct = state.mateWhite > 0 ? 96 : 4;
      label = state.mateWhite === 0 ? '#' : `M${Math.abs(state.mateWhite)}`;
    } else {
      const clamped = Math.max(-1000, Math.min(1000, state.evalWhiteCp));
      pct = 50 + (Math.tanh(clamped / 360) * 46);
      const pawns = state.evalWhiteCp / 100;
      label = `${pawns >= 0 ? '+' : ''}${pawns.toFixed(1)}`;
    }
    evalFillEl.style.blockSize = `${pct.toFixed(1)}%`;
    evalLabelEl.textContent = label;
  }

  function applyFairPlayUI(locked, badgeText) {
    state.fairPlayLocked = locked;
    fairPlayBadgeEl.classList.toggle('locked', locked);
    fairPlayIconEl.textContent = locked ? '🔒' : '🛡️';
    fairPlayTextEl.textContent = badgeText;
    fairPlayLockCard.classList.toggle('hidden', !locked);
    coachContentEl.classList.toggle('hidden', locked);
    if (locked && mobileCoachStrip) mobileCoachStrip.classList.add('hidden');
    updateEvalBar();
    renderArrows();
  }

  function renderCoachPanel(step) {
    if (!step) return;
    const facts = step.facts;
    moveClassPill.className = 'move-class-pill';
    while (factsGridEl.firstChild) factsGridEl.removeChild(factsGridEl.firstChild);

    if (!facts) {
      moveClassPill.textContent = 'Θέση';
      moveSanTitle.textContent = step.san || 'Έναρξη';
      commentSourceTag.textContent = '3-Tier Engine';
      coachCommentEl.textContent = step.comment || 'Έτοιμο για ανάλυση.';
      if (mobileCoachStrip && mobClassPill && mobSanTitle && mobCoachText) {
        mobileCoachStrip.classList.toggle('hidden', state.fairPlayLocked);
        mobClassPill.className = 'move-class-pill';
        mobClassPill.textContent = 'Θέση';
        mobSanTitle.textContent = step.san || 'Έναρξη';
        mobCoachText.textContent = coachCommentEl.textContent;
      }
      return;
    }

    moveClassPill.classList.add(`cls-${facts.classification}`);
    const enLabel = facts.classification_label_en ? ` (${facts.classification_label_en})` : '';
    moveClassPill.textContent = `${facts.classification_symbol} ${facts.classification_label_el}`;
    moveClassPill.title = `${facts.classification_label_el}${enLabel}: ${facts.classification_desc_el || ''}`;
    moveSanTitle.textContent = `${facts.move_number}. ${facts.san} (${facts.color_el})`;

    const sourceLabelMap = {
      gemini: 'Gemini Flash',
      rule_based: 'Rule-based EL',
      skipped: 'Ήρεμη κίνηση',
      intro: 'Αρχή',
    };
    commentSourceTag.textContent = sourceLabelMap[step.comment_source] || step.comment_source || 'AI Coach';

    if (step.comment) {
      coachCommentEl.textContent = step.comment;
    } else if (step.comment_source === 'skipped') {
      coachCommentEl.textContent = `Ήρεμη κίνηση (μεταβολή ${facts.eval_diff_cp >= 0 ? '+' : ''}${(facts.eval_diff_cp / 100).toFixed(2)}) — δεν απαιτείται παρέμβαση προπονητή.`;
    }

    // Mirror compact AI commentary right below the board on mobile / tablet
    if (mobileCoachStrip && mobClassPill && mobSanTitle && mobCoachText) {
      mobileCoachStrip.classList.toggle('hidden', state.fairPlayLocked);
      mobClassPill.className = moveClassPill.className;
      mobClassPill.textContent = moveClassPill.textContent;
      mobSanTitle.textContent = moveSanTitle.textContent;
      mobCoachText.textContent = coachCommentEl.textContent;
      if (mobLastUserCritique) {
        const showPrev =
          state.mode === 'sandbox' &&
          state.lastUserStep &&
          state.lastUserStep.ply !== step.ply &&
          state.lastUserStep.comment;
        if (showPrev) {
          const uf = state.lastUserStep.facts;
          const lbl = uf ? `${uf.move_number}. ${uf.san} (${uf.classification_symbol})` : state.lastUserStep.san;
          mobLastUserCritique.textContent = `Η κίνησή σου ${lbl}: ${state.lastUserStep.comment}`;
          mobLastUserCritique.classList.remove('hidden');
        } else {
          mobLastUserCritique.classList.add('hidden');
        }
      }
    }
    renderCritiqueFeed();
    pulseCoachCard();

    const addChip = (label) => {
      const chip = document.createElement('span');
      chip.className = 'fact-chip';
      chip.textContent = label;
      factsGridEl.appendChild(chip);
    };

    const diffPawns = facts.eval_diff_cp / 100;
    addChip(`Δ: ${diffPawns >= 0 ? '+' : ''}${diffPawns.toFixed(2)}`);
    if (typeof facts.move_accuracy === 'number') {
      addChip(`Ακρίβεια: ${facts.move_accuracy.toFixed(1)}%`);
    }
    if (facts.best_move_san && facts.best_move_san !== facts.san) {
      addChip(`Καλύτερη: ${facts.best_move_san}`);
    }
    if (facts.hanging_pieces_after && facts.hanging_pieces_after.length) {
      const h = facts.hanging_pieces_after[0];
      addChip(`Κρεμασμένο: ${h.piece_name_el} ${h.square}`);
    }
    if (facts.lost_castling_right && facts.lost_castling_right.length) {
      addChip('Απώλεια ροκέ');
    }
    if (facts.double_attack_targets && facts.double_attack_targets.length) {
      addChip('Διπλή απειλή!');
    }
    if (facts.gives_check) addChip('Σαχ +');
    if (facts.is_checkmate) addChip('Ματ #');
    if (facts.strategic) {
      if (facts.strategic.phase_el) addChip(`Φάση: ${facts.strategic.phase_el}`);
      for (const lbl of (facts.strategic.labels_el || [])) {
        addChip(`🎯 ${lbl}`);
      }
    }
  }

  function renderCritiqueFeed(autoScroll = false) {
    if (!critiqueFeedWrap || !critiqueFeedEl) return;
    const entries = state.steps.filter((s, idx) => idx > 0 && (s.comment || (s.facts && s.facts.classification)));
    if (!entries.length || state.fairPlayLocked) {
      critiqueFeedWrap.classList.add('hidden');
      return;
    }
    critiqueFeedWrap.classList.remove('hidden');
    if (critiqueFeedCount) critiqueFeedCount.textContent = String(entries.length);

    // Fast path: if only active ply changed (or same entry list), just toggle .is-active
    const sig = entries.map((e) => `${e.ply}:${e.comment_source || ''}:${e.comment ? e.comment.length : 0}`).join('|');
    if (critiqueFeedEl.dataset.sig === sig && critiqueFeedEl.children.length === entries.length) {
      for (const el of critiqueFeedEl.children) {
        el.classList.toggle('is-active', Number(el.dataset.ply) === state.currentPly);
      }
      if (autoScroll) critiqueFeedEl.scrollTop = critiqueFeedEl.scrollHeight;
      return;
    }
    critiqueFeedEl.dataset.sig = sig;

    while (critiqueFeedEl.firstChild) critiqueFeedEl.removeChild(critiqueFeedEl.firstChild);
    const frag = document.createDocumentFragment();
    for (const st of entries) {
      const f = st.facts || {};
      const isBotMove = state.mode === 'sandbox' && f.color && f.color !== state.playerColor;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.dataset.ply = String(st.ply);
      btn.className = `critique-item ${isBotMove ? 'is-bot' : 'is-user'}${st.ply === state.currentPly ? ' is-active' : ''}`;
      btn.setAttribute('role', 'listitem');

      const head = document.createElement('div');
      head.className = 'critique-item-head';
      const titleWrap = document.createElement('span');
      titleWrap.className = 'critique-item-title';

      const pill = document.createElement('span');
      pill.className = `move-class-pill${f.classification ? ` cls-${f.classification}` : ''}`;
      pill.textContent = f.classification_symbol || '•';
      const mvTxt = document.createElement('span');
      const mvPrefix = f.move_number ? `${f.move_number}${f.color === 'black' ? '...' : '.'} ` : '';
      mvTxt.textContent = `${mvPrefix}${st.san || ''}${isBotMove ? ` · @${BOT_USERNAME}` : ''}`;
      titleWrap.append(pill, mvTxt);

      const src = document.createElement('span');
      src.className = 'muted-hint';
      src.textContent = st.comment_source === 'gemini' ? 'Gemini' : (f.classification_label_el || '');
      head.append(titleWrap, src);

      const bodyP = document.createElement('p');
      bodyP.className = 'critique-item-text';
      bodyP.textContent = st.comment || (f.eval_diff_cp != null
        ? `Ήρεμη κίνηση (Δ ${f.eval_diff_cp >= 0 ? '+' : ''}${(f.eval_diff_cp / 100).toFixed(2)})`
        : '');

      btn.append(head, bodyP);
      btn.addEventListener('click', () => goToPly(st.ply));
      frag.appendChild(btn);
    }
    critiqueFeedEl.appendChild(frag);
    if (autoScroll) {
      critiqueFeedEl.scrollTop = critiqueFeedEl.scrollHeight;
    }
  }

  function applyQuotaBanner(payload) {
    if (!payload) return;
    if (payload.quota_guard_triggered) {
      const msg = payload.quota_message || 'Φτάσαμε στο όριο του 1/3 του δωρεάν Gemini. Εισήγαγε το δικό σου API key για συνέχεια.';
      if (quotaGuardBanner && quotaGuardText) {
        quotaGuardText.textContent = msg;
        quotaGuardBanner.classList.remove('hidden');
      }
      if (!state.quotaAlertShown) {
        state.quotaAlertShown = true;
        showToast('⚠️ Δικλείδα tokens (1/3): σταμάτησε το server Gemini. Πρόσθεσε δικό σου API key.');
      }
    } else if (payload.quota && !payload.quota.guard_triggered && quotaGuardBanner) {
      quotaGuardBanner.classList.add('hidden');
    }
  }

  function cancelPendingBotMove() {
    state.botDelayToken += 1;
    if (state.botDelayTimer) {
      clearTimeout(state.botDelayTimer);
      state.botDelayTimer = null;
    }
    if (state.botDelayInterval) {
      clearInterval(state.botDelayInterval);
      state.botDelayInterval = null;
    }
    if (state.skipBotDelay) {
      state.skipBotDelay();
      state.skipBotDelay = null;
    }
    if (botCountdownBar) botCountdownBar.classList.add('hidden');
    if (mobBotCountdown) mobBotCountdown.classList.add('hidden');
    state.waitingBot = false;
  }

  function waitBeforeBotMove(durationMs, token) {
    return new Promise((resolve) => {
      const start = Date.now();
      const finish = () => {
        if (state.botDelayTimer) {
          clearTimeout(state.botDelayTimer);
          state.botDelayTimer = null;
        }
        if (state.botDelayInterval) {
          clearInterval(state.botDelayInterval);
          state.botDelayInterval = null;
        }
        state.skipBotDelay = null;
        if (botCountdownBar) botCountdownBar.classList.add('hidden');
        if (mobBotCountdown) mobBotCountdown.classList.add('hidden');
        resolve(token === state.botDelayToken);
      };

      state.skipBotDelay = finish;
      const updateUI = () => {
        const elapsed = Date.now() - start;
        const leftMs = Math.max(0, durationMs - elapsed);
        const leftSec = Math.ceil(leftMs / 1000);
        const pct = Math.max(0, (leftMs / durationMs) * 100);
        const msg = currentLang === 'en'
          ? `⏳ Read your critique — @${BOT_USERNAME} plays in ${leftSec}s…`
          : `⏳ Διάβασε την κριτική σου — το @${BOT_USERNAME} παίζει σε ${leftSec}s…`;
        if (botCountdownBar && botCountdownText && botCountdownFill) {
          botCountdownBar.classList.remove('hidden');
          botCountdownText.textContent = msg;
          botCountdownFill.style.inlineSize = `${pct}%`;
        }
        if (mobBotCountdown && mobBotCountdownText && mobCountdownFill) {
          mobBotCountdown.classList.remove('hidden');
          mobBotCountdownText.textContent = msg;
          mobCountdownFill.style.inlineSize = `${pct}%`;
        }
      };

      updateUI();
      state.botDelayInterval = setInterval(updateUI, 150);
      state.botDelayTimer = setTimeout(finish, durationMs);
    });
  }

  if (btnSkipBotDelay) {
    btnSkipBotDelay.addEventListener('click', () => {
      if (state.skipBotDelay) state.skipBotDelay();
    });
  }

  function renderMovesList() {
    while (movesListEl.firstChild) movesListEl.removeChild(movesListEl.firstChild);
    const moveSteps = state.steps.slice(1);
    movesCountEl.textContent = `${moveSteps.length} ${t('moves_unit')}`;

    for (let i = 0; i < moveSteps.length; i += 2) {
      const numEl = document.createElement('span');
      numEl.className = 'move-num';
      numEl.textContent = `${Math.floor(i / 2) + 1}.`;
      movesListEl.appendChild(numEl);

      for (const offset of [0, 1]) {
        const s = moveSteps[i + offset];
        if (!s) {
          movesListEl.appendChild(document.createElement('span'));
          continue;
        }
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = `move-btn${state.currentPly === s.ply ? ' active' : ''}`;
        const sanSpan = document.createElement('span');
        sanSpan.textContent = s.san;
        btn.appendChild(sanSpan);

        if (s.facts && !state.fairPlayLocked && ['brilliant', 'excellent', 'inaccuracy', 'mistake', 'blunder'].includes(s.facts.classification)) {
          const sym = document.createElement('span');
          sym.className = `move-sym-${s.facts.classification}`;
          sym.textContent = s.facts.classification_symbol;
          sym.title = s.facts.classification_label_el;
          btn.appendChild(sym);
        }
        btn.addEventListener('click', () => goToPly(s.ply));
        movesListEl.appendChild(btn);
      }
    }
  }

  function renderEvalChart() {
    while (evalChartEl.firstChild) evalChartEl.removeChild(evalChartEl.firstChild);
    if (state.steps.length < 2) return;

    const ns = 'http://www.w3.org/2000/svg';
    const w = 400;
    const h = 84;
    const midY = h / 2;

    const zeroLine = document.createElementNS(ns, 'line');
    zeroLine.setAttribute('x1', '0');
    zeroLine.setAttribute('x2', String(w));
    zeroLine.setAttribute('y1', String(midY));
    zeroLine.setAttribute('y2', String(midY));
    zeroLine.setAttribute('stroke', 'currentColor');
    zeroLine.setAttribute('stroke-opacity', '0.18');
    zeroLine.setAttribute('stroke-dasharray', '3 3');
    evalChartEl.appendChild(zeroLine);

    const coords = state.steps.map((s, idx) => {
      const x = (idx / (state.steps.length - 1)) * w;
      const clamped = Math.max(-700, Math.min(700, s.eval_white_cp || 0));
      const y = midY - (clamped / 700) * (midY - 12);
      return { x, y, step: s };
    });
    const pts = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`);

    const area = document.createElementNS(ns, 'polygon');
    area.setAttribute('points', `0,${midY} ${pts.join(' ')} ${w},${midY}`);
    area.setAttribute('fill', '#6c28fe');
    area.setAttribute('fill-opacity', '0.10');
    evalChartEl.appendChild(area);

    const line = document.createElementNS(ns, 'polyline');
    line.setAttribute('points', pts.join(' '));
    line.setAttribute('fill', 'none');
    line.setAttribute('stroke', '#3b3d47');
    line.setAttribute('stroke-opacity', '0.88');
    line.setAttribute('stroke-width', '2');
    line.setAttribute('stroke-linejoin', 'round');
    evalChartEl.appendChild(line);

    // Take Take Take floating badge pins directly on eval graph (Frames 02, 03, 05!)
    const pinColors = {
      brilliant: '#3fc4c1',
      excellent: '#13b36e',
      mistake: '#f27038',
      inaccuracy: '#eb8671',
      blunder: '#d94126',
    };
    const bigPins = [];
    for (const c of coords) {
      const cls = c.step?.facts?.classification;
      if (!cls || !pinColors[cls]) continue;
      if (cls === 'brilliant' || cls === 'blunder') {
        bigPins.push({ ...c, cls });
      } else {
        const dot = document.createElementNS(ns, 'circle');
        dot.setAttribute('cx', c.x.toFixed(1));
        dot.setAttribute('cy', c.y.toFixed(1));
        dot.setAttribute('r', '3.3');
        dot.setAttribute('fill', pinColors[cls]);
        dot.setAttribute('stroke', '#ffffff');
        dot.setAttribute('stroke-width', '1.1');
        evalChartEl.appendChild(dot);
      }
    }
    for (const bp of bigPins.slice(-6)) {
      const g = document.createElementNS(ns, 'g');
      const bw = 18;
      const bh = 14;
      const rx = Math.max(2, Math.min(w - bw - 2, bp.x - bw / 2));
      const ry = Math.max(2, Math.min(h - bh - 2, bp.y - bh - 3));
      const stem = document.createElementNS(ns, 'line');
      stem.setAttribute('x1', bp.x.toFixed(1));
      stem.setAttribute('x2', bp.x.toFixed(1));
      stem.setAttribute('y1', bp.y.toFixed(1));
      stem.setAttribute('y2', (ry + bh / 2).toFixed(1));
      stem.setAttribute('stroke', pinColors[bp.cls]);
      stem.setAttribute('stroke-width', '1.4');
      g.appendChild(stem);
      const rect = document.createElementNS(ns, 'rect');
      rect.setAttribute('x', rx.toFixed(1));
      rect.setAttribute('y', ry.toFixed(1));
      rect.setAttribute('width', String(bw));
      rect.setAttribute('height', String(bh));
      rect.setAttribute('rx', '4');
      rect.setAttribute('fill', pinColors[bp.cls]);
      rect.setAttribute('stroke', '#ffffff');
      rect.setAttribute('stroke-width', '1.1');
      g.appendChild(rect);
      const txt = document.createElementNS(ns, 'text');
      txt.setAttribute('x', (rx + bw / 2).toFixed(1));
      txt.setAttribute('y', (ry + bh / 2 + 3.2).toFixed(1));
      txt.setAttribute('text-anchor', 'middle');
      txt.setAttribute('fill', '#ffffff');
      txt.setAttribute('font-size', '8.2');
      txt.setAttribute('font-weight', '900');
      txt.textContent = bp.cls === 'brilliant' ? '!!' : '??';
      g.appendChild(txt);
      evalChartEl.appendChild(g);
    }

    const markerX = (state.currentPly / (state.steps.length - 1)) * w;
    const marker = document.createElementNS(ns, 'line');
    marker.setAttribute('x1', String(markerX));
    marker.setAttribute('x2', String(markerX));
    marker.setAttribute('y1', '0');
    marker.setAttribute('y2', String(h));
    marker.setAttribute('stroke', '#6c28fe');
    marker.setAttribute('stroke-width', '2.2');
    evalChartEl.appendChild(marker);
  }

  evalChartEl.addEventListener('click', (e) => {
    if (state.steps.length < 2) return;
    const rect = evalChartEl.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const ply = Math.round(ratio * (state.steps.length - 1));
    goToPly(ply);
  });

  function goToPly(ply, shouldPlaySound = true) {
    if (!state.steps.length) return;
    const prevPly = state.currentPly;
    const target = Math.max(0, Math.min(state.steps.length - 1, ply));
    state.currentPly = target;
    const step = state.steps[target];
    state.fen = step.fen;
    state.selectedSq = null;
    state.evalWhiteCp = step.eval_white_cp || 0;
    state.mateWhite = step.mate_white ?? null;
    state.bestMoveUci = state.fairPlayLocked ? null : (step.best_move_uci || null);
    state.lastMove = step.uci ? { from: step.uci.slice(0, 2), to: step.uci.slice(2, 4) } : null;
    state.inCheck = Boolean(step.facts && step.facts.gives_check);

    const prevStep = state.steps[prevPly];
    const anim = (target === prevPly + 1 && state.lastMove)
      ? {
          ...state.lastMove,
          captured: prevStep ? parseFen(prevStep.fen).board[state.lastMove.to] : null,
        }
      : null;
    updateEvalBar();
    renderBoard(anim);
    renderMovesList();
    renderEvalChart();
    if (!state.fairPlayLocked) renderCoachPanel(step);
    if (shouldPlaySound && target !== prevPly) playStepSound(step);
  }

  // Tabs (AI Coach / Recap / Bot Profile Report)
  const tabCoach = document.getElementById('tab-coach');
  const tabRecap = document.getElementById('tab-recap');
  const tabPuzzles = document.getElementById('tab-puzzles');
  const tabProfile = document.getElementById('tab-profile');
  const panelCoach = document.getElementById('panel-coach');
  const panelRecap = document.getElementById('panel-recap');
  const panelPuzzles = document.getElementById('panel-puzzles');
  const panelProfile = document.getElementById('panel-profile');

  function switchTab(name) {
    const map = [
      ['coach', tabCoach, panelCoach],
      ['recap', tabRecap, panelRecap],
      ['puzzles', tabPuzzles, panelPuzzles],
      ['profile', tabProfile, panelProfile],
    ];
    for (const [key, btn, panel] of map) {
      if (!btn || !panel) continue;
      const active = key === name;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-selected', String(active));
      panel.classList.toggle('hidden', !active);
    }
    for (const dBtn of document.querySelectorAll('.dock-btn[data-dock-tab]')) {
      dBtn.classList.toggle('active', dBtn.dataset.dockTab === name);
    }
  }
  for (const dBtn of document.querySelectorAll('.dock-btn[data-dock-tab]')) {
    dBtn.addEventListener('click', () => {
      const target = dBtn.dataset.dockTab;
      switchTab(target);
      if (target === 'puzzles' && !puzzleState.loaded) loadPuzzlesSession(false);
    });
  }
  document.getElementById('btn-dock-play')?.addEventListener('click', () => {
    document.getElementById('btn-play-bot')?.click();
  });
  tabCoach.addEventListener('click', () => switchTab('coach'));
  tabRecap.addEventListener('click', () => switchTab('recap'));
  if (tabPuzzles) tabPuzzles.addEventListener('click', () => {
    switchTab('puzzles');
    if (!puzzleState.loaded) loadPuzzlesSession(false);
  });
  if (tabProfile) tabProfile.addEventListener('click', () => switchTab('profile'));
  const menuPuzzlesBtn = document.getElementById('btn-menu-puzzles');
  if (menuPuzzlesBtn) {
    menuPuzzlesBtn.addEventListener('click', () => {
      document.getElementById('nav-menu-popover')?.hidePopover?.();
      switchTab('puzzles');
      if (!puzzleState.loaded) loadPuzzlesSession(false);
    });
  }

  // Controls
  document.getElementById('btn-first').addEventListener('click', () => goToPly(0));
  document.getElementById('btn-prev').addEventListener('click', () => goToPly(state.currentPly - 1));
  document.getElementById('btn-next').addEventListener('click', () => goToPly(state.currentPly + 1));
  document.getElementById('btn-last').addEventListener('click', () => goToPly(state.steps.length - 1));
  document.getElementById('btn-flip').addEventListener('click', () => {
    state.orientation = state.orientation === 'white' ? 'black' : 'white';
    renderBoard();
  });

  document.addEventListener('keydown', (e) => {
    if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName)) return;
    if (e.key === 'ArrowLeft') goToPly(state.currentPly - 1);
    else if (e.key === 'ArrowRight') goToPly(state.currentPly + 1);
    else if (e.key === 'Home') goToPly(0);
    else if (e.key === 'End') goToPly(state.steps.length - 1);
  });

  // --- Sandbox / Live Move Interaction ---

  async function refreshSandboxLegal() {
    const resp = await fetch('/api/sandbox/legal', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ fen: state.fen }),
    });
    const data = await resp.json();
    state.legalMoves = data.legal || {};
    state.inCheck = Boolean(data.in_check);
    return data;
  }

  function promptPromotion(from, to) {
    return new Promise((resolve) => {
      const dlg = document.getElementById('dialog-promotion');
      const choices = document.getElementById('promo-choices');
      const handler = (e) => {
        const btn = e.target.closest('button[data-piece]');
        if (!btn) return;
        choices.removeEventListener('click', handler);
        dlg.close();
        resolve(`${from}${to}${btn.dataset.piece}`);
      };
      choices.addEventListener('click', handler);
      dlg.showModal();
    });
  }

  async function handleSquareClick(sq) {
    if (state.waitingBot) return;
    if (state.mode !== 'sandbox' && state.mode !== 'live_lichess' && state.mode !== 'puzzle') {
      return;
    }

    if (state.mode === 'puzzle') {
      const pz = currentPuzzle();
      if (!pz || puzzleState.solvedCurrent) return;
      if (!state.selectedSq) {
        if (state.legalMoves[sq]) {
          state.selectedSq = sq;
          renderBoard();
        }
        return;
      }
      if (sq === state.selectedSq) {
        state.selectedSq = null;
        renderBoard();
        return;
      }
      const targets = state.legalMoves[state.selectedSq] || [];
      if (!targets.includes(sq)) {
        state.selectedSq = state.legalMoves[sq] ? sq : null;
        renderBoard();
        return;
      }
      const from = state.selectedSq;
      state.selectedSq = null;
      let uci = `${from}${sq}`;
      const { board } = parseFen(state.fen);
      const movingPiece = board[from];
      if (movingPiece && movingPiece.toLowerCase() === 'p' && (sq[1] === '8' || sq[1] === '1')) {
        uci = await promptPromotion(from, sq);
      }
      await submitPuzzleAttempt(uci);
      return;
    }

    if (state.mode === 'sandbox') {
      const { turn } = parseFen(state.fen);
      if (turn !== state.playerColor) return;

      if (!state.selectedSq) {
        if (state.legalMoves[sq]) {
          state.selectedSq = sq;
          renderBoard();
        }
        return;
      }

      if (sq === state.selectedSq) {
        state.selectedSq = null;
        renderBoard();
        return;
      }

      const targets = state.legalMoves[state.selectedSq] || [];
      if (!targets.includes(sq)) {
        state.selectedSq = state.legalMoves[sq] ? sq : null;
        renderBoard();
        return;
      }

      const from = state.selectedSq;
      state.selectedSq = null;
      await submitSandboxMove(`${from}${sq}`);
    } else if (state.mode === 'live_lichess' && state.liveGameId) {
      const { turn } = parseFen(state.fen);
      if (turn !== state.playerColor) return;

      if (!state.selectedSq) {
        if (state.legalMoves[sq]) {
          state.selectedSq = sq;
          renderBoard();
        }
        return;
      }
      if (sq === state.selectedSq) {
        state.selectedSq = null;
        renderBoard();
        return;
      }
      const targets = state.legalMoves[state.selectedSq] || [];
      if (!targets.includes(sq)) {
        state.selectedSq = state.legalMoves[sq] ? sq : null;
        renderBoard();
        return;
      }
      const from = state.selectedSq;
      state.selectedSq = null;
      let uci = `${from}${sq}`;
      // Detect pawn promotion
      const { board } = parseFen(state.fen);
      const movingPiece = board[from];
      if (movingPiece && movingPiece.toLowerCase() === 'p' && (sq[1] === '8' || sq[1] === '1')) {
        uci = await promptPromotion(from, sq);
      }
      renderBoard();
      const resp = await fetch(`/api/board/game/${state.liveGameId}/move/${uci}`, { method: 'POST' });
      if (!resp.ok) showToast('Η κίνηση δεν έγινε δεκτή από το Lichess.');
    }
  }

  async function submitSandboxMove(uci) {
    const resp = await fetch('/api/sandbox/move', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ fen: state.fen, uci }),
    });
    const data = await resp.json();
    if (data.needs_promotion) {
      const fullUci = await promptPromotion(uci.slice(0, 2), uci.slice(2, 4));
      return submitSandboxMove(fullUci);
    }
    if (!resp.ok || !data.ok) {
      showToast(data.error || 'Παράνομη κίνηση.');
      return;
    }

    const prevBoardMap = parseFen(state.fen).board;
    state.fen = data.fen;
    state.lastMove = { from: data.uci.slice(0, 2), to: data.uci.slice(2, 4) };
    const capturedByPlayer = prevBoardMap[state.lastMove.to] || null;
    state.inCheck = Boolean(data.in_check);

    // Optimistic instant board update (piece moves immediately without waiting for Stockfish!)
    const newStep = {
      ply: state.steps.length,
      fen: data.fen,
      san: data.san,
      uci: data.uci,
      eval_white_cp: state.evalWhiteCp,
      mate_white: state.mateWhite,
      best_move_uci: null,
      facts: null,
      comment: currentLang === 'en' ? 'Analyzing move…' : 'Ανάλυση κίνησης…',
      comment_source: 'intro',
    };
    state.steps.push(newStep);
    state.lastUserStep = newStep;
    state.currentPly = newStep.ply;
    renderBoard({ ...state.lastMove, captured: capturedByPlayer });
    renderMovesList();
    playSound(data.in_check ? 'check' : (capturedByPlayer ? 'capture' : 'move'));

    // Run live Stockfish + Coach analysis in background right after snappy board render
    const analysisResp = await fetch('/api/analyze-position', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        fen_before: data.fen_before,
        last_move_uci: data.uci,
        fen: data.fen,
        is_live: false,
        use_llm: true,
      }),
    });
    const analysis = await analysisResp.json();
    applyQuotaBanner(analysis);
    state.evalWhiteCp = analysis.eval_white_cp || 0;
    state.mateWhite = analysis.mate_white ?? null;
    state.bestMoveUci = analysis.best_move_uci || null;

    newStep.eval_white_cp = state.evalWhiteCp;
    newStep.mate_white = state.mateWhite;
    newStep.best_move_uci = state.bestMoveUci;
    newStep.facts = analysis.facts;
    newStep.comment = analysis.comment;
    newStep.comment_source = analysis.comment_source;

    updateEvalBar();
    renderEvalChart();
    renderCoachPanel(newStep);
    renderCritiqueFeed(true);
    // Play only special feedback chime (move/capture/check sound already played optimistically!)
    if (newStep.facts && !state.fairPlayLocked) {
      evaluateMedalsForStep(newStep, state.steps);
      const cls = newStep.facts.classification;
      if (newStep.facts.is_checkmate) playSound('mate');
      else if (cls === 'blunder') playSound('blunder');
      else if (cls === 'brilliant' || cls === 'best') playSound('good');
    }

    if (data.game_over) {
      showToast(`Τέλος παρτίδας: ${data.result}`);
      return;
    }

    // Wait 5 seconds before the bot plays so the user can read their move critique!
    cancelPendingBotMove();
    const myToken = ++state.botDelayToken;
    state.waitingBot = true;
    const fenAtTrigger = state.fen;
    try {
      const botPromise = fetch('/api/demo/bot-move', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ fen: fenAtTrigger }),
      }).then((r) => r.json()).catch(() => null);

      const shouldProceed = await waitBeforeBotMove(5000, myToken);
      if (!shouldProceed || state.mode !== 'sandbox' || state.fen !== fenAtTrigger) return;

      const botData = await botPromise;
      if (!botData) return;
      if (botData.uci) {
        const applyResp = await fetch('/api/sandbox/move', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ fen: state.fen, uci: botData.uci }),
        });
        const applied = await applyResp.json();
        if (applied.ok) {
          const prevBotBoard = parseFen(state.fen).board;
          state.fen = applied.fen;
          state.lastMove = { from: applied.uci.slice(0, 2), to: applied.uci.slice(2, 4) };
          const capturedByBot = prevBotBoard[state.lastMove.to] || null;
          state.inCheck = Boolean(applied.in_check);

          // Optimistic instant bot move render!
          const sourceLabel = botData.source === 'user_profile'
            ? `από τις παρτίδες του @${botData.clone_target}`
            : botData.source === 'human_opening_book'
              ? 'ανθρώπινο opening book (ποικιλία ανοιγμάτων)'
              : botData.source === 'user_style_stockfish'
                ? `εκτός opening book — στυλ @${botData.clone_target} (Stockfish MultiPV)`
                : botData.source;
          const guardNote = botData.guard_triggered
            ? ` (Blunder Guard ενεργοποιήθηκε: απορρίφθηκε η ${botData.rejected_onnx_san} — απώλεια ${botData.eval_loss_cp} cp)`
            : '';
          const botStep = {
            ply: state.steps.length,
            fen: applied.fen,
            san: applied.san,
            uci: applied.uci,
            eval_white_cp: state.evalWhiteCp,
            mate_white: state.mateWhite,
            best_move_uci: null,
            facts: null,
            comment: `Το @${BOT_USERNAME} έπαιξε ${applied.san} [${sourceLabel}]${guardNote}.`,
            comment_source: 'rule_based',
          };
          state.steps.push(botStep);
          state.currentPly = botStep.ply;
          renderBoard({ ...state.lastMove, captured: capturedByBot });
          renderMovesList();
          renderCoachPanel(botStep);
          renderCritiqueFeed(true);
          playSound(applied.in_check ? 'check' : (capturedByBot ? 'capture' : 'move'));

          // Run legal-moves refresh and Stockfish eval IN PARALLEL
          const [, postAnalysisResp] = await Promise.all([
            refreshSandboxLegal(),
            fetch('/api/analyze-position', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({
                fen_before: applied.fen_before,
                last_move_uci: applied.uci,
                fen: applied.fen,
                is_live: false,
                use_llm: false,
              }),
            }),
          ]);
          const postAn = await postAnalysisResp.json();
          state.evalWhiteCp = postAn.eval_white_cp || 0;
          state.mateWhite = postAn.mate_white ?? null;
          state.bestMoveUci = postAn.best_move_uci || null;
          botStep.eval_white_cp = state.evalWhiteCp;
          botStep.mate_white = state.mateWhite;
          botStep.best_move_uci = state.bestMoveUci;
          botStep.facts = postAn.facts;

          updateEvalBar();
          renderEvalChart();
          renderCoachPanel(botStep);
          renderCritiqueFeed(true);
          if (applied.game_over) showToast(`Τέλος παρτίδας: ${applied.result}`);
        }
      }
    } finally {
      if (myToken === state.botDelayToken) state.waitingBot = false;
    }
  }

  // Helper: cleanly disconnect all live Lichess SSE streams (without logging out the user!)
  function disconnectLiveLichessStreams() {
    cancelPendingBotMove();
    let hadLive = false;
    if (state.eventSource) {
      state.eventSource.close();
      state.eventSource = null;
      hadLive = true;
    }
    if (state.globalEventSource) {
      state.globalEventSource.close();
      state.globalEventSource = null;
    }
    state.liveGameId = null;
    state.liveOpponent = null;
    state.liveRated = false;
    state.liveMovesStr = '';
    state.liveLastPgn = '';
    state.liveInitialFen = 'startpos';
    if (topClockEl) topClockEl.textContent = '—';
    if (bottomClockEl) bottomClockEl.textContent = '—';
    btnResign.classList.add('hidden');
    return hadLive;
  }

  // --- Play vs AI Coach Bot (auto-disconnects live Lichess streams & plays your local clone immediately!) ---
  document.getElementById('btn-play-bot').addEventListener('click', async () => {
    switchTab('coach');
    const wasLive = disconnectLiveLichessStreams();
    const resp = await fetch('/api/play-bot', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ color: 'white', time: 10, increment: 5, mode: 'local_sandbox' }),
    });
    const data = await resp.json();
    if (!resp.ok || !data.ok) {
      showToast(data.error || 'Αδυναμία έναρξης παρτίδας με bot.');
      return;
    }

    if (data.mode === 'lichess_bot' && data.game_id) {
      connectLiveLichessStream(data.game_id, BOT_USERNAME, false);
      showToast(`Στάλθηκε casual πρόκληση στο @${BOT_USERNAME}!`);
      return;
    }

    // Local Sandbox mode
    state.mode = 'sandbox';
    state.fen = START_FEN;
    state.playerColor = 'white';
    state.orientation = 'white';
    state.selectedSq = null;
    state.lastMove = null;
    state.evalWhiteCp = 0;
    state.mateWhite = null;
    state.bestMoveUci = null;
    state.lastUserStep = null;
    resetGameMedalTracker();
    const introComment = data.profile_active
      ? `Casual παρτίδα vs @${BOT_USERNAME} εκπαιδευμένο στις παρτίδες του @${data.clone_style} (${data.profile_summary?.games_analyzed || 0} παρτίδες, ${data.profile_summary?.positions_indexed || 0} θέσεις) + Stockfish Blunder Guard.`
      : `⚠️ Δεν έχει εκπαιδευτεί ακόμα προφίλ! Το @${BOT_USERNAME} παίζει με default engine. Πάτησε «🧬 Εκπαίδευση Bot» (πάνω δεξιά ή από το Recap Feed) για να μάθει τις δικές σου κινήσεις!`;
    state.steps = [
      {
        ply: 0,
        fen: START_FEN,
        san: 'Έναρξη',
        uci: null,
        eval_white_cp: 0,
        mate_white: null,
        best_move_uci: null,
        facts: null,
        comment: introComment,
        comment_source: 'intro',
      },
    ];
    state.currentPly = 0;
    summaryStripEl.classList.add('hidden');
    btnResign.classList.add('hidden');
    topPlayerName.textContent = `@${BOT_USERNAME}`;
    topPlayerRating.textContent = data.profile_active ? `Clone @${data.clone_style}` : (data.onnx_active ? 'ONNX Clone' : 'Untrained Fallback');
    bottomPlayerName.textContent = body.dataset.username || 'Εσύ';
    bottomPlayerRating.textContent = 'Λευκά';
    applyFairPlayUI(false, `Casual vs @${BOT_USERNAME} · Live AI Coach Ενεργό`);
    await refreshSandboxLegal();
    renderBoard();
    renderMovesList();
    renderEvalChart();
    renderCoachPanel(state.steps[0]);
    showToast(
      wasLive
        ? `Αποσυνδέθηκε το live Lichess stream — ξεκίνησε παρτίδα vs @${BOT_USERNAME}!`
        : `Ξεκίνησε casual παρτίδα vs @${BOT_USERNAME}!`
    );
  });

  // --- Lichess Live SSE Stream (Board + Clocks + Legal Moves + Fair Play) ---
  const topClockEl = document.getElementById('top-clock');
  const bottomClockEl = document.getElementById('bottom-clock');

  function formatClockMs(ms) {
    if (typeof ms !== 'number' || Number.isNaN(ms)) return '—';
    const totalSec = Math.max(0, Math.floor(ms / 1000));
    const m = Math.floor(totalSec / 60);
    const s = totalSec % 60;
    return `${m}:${String(s).padStart(2, '0')}`;
  }

  async function syncLiveMoves(movesStr, prevMoveCount) {
    const resp = await fetch('/api/board/sync-moves', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        initial_fen: state.liveInitialFen || 'startpos',
        moves: movesStr || '',
      }),
    });
    if (!resp.ok) return;
    const data = await resp.json();
    const prevLiveBoard = parseFen(state.fen).board;
    state.fen = data.fen;
    state.legalMoves = data.legal || {};
    state.inCheck = Boolean(data.in_check);
    state.lastMove = data.last_move ? { from: data.last_move.from, to: data.last_move.to } : null;
    state.steps = data.steps || [];
    state.currentPly = Math.max(0, state.steps.length - 1);
    state.liveLastPgn = data.pgn || '';

    const isNewMove = state.steps.length - 1 > prevMoveCount;
    const anim = (isNewMove && state.lastMove)
      ? { ...state.lastMove, captured: prevLiveBoard[state.lastMove.to] || null }
      : null;
    renderBoard(anim);
    renderMovesList();
    if (isNewMove) {
      if (data.is_checkmate) playSound('mate');
      else if (data.in_check) playSound('check');
      else playSound('move');
    }
  }

  function connectLiveLichessStream(gameId, opponent, rated) {
    if (state.liveGameId === gameId && state.eventSource) return;
    if (state.eventSource) state.eventSource.close();
    switchTab('coach');
    state.mode = 'live_lichess';
    state.liveGameId = gameId;
    state.liveOpponent = opponent || 'Lichess Player';
    state.liveRated = Boolean(rated);
    state.liveInitialFen = 'startpos';
    state.liveMovesStr = '';
    state.selectedSq = null;
    btnResign.classList.remove('hidden');
    summaryStripEl.classList.add('hidden');

    const isBot = (state.liveOpponent || '').toLowerCase() === BOT_USERNAME.toLowerCase() && !state.liveRated;
    applyFairPlayUI(!isBot, isBot ? `Casual vs @${BOT_USERNAME} · Coach Ενεργό` : `Fair Play Ενεργό · vs ${state.liveOpponent}`);

    const es = new EventSource(`/api/board/game/stream/${gameId}`);
    state.eventSource = es;

    es.onmessage = async (ev) => {
      let msg;
      try { msg = JSON.parse(ev.data); } catch { return; }
      if (msg.type === 'error') {
        showToast('Αποσύνδεση από Lichess live stream.');
        es.close();
        state.eventSource = null;
        return;
      }
      if (typeof msg.coach_allowed === 'boolean') {
        const locked = !msg.coach_allowed;
        applyFairPlayUI(
          locked,
          locked ? `Fair Play Ενεργό · vs ${state.liveOpponent}` : `Coach Ξεκλειδωμένο · ${state.liveOpponent}`
        );
      }
      if (msg.type === 'gameFull') {
        const w = msg.white?.name || msg.white?.id || 'White';
        const b = msg.black?.name || msg.black?.id || 'Black';
        if (msg.opponent_name) state.liveOpponent = msg.opponent_name;
        if (msg.my_color === 'black' || msg.my_color === 'white') {
          state.playerColor = msg.my_color;
          state.orientation = msg.my_color;
        }
        state.liveInitialFen = msg.initialFen || 'startpos';
        if (state.playerColor === 'black') {
          topPlayerName.textContent = w;
          topPlayerRating.textContent = msg.white?.rating ? String(msg.white.rating) : 'White';
          bottomPlayerName.textContent = b;
          bottomPlayerRating.textContent = msg.black?.rating ? String(msg.black.rating) : 'Black';
        } else {
          topPlayerName.textContent = b;
          topPlayerRating.textContent = msg.black?.rating ? String(msg.black.rating) : 'Black';
          bottomPlayerName.textContent = w;
          bottomPlayerRating.textContent = msg.white?.rating ? String(msg.white.rating) : 'White';
        }
      }

      const st = msg.type === 'gameFull' ? msg.state : msg;
      if (st && typeof st.moves === 'string') {
        const prevCount = state.liveMovesStr ? state.liveMovesStr.trim().split(/\s+/).filter(Boolean).length : 0;
        if (st.moves !== state.liveMovesStr || msg.type === 'gameFull') {
          state.liveMovesStr = st.moves;
          await syncLiveMoves(st.moves, prevCount);
        }
        if (typeof st.wtime === 'number' && typeof st.btime === 'number') {
          if (state.playerColor === 'black') {
            if (topClockEl) topClockEl.textContent = formatClockMs(st.wtime);
            if (bottomClockEl) bottomClockEl.textContent = formatClockMs(st.btime);
          } else {
            if (topClockEl) topClockEl.textContent = formatClockMs(st.btime);
            if (bottomClockEl) bottomClockEl.textContent = formatClockMs(st.wtime);
          }
        }
      }

      if (st && st.status && st.status !== 'started' && st.status !== 'created') {
        btnResign.classList.add('hidden');
        es.close();
        state.eventSource = null;
        applyFairPlayUI(false, `Ολοκληρώθηκε (${st.status}) · AI Review Διαθέσιμο`);
        showToast(`Η παρτίδα ολοκληρώθηκε (${st.status})! Ξεκινάει το Post-Game AI Review…`);
        if (state.liveLastPgn) {
          await loadReviewFromPgn(state.liveLastPgn, {}, false);
        }
      }
    };
  }

  // Listen to Lichess global event stream + check currently playing games on boot
  async function attachLichessLiveDiscovery() {
    if (body.dataset.authenticated !== '1') return;

    try {
      const playingResp = await fetch('/api/account/playing');
      if (playingResp.ok) {
        const playingData = await playingResp.json();
        const active = (playingData.nowPlaying || [])[0];
        if (active && active.gameId) {
          const opp = active.opponent?.username || 'Lichess Player';
          showToast(`Βρέθηκε ενεργή παρτίδα στο Lichess vs ${opp}! Σύνδεση…`);
          connectLiveLichessStream(active.gameId, opp, Boolean(active.rated));
        }
      }
    } catch { /* ignore */ }

    if (state.globalEventSource) state.globalEventSource.close();
    const ges = new EventSource('/api/stream/event');
    state.globalEventSource = ges;
    ges.onmessage = (ev) => {
      let msg;
      try { msg = JSON.parse(ev.data); } catch { return; }
      if (msg.type === 'gameStart' && msg.game) {
        const gid = msg.game.gameId || msg.game.id;
        const opp = msg.game.opponent?.username || 'Lichess Player';
        if (gid) {
          const pairDlg = document.getElementById('dialog-pairing');
          if (pairDlg && pairDlg.open) pairDlg.close();
          showToast(`Νέα ζωντανή παρτίδα vs ${opp}!`);
          connectLiveLichessStream(gid, opp, Boolean(msg.game.rated));
        }
      }
    };
  }

  btnResign.addEventListener('click', async () => {
    if (!state.liveGameId) return;
    await fetch(`/api/board/game/${state.liveGameId}/resign`, { method: 'POST' });
    showToast('Παραιτήθηκες από την παρτίδα.');
    btnResign.classList.add('hidden');
  });

  // Reconnect Lichess live stream when user opens Pairing dialog
  const openPairingBtn = document.getElementById('btn-open-pairing');
  if (openPairingBtn) {
    openPairingBtn.addEventListener('click', () => {
      if (body.dataset.authenticated === '1' && !state.globalEventSource) {
        attachLichessLiveDiscovery();
      }
    });
  }

  // --- Pairing Dialog Forms ---
  const pairingFeedback = document.getElementById('pairing-feedback');
  document.getElementById('form-seek').addEventListener('submit', async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    pairingFeedback.textContent = 'Αναζήτηση αντιπάλου…';
    const resp = await fetch('/api/seek', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        time: Number(fd.get('time')),
        increment: Number(fd.get('increment')),
        rated: fd.get('rated') === 'on',
      }),
    });
    const data = await resp.json();
    pairingFeedback.textContent = data.message || data.error || 'Ολοκληρώθηκε.';
  });

  document.getElementById('form-challenge').addEventListener('submit', async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const username = String(fd.get('username') || '').trim();
    pairingFeedback.textContent = `Αποστολή πρόκλησης σε ${username}…`;
    const resp = await fetch('/api/challenge-player', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        username,
        time: Number(fd.get('time')),
        increment: Number(fd.get('increment')),
        color: String(fd.get('color') || 'random'),
      }),
    });
    const data = await resp.json();
    if (resp.ok && data.ok) {
      pairingFeedback.textContent = `Στάλθηκε πρόκληση στον/στην ${username}!`;
      if (data.game_id) {
        document.getElementById('dialog-pairing').close();
        connectLiveLichessStream(data.game_id, username, false);
      }
    } else {
      pairingFeedback.textContent = data.error || 'Η πρόκληση απέτυχε.';
    }
  });

  // --- Post-Game Review from PGN ---
  async function loadReviewFromPgn(pgn, meta = {}, useLlm = false) {
    switchTab('coach');
    if (state.eventSource) {
      state.eventSource.close();
      state.eventSource = null;
    }
    btnResign.classList.add('hidden');
    applyFairPlayUI(false, 'Post-Game AI Review · Ξεκλειδωμένο');
    coachCommentEl.textContent = 'Ανάλυση παρτίδας με Stockfish & Tactical Detector…';
    showToast('Εκτελείται ανάλυση παρτίδας…');

    const resp = await fetch('/api/review-game', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        pgn,
        moves: meta.moves || '',
        game_id: meta.id || '',
        use_llm: useLlm,
        max_plies: 300,
      }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      showToast(data.error || 'Αποτυχία ανάλυσης PGN.');
      return;
    }
    applyQuotaBanner(data);

    state.mode = 'review';
    state.steps = data.steps || [];
    state.currentPly = 0;
    const h = data.headers || {};
    const whiteName = meta.white || h.White || 'White';
    const blackName = meta.black || h.Black || 'Black';
    const whiteRating = meta.whiteRating ? String(meta.whiteRating) : (h.WhiteElo || 'White');
    const blackRating = meta.blackRating ? String(meta.blackRating) : (h.BlackElo || 'Black');
    const viewer = (
      body.dataset.username ||
      document.getElementById('recap-username-input')?.value.trim() ||
      ''
    ).toLowerCase();
    const viewerIsBlack = Boolean(viewer) && blackName.toLowerCase() === viewer;
    state.orientation = viewerIsBlack ? 'black' : 'white';

    const topDot = document.querySelector('#player-top .player-dot');
    const bottomDot = document.querySelector('#player-bottom .player-dot');
    if (viewerIsBlack) {
      topPlayerName.textContent = whiteName;
      topPlayerRating.textContent = whiteRating;
      bottomPlayerName.textContent = blackName;
      bottomPlayerRating.textContent = blackRating;
      if (topDot) topDot.className = 'player-dot white';
      if (bottomDot) bottomDot.className = 'player-dot black';
    } else {
      topPlayerName.textContent = blackName;
      topPlayerRating.textContent = blackRating;
      bottomPlayerName.textContent = whiteName;
      bottomPlayerRating.textContent = whiteRating;
      if (topDot) topDot.className = 'player-dot black';
      if (bottomDot) bottomDot.className = 'player-dot white';
    }

    if (data.summary) {
      summaryStripEl.classList.remove('hidden');
      whiteAccEl.textContent = `${data.summary.white_accuracy}%`;
      blackAccEl.textContent = `${data.summary.black_accuracy}%`;
      whiteAcplEl.textContent = `ACPL: ${data.summary.white_acpl}`;
      blackAcplEl.textContent = `ACPL: ${data.summary.black_acpl}`;
      if (data.summary.counts) {
        renderBreakdown(
          document.getElementById('white-class-bar'),
          document.getElementById('white-class-legend'),
          data.summary.counts.white
        );
        renderBreakdown(
          document.getElementById('black-class-bar'),
          document.getElementById('black-class-legend'),
          data.summary.counts.black
        );
      }
    }

    goToPly(Math.min(1, state.steps.length - 1), false);
    // Scan reviewed game once for newly earned Common / Uncommon / Rare / Unique medals!
    resetGameMedalTracker();
    for (const st of state.steps) {
      if (st && st.facts) evaluateMedalsForStep(st, state.steps);
    }
    showToast(`Ολοκληρώθηκε το AI Review (${data.engine})!`);
  }

  document.getElementById('form-pgn').addEventListener('submit', async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const pgn = String(fd.get('pgn') || '').trim();
    const useLlm = fd.get('use_llm') === 'on';
    document.getElementById('dialog-pgn').close();
    await loadReviewFromPgn(pgn, {}, useLlm);
  });

  // --- Recap Feed (with per-game selection checkboxes for targeted bot training) ---
  const recapGrid = document.getElementById('recap-grid');
  const recapSourceNote = document.getElementById('recap-source-note');
  const recapTrainBar = document.getElementById('recap-train-bar');
  const recapSelectedCountEl = document.getElementById('recap-selected-count');
  const selectedRecapGames = new Map(); // id -> game object

  function updateRecapSelectionBar() {
    const n = selectedRecapGames.size;
    if (recapTrainBar) recapTrainBar.classList.toggle('hidden', n === 0);
    if (recapSelectedCountEl) {
      recapSelectedCountEl.textContent = n === 1 ? '1 επιλεγμένη παρτίδα' : `${n} επιλεγμένες παρτίδες`;
    }
  }

  const clearSelBtn = document.getElementById('btn-recap-clear-sel');
  if (clearSelBtn) {
    clearSelBtn.addEventListener('click', () => {
      selectedRecapGames.clear();
      for (const cb of recapGrid.querySelectorAll('input[type="checkbox"]')) cb.checked = false;
      for (const card of recapGrid.querySelectorAll('.recap-card')) card.classList.remove('is-selected');
      updateRecapSelectionBar();
    });
  }

  const trainSelectedBtn = document.getElementById('btn-recap-train-selected');
  if (trainSelectedBtn) {
    trainSelectedBtn.addEventListener('click', async () => {
      const pgns = Array.from(selectedRecapGames.values()).map((g) => g.pgn).filter(Boolean);
      if (!pgns.length) return;
      trainSelectedBtn.disabled = true;
      try {
        const resp = await fetch('/api/bot/train-profile', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            username: body.dataset.username || document.getElementById('recap-username-input').value.trim() || 'custom',
            pgns,
            merge: true,
          }),
        });
        const data = await resp.json();
        showToast(data.message || data.error || 'Ολοκληρώθηκε.');
        if (resp.ok && data.profile) {
          renderActiveProfileCard(data.profile);
          loadHealth();
          switchTab('profile');
        }
      } finally {
        trainSelectedBtn.disabled = false;
      }
    });
  }

  const recapLoadMoreBtn = document.getElementById('btn-recap-load-more');
  const recapLoadedKeys = new Set();
  let recapCurrentUsername = '';
  let recapNextUntil = null;

  async function loadRecapFeed(username = '', opts = {}) {
    const append = Boolean(opts.append);
    const params = new URLSearchParams();
    if (username) params.set('username', username);
    params.set('max', '12');
    if (append && recapNextUntil) params.set('until', String(recapNextUntil));
    if (append && recapLoadMoreBtn) {
      recapLoadMoreBtn.disabled = true;
      recapLoadMoreBtn.textContent = currentLang === 'en' ? 'Loading…' : 'Φόρτωση…';
    }
    const resp = await fetch(`/api/games/recap?${params.toString()}`);
    const data = await resp.json();

    if (!append) {
      while (recapGrid.firstChild) recapGrid.removeChild(recapGrid.firstChild);
      recapLoadedKeys.clear();
      recapCurrentUsername = data.username || username || '';
    }
    recapNextUntil = data.next_until || null;

    if (!append && username) {
      try { localStorage.setItem('chess_recap_username', username); } catch {}
      const inp = document.getElementById('recap-username-input');
      if (inp && !inp.value.trim()) inp.value = username;
    }
    recapSourceNote.textContent =
      data.source === 'lichess'
        ? `Πρόσφατες παρτίδες από Lichess για @${data.username} (τίκαρε όσες θέλεις για εκπαίδευση bot)`
        : data.source === 'demo_empty'
          ? `Δεν βρέθηκαν παρτίδες για @${data.username} στο Lichess — προβάλλονται demo.`
          : data.source === 'demo_fallback'
            ? `Προσωρινή αδυναμία φόρτωσης από Lichess για @${data.username} — προβάλλονται demo.`
            : 'Συνδέσου με Lichess ή γράψε το username σου για να δεις τις δικές σου παρτίδες.';

    for (const [idx, g] of (data.games || []).entries()) {
      const gKey = g.id || `${g.white}-${g.black}-${g.date}`;
      if (recapLoadedKeys.has(gKey)) continue;
      recapLoadedKeys.add(gKey);
      const card = document.createElement('article');
      card.style.animationDelay = `${Math.min(idx * 35, 280)}ms`;
      card.className = `recap-card${selectedRecapGames.has(gKey) ? ' is-selected' : ''}`;

      // Left: graphical mini chessboard thumbnail of final position (oriented to viewer's color)
      const recapViewer = (data.username || body.dataset.username || '').toLowerCase();
      const thumbOrientation = (recapViewer && (g.black || '').toLowerCase() === recapViewer) ? 'black' : 'white';
      const thumb = createMiniBoardSvg(g.final_fen, g.last_move_uci, thumbOrientation);
      card.appendChild(thumb);

      // Right: visual matchup & metadata
      const bodyCol = document.createElement('div');
      bodyCol.className = 'recap-body';

      const top = document.createElement('div');
      top.className = 'recap-card-top';
      const selLabel = document.createElement('label');
      selLabel.className = 'recap-select-check';
      const selCb = document.createElement('input');
      selCb.type = 'checkbox';
      selCb.checked = selectedRecapGames.has(gKey);
      selCb.addEventListener('change', () => {
        if (selCb.checked) {
          selectedRecapGames.set(gKey, g);
          card.classList.add('is-selected');
        } else {
          selectedRecapGames.delete(gKey);
          card.classList.remove('is-selected');
        }
        updateRecapSelectionBar();
      });
      const selTxt = document.createElement('span');
      selTxt.textContent = t('select_lbl');
      selLabel.append(selCb, selTxt);

      const speed = document.createElement('span');
      speed.className = 'recap-speed';
      speed.textContent = g.perf || g.speed;
      top.append(selLabel, speed);

      const players = document.createElement('div');
      players.className = 'recap-players';
      const makePlayerRow = (colorCls, name, rating) => {
        const row = document.createElement('div');
        row.className = 'recap-player-line';
        const nm = document.createElement('span');
        nm.className = 'recap-player-name';
        const dot = document.createElement('span');
        dot.className = `player-dot ${colorCls}`;
        dot.setAttribute('aria-hidden', 'true');
        const txt = document.createElement('span');
        txt.textContent = name || '—';
        nm.append(dot, txt);
        const rt = document.createElement('span');
        rt.className = 'recap-player-rating';
        rt.textContent = rating ? String(rating) : '';
        row.append(nm, rt);
        return row;
      };
      players.append(
        makePlayerRow('white', g.white, g.whiteRating),
        makePlayerRow('black', g.black, g.blackRating)
      );

      const opening = document.createElement('p');
      opening.className = 'recap-opening';
      opening.textContent = g.opening || 'Standard Chess';
      opening.title = g.opening || '';

      const footer = document.createElement('div');
      footer.className = 'recap-footer';

      const chips = document.createElement('div');
      chips.className = 'recap-chip-row';
      const resPill = document.createElement('span');
      const viewer = (data.username || '').toLowerCase();
      let resClass = 'res-draw';
      let resLabel = '🤝 ½-½';
      if (g.winner === 'white' || g.winner === 'black') {
        const winnerName = (g.winner === 'white' ? g.white : g.black || '').toLowerCase();
        if (viewer && winnerName === viewer) {
          resClass = 'res-win';
          resLabel = '🏆 Νίκη';
        } else if (viewer && ((g.white || '').toLowerCase() === viewer || (g.black || '').toLowerCase() === viewer)) {
          resClass = 'res-loss';
          resLabel = '✖ Ήττα';
        } else {
          resClass = 'res-win';
          resLabel = g.winner === 'white' ? '🏆 1-0' : '🏆 0-1';
        }
      }
      resPill.className = `recap-result-pill ${resClass}`;
      resPill.textContent = resLabel;
      chips.appendChild(resPill);

      if (g.move_count) {
        const mc = document.createElement('span');
        mc.className = 'muted-hint';
        mc.textContent = `${g.move_count} κιν.`;
        chips.appendChild(mc);
      }

      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'btn btn-primary';
      btn.textContent = 'AI Review';
      btn.addEventListener('click', () => loadReviewFromPgn(g.pgn, g, false));
      footer.append(chips, btn);

      bodyCol.append(top, players, opening, footer);
      card.appendChild(bodyCol);
      recapGrid.appendChild(card);
    }

    if (recapLoadMoreBtn) {
      const canMore = data.source === 'lichess' && Boolean(data.has_more) && Boolean(recapNextUntil);
      recapLoadMoreBtn.classList.toggle('hidden', !canMore);
      recapLoadMoreBtn.disabled = false;
      recapLoadMoreBtn.textContent = t('btn_load_more');
    }
  }

  if (recapLoadMoreBtn) {
    recapLoadMoreBtn.addEventListener('click', () => {
      if (recapNextUntil) loadRecapFeed(recapCurrentUsername, { append: true });
    });
  }

  document.getElementById('recap-search-form').addEventListener('submit', (e) => {
    e.preventDefault();
    const val = document.getElementById('recap-username-input').value.trim();
    loadRecapFeed(val);
  });

  // Logout
  const logoutBtn = document.getElementById('btn-logout');
  if (logoutBtn) {
    logoutBtn.addEventListener('click', async () => {
      await fetch('/auth/logout', { method: 'POST' });
      location.reload();
    });
  }

  function renderProfileReport(profile) {
    const emptyEl = document.getElementById('profile-report-empty');
    const contentEl = document.getElementById('profile-report-content');
    if (!emptyEl || !contentEl) return;
    while (contentEl.firstChild) contentEl.removeChild(contentEl.firstChild);

    if (!profile || !profile.games_analyzed) {
      emptyEl.classList.remove('hidden');
      contentEl.classList.add('hidden');
      return;
    }
    emptyEl.classList.add('hidden');
    contentEl.classList.remove('hidden');

    const sf = profile.stockfish_eval;
    const arch = profile.archetype || { emoji: '♟️', name: 'Ισορροπημένος', summary: '' };
    const m = profile.style_metrics || {};

    // Hero Elo & Archetype card
    const hero = document.createElement('div');
    hero.className = 'elo-hero';
    const circle = document.createElement('div');
    circle.className = 'elo-badge-circle';
    const num = document.createElement('span');
    num.className = 'elo-badge-num';
    num.textContent = sf ? `~${sf.estimated_elo}` : '—';
    const lbl = document.createElement('span');
    lbl.className = 'elo-badge-lbl';
    lbl.textContent = sf ? 'Est. Elo' : 'No SF';
    circle.append(num, lbl);

    const meta = document.createElement('div');
    meta.className = 'elo-meta';
    const h3 = document.createElement('h3');
    h3.textContent = `${arch.emoji} ${arch.name} (@${profile.username})`;
    const sub = document.createElement('p');
    const perfsNote = (profile.perf_types && profile.perf_types.length)
      ? ` · Ρυθμοί: ${profile.perf_types.join(', ')}`
      : '';
    sub.textContent = sf
      ? `${sf.elo_tier} · ACPL: ${sf.acpl} cp · Ακρίβεια: ${sf.accuracy}% (${sf.samples_analyzed} θέσεις, ${sf.confidence || 'μέτρια'} αξιοπιστία)${perfsNote}`
      : `${profile.games_analyzed} παρτίδες · ${profile.positions_indexed} θέσεις${perfsNote}`;
    const desc = document.createElement('p');
    desc.textContent = arch.summary || '';
    meta.append(h3, sub, desc);
    hero.append(circle, meta);
    contentEl.appendChild(hero);

    // Playstyle Bars
    const styleSec = document.createElement('div');
    styleSec.className = 'report-section';
    const styleH = document.createElement('h3');
    styleH.textContent = '📊 Δείκτες Στυλ Παιχνιδιού';
    styleSec.appendChild(styleH);
    const addBar = (label, pct, valText) => {
      const row = document.createElement('div');
      row.className = 'metric-bar-row';
      const l = document.createElement('span');
      l.textContent = label;
      const track = document.createElement('div');
      track.className = 'metric-track';
      const fill = document.createElement('div');
      fill.className = 'metric-fill';
      fill.style.inlineSize = `${Math.max(4, Math.min(100, pct))}%`;
      track.appendChild(fill);
      const v = document.createElement('strong');
      v.style.textAlign = 'end';
      v.textContent = valText;
      row.append(l, track, v);
      styleSec.appendChild(row);
    };
    addBar('Επιθετικότητα', m.aggression_score || 0, `${Math.round(m.aggression_score || 0)}%`);
    addBar('Ποσοστό Ροκέ', (m.castling_rate || 0) * 100, `${Math.round((m.castling_rate || 0) * 100)}%`);
    addBar('Έγκαιρο Ροκέ', (m.early_castling_rate || 0) * 100, `${Math.round((m.early_castling_rate || 0) * 100)}%`);
    addBar('Συλλήψεις', Math.min(100, (m.capture_rate || 0) * 250), `${Math.round((m.capture_rate || 0) * 100)}%`);
    if (sf) {
      addBar('Καλές/★ SF', sf.best_rate * 100, `${Math.round(sf.best_rate * 100)}%`);
      addBar('Blunders (??)', Math.min(100, sf.blunder_rate * 300), `${Math.round(sf.blunder_rate * 100)}%`);
    }
    contentEl.appendChild(styleSec);

    // White & Black Repertoire with W/D/L bars
    const rep = profile.repertoire || { white: [], black: [] };
    for (const [side, title] of [['white', '⚪ Ανοίγματα με Λευκά'], ['black', '⚫ Ανοίγματα με Μαύρα']]) {
      const list = rep[side] || [];
      if (!list.length) continue;
      const sec = document.createElement('div');
      sec.className = 'report-section';
      const sh = document.createElement('h3');
      sh.textContent = title;
      sec.appendChild(sh);
      for (const op of list.slice(0, 4)) {
        const item = document.createElement('div');
        item.className = 'rep-item';
        const head = document.createElement('div');
        head.className = 'rep-item-head';
        const nm = document.createElement('strong');
        nm.textContent = op.name;
        const st = document.createElement('span');
        st.className = 'muted-hint';
        st.textContent = `${op.games} παρτ. · ${op.win_pct}% W`;
        head.append(nm, st);
        const bar = document.createElement('div');
        bar.className = 'rep-wdl-bar';
        for (const [cls, pct] of [['wdl-w', op.win_pct], ['wdl-d', op.draw_pct], ['wdl-l', op.loss_pct]]) {
          if (pct > 0) {
            const seg = document.createElement('span');
            seg.className = cls;
            seg.style.inlineSize = `${pct}%`;
            bar.appendChild(seg);
          }
        }
        item.append(head, bar);
        sec.appendChild(item);
      }
      contentEl.appendChild(sec);
    }

    // Strategic Recommendations
    const tips = profile.recommendations || [];
    if (tips.length) {
      const tSec = document.createElement('div');
      tSec.className = 'report-section';
      const th = document.createElement('h3');
      th.textContent = '💡 Προτάσεις Βελτίωσης';
      tSec.appendChild(th);
      const ul = document.createElement('ul');
      ul.className = 'tips-list';
      for (const tip of tips) {
        const li = document.createElement('li');
        li.textContent = tip;
        ul.appendChild(li);
      }
      tSec.appendChild(ul);
      contentEl.appendChild(tSec);
    }

    const actionRow = document.createElement('div');
    actionRow.style.display = 'flex';
    actionRow.style.gap = '0.5rem';
    const trainBtn = document.createElement('button');
    trainBtn.type = 'button';
    trainBtn.className = 'btn btn-subtle';
    trainBtn.textContent = '🔄 Επανεκπαίδευση';
    trainBtn.addEventListener('click', () => {
      const dlg = document.getElementById('dialog-post-login-train');
      if (dlg && typeof dlg.showModal === 'function') dlg.showModal();
    });
    const playBtn = document.createElement('button');
    playBtn.type = 'button';
    playBtn.className = 'btn btn-primary';
    playBtn.textContent = '🤖 Παίξε με το Clone Bot';
    playBtn.addEventListener('click', () => document.getElementById('btn-play-bot').click());
    actionRow.append(trainBtn, playBtn);
    contentEl.appendChild(actionRow);
  }

  function renderActiveProfileCard(profile) {
    renderProfileReport(profile);
    const box = document.getElementById('active-profile-card');
    if (!box) return;
    while (box.firstChild) box.removeChild(box.firstChild);
    if (!profile || !profile.games_analyzed) {
      box.classList.add('hidden');
      return;
    }
    box.classList.remove('hidden');
    const add = (txt) => {
      const c = document.createElement('span');
      c.className = 'fact-chip';
      c.textContent = txt;
      box.appendChild(c);
    };
    add(`@${profile.username}`);
    add(`${profile.games_analyzed} παρτίδες`);
    add(`${profile.positions_indexed} θέσεις`);
    if (profile.style_metrics) {
      add(`Επιθετικότητα: ${profile.style_metrics.aggression_score}/100`);
      add(`Ροκέ: ${Math.round((profile.style_metrics.castling_rate || 0) * 100)}%`);
    }
    for (const op of (profile.top_openings || []).slice(0, 2)) {
      add(`Άνοιγμα: ${op.name} (${op.count})`);
    }
  }

  const trainForm = document.getElementById('form-train-profile');
  if (trainForm) {
    trainForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const statusEl = document.getElementById('train-profile-status');
      const username = document.getElementById('train-username-input').value.trim();
      statusEl.textContent = 'Λήψη παρτίδων & εκπαίδευση bot…';
      const resp = await fetch('/api/bot/train-profile', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username }),
      });
      const data = await resp.json();
      statusEl.textContent = data.message || data.error || 'Ολοκληρώθηκε.';
      if (resp.ok && data.profile) {
        renderActiveProfileCard(data.profile);
        loadHealth();
        showToast(`Bot εκπαιδεύτηκε από @${data.profile.username}!`);
      }
    });
  }

  // Health & Settings Dialog
  async function loadHealth() {
    const resp = await fetch('/api/health');
    const h = await resp.json();
    engineStatusPill.textContent = h.stockfish_available
      ? 'Stockfish: Ενεργό'
      : 'Fallback Evaluator (Χωρίς Stockfish)';

    const dl = document.getElementById('health-list');
    while (dl.firstChild) dl.removeChild(dl.firstChild);
    const profText = h.active_profile
      ? `✅ @${h.active_profile.username} (${h.active_profile.games_analyzed} παρτίδες)`
      : 'Δεν έχει εκπαιδευτεί ακόμα';
    const qInfo = h.llm_quota;
    const quotaText = qInfo
      ? `${qInfo.tokens_24h.toLocaleString()} / ${qInfo.token_guard_limit.toLocaleString()} tok (όριο 1/3) · ${qInfo.requests_24h}/${qInfo.request_guard_limit} κλήσεις`
      : '—';
    const llmStatus = h.user_gemini_configured
      ? `✅ Προσωπικό Gemini Key ενεργό (${h.gemini_model})`
      : (h.server_gemini_enabled && h.gemini_configured
          ? (qInfo && qInfo.guard_triggered
              ? `🛑 Server Key σε παύση (όριο 1/3: ${quotaText})`
              : `✅ ${h.gemini_model} · ${quotaText}`)
          : '🆓 Χωρίς tokens (Stockfish + Βάση PGN) — προαιρετικό δικό σου Gemini Key');
    const rows = [
      ['Bot Username', `@${h.bot_username}`],
      ['Stockfish', h.stockfish_available ? `✅ ${h.stockfish_path}` : '⚠️ Δεν βρέθηκε (fallback)'],
      ['User Style Clone', profText],
      ['ONNX Clone Model', h.onnx_loaded ? `✅ ${h.onnx_model_path} (${h.target_username})` : '⚠️ Δεν βρέθηκε (user profile / fallback)'],
      ['LLM (Gemini)', llmStatus],
      ['Blunder Guard Threshold', `${h.blunder_threshold_cp} centipawns`],
      ['Lichess OAuth2 PKCE', h.authenticated ? '✅ Συνδεδεμένος' : 'Επισκέπτης / Demo'],
    ];
    const removeKeyBtn = document.getElementById('btn-remove-gemini-key');
    if (removeKeyBtn) removeKeyBtn.classList.toggle('hidden', !h.user_gemini_configured);
    const serverEnabled = Boolean(h.server_gemini_enabled && h.gemini_configured);
    if (qInfo && qInfo.guard_triggered && !h.user_gemini_configured && serverEnabled) {
      applyQuotaBanner({ quota_guard_triggered: true, quota: qInfo });
      if (aiUpgradeBanner) aiUpgradeBanner.classList.add('hidden');
    } else {
      if (quotaGuardBanner) quotaGuardBanner.classList.add('hidden');
      const dismissed = sessionStorage.getItem('ai_upgrade_dismissed') === '1';
      if (aiUpgradeBanner) {
        aiUpgradeBanner.classList.toggle('hidden', Boolean(h.user_gemini_configured || serverEnabled || dismissed));
      }
    }
    for (const [k, v] of rows) {
      const div = document.createElement('div');
      const dt = document.createElement('dt');
      dt.textContent = k;
      const dd = document.createElement('dd');
      dd.textContent = v;
      div.append(dt, dd);
      dl.appendChild(div);
    }
    renderActiveProfileCard(h.active_profile);
  }

  // --- Post-Login Bot Training Onboarding Modal ---
  const postLoginDlg = document.getElementById('dialog-post-login-train');
  const postLoginForm = document.getElementById('form-post-login-train');
  const postLoginMode = document.getElementById('post-login-train-mode');
  const trainRecentFields = document.getElementById('train-recent-fields');
  const trainSpecificFields = document.getElementById('train-specific-fields');
  const postLoginFeedback = document.getElementById('post-login-feedback');
  const postLoginResultCard = document.getElementById('post-login-result-card');
  const postLoginPlayBtn = document.getElementById('btn-post-login-play');
  const postLoginStartBtn = document.getElementById('btn-post-login-start');

  if (postLoginMode && trainRecentFields && trainSpecificFields) {
    postLoginMode.addEventListener('change', () => {
      const isSpecific = postLoginMode.value === 'specific';
      trainRecentFields.classList.toggle('hidden', isSpecific);
      trainSpecificFields.classList.toggle('hidden', !isSpecific);
    });
  }

  if (postLoginForm && postLoginDlg) {
    postLoginForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const username = body.dataset.username || '';
      const mode = postLoginMode ? postLoginMode.value : 'recent';
      postLoginStartBtn.disabled = true;

      let payload = { username };
      if (mode === 'specific') {
        const rawIds = (document.getElementById('post-login-game-ids')?.value || '').trim();
        const gameIds = rawIds ? rawIds.split(/[\s,;]+/).filter(Boolean) : [];
        let pgnText = (document.getElementById('post-login-pgn-text')?.value || '').trim();
        const fileInput = document.getElementById('post-login-pgn-file');
        if (fileInput && fileInput.files && fileInput.files[0]) {
          const fileContent = await fileInput.files[0].text();
          pgnText = pgnText ? `${pgnText}\n\n${fileContent}` : fileContent;
        }
        const merge = Boolean(document.getElementById('post-login-merge')?.checked);
        payload = { username, game_ids: gameIds, pgn_text: pgnText, merge };
        postLoginFeedback.textContent = 'Εκπαίδευση από τις επιλεγμένες παρτίδες…';
      } else {
        const maxGames = Number(document.getElementById('post-login-max-games').value || 100);
        const perfTypes = Array.from(
          postLoginForm.querySelectorAll('input[name="perf_types"]:checked')
        ).map((el) => el.value);
        if (!perfTypes.length) {
          postLoginFeedback.textContent = 'Επίλεξε τουλάχιστον μία διάρκεια παρτίδας (π.χ. Rapid / Classical).';
          postLoginStartBtn.disabled = false;
          return;
        }
        payload = { username, max_games: maxGames, perf_types: perfTypes };
        postLoginFeedback.textContent = `Λήψη έως ${maxGames} παρτίδων (${perfTypes.join(', ')}) του @${username} & εκπαίδευση…`;
      }

      try {
        const resp = await fetch('/api/bot/train-profile', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        const data = await resp.json();
        postLoginFeedback.textContent = data.message || data.error || 'Ολοκληρώθηκε.';
        if (resp.ok && data.profile) {
          renderActiveProfileCard(data.profile);
          while (postLoginResultCard.firstChild) postLoginResultCard.removeChild(postLoginResultCard.firstChild);
          postLoginResultCard.classList.remove('hidden');
          const addChip = (t) => {
            const c = document.createElement('span');
            c.className = 'fact-chip';
            c.textContent = t;
            postLoginResultCard.appendChild(c);
          };
          addChip(`${data.profile.games_analyzed} παρτίδες`);
          addChip(`${data.profile.positions_indexed} θέσεις`);
          if (data.profile.style_metrics) {
            addChip(`Επιθετικότητα: ${data.profile.style_metrics.aggression_score}/100`);
          }
          for (const op of (data.profile.top_openings || []).slice(0, 2)) {
            addChip(`${op.name} (${op.count})`);
          }
          postLoginPlayBtn.classList.remove('hidden');
          loadHealth();
          switchTab('profile');
          showToast(`Το bot εκπαιδεύτηκε από τις παρτίδες του @${data.profile.username}!`);
        }
      } catch {
        postLoginFeedback.textContent = 'Σφάλμα σύνδεσης κατά την εκπαίδευση.';
      } finally {
        postLoginStartBtn.disabled = false;
      }
    });

    if (postLoginPlayBtn) {
      postLoginPlayBtn.addEventListener('click', () => {
        postLoginDlg.close();
        document.getElementById('btn-play-bot').click();
      });
    }
    const skipBtn = document.getElementById('btn-post-login-skip');
    if (skipBtn) {
      skipBtn.addEventListener('click', () => postLoginDlg.close());
    }
    const welcomeX = document.getElementById('btn-welcome-x');
    if (welcomeX) {
      welcomeX.addEventListener('click', () => postLoginDlg.close());
    }
  }

  // --- BYO Gemini API Key Dialog ---
  const geminiDlg = document.getElementById('dialog-gemini-key');
  const geminiForm = document.getElementById('form-gemini-key');
  const geminiInput = document.getElementById('input-user-gemini-key');
  const geminiFeedback = document.getElementById('gemini-key-feedback');
  const geminiRemoveBtn = document.getElementById('btn-remove-gemini-key');
  const geminiFreeBtn = document.getElementById('btn-gemini-continue-free');

  if (geminiForm && geminiDlg) {
    geminiForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const key = (geminiInput?.value || '').trim();
      if (!key) return;
      geminiFeedback.textContent = 'Ενεργοποίηση…';
      try {
        const resp = await fetch('/api/llm/user-key', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ api_key: key }),
        });
        const data = await resp.json();
        geminiFeedback.textContent = data.message || data.error || '';
        if (resp.ok && data.ok) {
          if (geminiInput) geminiInput.value = '';
          state.quotaAlertShown = false;
          if (quotaGuardBanner) quotaGuardBanner.classList.add('hidden');
          if (aiUpgradeBanner) aiUpgradeBanner.classList.add('hidden');
          if (geminiRemoveBtn) geminiRemoveBtn.classList.remove('hidden');
          showToast('🔑 Το προσωπικό σου Gemini API key ενεργοποιήθηκε!');
          loadHealth();
          setTimeout(() => geminiDlg.close(), 500);
        }
      } catch {
        geminiFeedback.textContent = 'Σφάλμα σύνδεσης.';
      }
    });
  }
  if (geminiRemoveBtn) {
    geminiRemoveBtn.addEventListener('click', async () => {
      await fetch('/api/llm/user-key', { method: 'DELETE' });
      geminiFeedback.textContent = 'Αφαιρέθηκε το προσωπικό key.';
      geminiRemoveBtn.classList.add('hidden');
      loadHealth();
    });
  }
  if (geminiFreeBtn && geminiDlg) {
    geminiFreeBtn.addEventListener('click', () => geminiDlg.close());
  }
  if (btnUpgradeDismiss && aiUpgradeBanner) {
    btnUpgradeDismiss.addEventListener('click', () => {
      sessionStorage.setItem('ai_upgrade_dismissed', '1');
      aiUpgradeBanner.classList.add('hidden');
    });
  }

  // --- Interactive AI Coach Chat (grounded in Stockfish 19 + Gemini / Rule-based) ---
  const chatForm = document.getElementById('chat-form');
  const chatInput = document.getElementById('chat-input');
  const chatMessages = document.getElementById('chat-messages');
  const chatSourceHint = document.getElementById('chat-source-hint');
  const chatSendBtn = document.getElementById('chat-send-btn');
  const chatHistory = [];

  function appendChatBubble(role, text) {
    if (!chatMessages) return;
    const div = document.createElement('div');
    div.className = `chat-msg ${role}`;
    div.textContent = text;
    chatMessages.appendChild(div);
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }

  async function sendCoachQuestion(question) {
    const msg = (question || '').trim();
    if (!msg || state.fairPlayLocked) return;
    appendChatBubble('user', msg);
    chatHistory.push({ role: 'user', text: msg });
    if (chatInput) chatInput.value = '';
    if (chatSendBtn) chatSendBtn.disabled = true;

    const curStep = state.steps[state.currentPly] || {};
    try {
      const resp = await fetch('/api/coach/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message: msg,
          fen: state.fen,
          last_move_san: curStep.san !== 'Έναρξη' ? curStep.san : null,
          facts: curStep.facts || null,
          history: chatHistory.slice(-6),
          lang: currentLang,
          is_live: state.mode === 'live_lichess',
          opponent: state.liveOpponent,
          rated: state.liveRated,
          game_id: state.liveGameId,
        }),
      });
      const data = await resp.json();
      applyQuotaBanner(data);
      if (resp.ok && data.reply) {
        appendChatBubble('assistant', data.reply);
        chatHistory.push({ role: 'assistant', text: data.reply });
        if (chatSourceHint) {
          if (data.source === 'gemini' && data.usage) {
            chatSourceHint.textContent = `Gemini · ${data.usage.total_tokens} tok`;
          } else {
            chatSourceHint.textContent = data.source === 'gemini' ? 'Gemini' : 'Rule-based · 0 tok';
          }
        }
      } else {
        appendChatBubble('assistant', data.error || 'Σφάλμα απάντησης.');
      }
    } catch {
      appendChatBubble('assistant', 'Αδυναμία επικοινωνίας με τον server.');
    } finally {
      if (chatSendBtn) chatSendBtn.disabled = false;
    }
  }

  if (chatForm) {
    chatForm.addEventListener('submit', (e) => {
      e.preventDefault();
      sendCoachQuestion(chatInput ? chatInput.value : '');
    });
  }
  const quickChips = document.getElementById('chat-quick-chips');
  if (quickChips) {
    quickChips.addEventListener('click', (e) => {
      const btn = e.target.closest('button[data-q]');
      if (btn) sendCoachQuestion(btn.dataset.q);
    });
  }

  // --- Interactive Personalized Puzzle Session ---
  const puzzleState = {
    loaded: false,
    allPuzzles: [],
    queue: [],
    idx: 0,
    solved: 0,
    firstTryCorrect: 0,
    attempts: 0,
    streak: 0,
    bestStreak: 0,
    missed: [],
    solvedCurrent: false,
    hadWrongCurrent: false,
    hintSquare: null,
    source: 'trained_games',
  };

  const pzEmptyEl = document.getElementById('puzzle-empty');
  const pzActiveCard = document.getElementById('puzzle-active-card');
  const pzSummaryCard = document.getElementById('puzzle-summary-card');
  const pzTurnPill = document.getElementById('pz-turn-pill');
  const pzSourceTag = document.getElementById('pz-source-tag');
  const pzPrompt = document.getElementById('pz-prompt');
  const pzMeta = document.getElementById('pz-meta');
  const pzFeedback = document.getElementById('pz-feedback');
  const pzDoneText = document.getElementById('pz-done-text');

  function currentPuzzle() {
    return puzzleState.queue[puzzleState.idx] || null;
  }

  function updatePuzzleStatsUI() {
    const elS = document.getElementById('pz-stat-solved');
    const elSt = document.getElementById('pz-stat-streak');
    const elA = document.getElementById('pz-stat-acc');
    const elP = document.getElementById('pz-stat-progress');
    if (elS) elS.textContent = String(puzzleState.solved);
    if (elSt) elSt.textContent = String(puzzleState.streak);
    if (elA) {
      elA.textContent = puzzleState.attempts > 0
        ? `${Math.round((puzzleState.firstTryCorrect / Math.max(1, puzzleState.solved + puzzleState.missed.length)) * 100)}%`
        : '—';
    }
    if (elP) {
      const total = puzzleState.queue.length;
      elP.textContent = total ? `${Math.min(puzzleState.idx + 1, total)}/${total}` : '0/0';
    }
  }

  function setPuzzleFeedback(text, kind) {
    if (!pzFeedback) return;
    pzFeedback.textContent = text;
    pzFeedback.className = `puzzle-feedback${kind ? ` is-${kind}` : ''}`;
    pzFeedback.classList.remove('hidden');
  }

  async function showCurrentPuzzle() {
    const pz = currentPuzzle();
    if (!pz) {
      if (pzActiveCard) pzActiveCard.classList.add('hidden');
      if (pzSummaryCard) {
        pzSummaryCard.classList.remove('hidden');
        if (pzDoneText) {
          pzDoneText.textContent = currentLang === 'en'
            ? `Solved ${puzzleState.solved}/${puzzleState.queue.length} · Best streak: ${puzzleState.bestStreak} · First-try accuracy: ${Math.round((puzzleState.firstTryCorrect / Math.max(1, puzzleState.queue.length)) * 100)}%`
            : `Έλυσες ${puzzleState.solved}/${puzzleState.queue.length} γρίφους · Καλύτερο σερί: ${puzzleState.bestStreak} · Ακρίβεια 1ης προσπάθειας: ${Math.round((puzzleState.firstTryCorrect / Math.max(1, puzzleState.queue.length)) * 100)}%`;
        }
      }
      const repBtn = document.getElementById('btn-pz-replay-missed');
      if (repBtn) repBtn.classList.toggle('hidden', puzzleState.missed.length === 0);
      updatePuzzleStatsUI();
      return;
    }

    disconnectLiveLichessStreams();
    state.mode = 'puzzle';
    state.fen = pz.fen;
    state.playerColor = pz.color === 'black' ? 'black' : 'white';
    state.orientation = state.playerColor;
    state.selectedSq = null;
    state.lastMove = null;
    state.bestMoveUci = null;
    state.inCheck = false;
    puzzleState.solvedCurrent = false;
    puzzleState.hadWrongCurrent = false;
    puzzleState.hintSquare = null;

    if (pzEmptyEl) pzEmptyEl.classList.add('hidden');
    if (pzSummaryCard) pzSummaryCard.classList.add('hidden');
    if (pzActiveCard) pzActiveCard.classList.remove('hidden');
    if (pzFeedback) pzFeedback.classList.add('hidden');

    if (pzTurnPill) {
      pzTurnPill.className = 'move-class-pill';
      pzTurnPill.textContent = pz.color === 'black'
        ? (currentLang === 'en' ? '⚫ Black to move' : '⚫ Μαύρα να παίξουν')
        : (currentLang === 'en' ? '⚪ White to move' : '⚪ Λευκά να παίξουν');
    }
    if (pzSourceTag) {
      pzSourceTag.textContent = puzzleState.source === 'demo'
        ? 'Demo'
        : (pz.missed_mate ? 'Χαμένο ματ' : (pz.severity === 'blunder' ? 'Blunder ??' : 'Mistake ?'));
    }
    if (pzPrompt) {
      pzPrompt.textContent = currentLang === 'en'
        ? `Find the best move! (In the game you played ${pz.move_number}. ${pz.played_san})`
        : `Βρες την καλύτερη κίνηση! (Στην παρτίδα έπαιξες ${pz.move_number}. ${pz.played_san})`;
    }
    if (pzMeta) {
      pzMeta.textContent = `${pz.opening || 'Standard Chess'} · vs ${pz.opponent || 'Opponent'}`;
    }
    topPlayerName.textContent = pz.opponent || 'Opponent';
    topPlayerRating.textContent = pz.opening || 'Puzzle';
    bottomPlayerName.textContent = body.dataset.username || (currentLang === 'en' ? 'You' : 'Εσύ');
    bottomPlayerRating.textContent = pz.color === 'black' ? 'Black' : 'White';
    applyFairPlayUI(false, `🧩 Puzzle Session (${puzzleState.idx + 1}/${puzzleState.queue.length})`);

    await refreshSandboxLegal();
    renderBoard();
    updatePuzzleStatsUI();
  }

  async function submitPuzzleAttempt(uci) {
    const pz = currentPuzzle();
    if (!pz) return;
    puzzleState.attempts += 1;

    if (uci === pz.solution_uci) {
      const applyResp = await fetch('/api/sandbox/move', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ fen: state.fen, uci }),
      });
      const applied = await applyResp.json();
      if (applied.ok) {
        const prevMap = parseFen(state.fen).board;
        state.fen = applied.fen;
        state.lastMove = { from: uci.slice(0, 2), to: uci.slice(2, 4) };
        state.inCheck = Boolean(applied.in_check);
        renderBoard({ ...state.lastMove, captured: prevMap[state.lastMove.to] || null });
      }
      puzzleState.solvedCurrent = true;
      puzzleState.solved += 1;
      if (!puzzleState.hadWrongCurrent) {
        puzzleState.firstTryCorrect += 1;
        puzzleState.streak += 1;
        puzzleState.bestStreak = Math.max(puzzleState.bestStreak, puzzleState.streak);
        if (puzzleState.streak === 3) awardMedal('hot_streak', false);
        if (puzzleState.streak === 7) awardMedal('unstoppable', false);
      }
      playSound('good');
      const lossTxt = pz.missed_mate
        ? (currentLang === 'en' ? 'missed forced mate!' : 'είχε χαθεί αναγκαστικό ματ!')
        : `−${(pz.drop_cp / 100).toFixed(1)}`;
      const lineTxt = (pz.pv_san && pz.pv_san.length > 1) ? ` (${pz.pv_san.join(' ')})` : '';
      setPuzzleFeedback(
        currentLang === 'en'
          ? `✓ Spot on! Best move is ${pz.solution_san}${lineTxt}. In the game you played ${pz.played_san} (${lossTxt}).`
          : `✓ Εξαιρετικά! Η σωστή κίνηση είναι ${pz.solution_san}${lineTxt}. Στην παρτίδα είχες παίξει ${pz.played_san} (${lossTxt}).`,
        'ok'
      );
      updatePuzzleStatsUI();
    } else {
      puzzleState.hadWrongCurrent = true;
      puzzleState.streak = 0;
      if (!puzzleState.missed.some((m) => m.id === pz.id)) puzzleState.missed.push(pz);
      playSound('blunder');
      const frame = document.querySelector('.board-frame');
      if (frame) {
        frame.classList.remove('fx-blunder-shake');
        void frame.offsetWidth;
        frame.classList.add('fx-blunder-shake');
      }
      setPuzzleFeedback(
        currentLang === 'en'
          ? '✗ Not the best move here — try again or tap Hint!'
          : '✗ Όχι αυτή — δοκίμασε ξανά ή πάτησε Υπόδειξη!',
        'wrong'
      );
      updatePuzzleStatsUI();
    }
  }

  function startPuzzleBatch(puzzles, source) {
    puzzleState.loaded = true;
    puzzleState.allPuzzles = puzzles || [];
    puzzleState.queue = [...puzzleState.allPuzzles];
    puzzleState.idx = 0;
    puzzleState.solved = 0;
    puzzleState.firstTryCorrect = 0;
    puzzleState.attempts = 0;
    puzzleState.streak = 0;
    puzzleState.bestStreak = 0;
    puzzleState.missed = [];
    puzzleState.source = source || 'trained_games';
    showCurrentPuzzle();
  }

  async function loadPuzzlesSession(forceGenerate = false) {
    if (pzEmptyEl && !puzzleState.loaded) pzEmptyEl.classList.remove('hidden');
    if (forceGenerate) {
      showToast(currentLang === 'en' ? 'Scanning your games for tactical puzzles…' : 'Σάρωση των παρτίδων σου για γρίφους…');
    }
    try {
      if (!forceGenerate) {
        const resp = await fetch('/api/puzzles');
        const data = await resp.json();
        if (resp.ok && data.puzzles && data.puzzles.length) {
          startPuzzleBatch(data.puzzles, data.source);
          return;
        }
      }
      const genResp = await fetch('/api/puzzles/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ max_puzzles: 12 }),
      });
      const genData = await genResp.json();
      if (!genResp.ok || !genData.puzzles || !genData.puzzles.length) {
        showToast(genData.error || 'Δεν βρέθηκαν γρίφοι.');
        return;
      }
      startPuzzleBatch(genData.puzzles, genData.source);
      if (genData.source === 'demo') {
        showToast(currentLang === 'en'
          ? 'Loaded demo puzzles — train your bot for puzzles from your own games!'
          : 'Φορτώθηκαν demo γρίφοι — εκπαίδευσε το bot για γρίφους από τις δικές σου παρτίδες!');
      } else {
        showToast(currentLang === 'en'
          ? `Found ${genData.puzzles.length} puzzles from your games!`
          : `Βρέθηκαν ${genData.puzzles.length} γρίφοι από τις παρτίδες σου!`);
      }
    } catch {
      showToast('Σφάλμα φόρτωσης γρίφων.');
    }
  }

  document.getElementById('btn-pz-start')?.addEventListener('click', () => loadPuzzlesSession(false));
  document.getElementById('btn-pz-refresh')?.addEventListener('click', () => loadPuzzlesSession(true));
  document.getElementById('btn-pz-next')?.addEventListener('click', () => {
    puzzleState.idx += 1;
    showCurrentPuzzle();
  });
  document.getElementById('btn-pz-restart')?.addEventListener('click', () => {
    startPuzzleBatch(puzzleState.allPuzzles, puzzleState.source);
  });
  document.getElementById('btn-pz-replay-missed')?.addEventListener('click', () => {
    if (puzzleState.missed.length) startPuzzleBatch(puzzleState.missed, puzzleState.source);
  });
  document.getElementById('btn-pz-hint')?.addEventListener('click', () => {
    const pz = currentPuzzle();
    if (!pz || puzzleState.solvedCurrent) return;
    puzzleState.hintSquare = pz.hint_square;
    boardEl.querySelectorAll('.pz-hint-sq').forEach((el) => el.classList.remove('pz-hint-sq'));
    const sqEl = boardEl.querySelector(`[data-square="${pz.hint_square}"]`);
    if (sqEl) sqEl.classList.add('pz-hint-sq');
    setPuzzleFeedback(currentLang === 'en' ? pz.hint_en : pz.hint_el, 'hint');
  });
  document.getElementById('btn-pz-solution')?.addEventListener('click', () => {
    const pz = currentPuzzle();
    if (!pz) return;
    puzzleState.hadWrongCurrent = true;
    puzzleState.streak = 0;
    if (!puzzleState.missed.some((m) => m.id === pz.id)) puzzleState.missed.push(pz);
    state.bestMoveUci = pz.solution_uci;
    renderArrows();
    const lineTxt = (pz.pv_san && pz.pv_san.length) ? pz.pv_san.join(' ') : pz.solution_san;
    setPuzzleFeedback(
      currentLang === 'en'
        ? `Solution: ${lineTxt} (instead of ${pz.played_san}).`
        : `Λύση: ${lineTxt} (αντί για ${pz.played_san}).`,
      'hint'
    );
    updatePuzzleStatsUI();
  });

  // --- Take Take Take Medals / Treasure Chest (Common / Uncommon / Rare / Unique) ---
  const MEDALS_STORAGE_KEY = 'chess_medals_v1';
  const MEDAL_RARITIES = {
    common: { label: 'COMMON', fill: '#b7b0dc', inner: '#a59ccf', ink: '#181426' },
    uncommon: { label: 'UNCOMMON', fill: '#6c28fe', inner: '#5a1be3', ink: '#ffffff' },
    rare: { label: 'RARE', fill: '#f7d94a', inner: '#ebca2e', ink: '#181426' },
    unique: { label: 'UNIQUE', fill: '#222228', inner: '#17171c', ink: '#f7d94a' },
  };

  const MEDALS_CATALOG = [
    // COMMON (lavender-periwinkle ribbon, dark icon)
    { id: 'fork', rarity: 'common', icon: '⑂', name_el: 'Πιρούνι (Fork)', name_en: 'Fork', desc_el: 'Διπλή απειλή σε δύο στόχους ταυτόχρονα!', desc_en: 'Double attack against two targets at once!' },
    { id: 'punisher', rarity: 'common', icon: '☠', name_el: 'Τιμωρός (Punisher)', name_en: 'Punisher', desc_el: 'Άρπαξες απροστάτευτο κομμάτι του αντιπάλου.', desc_en: 'Captured an undefended opponent piece.' },
    { id: 'queen_mate', rarity: 'common', icon: '♛', name_el: 'Queen Mate', name_en: 'Queen Mate', desc_el: 'Ματ με τη βασίλισσα!', desc_en: 'Delivered checkmate with your Queen!' },
    { id: 'rollercoaster', rarity: 'common', icon: '🎢', name_el: 'Ανατροπή (Rollercoaster)', name_en: 'Rollercoaster Win', desc_el: 'Γύρισες παρτίδα από μειονέκτημα ≤ -2.5!', desc_en: 'Bounced back from a ≤ -2.5 disadvantage!' },
    { id: 'marathon', rarity: 'common', icon: '👟', name_el: 'Μαραθώνιος', name_en: 'Marathon', desc_el: 'Ανθεκτική παρτίδα 45+ κινήσεων.', desc_en: 'Played a fighting 45+ move game.' },

    // UNCOMMON (electric violet ribbon, white icon)
    { id: 'back_rank_mate', rarity: 'uncommon', icon: '♜', name_el: 'Back Rank Mate', name_en: 'Back Rank Mate', desc_el: 'Ματ στην 1η ή 8η γραμμή!', desc_en: 'Delivered a back-rank checkmate!' },
    { id: 'rook_mate', rarity: 'uncommon', icon: '♖', name_el: 'Rook Mate', name_en: 'Rook Mate', desc_el: 'Ματ με τον πύργο!', desc_en: 'Checkmated with a Rook!' },
    { id: 'hot_streak', rarity: 'uncommon', icon: '🔥', name_el: 'Hot Streak (×3)', name_en: 'Hot Streak (×3)', desc_el: '3 συνεχόμενες κορυφαίες κινήσεις ή γρίφοι!', desc_en: '3 top moves or puzzles in a row!' },
    { id: 'two_forks', rarity: 'uncommon', icon: 'Ψ', name_el: 'Two Forks', name_en: 'Two Forks', desc_el: 'Δύο ή περισσότερα πιρούνια στην ίδια παρτίδα!', desc_en: 'Landed 2+ forks in a single game!' },
    { id: 'sweet_escape', rarity: 'uncommon', icon: '⤴', name_el: 'Sweet Escape', name_en: 'Sweet Escape', desc_el: 'Ξέφυγες από αναγκαστικό ματ!', desc_en: 'Escaped a forced mate threat!' },

    // RARE (bright gold ribbon, dark icon)
    { id: 'brilliant_move', rarity: 'rare', icon: '!!', name_el: 'Brilliant Move', name_en: 'Brilliant Move', desc_el: 'Έπαιξες λαμπρή κίνηση (!!)!', desc_en: 'Played a brilliant move (!!)!' },
    { id: 'two_bishops_mate', rarity: 'rare', icon: '♝', name_el: 'Two Bishops Mate', name_en: 'Two Bishops Mate', desc_el: 'Ματ με ζεύγος αξιωματικών!', desc_en: 'Checkmated with the bishop pair!' },
    { id: 'family_fork', rarity: 'rare', icon: '♔', name_el: 'Family Fork', name_en: 'Family Fork', desc_el: 'Διπλή απειλή σε Βασιλιά & Βασίλισσα!', desc_en: 'Forked both the King and Queen!' },
    { id: 'unstoppable', rarity: 'rare', icon: '7', name_el: 'Unstoppable', name_en: 'Unstoppable', desc_el: 'Σερί 7+ κορυφαίων κινήσεων ή γρίφων!', desc_en: '7+ top moves or puzzles in a row!' },

    // UNIQUE (obsidian black ribbon, gold icon)
    { id: 'castle_mate', rarity: 'unique', icon: 'O', name_el: 'Castle Checkmate', name_en: 'Castle Checkmate', desc_el: 'Ματ κάνοντας ροκέ!!', desc_en: 'Delivered checkmate by castling!' },
    { id: 'bishop_knight_mate', rarity: 'unique', icon: '♞', name_el: 'Bishop & Knight Mate', name_en: 'Bishop & Knight Mate', desc_el: 'Το θρυλικό ματ αξιωματικού & ίππου!', desc_en: 'The legendary bishop and knight mate!' },
    { id: 'back_to_back_brilliant', rarity: 'unique', icon: '!!', name_el: 'Back to Back Brilliant', name_en: 'Back to Back Brilliant', desc_el: 'Δύο συνεχόμενες λαμπρές κινήσεις (!!)!', desc_en: 'Two consecutive brilliant moves!' },
    { id: 'five_brilliant', rarity: 'unique', icon: '★', name_el: '5 Brilliant', name_en: '5 Brilliant', desc_el: 'Συγκέντρωσες 5 λαμπρές κινήσεις στο Treasure Chest!', desc_en: 'Reached 5 total brilliant moves!' },
  ];

  const medalStats = loadMedalCounts();
  const gameMedalTracker = {
    awardedThisGame: new Set(),
    forksInGame: 0,
    goodStreak: 0,
    prevBrilliant: false,
    minEvalCp: 0,
  };

  function loadMedalCounts() {
    try {
      const raw = localStorage.getItem(MEDALS_STORAGE_KEY);
      const parsed = raw ? JSON.parse(raw) : {};
      return parsed && typeof parsed === 'object' ? parsed : {};
    } catch {
      return {};
    }
  }

  function saveMedalCounts() {
    try {
      localStorage.setItem(MEDALS_STORAGE_KEY, JSON.stringify(medalStats));
    } catch {}
    updateTopbarMedalCount();
  }

  function updateTopbarMedalCount() {
    const el = document.getElementById('topbar-medals-count');
    if (!el) return;
    const unlocked = MEDALS_CATALOG.filter((m) => (medalStats[m.id] || 0) > 0).length;
    el.textContent = String(unlocked);
  }

  function resetGameMedalTracker() {
    gameMedalTracker.awardedThisGame.clear();
    gameMedalTracker.forksInGame = 0;
    gameMedalTracker.goodStreak = 0;
    gameMedalTracker.prevBrilliant = false;
    gameMedalTracker.minEvalCp = 0;
  }

  function createMedalSvg(medal, locked = false, size = 60) {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 64 74');
    svg.setAttribute('width', String(size));
    svg.setAttribute('height', String(Math.round((size * 74) / 64)));
    svg.setAttribute('aria-hidden', 'true');

    const rCfg = locked
      ? { fill: '#dcdfe6', inner: '#cfd3dc', ink: '#8b8f9c' }
      : (MEDAL_RARITIES[medal.rarity] || MEDAL_RARITIES.common);

    // Notched ribbon tail (matches Take Take Take Treasure Chest shape)
    const tail = document.createElementNS(ns, 'path');
    tail.setAttribute('d', 'M20 44 L20 71 L32 63 L44 71 L44 44 Z');
    tail.setAttribute('fill', rCfg.inner);
    svg.appendChild(tail);

    // Main circular coin
    const outer = document.createElementNS(ns, 'circle');
    outer.setAttribute('cx', '32');
    outer.setAttribute('cy', '29');
    outer.setAttribute('r', '25');
    outer.setAttribute('fill', rCfg.fill);
    svg.appendChild(outer);

    const inner = document.createElementNS(ns, 'circle');
    inner.setAttribute('cx', '32');
    inner.setAttribute('cy', '29');
    inner.setAttribute('r', '20');
    inner.setAttribute('fill', 'none');
    inner.setAttribute('stroke', locked ? '#c3c8d4' : 'rgba(255,255,255,0.22)');
    inner.setAttribute('stroke-width', '2');
    svg.appendChild(inner);

    const txt = document.createElementNS(ns, 'text');
    txt.setAttribute('x', '32');
    txt.setAttribute('y', medal.icon.length > 1 ? '35' : '37');
    txt.setAttribute('text-anchor', 'middle');
    txt.setAttribute('fill', rCfg.ink);
    txt.setAttribute('font-size', medal.icon.length > 1 ? '19' : '22');
    txt.setAttribute('font-weight', '900');
    txt.setAttribute('font-style', medal.icon === '!!' ? 'italic' : 'normal');
    txt.textContent = locked ? '🔒' : medal.icon;
    svg.appendChild(txt);

    return svg;
  }

  function renderMedalsChest() {
    const bodyEl = document.getElementById('medals-chest-body');
    const summaryEl = document.getElementById('medals-summary-line');
    const detailEl = document.getElementById('medals-detail-line');
    if (!bodyEl) return;
    while (bodyEl.firstChild) bodyEl.removeChild(bodyEl.firstChild);

    const unlocked = MEDALS_CATALOG.filter((m) => (medalStats[m.id] || 0) > 0).length;
    if (summaryEl) {
      summaryEl.textContent = currentLang === 'en'
        ? `Unlocked ${unlocked}/${MEDALS_CATALOG.length} medals across Common, Uncommon, Rare & Unique tiers.`
        : `Ξεκλείδωσες ${unlocked}/${MEDALS_CATALOG.length} μετάλλια (Common, Uncommon, Rare & Unique).`;
    }

    for (const rarityKey of ['common', 'uncommon', 'rare', 'unique']) {
      const items = MEDALS_CATALOG.filter((m) => m.rarity === rarityKey);
      const sec = document.createElement('section');
      const h = document.createElement('h2');
      h.className = 'medal-tier-heading';
      h.textContent = MEDAL_RARITIES[rarityKey].label;
      sec.appendChild(h);

      const grid = document.createElement('div');
      grid.className = 'medal-tier-grid';
      for (const m of items) {
        const cnt = medalStats[m.id] || 0;
        const locked = cnt <= 0;
        const slot = document.createElement('button');
        slot.type = 'button';
        slot.className = `medal-slot${locked ? ' is-locked' : ''}`;
        const wrap = document.createElement('div');
        wrap.className = 'medal-ribbon-wrap';
        wrap.appendChild(createMedalSvg(m, locked, 60));
        if (cnt > 0) {
          const pill = document.createElement('span');
          pill.className = 'medal-count-pill';
          pill.textContent = cnt > 9 ? '9+' : String(cnt);
          wrap.appendChild(pill);
        }
        const nm = document.createElement('span');
        nm.className = 'medal-slot-name';
        nm.textContent = currentLang === 'en' ? m.name_en : m.name_el;
        slot.append(wrap, nm);
        slot.addEventListener('click', () => {
          if (detailEl) {
            const desc = currentLang === 'en' ? m.desc_en : m.desc_el;
            detailEl.textContent = `${MEDAL_RARITIES[m.rarity].label} · ${nm.textContent}: ${desc}${cnt > 0 ? ` (×${cnt})` : ''}`;
          }
        });
        grid.appendChild(slot);
      }
      sec.appendChild(grid);
      bodyEl.appendChild(sec);
    }
  }

  function awardMedal(medalId, dedupePerGame = true) {
    if (dedupePerGame && gameMedalTracker.awardedThisGame.has(medalId)) return;
    const medal = MEDALS_CATALOG.find((m) => m.id === medalId);
    if (!medal) return;
    if (dedupePerGame) gameMedalTracker.awardedThisGame.add(medalId);

    medalStats[medalId] = (medalStats[medalId] || 0) + 1;
    saveMedalCounts();

    // Check meta-medal: 5 Brilliant
    if (medalId === 'brilliant_move' && (medalStats.brilliant_move || 0) >= 5 && !(medalStats.five_brilliant > 0)) {
      awardMedal('five_brilliant', false);
    }

    // Show non-blocking Take Take Take medal award card
    const stack = document.getElementById('medal-award-stack');
    if (!stack) return;
    const toast = document.createElement('div');
    toast.className = `medal-award-toast rarity-${medal.rarity}`;
    toast.appendChild(createMedalSvg(medal, false, 46));
    const copy = document.createElement('div');
    copy.className = 'medal-award-copy';
    const tier = document.createElement('span');
    tier.className = 'medal-award-tier';
    tier.textContent = `${MEDAL_RARITIES[medal.rarity].label} MEDAL`;
    const title = document.createElement('strong');
    title.className = 'medal-award-title';
    title.textContent = currentLang === 'en' ? medal.name_en : medal.name_el;
    const reason = document.createElement('span');
    reason.className = 'medal-award-reason';
    reason.textContent = currentLang === 'en' ? medal.desc_en : medal.desc_el;
    copy.append(tier, title, reason);
    toast.appendChild(copy);
    toast.addEventListener('click', () => {
      toast.remove();
      renderMedalsChest();
      document.getElementById('dialog-medals')?.showModal?.();
    });
    stack.appendChild(toast);
    playSound('good');
    setTimeout(() => toast.remove(), 4200);
  }

  function evaluateMedalsForStep(step, allSteps = []) {
    if (!step || !step.facts || state.fairPlayLocked) return;
    const f = step.facts;
    const cls = f.classification;

    // Track worst eval for Rollercoaster Win
    const evWhite = Number(step.eval_white_cp || 0);
    const moverEv = f.color === 'white' ? evWhite : -evWhite;
    gameMedalTracker.minEvalCp = Math.min(gameMedalTracker.minEvalCp, moverEv);

    // Brilliant & Back-to-Back Brilliant
    if (cls === 'brilliant') {
      awardMedal('brilliant_move');
      if (gameMedalTracker.prevBrilliant) awardMedal('back_to_back_brilliant');
      gameMedalTracker.prevBrilliant = true;
    } else {
      gameMedalTracker.prevBrilliant = false;
    }

    // Quality streaks (Hot Streak x3 / Unstoppable x7)
    if (cls === 'best' || cls === 'excellent' || cls === 'brilliant') {
      gameMedalTracker.goodStreak += 1;
      if (gameMedalTracker.goodStreak === 3) awardMedal('hot_streak');
      if (gameMedalTracker.goodStreak === 7) awardMedal('unstoppable');
    } else {
      gameMedalTracker.goodStreak = 0;
    }

    // Forks (double attacks)
    const targets = f.double_attack_targets || [];
    if (targets.length >= 2) {
      gameMedalTracker.forksInGame += 1;
      awardMedal('fork');
      if (gameMedalTracker.forksInGame >= 2) awardMedal('two_forks');
      const tLow = targets.join(' ').toLowerCase();
      if ((tLow.includes('βασιλιάς') || tLow.includes('king') || tLow.includes('k')) &&
          (tLow.includes('βασίλισσα') || tLow.includes('queen') || tLow.includes('q'))) {
        awardMedal('family_fork');
      }
    }

    // Sweet escape from forced mate
    if (f.mate_before != null && f.mate_before < 0 && f.mate_after == null) {
      awardMedal('sweet_escape');
    }

    // Punisher: capturing hanging/free piece
    if (f.captured_piece && (f.eval_diff_cp || 0) >= 120) {
      awardMedal('punisher');
    }

    // Marathon 45+ moves (90+ plies)
    if ((f.move_number || 0) >= 45) {
      awardMedal('marathon');
    }

    // Checkmates (Common / Uncommon / Rare / Unique!)
    if (f.is_checkmate) {
      if (f.is_castle) awardMedal('castle_mate');
      const moverIsWhite = f.color === 'white';
      const { board } = parseFen(step.fen || state.fen);
      const myPieces = Object.values(board).filter((p) =>
        moverIsWhite ? p === p.toUpperCase() : p === p.toLowerCase()
      ).map((p) => p.toUpperCase());
      const nonKP = myPieces.filter((p) => p !== 'K' && p !== 'P');
      const bCnt = nonKP.filter((p) => p === 'B').length;
      const nCnt = nonKP.filter((p) => p === 'N').length;
      const rCnt = nonKP.filter((p) => p === 'R').length;
      const qCnt = nonKP.filter((p) => p === 'Q').length;

      if (bCnt >= 1 && nCnt >= 1 && rCnt === 0 && qCnt === 0 && bCnt === 1) {
        awardMedal('bishop_knight_mate');
      } else if (bCnt >= 2 && rCnt === 0 && qCnt === 0 && nCnt === 0) {
        awardMedal('two_bishops_mate');
      }
      const san = String(f.san || '');
      if (san.startsWith('Q')) awardMedal('queen_mate');
      if (san.startsWith('R')) {
        awardMedal('rook_mate');
        const kingSq = Object.keys(board).find((k) => board[k] === (moverIsWhite ? 'k' : 'K'));
        if (kingSq && (kingSq[1] === '1' || kingSq[1] === '8')) awardMedal('back_rank_mate');
      }
      if (gameMedalTracker.minEvalCp <= -250) awardMedal('rollercoaster');
    }
  }

  document.getElementById('btn-topbar-medals')?.addEventListener('click', renderMedalsChest);
  document.getElementById('btn-open-medals')?.addEventListener('click', renderMedalsChest);
  updateTopbarMedalCount();

  // Initial boot
  renderBoard();
  loadHealth();
  const savedRecapUser = (() => {
    try { return localStorage.getItem('chess_recap_username') || ''; } catch { return ''; }
  })();
  loadRecapFeed(body.dataset.username || savedRecapUser || '');
  attachLichessLiveDiscovery();

  // Open post-login bot training modal automatically right after Lichess OAuth callback
  const params = new URLSearchParams(window.location.search);
  const shouldOpenTrainModal =
    (body.dataset.showTrainPrompt === '1' || params.get('auth') === 'ok') &&
    body.dataset.authenticated === '1' &&
    Boolean(postLoginDlg);

  if (shouldOpenTrainModal && typeof postLoginDlg.showModal === 'function') {
    postLoginDlg.showModal();
  }
  if (params.has('auth')) {
    params.delete('auth');
    const cleanUrl = `${window.location.pathname}${params.toString() ? `?${params.toString()}` : ''}`;
    window.history.replaceState({}, '', cleanUrl);
  }
  if (params.get('action') === 'play-bot') {
    document.getElementById('btn-play-bot')?.click();
  }

  // Register Service Worker & handle PWA install prompt (Android / Play Store TWA ready)
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
      navigator.serviceWorker.register('/sw.js').catch(() => {});
    });
  }
  let deferredInstallPrompt = null;
  const installBtn = document.getElementById('btn-install-pwa');
  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    deferredInstallPrompt = e;
    if (installBtn) installBtn.classList.remove('hidden');
  });
  if (installBtn) {
    installBtn.addEventListener('click', async () => {
      if (!deferredInstallPrompt) return;
      deferredInstallPrompt.prompt();
      try { await deferredInstallPrompt.userChoice; } catch { /* ignore */ }
      deferredInstallPrompt = null;
      installBtn.classList.add('hidden');
    });
  }
})();
