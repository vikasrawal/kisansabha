(function () {
  var btn = document.querySelector('.menu-toggle'), nav = document.getElementById('site-nav');
  if (btn && nav) btn.addEventListener('click', function () {
    var open = nav.classList.toggle('open');
    btn.setAttribute('aria-expanded', open ? 'true' : 'false');
  });
  var top = document.getElementById('scroll-top');
  if (top) {
    window.addEventListener('scroll', function () { top.classList.toggle('show', window.scrollY > 400); }, { passive: true });
    top.addEventListener('click', function (e) { e.preventDefault(); window.scrollTo({ top: 0 }); });
  }

  // client-side search (search page only)
  var input = document.getElementById('search-input');
  if (!input) return;
  var list = document.getElementById('search-results'), status = document.getElementById('search-status');
  var fuse = null, timer = null;
  function esc(s) { return String(s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function run() {
    var q = input.value.trim();
    try { history.replaceState(null, '', q ? '?q=' + encodeURIComponent(q) : location.pathname); } catch (e) {}
    if (!fuse || q.length < 2) { list.innerHTML = ''; status.textContent = fuse ? '' : 'Loading index…'; return; }
    var res = fuse.search(q, { limit: 50 });
    status.textContent = res.length + (res.length === 50 ? '+' : '') + ' results';
    list.innerHTML = res.map(function (r) {
      var i = r.item;
      return '<li><a href="' + esc(i.u) + '">' + esc(i.t) + '</a> <span class="meta">' + esc(i.d) + '</span><p>' + esc(i.s) + '</p></li>';
    }).join('');
  }
  input.addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(run, 150); });
  var params = new URLSearchParams(location.search);
  if (params.get('q')) input.value = params.get('q');
  status.textContent = 'Loading index…';
  window.addEventListener('load', function () {
    fetch(input.getAttribute('data-index') || '/index.json').then(function (r) { return r.json(); }).then(function (data) {
      if (typeof Fuse === 'undefined') { status.textContent = 'Search library failed to load.'; return; }
      fuse = new Fuse(data, { keys: [{ name: 't', weight: 3 }, { name: 's', weight: 1 }], threshold: 0.35, ignoreLocation: true, minMatchCharLength: 2 });
      status.textContent = '';
      run();
    }).catch(function () { status.textContent = 'Could not load the search index.'; });
  });
})();
