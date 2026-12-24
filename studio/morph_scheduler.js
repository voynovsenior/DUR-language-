'use strict';
// Single-flight latest-only conversion scheduler, shared by renderer and Node tests.
(function (root) {
  function createMorphScheduler({ request, pending, result, schedule = setTimeout,
      cancel = clearTimeout, delay = 350 }) {
    let timer = null, revision = 0, latest = null, ready = false, inFlight = false;
    function pump() {
      if (!latest || !ready || inFlight) return;
      const task = latest;
      ready = false;
      inFlight = true;
      // Promise.resolve().then also captures synchronous transport errors.
      Promise.resolve().then(() => request(task.target, task.text)).then(
        value => { if (latest?.revision === task.revision) result(value); },
        error => { if (latest?.revision === task.revision) result({ok:false,stdout:'',stderr:String(error?.message||error)}); }
      ).finally(() => { inFlight = false; pump(); });
    }
    function clearTimer() { if (timer !== null) cancel(timer); timer = null; }
    return Object.freeze({
      refresh(target, text) {
        clearTimer();
        latest = {target,text,revision:++revision};
        ready = false;
        pending();
        const id = revision;
        timer = schedule(() => {
          if (latest?.revision !== id) return;
          timer = null; ready = true; pump();
        }, delay);
      },
      stop() { clearTimer(); latest = null; ready = false; ++revision; }
    });
  }
  if (typeof module === 'object' && module.exports) module.exports = { createMorphScheduler };
  else root.createMorphScheduler = createMorphScheduler;
})(typeof globalThis === 'object' ? globalThis : this);
