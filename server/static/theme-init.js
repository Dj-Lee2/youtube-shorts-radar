(() => {
  'use strict';
  let theme = 'light';
  try {
    if (localStorage.getItem('radar.theme') === 'dark') theme = 'dark';
  } catch (_) { /* Storage may be unavailable in private/embedded browsers. */ }
  document.documentElement.dataset.theme = theme;
})();
