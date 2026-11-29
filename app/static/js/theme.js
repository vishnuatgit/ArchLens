// Apply the theme before the page paints: the saved choice, else the system setting.
// Storage can be unavailable (privacy modes, blocked cookies), so it is guarded.
// This runs as a blocking script in <head> (not deferred) so there is no flash of the wrong theme.
(function () {
    var root = document.documentElement, theme = null;
    root.classList.add('js');
    try { theme = localStorage.getItem('theme'); } catch (e) {}
    if (theme !== 'light' && theme !== 'dark') {
        theme = window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark';
    }
    root.setAttribute('data-theme', theme);
})();
