/*==========================================
 * @author: John S. Durham
 * @date: 2026-12-09
 * @file: intro.js
 * @description: Timed choreography controller for the OrdnanceOS GitHub Pages full-screen black intro overlay. Manages the 4-beat narrative sequence (including Beat 3 snap-in punchline and Beat 4 closing line), skip button and keyboard shortcuts (Escape/Space/Enter), sessionStorage persistence, ?intro=1 forced replay, and prefers-reduced-motion timing adjustments.
 * @andMore: Loaded with `defer` by site/index.html alongside releases.js so GitHub Release resolution completes asynchronously during the intro. Zero external dependencies, zero trackers, zero network calls. Exports timing constants and shouldPlayIntro() when imported in Node.js for automated testing. Licensed under GNU GPLv3.
 *==========================================*/

(function (root) {
  'use strict';

  /** @brief sessionStorage key marking that the operator already viewed or skipped the intro in this tab session. */
  var STORAGE_KEY = 'ordnanceos_intro_seen';

  /**
   * @brief Standard choreography durations in milliseconds matching the 4-beat sequence.
   * @note Total runtime: Beat 1 (1200+5400+2200=8800ms) + Beat 2 (1200+8800+2200=12200ms) +
   *       Beat 3 (1200+2400+500+4400+2200=10700ms) + Beat 4 (1200+4500=5700ms) +
   *       Overlay & Beat 4 dissolve (2500ms) = 39900ms.
   */
  var TIMINGS_DEFAULT = {
    beat1FadeIn: 1200,
    beat1Hold: 5400,
    beat1FadeOut: 2200,
    beat2FadeIn: 1200,
    beat2Hold: 8800,
    beat2FadeOut: 2200,
    beat3FadeIn: 1200,
    beat3HoldBeforePunch: 2400,
    punchFadeIn: 500,
    beat3HoldAfterPunch: 4400,
    beat3FadeOut: 2200,
    beat4FadeIn: 1200,
    beat4Hold: 4500,
    overlayFadeOut: 2500
  };

  /**
   * @brief Shortened fade durations applied when `@media (prefers-reduced-motion: reduce)` is active.
   * @note Preserves extended readable hold times while eliminating slow fade animations.
   */
  var TIMINGS_REDUCED = {
    beat1FadeIn: 250,
    beat1Hold: 4200,
    beat1FadeOut: 200,
    beat2FadeIn: 250,
    beat2Hold: 6500,
    beat2FadeOut: 200,
    beat3FadeIn: 250,
    beat3HoldBeforePunch: 1800,
    punchFadeIn: 200,
    beat3HoldAfterPunch: 3000,
    beat3FadeOut: 200,
    beat4FadeIn: 250,
    beat4Hold: 3200,
    overlayFadeOut: 250
  };

  /**
   * @brief Determine whether the URL query string explicitly forces an intro replay (`?intro=1`).
   * @param {string} search Window `location.search` string (e.g., `"?intro=1"`).
   * @return {boolean} `true` when `intro=1` is present as a query parameter.
   */
  function hasForceReplayParam(search) {
    if (typeof search !== 'string' || !search) {
      return false;
    }
    return /(?:^\?|&)intro=1(?:&|$)/.test(search);
  }

  /**
   * @brief Decide whether the intro overlay should play for the current page load.
   * @param {string} search Current `location.search` query string.
   * @param {string|null} storedValue Current value of `sessionStorage.getItem('ordnanceos_intro_seen')`.
   * @return {boolean} `true` if the intro should run; `false` if already seen in this session without `?intro=1`.
   */
  function shouldPlayIntro(search, storedValue) {
    if (hasForceReplayParam(search)) {
      return true;
    }
    return storedValue !== '1';
  }

  /**
   * @brief Compute the ordered timeline schedule (cumulative start timestamps in ms) for all choreography steps.
   * @param {boolean} reducedMotion Whether reduced-motion timings should be used.
   * @return {Object} Milestone timestamps (`beat1In`, `beat1Out`, `beat2In`, `beat2Out`, `beat3In`, `punchIn`, `beat3Out`, `beat4In`, `overlayOut`, `done`).
   */
  function buildSchedule(reducedMotion) {
    var t = reducedMotion ? TIMINGS_REDUCED : TIMINGS_DEFAULT;
    var beat1In = 60;
    var beat1Out = beat1In + t.beat1FadeIn + t.beat1Hold;
    var beat2In = beat1Out + t.beat1FadeOut;
    var beat2Out = beat2In + t.beat2FadeIn + t.beat2Hold;
    var beat3In = beat2Out + t.beat2FadeOut;
    var punchIn = beat3In + t.beat3FadeIn + t.beat3HoldBeforePunch;
    var beat3Out = punchIn + t.punchFadeIn + t.beat3HoldAfterPunch;
    var beat4In = beat3Out + t.beat3FadeOut;
    var overlayOut = beat4In + t.beat4FadeIn + t.beat4Hold;
    var done = overlayOut + t.overlayFadeOut;
    return {
      timings: t,
      beat1In: beat1In,
      beat1Out: beat1Out,
      beat2In: beat2In,
      beat2Out: beat2Out,
      beat3In: beat3In,
      punchIn: punchIn,
      beat3Out: beat3Out,
      beat4In: beat4In,
      overlayOut: overlayOut,
      done: done
    };
  }

  /**
   * @brief Safely read `sessionStorage` without throwing in restricted/private browser contexts.
   * @return {string|null} Stored flag value or `null` if unavailable.
   */
  function safeGetSeen() {
    try {
      return window.sessionStorage.getItem(STORAGE_KEY);
    } catch (_err) {
      return null;
    }
  }

  /**
   * @brief Safely persist `ordnanceos_intro_seen=1` in `sessionStorage` once completed or skipped.
   */
  function safeMarkSeen() {
    try {
      window.sessionStorage.setItem(STORAGE_KEY, '1');
    } catch (_err) {
      // Ignore storage errors in privacy-hardened or sandboxed contexts.
    }
  }

  /**
   * @brief Initialize and drive the full-screen intro overlay lifecycle inside the browser DOM.
   * @note Guarantees `overflow: hidden` is removed from `<html>` and `<body>` and pointer events are
   *       disabled on exit, whether the sequence finishes naturally or is skipped via button/keyboard.
   */
  function initIntroOverlay() {
    if (typeof document === 'undefined' || typeof window === 'undefined') {
      return;
    }

    var overlay = document.getElementById('ordnance-intro');
    if (!overlay) {
      return;
    }

    var docEl = document.documentElement;
    var body = document.body;
    var search = window.location ? window.location.search : '';

    if (!shouldPlayIntro(search, safeGetSeen())) {
      docEl.classList.remove('intro-active');
      docEl.classList.add('intro-skipped');
      if (body) {
        body.classList.remove('intro-active');
      }
      overlay.classList.add('intro-done');
      overlay.setAttribute('aria-hidden', 'true');
      return;
    }

    docEl.classList.remove('intro-skipped');
    docEl.classList.add('intro-active');
    if (body) {
      body.classList.add('intro-active');
    }

    var beat1 = document.getElementById('intro-beat-1');
    var beat2 = document.getElementById('intro-beat-2');
    var beat3 = document.getElementById('intro-beat-3');
    var punch = document.getElementById('intro-punchline');
    var beat4 = document.getElementById('intro-beat-4');
    var skipBtn = document.getElementById('intro-skip-btn');

    var reducedMotion =
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    var schedule = buildSchedule(reducedMotion);

    var timers = [];
    var finished = false;
    var exiting = false;

    /**
     * @brief Schedule a tracked timeout so skip/cleanup cancels all pending beats cleanly.
     * @param {Function} fn Callback to execute.
     * @param {number} delayMs Millisecond delay.
     */
    function later(fn, delayMs) {
      timers.push(window.setTimeout(fn, delayMs));
    }

    /**
     * @brief Cancel all pending choreography timers.
     */
    function clearAllTimers() {
      for (var i = 0; i < timers.length; i += 1) {
        window.clearTimeout(timers[i]);
      }
      timers.length = 0;
    }

    /**
     * @brief Finalize overlay cleanup, restore body scrolling, and unbind keyboard listeners.
     */
    function finalizeOverlay() {
      if (finished) {
        return;
      }
      finished = true;
      clearAllTimers();
      safeMarkSeen();
      docEl.classList.remove('intro-active');
      if (body) {
        body.classList.remove('intro-active');
      }
      overlay.classList.add('intro-done');
      overlay.setAttribute('aria-hidden', 'true');
      document.removeEventListener('keydown', onKeyDown);
    }

    /**
     * @brief Transition the overlay smoothly out into the main portal.
     * @param {boolean} immediate When `true` (user skip), accelerates fade-out to ~350ms for snappy UX.
     * @note Removes `overflow: hidden` and sets `pointer-events: none; display: none` upon transition completion in `finalizeOverlay()`.
     */
    function exitIntro(immediate) {
      if (exiting || finished) {
        return;
      }
      exiting = true;
      clearAllTimers();
      safeMarkSeen();

      if (immediate) {
        overlay.style.transitionDuration = reducedMotion ? '0.15s' : '0.35s';
      }
      overlay.classList.add('intro-exiting');

      var fadeMs = immediate ? (reducedMotion ? 160 : 360) : schedule.timings.overlayFadeOut;
      later(finalizeOverlay, fadeMs);
    }

    /**
     * @brief Handle `Escape`, `Space`, and `Enter` keyboard shortcuts to skip the intro immediately.
     * @param {KeyboardEvent} ev Browser keydown event.
     */
    function onKeyDown(ev) {
      if (finished || exiting) {
        return;
      }
      var key = ev.key;
      if (key === 'Escape' || key === 'Esc' || key === 'Enter' || key === ' ' || key === 'Spacebar') {
        ev.preventDefault();
        exitIntro(true);
      }
    }

    if (skipBtn) {
      skipBtn.addEventListener('click', function () {
        exitIntro(true);
      });
    }
    document.addEventListener('keydown', onKeyDown);

    // Beat 1: Fade in (1.2s) -> Hold (5.4s) -> Slow fade out (2.2s)
    later(function () {
      if (beat1) {
        beat1.classList.add('is-visible');
      }
    }, schedule.beat1In);

    later(function () {
      if (beat1) {
        beat1.classList.remove('is-visible');
        beat1.classList.add('is-fading-out');
      }
    }, schedule.beat1Out);

    // Beat 2: Fade in (1.2s) -> Hold (8.8s) -> Slow fade out (2.2s)
    later(function () {
      if (beat1) {
        beat1.classList.remove('is-fading-out');
      }
      if (beat2) {
        beat2.classList.add('is-visible');
      }
    }, schedule.beat2In);

    later(function () {
      if (beat2) {
        beat2.classList.remove('is-visible');
        beat2.classList.add('is-fading-out');
      }
    }, schedule.beat2Out);

    // Beat 3: Fade in (1.2s) -> Hold (2.4s) -> Pop-up punchline (0.5s) -> Hold both (4.4s) -> Slow fade out (2.2s)
    later(function () {
      if (beat2) {
        beat2.classList.remove('is-fading-out');
      }
      if (beat3) {
        beat3.classList.add('is-visible');
      }
    }, schedule.beat3In);

    later(function () {
      if (punch) {
        punch.classList.add('is-visible');
      }
    }, schedule.punchIn);

    later(function () {
      if (beat3) {
        beat3.classList.remove('is-visible');
        beat3.classList.add('is-fading-out');
      }
    }, schedule.beat3Out);

    // Beat 4: Fade in closing line (1.2s) -> Hold (4.5s)
    later(function () {
      if (beat3) {
        beat3.classList.remove('is-fading-out');
      }
      if (punch) {
        punch.classList.remove('is-visible');
      }
      if (beat4) {
        beat4.classList.add('is-visible');
      }
    }, schedule.beat4In);

    // Transition: Slow fade out of Beat 4 and pure-black overlay together (2.5s) revealing main portal
    later(function () {
      exitIntro(false);
    }, schedule.overlayOut);
  }

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = {
      STORAGE_KEY: STORAGE_KEY,
      TIMINGS_DEFAULT: TIMINGS_DEFAULT,
      TIMINGS_REDUCED: TIMINGS_REDUCED,
      hasForceReplayParam: hasForceReplayParam,
      shouldPlayIntro: shouldPlayIntro,
      buildSchedule: buildSchedule
    };
  } else {
    root.OrdnanceIntro = {
      STORAGE_KEY: STORAGE_KEY,
      TIMINGS_DEFAULT: TIMINGS_DEFAULT,
      TIMINGS_REDUCED: TIMINGS_REDUCED,
      shouldPlayIntro: shouldPlayIntro,
      buildSchedule: buildSchedule
    };
    if (typeof document !== 'undefined') {
      if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initIntroOverlay);
      } else {
        initIntroOverlay();
      }
    }
  }
})(typeof globalThis !== 'undefined' ? globalThis : this);
