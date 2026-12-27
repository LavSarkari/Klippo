/* Klippo V2 deterministic motion physics runtime (Apache-2.0, zero deps).
 * Mirrors src/klippo/motion.py to floating-point parity.
 * Exposes window.KlippoMotion for Tier 2 templates & unified scene stage.
 */
(function (root) {
  'use strict';

  var CRIT_EPS = 1e-4;

  var SPRING_PRESETS = {
    snappy:    { stiffness: 380.0, damping: 26.0, mass: 1.0 },
    bouncy:    { stiffness: 260.0, damping: 14.0, mass: 1.0 },
    heavy:     { stiffness: 180.0, damping: 22.0, mass: 1.4 },
    gentle:    { stiffness: 120.0, damping: 20.0, mass: 1.0 },
    editorial: { stiffness: 220.0, damping: 28.0, mass: 1.0 },
    whip:      { stiffness: 520.0, damping: 32.0, mass: 0.9 }
  };

  function resolveSpringParams(opts) {
    var o = opts || {};
    var presetName = o.preset || 'snappy';
    var base = SPRING_PRESETS[presetName];
    if (!base) {
      throw new Error("Unknown spring preset '" + presetName + "'");
    }
    var k = (o.stiffness !== undefined && o.stiffness !== null) ? Number(o.stiffness) : base.stiffness;
    var c = (o.damping !== undefined && o.damping !== null) ? Number(o.damping) : base.damping;
    var m = (o.mass !== undefined && o.mass !== null) ? Number(o.mass) : base.mass;
    if (!(k > 0)) throw new Error('Spring stiffness must be > 0');
    if (!(c >= 0)) throw new Error('Spring damping must be >= 0');
    if (!(m > 0)) throw new Error('Spring mass must be > 0');
    return { k: k, c: c, m: m };
  }

  function springState(t, opts) {
    var o = opts || {};
    var params = resolveSpringParams(o);
    var k = params.k;
    var c = params.c;
    var m = params.m;

    var tF = Number(t);
    var fromVal = (o.from !== undefined) ? o.from : (o.fromVal !== undefined ? o.fromVal : 0.0);
    var toVal = (o.to !== undefined) ? o.to : (o.toVal !== undefined ? o.toVal : 1.0);
    var fromF = Number(fromVal);
    var toF = Number(toVal);
    var v0 = (o.initialVelocity !== undefined && o.initialVelocity !== null) ? Number(o.initialVelocity) : 0.0;

    if (tF <= 0.0) {
      return { value: fromF, velocity: v0 };
    }

    var x0 = fromF - toF;
    var omega0 = Math.sqrt(k / m);
    var zeta = c / (2.0 * Math.sqrt(k * m));
    var x, v;

    if (Math.abs(zeta - 1.0) < CRIT_EPS) {
      var bCrit = v0 + omega0 * x0;
      var eCrit = Math.exp(-omega0 * tF);
      x = toF + eCrit * (x0 + bCrit * tF);
      v = eCrit * (bCrit - omega0 * (x0 + bCrit * tF));
    } else if (zeta < 1.0) {
      var omegaD = omega0 * Math.sqrt(1.0 - zeta * zeta);
      var a = x0;
      var b = (v0 + zeta * omega0 * x0) / omegaD;
      var decay = zeta * omega0;
      var e = Math.exp(-decay * tF);
      var cosT = Math.cos(omegaD * tF);
      var sinT = Math.sin(omegaD * tF);
      x = toF + e * (a * cosT + b * sinT);
      v = e * (
        (b * omegaD - a * decay) * cosT -
        (a * omegaD + b * decay) * sinT
      );
    } else {
      var gamma = omega0 * Math.sqrt(zeta * zeta - 1.0);
      var r1 = -zeta * omega0 + gamma;
      var r2 = -zeta * omega0 - gamma;
      var c1 = (v0 - r2 * x0) / (r1 - r2);
      var c2 = x0 - c1;
      var e1 = Math.exp(r1 * tF);
      var e2 = Math.exp(r2 * tF);
      x = toF + c1 * e1 + c2 * e2;
      v = c1 * r1 * e1 + c2 * r2 * e2;
    }

    return { value: x, velocity: v };
  }

  function springValue(t, opts) {
    return springState(t, opts).value;
  }

  function springVelocity(t, opts) {
    return springState(t, opts).velocity;
  }

  function anticipateSnap(t, opts) {
    var o = opts || {};
    var delay = (o.delay !== undefined) ? Number(o.delay) : 0.0;
    var dipDur = Math.max(0.0, (o.dipDuration !== undefined) ? Number(o.dipDuration) : 0.08);
    var dipAmt = (o.dipAmount !== undefined) ? Number(o.dipAmount) : 0.07;
    var localT = Number(t) - delay;

    if (localT <= 0.0) {
      return { value: 0.0, velocity: 0.0, phase: 'idle' };
    }

    if (dipDur > 0.0 && localT < dipDur) {
      var u = localT / dipDur;
      var inv = 1.0 - u;
      return {
        value: -dipAmt * (1.0 - inv * inv),
        velocity: -dipAmt * 2.0 * inv / dipDur,
        phase: 'anticipation'
      };
    }

    var snapT = localT - dipDur;
    var st = springState(snapT, {
      from: -dipAmt,
      to: 1.0,
      initialVelocity: 0.0,
      preset: o.preset || 'snappy',
      stiffness: o.stiffness,
      damping: o.damping,
      mass: o.mass
    });
    var phase = (Math.abs(st.value - 1.0) < 1e-3 && Math.abs(st.velocity) < 1e-2) ? 'done' : 'snap';
    return { value: st.value, velocity: st.velocity, phase: phase };
  }

  function motionFX(vx, vy, dscale, opts) {
    var o = opts || {};
    var blurScale = (o.blurScale !== undefined) ? Number(o.blurScale) : 0.012;
    var maxBlurPx = (o.maxBlurPx !== undefined) ? Number(o.maxBlurPx) : 18.0;
    var blurThreshold = (o.blurThreshold !== undefined) ? Number(o.blurThreshold) : 1.0;
    var squashAmount = (o.squashAmount !== undefined) ? Number(o.squashAmount) : 0.00018;
    var maxSquash = (o.maxSquash !== undefined) ? Number(o.maxSquash) : 0.14;

    var vxF = Number(vx) || 0.0;
    var vyF = Number(vy) || 0.0;
    var dsF = Number(dscale) || 0.0;

    var rawBx = Math.abs(vxF) * blurScale;
    var rawBy = Math.abs(vyF) * blurScale;
    var blurX = (rawBx >= blurThreshold) ? Math.min(maxBlurPx, rawBx) : 0.0;
    var blurY = (rawBy >= blurThreshold) ? Math.min(maxBlurPx, rawBy) : 0.0;
    var active = (blurX > 0.0) || (blurY > 0.0);

    var rawSq = (Math.abs(vxF) - Math.abs(vyF)) * squashAmount + dsF * squashAmount * 50.0;
    var scaleX = Math.max(1.0 - maxSquash, Math.min(1.0 + maxSquash, 1.0 + rawSq));
    var scaleY = 1.0 / scaleX;

    return {
      blurX: blurX,
      blurY: blurY,
      active: active,
      scaleX: scaleX,
      scaleY: scaleY
    };
  }

  function maskedRise(t, opts) {
    var o = opts || {};
    var delay = (o.delay !== undefined) ? Number(o.delay) : 0.0;
    var direction = o.direction || 'up';
    var distancePx = (o.distancePx !== undefined) ? Number(o.distancePx) : 36.0;
    var overshootPad = (o.overshootPad !== undefined) ? Number(o.overshootPad) : 12.0;

    var st = springState(Number(t) - delay, {
      from: 0.0,
      to: 1.0,
      initialVelocity: 0.0,
      preset: o.preset || 'editorial',
      stiffness: o.stiffness,
      damping: o.damping,
      mass: o.mass
    });
    var p = st.value;
    var clampedClip = Math.max(0.0, Math.min(1.0, p));
    var hiddenPct = (1.0 - clampedClip) * 100.0;
    var pad = -Math.abs(overshootPad);
    var rem = 1.0 - p;
    var clipPath, transform;

    if (direction === 'down') {
      clipPath = 'inset(' + pad.toFixed(2) + '% ' + pad.toFixed(2) + '% ' + hiddenPct.toFixed(2) + '% ' + pad.toFixed(2) + '%)';
      transform = 'translate3d(0px, ' + (-rem * distancePx).toFixed(2) + 'px, 0px)';
    } else if (direction === 'left') {
      clipPath = 'inset(' + pad.toFixed(2) + '% ' + pad.toFixed(2) + '% ' + pad.toFixed(2) + '% ' + hiddenPct.toFixed(2) + '%)';
      transform = 'translate3d(' + (rem * distancePx).toFixed(2) + 'px, 0px, 0px)';
    } else if (direction === 'right') {
      clipPath = 'inset(' + pad.toFixed(2) + '% ' + hiddenPct.toFixed(2) + '% ' + pad.toFixed(2) + '% ' + pad.toFixed(2) + '%)';
      transform = 'translate3d(' + (-rem * distancePx).toFixed(2) + 'px, 0px, 0px)';
    } else {
      // 'up' (default): rises cleanly out of an invisible baseline floor
      clipPath = 'inset(' + hiddenPct.toFixed(2) + '% ' + pad.toFixed(2) + '% ' + pad.toFixed(2) + '% ' + pad.toFixed(2) + '%)';
      transform = 'translate3d(0px, ' + (rem * distancePx).toFixed(2) + 'px, 0px)';
    }

    return {
      clipPath: clipPath,
      transform: transform,
      progress: p,
      velocity: st.velocity
    };
  }

  function stagger(index, opts) {
    var o = opts || {};
    var idx = Number(index) || 0;
    var baseDelay = (o.baseDelay !== undefined) ? Number(o.baseDelay) : 0.06;
    var step = (o.step !== undefined) ? Number(o.step) : 0.065;
    var curve = o.curve || 'linear';
    if (idx <= 0) return baseDelay;
    if (curve === 'ease_out') return baseDelay + step * Math.pow(idx, 0.85);
    if (curve === 'ease_in') return baseDelay + step * Math.pow(idx, 1.15);
    return baseDelay + idx * step;
  }

  function beatTimings(beatProps) {
    var bp = beatProps || {};
    var staggerMs = (bp.stagger_ms !== undefined)
      ? Number(bp.stagger_ms)
      : (bp.motion && bp.motion.stagger_ms !== undefined ? Number(bp.motion.stagger_ms) : 45);
    var secStep = Math.max(0.015, staggerMs / 1000.0);
    return {
      kicker: 0.0,
      headline: 0.05,
      visual: 0.11,
      accent: 0.20,
      secondary: function (i) {
        return 0.24 + (Number(i) || 0) * secStep;
      }
    };
  }

  function ensureBlurFilter(filterId, blurX, blurY) {
    var bx = Math.max(0.0, Number(blurX) || 0.0);
    var by = Math.max(0.0, Number(blurY) || 0.0);
    if (bx <= 0.0 && by <= 0.0) {
      return 'none';
    }
    if (typeof document === 'undefined') {
      return 'none';
    }
    var svgNS = 'http://www.w3.org/2000/svg';
    var svg = document.getElementById('klippo-fx-defs');
    if (!svg) {
      svg = document.createElementNS(svgNS, 'svg');
      svg.setAttribute('id', 'klippo-fx-defs');
      svg.setAttribute('width', '0');
      svg.setAttribute('height', '0');
      svg.setAttribute('aria-hidden', 'true');
      svg.style.position = 'absolute';
      svg.style.width = '0px';
      svg.style.height = '0px';
      svg.style.overflow = 'hidden';
      svg.style.pointerEvents = 'none';
      var defs = document.createElementNS(svgNS, 'defs');
      svg.appendChild(defs);
      (document.body || document.documentElement).appendChild(svg);
    }
    var defsEl = svg.querySelector('defs');
    if (!defsEl) {
      defsEl = document.createElementNS(svgNS, 'defs');
      svg.appendChild(defsEl);
    }
    var safeId = String(filterId || 'klippo-blur');
    var filter = document.getElementById(safeId);
    var fe;
    if (!filter) {
      filter = document.createElementNS(svgNS, 'filter');
      filter.setAttribute('id', safeId);
      filter.setAttribute('x', '-25%');
      filter.setAttribute('y', '-25%');
      filter.setAttribute('width', '150%');
      filter.setAttribute('height', '150%');
      filter.setAttribute('color-interpolation-filters', 'sRGB');
      fe = document.createElementNS(svgNS, 'feGaussianBlur');
      fe.setAttribute('in', 'SourceGraphic');
      fe.setAttribute('edgeMode', 'duplicate');
      filter.appendChild(fe);
      defsEl.appendChild(filter);
    } else {
      fe = filter.querySelector('feGaussianBlur');
    }
    if (fe) {
      fe.setAttribute('stdDeviation', bx.toFixed(3) + ' ' + by.toFixed(3));
    }
    return 'url(#' + safeId + ')';
  }

  function clampToSafeZone(rect, safeZone, stageW, stageH) {
    var r = rect || { x: 0, y: 0, width: stageW, height: stageH };
    var sz = safeZone || {};
    var w = Number(stageW) || 1080;
    var h = Number(stageH) || 1920;

    var topPct = (sz.top_pct !== undefined) ? Number(sz.top_pct) : (sz.topPct !== undefined ? Number(sz.topPct) : 6);
    var bottomPct = (sz.bottom_pct !== undefined) ? Number(sz.bottom_pct) : (sz.bottomPct !== undefined ? Number(sz.bottomPct) : 24);
    var leftPct = (sz.left_pct !== undefined) ? Number(sz.left_pct) : (sz.leftPct !== undefined ? Number(sz.leftPct) : 6);
    var rightPct = (sz.right_pct !== undefined) ? Number(sz.right_pct) : (sz.rightPct !== undefined ? Number(sz.rightPct) : 6);

    var minX = (leftPct / 100.0) * w;
    var maxX = w - (rightPct / 100.0) * w;
    var minY = (topPct / 100.0) * h;
    var maxY = h - (bottomPct / 100.0) * h;

    var safeW = Math.max(0, maxX - minX);
    var safeH = Math.max(0, maxY - minY);

    var rw = Math.min(Number(r.width) || 0, safeW);
    var rh = Math.min(Number(r.height) || 0, safeH);
    var rx = Math.max(minX, Math.min(Number(r.x) || 0, maxX - rw));
    var ry = Math.max(minY, Math.min(Number(r.y) || 0, maxY - rh));

    return {
      x: rx,
      y: ry,
      width: rw,
      height: rh,
      safeBounds: { minX: minX, minY: minY, maxX: maxX, maxY: maxY, width: safeW, height: safeH }
    };
  }

  root.KlippoMotion = {
    SPRING_PRESETS: SPRING_PRESETS,
    springState: springState,
    springValue: springValue,
    springVelocity: springVelocity,
    anticipateSnap: anticipateSnap,
    motionFX: motionFX,
    maskedRise: maskedRise,
    stagger: stagger,
    beatTimings: beatTimings,
    ensureBlurFilter: ensureBlurFilter,
    clampToSafeZone: clampToSafeZone
  };
})(typeof window !== 'undefined' ? window : globalThis);
