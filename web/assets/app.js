'use strict';
/* Interface Escale : application monopage sans dépendance. Le contenu dynamique est construit via le DOM (pas d'innerHTML). */

const $ = (s, r = document) => r.querySelector(s);
const root = $('#app');
const state = { villes: [], equipements: [], demo: null };

/* ---------- utilitaires ---------- */
function el(tag, props = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') n.className = v;
    else if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
    else if (k === 'svg') n.innerHTML = v;
    else if (v === true) n.setAttribute(k, '');
    else n.setAttribute(k, v);
  }
  for (const kid of kids.flat(Infinity)) if (kid != null && kid !== false) n.append(kid.nodeType ? kid : document.createTextNode(kid));
  return n;
}
const ICON = {
  star: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="m12 2.8 2.7 5.9 6.4.7-4.8 4.3 1.4 6.3L12 16.7 6.3 20l1.4-6.3L2.9 9.4l6.4-.7z"/></svg>',
  check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>',
  left: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="m15 5-7 7 7 7"/></svg>',
  right: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="m9 5 7 7-7 7"/></svg>',
  close: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg>',
};
const icon = (name, cls) => el('span', { class: cls || 'ico', svg: ICON[name], style: 'display:inline-flex' });
const MAD = new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'MAD', maximumFractionDigits: 0 });
const mad = (n) => MAD.format(n).replace(/\s/g, '\u00a0');
const dec = (n, d = 1) => Number(n).toLocaleString('fr-FR', { minimumFractionDigits: d, maximumFractionDigits: d });
const pct = (n) => dec(n, 1) + '\u00a0%';
const fmtDate = (iso, opts = { day: 'numeric', month: 'short' }) => new Date(iso + 'T12:00:00').toLocaleDateString('fr-FR', opts);
const iso = (d) => { const z = new Date(d.getTime() - d.getTimezoneOffset() * 60000); return z.toISOString().slice(0, 10); };
const today = () => iso(new Date());
const addDays = (s, n) => { const d = new Date(s + 'T12:00:00'); d.setDate(d.getDate() + n); return iso(d); };
const plural = (n, un, plus) => `${n}\u00a0${n > 1 ? plus : un}`;

async function api(path, opts) {
  let res;
  try { res = await fetch(path, opts); } catch { throw Object.assign(new Error('Connexion impossible. Vérifiez votre réseau et réessayez.'), { code: 'reseau' }); }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const e = data.erreur || (Array.isArray(data.detail) ? { code: 'validation', message: 'Certaines informations sont invalides : ' + data.detail.map((d) => d.loc.slice(-1)[0]).join(', ') + '.' } : null);
    throw Object.assign(new Error(e ? e.message : 'Une erreur est survenue.'), { code: e ? e.code : 'inconnue', status: res.status });
  }
  return data;
}
const qs = (obj) => { const p = new URLSearchParams(); for (const [k, v] of Object.entries(obj)) if (v !== '' && v != null && v !== false) p.set(k, v); return p.toString(); };

function toast(msg, err) {
  const t = el('div', { class: 'toast' + (err ? ' err' : '') }, msg);
  $('#toasts').append(t);
  setTimeout(() => t.remove(), 5200);
}
function setTitle(t) { document.title = t ? `${t} · Escale` : 'Escale · Hôtels et riads au Maroc'; }

/* ---------- routeur ---------- */
function go(url, replace) {
  if (replace) history.replaceState(null, '', url); else history.pushState(null, '', url);
  render();
}
document.addEventListener('click', (e) => {
  const a = e.target.closest('a[data-link]');
  if (!a || e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
  e.preventDefault();
  go(a.getAttribute('href'));
  window.scrollTo(0, 0);
});
addEventListener('popstate', render);

let renderToken = 0;
async function render() {
  const token = ++renderToken;
  const url = new URL(location.href);
  const path = url.pathname.replace(/\/$/, '') || '/';
  const q = Object.fromEntries(url.searchParams);
  document.querySelectorAll('nav a').forEach((a) => {
    const key = a.dataset.nav;
    const on = (key === 'home' && (path === '/' || path.startsWith('/hotel'))) || path === '/' + key;
    on ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current');
  });
  let view;
  if (path === '/') view = viewHome(q);
  else if (path.startsWith('/hotel/')) view = viewHotel(parseInt(path.split('/')[2], 10), q);
  else if (path === '/reservation') view = viewReservation(q);
  else if (path === '/statistiques') view = viewStats(q);
  else { setTitle('Page introuvable'); view = Promise.resolve(el('div', { class: 'wrap page' }, el('div', { class: 'empty' }, el('h1', {}, 'Page introuvable'), el('a', { class: 'btn', href: '/', 'data-link': true }, 'Retour à la recherche')))); }
  try {
    const node = await view;
    if (token === renderToken) root.replaceChildren(node);
  } catch (err) {
    if (token === renderToken) root.replaceChildren(el('div', { class: 'wrap page' }, errorBox(err, render)));
  }
}
function errorBox(err, retry) {
  return el('div', { class: 'empty', role: 'alert' }, el('h2', {}, 'Impossible de charger cette page'), el('p', { class: 'muted' }, err.message), retry && el('button', { class: 'btn secondary', onclick: retry }, 'Réessayer'));
}

/* ---------- composants ---------- */
function stars(n) {
  return el('span', { class: 'rating', 'aria-label': `Note ${dec(n)} sur 5` }, icon('star'), dec(n, 2));
}
function noteBadge(c) {
  return c.note ? el('span', { class: 'rating', 'aria-label': `Note ${dec(c.note, 2)} sur 5, ${c.nb_avis} avis` }, icon('star'), dec(c.note, 2), el('span', { class: 'muted', style: 'font-weight:400' }, `(${c.nb_avis})`)) : el('span', { class: 'muted small' }, 'Nouveau');
}
function hotelLink(c, q) {
  const p = qs({ du: q.du, au: q.au, voyageurs: q.voyageurs });
  return `/hotel/${c.id}${p ? '?' + p : ''}`;
}
function card(c, q = {}, priority = false) {
  let i = 0;
  const img = el('img', { src: c.photos[0], alt: `${c.nom}, ${c.type.toLowerCase()} à ${c.ville}`, width: 800, height: 600, loading: priority ? 'eager' : 'lazy', decoding: 'async' });
  const dots = c.photos.map((_, k) => el('i', { class: k === 0 ? 'on' : '' }));
  const show = (d) => {
    i = (i + d + c.photos.length) % c.photos.length;
    img.src = c.photos[i];
    dots.forEach((x, k) => x.classList.toggle('on', k === i));
  };
  const nav = c.photos.length > 1 ? [
    el('button', { class: 'arrow prev', type: 'button', 'aria-label': 'Photo précédente', onclick: () => show(-1) }, icon('left')),
    el('button', { class: 'arrow next', type: 'button', 'aria-label': 'Photo suivante', onclick: () => show(1) }, icon('right')),
    el('div', { class: 'dots', 'aria-hidden': 'true' }, dots)] : [];
  const prix = c.prix_total != null
    ? el('p', { class: 'price' }, el('strong', {}, mad(c.prix_nuit)), ' par nuit · ', el('span', { class: 'muted' }, `${mad(c.prix_total)} au total`))
    : c.prix_nuit != null ? el('p', { class: 'price' }, el('span', { class: 'muted' }, 'À partir de '), el('strong', {}, mad(c.prix_nuit)), ' par nuit') : el('p', { class: 'muted' }, 'Tarif indisponible');
  return el('article', { class: 'card' },
    el('div', { class: 'media' }, img, c.nb_chambres_libres != null && c.nb_chambres_libres <= 2 && el('span', { class: 'tag glass' }, plural(c.nb_chambres_libres, 'chambre restante', 'chambres restantes')), nav),
    el('div', { class: 'card-top' }, el('h3', {}, el('a', { href: hotelLink(c, q), 'data-link': true }, c.nom)), noteBadge(c)),
    el('p', { class: 'muted small' }, `${c.type}, ${c.etoiles} ${c.etoiles > 1 ? 'étoiles' : 'étoile'} à ${c.ville}`, c.distance_km != null && ` · à ${dec(c.distance_km)}\u00a0km`),
    el('p', { class: 'muted small' }, c.equipements.slice(0, 3).join(', ')),
    prix,
    c.nb_chambres_libres != null && c.nb_chambres_libres > 2 && el('p', { class: 'muted small' }, plural(c.nb_chambres_libres, 'chambre libre', 'chambres libres')));
}
function skeletons(n = 8) { return el('div', { class: 'grid', 'aria-hidden': 'true' }, Array.from({ length: n }, () => el('div', { class: 'skeleton card-sk' }))); }

function spin(btn, on, label) {
  btn.disabled = on; on ? btn.setAttribute('aria-busy', 'true') : btn.removeAttribute('aria-busy');
  btn.replaceChildren(...(on ? [el('span', { class: 'spinner' }), label || 'Chargement…'] : [btn.dataset.label]));
}
function field(label, input, hint, id) {
  const i = id || 'f' + Math.random().toString(36).slice(2, 8);
  input.id = i;
  return el('div', { class: 'field' }, el('label', { for: i }, label), input, hint && el('span', { class: 'hint' }, hint));
}

/* ---------- dialogue ---------- */
const dlg = $('#dialog');
function openDialog(title, body, wide) {
  dlg.className = 'glass dialog' + (wide ? ' wide' : '');
  dlg.replaceChildren(
    el('div', { class: 'dialog-head' }, el('h2', { id: 'dialog-title' }, title), el('button', { class: 'icon-btn', type: 'button', 'aria-label': 'Fermer', onclick: () => dlg.close() }, icon('close'))),
    body);
  if (!dlg.open) dlg.showModal();
}
dlg.addEventListener('click', (e) => { if (e.target === dlg) dlg.close(); });

/* ---------- accueil et recherche ---------- */
async function loadRefs() {
  if (state.villes.length) return;
  const [v, e, d] = await Promise.all([api('/api/villes'), api('/api/equipements'), api('/api/demo/exemples').catch(() => null)]);
  state.villes = v; state.equipements = e; state.demo = d;
}
function searchForm(q) {
  const ville = el('input', { type: 'text', name: 'ville', value: q.ville || '', list: 'liste-villes', placeholder: 'Marrakech, Rabat, Agadir…', autocomplete: 'off', spellcheck: 'false' });
  const du = el('input', { type: 'date', name: 'du', value: q.du || '', min: today() });
  const au = el('input', { type: 'date', name: 'au', value: q.au || '', min: q.du ? addDays(q.du, 1) : addDays(today(), 1) });
  const voy = el('input', { type: 'number', name: 'voyageurs', value: q.voyageurs || 2, min: 1, max: 8, inputmode: 'numeric' });
  du.addEventListener('change', () => { if (du.value) { au.min = addDays(du.value, 1); if (!au.value || au.value <= du.value) au.value = addDays(du.value, 2); } });
  const btn = el('button', { class: 'btn', type: 'submit', 'data-label': 'Rechercher' }, 'Rechercher');
  const err = el('p', { class: 'alert', role: 'alert', hidden: true });
  const form = el('form', { class: 'search glass', role: 'search', 'aria-label': 'Rechercher un séjour', novalidate: true, onsubmit: (e) => {
    e.preventDefault();
    if ((du.value || au.value) && !(du.value && au.value && au.value > du.value)) { err.hidden = false; err.textContent = 'Choisissez une date d’arrivée et une date de départ postérieure.'; (du.value ? au : du).focus(); return; }
    err.hidden = true;
    go('/?' + qs({ ville: ville.value.trim(), du: du.value, au: au.value, voyageurs: voy.value, note_min: q.note_min, prix_max: q.prix_max, equipements: q.equipements, tri: q.tri }));
  } },
    field('Destination', ville), field('Arrivée', du), field('Départ', au), field('Voyageurs', voy), btn,
    el('datalist', { id: 'liste-villes' }, state.villes.map((v) => el('option', { value: v.ville }))));
  return el('div', {}, form, err);
}
function hero(q, compact) {
  return el('section', { class: 'hero' + (compact ? ' compact' : '') },
    el('div', { class: 'hero-copy' }, el('h1', {}, 'Réservez un séjour au Maroc, sans mauvaise surprise'), el('p', {}, 'Seules les chambres réellement libres sur vos dates sont affichées, avec des avis de voyageurs qui ont séjourné sur place.')),
    searchForm(q),
    el('div', { class: 'near' }, el('button', { class: 'btn secondary small', type: 'button', onclick: geoloc }, 'Autour de moi')));
}
function geoloc(e) {
  const b = e.currentTarget;
  if (!navigator.geolocation) { toast('La géolocalisation n’est pas disponible sur cet appareil.', true); return; }
  b.disabled = true;
  navigator.geolocation.getCurrentPosition((p) => { b.disabled = false; go('/?' + qs({ lat: p.coords.latitude.toFixed(4), lng: p.coords.longitude.toFixed(4), rayon_km: 15 })); },
    () => { b.disabled = false; toast('Position refusée ou introuvable. Saisissez une destination.', true); }, { timeout: 8000 });
}
async function viewHome(q) {
  await loadRefs();
  setTitle(q.ville ? `Hébergements à ${q.ville}` : '');
  const out = el('div', { class: 'wrap' });
  const mode = q.lat ? 'proches' : (q.ville || q.du) ? 'recherche' : 'accueil';
  const page = el('div', {}, hero(q, mode !== 'accueil'), out);
  out.append(skeletons());
  loadResults(out, q, mode);
  return page;
}
async function loadResults(out, q, mode) {
  try {
    let data;
    if (mode === 'proches') {
      const r = await api('/api/proches?' + qs({ lat: q.lat, lng: q.lng, rayon_km: q.rayon_km || 15, limite: 24, du: q.du, au: q.au, voyageurs: q.voyageurs }));
      data = { resultats: r.resultats, total: r.resultats.length, pages: 1, page: 1 };
    } else {
      data = await api('/api/recherche?' + qs(mode === 'accueil' ? { tri: 'note' } : { ville: q.ville, du: q.du, au: q.au, voyageurs: q.voyageurs, prix_max: q.prix_max, note_min: q.note_min, equipements: q.equipements, tri: q.tri, page: q.page }));
    }
    out.replaceChildren(...resultsView(q, mode, data));
  } catch (err) { out.replaceChildren(errorBox(err, () => { out.replaceChildren(skeletons()); loadResults(out, q, mode); })); }
}
function resultsView(q, mode, data) {
  const sec = el('section', { class: 'section', 'aria-labelledby': 'res-titre' });
  let titre, sous;
  if (mode === 'accueil') { titre = 'Les établissements les mieux notés'; sous = 'Choisissez vos dates pour voir uniquement les chambres libres.'; }
  else if (mode === 'proches') { titre = `${plural(data.total, 'établissement', 'établissements')} autour de vous`; sous = 'Triés par distance.'; }
  else {
    titre = `${plural(data.total, 'établissement disponible', 'établissements disponibles')}${q.ville ? ' à ' + q.ville : ''}`;
    sous = q.du ? `${fmtDate(q.du)} → ${fmtDate(q.au)} · ${plural(Math.round((new Date(q.au) - new Date(q.du)) / 864e5), 'nuit', 'nuits')} · ${plural(q.voyageurs || 2, 'voyageur', 'voyageurs')}` : 'Sans dates, les prix affichés sont des tarifs « à partir de » pour aujourd’hui.';
  }
  sec.append(el('div', { class: 'section-head' }, el('div', {}, el('h2', { id: 'res-titre' }, titre), el('p', { class: 'muted' }, sous)),
    data.mesures_ms && el('p', { class: 'muted small num', title: 'Temps de réponse des deux bases' }, `MongoDB ${dec(data.mesures_ms.mongodb)}\u00a0ms · PostgreSQL ${dec(data.mesures_ms.postgresql)}\u00a0ms`)));
  const nodes = [];
  if (mode === 'recherche') nodes.push(filtersBar(q));
  if (mode === 'accueil') nodes.push(el('div', { class: 'chips', role: 'list', 'aria-label': 'Destinations' }, state.villes.slice(0, 12).map((v) => el('a', { class: 'chip', role: 'listitem', href: '/?' + qs({ ville: v.ville }), 'data-link': true }, `${v.ville} (${v.nb_hotels})`))));
  if (!data.resultats.length) {
    nodes.push(el('div', { class: 'empty' }, el('h3', {}, 'Aucune chambre ne correspond'), el('p', { class: 'muted' }, 'Essayez d’autres dates, d’augmenter le prix maximum ou de retirer un filtre.'),
      el('a', { class: 'btn secondary', href: '/?' + qs({ ville: q.ville, du: q.du, au: q.au, voyageurs: q.voyageurs }), 'data-link': true }, 'Retirer les filtres')));
  } else {
    nodes.push(el('div', { class: 'grid' }, data.resultats.map((c, i) => card(c, q, i < 4))));
    if (data.pages > 1) {
      const to = (p) => '/?' + qs({ ...q, page: p });
      nodes.push(el('nav', { class: 'pager', 'aria-label': 'Pagination' },
        data.page > 1 ? el('a', { class: 'btn secondary small', href: to(data.page - 1), 'data-link': true }, 'Précédent') : el('span'),
        el('span', { class: 'muted num' }, `Page ${data.page} sur ${data.pages}`),
        data.page < data.pages ? el('a', { class: 'btn secondary small', href: to(data.page + 1), 'data-link': true }, 'Suivant') : el('span')));
    }
  }
  sec.append(...nodes);
  return [sec];
}
function filtersBar(q) {
  const apply = (patch) => go('/?' + qs({ ...q, page: '', ...patch }), true);
  const sel = new Set((q.equipements || '').split(',').filter(Boolean));
  const prix = el('input', { type: 'number', min: 0, step: 100, value: q.prix_max || '', inputmode: 'numeric', placeholder: 'Sans limite', onchange: (e) => apply({ prix_max: e.target.value }) });
  const tri = el('select', { onchange: (e) => apply({ tri: e.target.value }) }, [['pertinence', 'Pertinence'], ['prix_asc', 'Prix croissant'], ['prix_desc', 'Prix décroissant'], ['note', 'Meilleure note']].map(([v, l]) => el('option', { value: v, selected: (q.tri || 'pertinence') === v }, l)));
  const menu = el('details', { class: 'menu' }, el('summary', {}, sel.size ? `Équipements (${sel.size})` : 'Équipements'),
    el('div', { class: 'pop glass' }, state.equipements.map((e) => el('label', { class: 'check' }, el('input', { type: 'checkbox', checked: sel.has(e.code), onchange: (ev) => { ev.target.checked ? sel.add(e.code) : sel.delete(e.code); apply({ equipements: [...sel].join(',') }); } }), e.libelle))));
  return el('div', { class: 'filters glass', role: 'group', 'aria-label': 'Filtres' },
    el('div', { class: 'chips', role: 'group', 'aria-label': 'Note minimale' }, [['', 'Toutes les notes'], ['3.5', '3,5 et plus'], ['4', '4 et plus'], ['4.5', '4,5 et plus']].map(([v, l]) =>
      el('button', { class: 'chip', type: 'button', 'aria-pressed': String((q.note_min || '') === v), onclick: () => apply({ note_min: v }) }, l))),
    el('div', { class: 'field' }, el('label', { for: 'prix-max' }, 'Prix max par nuit (MAD)'), Object.assign(prix, { id: 'prix-max' })),
    menu,
    el('div', { class: 'field' }, el('label', { for: 'tri' }, 'Trier par'), Object.assign(tri, { id: 'tri' })));
}

/* ---------- fiche hôtel ---------- */
const CRITERES = { proprete: 'Propreté', emplacement: 'Emplacement', service: 'Service', confort: 'Confort', rapport_qualite_prix: 'Rapport qualité-prix' };
const VOYAGEURS = { couple: 'En couple', famille: 'En famille', affaires: 'Voyage d’affaires', solo: 'Seul', amis: 'Entre amis' };

function barRow(label, value, max, text) {
  return el('div', { class: 'bar-row' }, el('span', {}, label), el('div', { class: 'bar', role: 'presentation' }, el('span', { style: `width:${Math.max(0, Math.min(100, (value / max) * 100))}%` })), el('span', { class: 'num muted', style: 'text-align:right' }, text));
}
function reviewItem(a) {
  return el('article', { class: 'review' },
    el('div', { style: 'display:flex;gap:10px;align-items:center;flex-wrap:wrap' }, el('strong', {}, a.auteur), a.pays && el('span', { class: 'muted small' }, a.pays), stars(a.note)),
    el('p', { class: 'muted small' }, [a.date_sejour && 'Séjour en ' + fmtDate(a.date_sejour, { month: 'long', year: 'numeric' }), a.type_voyageur && VOYAGEURS[a.type_voyageur]].filter(Boolean).join(' · ')),
    a.titre && el('h3', {}, a.titre), el('p', {}, a.commentaire),
    a.reponse && el('p', { class: 'reply' }, el('strong', {}, 'Réponse de l’établissement : '), a.reponse));
}
async function viewHotel(id, q) {
  if (!Number.isInteger(id)) throw new Error('Identifiant d’établissement invalide.');
  await loadRefs();
  const datesOk = q.du && q.au && q.au > q.du;
  const voy = parseInt(q.voyageurs || 2, 10);
  const [h, syn, avis, proches, rooms] = await Promise.all([
    api(`/api/hotels/${id}`), api(`/api/hotels/${id}/avis/synthese`), api(`/api/hotels/${id}/avis?page=1`),
    api(`/api/hotels/${id}/proches?` + qs({ rayon_km: 15, limite: 8, du: datesOk && q.du, au: datesOk && q.au, voyageurs: voy })).catch(() => ({ resultats: [] })),
    datesOk ? api(`/api/hotels/${id}/chambres?` + qs({ du: q.du, au: q.au, voyageurs: voy })).catch((e) => ({ erreur: e.message })) : null]);
  setTitle(h.nom);
  const nuits = datesOk ? Math.round((new Date(q.au) - new Date(q.du)) / 864e5) : 0;

  const photos = h.photos.slice(0, 5);
  const openAll = () => openDialog(`Photos · ${h.nom}`, el('div', { class: 'photos-list' }, h.photos.map((p) => el('figure', { style: 'margin:0' }, el('img', { src: p.url, alt: `${h.nom} : ${p.legende}`, width: 800, height: 600, loading: 'lazy' }), el('figcaption', { class: 'muted small', style: 'padding:6px 2px' }, p.legende)))), true);
  const gallery = el('div', { class: 'gallery' }, photos.map((p, i) => el('button', { type: 'button', 'aria-label': `Agrandir la photo : ${p.legende}`, onclick: openAll }, el('img', { src: p.url, alt: `${h.nom} : ${p.legende}`, width: 800, height: 600, loading: i < 2 ? 'eager' : 'lazy' }))),
    el('button', { class: 'btn secondary small all', type: 'button', onclick: openAll }, `Toutes les photos (${h.photos.length})`));

  /* carte de réservation */
  const du = el('input', { type: 'date', value: q.du || '', min: today() });
  const au = el('input', { type: 'date', value: q.au || '', min: q.du ? addDays(q.du, 1) : addDays(today(), 1) });
  const nv = el('input', { type: 'number', value: voy, min: 1, max: 8, inputmode: 'numeric' });
  du.addEventListener('change', () => { if (du.value) { au.min = addDays(du.value, 1); if (!au.value || au.value <= du.value) au.value = addDays(du.value, 2); } });
  const err = el('p', { class: 'alert', role: 'alert', hidden: true });
  const cheapest = rooms && rooms.chambres && rooms.chambres[0];
  const book = el('form', { class: 'book-card glass', novalidate: true, 'aria-label': 'Vérifier la disponibilité', onsubmit: (e) => {
    e.preventDefault();
    if (!(du.value && au.value && au.value > du.value)) { err.hidden = false; err.textContent = 'Choisissez une date d’arrivée et une date de départ postérieure.'; return; }
    go(`/hotel/${id}?` + qs({ du: du.value, au: au.value, voyageurs: nv.value }), true);
    setTimeout(() => $('#chambres') && $('#chambres').scrollIntoView({ behavior: 'smooth' }), 150);
  } },
    cheapest ? el('p', {}, el('span', { class: 'price' }, el('strong', { style: 'font-size:1.4rem' }, mad(cheapest.prix_nuit)), ' par nuit'), el('br'), el('span', { class: 'muted small' }, 'à partir de, pour vos dates')) : el('h2', {}, 'Vérifier la disponibilité'),
    el('div', { class: 'two' }, field('Arrivée', du), field('Départ', au)), field('Voyageurs', nv),
    err, el('button', { class: 'btn', type: 'submit', 'data-label': 'Voir les chambres libres' }, 'Voir les chambres libres'),
    el('p', { class: 'muted small' }, 'Vous ne payez qu’à l’étape suivante. Une chambre déjà prise sur vos dates n’est jamais proposée.'));

  /* chambres */
  const roomsSec = el('section', { id: 'chambres', 'aria-labelledby': 'ch-t' }, el('h2', { id: 'ch-t' }, 'Chambres disponibles'));
  if (!datesOk) roomsSec.append(el('p', { class: 'muted', style: 'margin-top:8px' }, 'Renseignez vos dates dans le panneau de réservation pour voir les chambres libres et le prix exact du séjour.'));
  else if (rooms.erreur) roomsSec.append(el('div', { class: 'alert', style: 'margin-top:12px', role: 'alert' }, rooms.erreur));
  else if (!rooms.chambres.length) roomsSec.append(el('div', { class: 'empty' }, el('h3', {}, 'Complet sur ces dates'), el('p', { class: 'muted' }, `Aucune chambre pour ${plural(voy, 'voyageur', 'voyageurs')} du ${fmtDate(q.du)} au ${fmtDate(q.au)}. Essayez d’autres dates ou consultez les établissements proches.`)));
  else {
    roomsSec.append(el('p', { class: 'muted', style: 'margin-top:4px' }, `${fmtDate(q.du)} → ${fmtDate(q.au)} · ${plural(nuits, 'nuit', 'nuits')}`),
      el('div', { class: 'rooms' }, rooms.chambres.map((c) => el('div', { class: 'room' },
        el('div', {}, el('h3', {}, { SIMPLE: 'Chambre simple', DOUBLE: 'Chambre double', TWIN: 'Chambre twin', FAMILIALE: 'Chambre familiale', SUITE: 'Suite' }[c.categorie]), el('p', { class: 'muted small' }, `Chambre ${c.numero} · jusqu’à ${plural(c.capacite, 'voyageur', 'voyageurs')}`)),
        el('div', { style: 'display:flex;gap:18px;align-items:center;flex-wrap:wrap' }, el('div', { class: 'room-price price' }, el('strong', {}, mad(c.total)), el('br'), el('span', { class: 'muted small' }, `${mad(c.prix_nuit)} par nuit`)),
          el('button', { class: 'btn', type: 'button', onclick: () => openBooking(h, c, q, nuits, voy) }, 'Réserver'))))));
  }

  /* équipements */
  const equip = el('section', {}, el('h2', {}, 'Équipements'), h.equipements.length ? el('ul', { class: 'equip' }, h.equipements.map((e) => el('li', {}, icon('check'), e.libelle))) : el('p', { class: 'muted' }, 'Aucun équipement renseigné.'));

  /* avis */
  const liste = el('div', { id: 'avis-liste' }, avis.avis.map(reviewItem));
  let page = 1, tri = 'recent';
  const more = el('button', { class: 'btn secondary', type: 'button', 'data-label': 'Afficher plus d’avis', onclick: async () => {
    spin(more, true, 'Chargement…');
    try { const r = await api(`/api/hotels/${id}/avis?` + qs({ page: ++page, tri })); liste.append(...r.avis.map(reviewItem)); more.hidden = page >= r.pages; } catch (e) { toast(e.message, true); }
    spin(more, false);
  } }, 'Afficher plus d’avis');
  more.hidden = avis.pages <= 1;
  const sortSel = el('select', { onchange: async (e) => { tri = e.target.value; page = 1; const r = await api(`/api/hotels/${id}/avis?` + qs({ page, tri })); liste.replaceChildren(...r.avis.map(reviewItem)); more.hidden = r.pages <= 1; } }, [['recent', 'Plus récents'], ['note_haute', 'Meilleures notes'], ['note_basse', 'Notes les plus basses']].map(([v, l]) => el('option', { value: v }, l)));
  const avisSec = el('section', { id: 'avis', 'aria-labelledby': 'av-t' }, el('h2', { id: 'av-t' }, syn.nb ? `${dec(syn.moyenne, 2)} sur 5 · ${plural(syn.nb, 'avis', 'avis')}` : 'Avis'));
  if (!syn.nb) avisSec.append(el('p', { class: 'muted', style: 'margin-top:8px' }, 'Cet établissement n’a pas encore d’avis. Seuls les voyageurs ayant séjourné sur place peuvent en publier.'));
  else avisSec.append(
    el('div', { class: 'review-summary' },
      el('div', {}, el('div', { class: 'big-rating num' }, dec(syn.moyenne, 2)), el('p', { class: 'muted small', style: 'margin-top:6px' }, 'Moyenne de voyageurs vérifiés, séjour terminé'),
        el('div', { class: 'bars', 'aria-label': 'Répartition des notes' }, ['5', '4', '3', '2', '1'].map((n) => barRow(`${n} ${n === '1' ? 'étoile' : 'étoiles'}`, syn.repartition[n], syn.nb, String(syn.repartition[n]))))),
      el('div', {}, el('h3', {}, 'Par critère'), el('div', { class: 'bars' }, Object.entries(syn.criteres).map(([k, v]) => barRow(CRITERES[k], v, 5, dec(v, 1)))),
        syn.par_voyageur.length > 0 && el('p', { class: 'muted small', style: 'margin-top:14px' }, 'Selon le profil : ' + syn.par_voyageur.map((p) => `${VOYAGEURS[p.type].toLowerCase()} ${dec(p.moyenne, 1)}`).join(', ') + '.'))),
    el('div', { style: 'display:flex;justify-content:space-between;align-items:center;margin-top:26px;gap:12px;flex-wrap:wrap' }, el('h3', {}, 'Commentaires'), el('div', { class: 'field', style: 'flex-direction:row;align-items:center' }, el('label', { for: 'avis-tri' }, 'Trier'), Object.assign(sortSel, { id: 'avis-tri', style: 'width:auto' }))),
    liste, el('div', { style: 'margin-top:12px' }, more));

  /* à proximité */
  const near = proches.resultats.length ? el('section', {}, el('h2', {}, 'À proximité'), el('p', { class: 'muted' }, datesOk ? 'Établissements libres sur vos dates, dans un rayon de 15 km.' : 'Établissements dans un rayon de 15 km.'), el('div', { class: 'near-grid' }, proches.resultats.map((c) => card(c, q)))) : null;

  return el('div', { class: 'wrap' },
    el('div', { class: 'crumb' }, el('a', { href: '/?' + qs({ ville: h.ville, du: datesOk && q.du, au: datesOk && q.au, voyageurs: q.voyageurs }), 'data-link': true, class: 'muted' }, `← Retour aux hébergements à ${h.ville}`)),
    el('div', { style: 'margin-top:14px' }, el('h1', {}, h.nom), el('p', { class: 'muted', style: 'margin-top:8px;display:flex;gap:10px;flex-wrap:wrap;align-items:center' },
      h.note ? el('a', { href: '#avis', class: 'rating', style: 'color:var(--ink)' }, icon('star'), dec(h.note, 2), ` (${h.nb_avis} avis)`) : 'Pas encore d’avis', el('span', {}, `${h.type}, ${h.etoiles} ${h.etoiles > 1 ? 'étoiles' : 'étoile'}`), h.adresse && el('span', {}, '· ' + h.adresse))),
    gallery,
    el('div', { class: 'detail' }, el('div', { class: 'detail-main' }, el('section', {}, el('h2', {}, 'À propos'), el('p', { style: 'margin-top:10px;max-width:68ch' }, h.description || 'Aucune description.'), el('p', { class: 'muted small', style: 'margin-top:10px' }, `Arrivée dès ${h.politique.arrivee || '15:00'} · départ avant ${h.politique.depart || '12:00'}`)), equip, roomsSec, avisSec, near), book));
}

/* ---------- réservation ---------- */
function openBooking(h, room, q, nuits, voyageurs) {
  const nom = el('input', { type: 'text', name: 'name', autocomplete: 'name', required: true, minlength: 2, maxlength: 80, placeholder: 'Prénom et nom' });
  const email = el('input', { type: 'email', name: 'email', autocomplete: 'email', required: true, inputmode: 'email', spellcheck: 'false', placeholder: 'vous@exemple.com' });
  const vy = el('input', { type: 'number', min: 1, max: room.capacite, value: Math.min(voyageurs, room.capacite), inputmode: 'numeric' });
  const errNom = el('span', { class: 'error', hidden: true }), errMail = el('span', { class: 'error', hidden: true });
  const message = el('div', { role: 'alert' });
  const echec = el('input', { type: 'checkbox' });
  const submit = el('button', { class: 'btn', type: 'submit', 'data-label': `Confirmer et payer ${mad(room.total)}` }, `Confirmer et payer ${mad(room.total)}`);
  const f = el('form', { class: 'dialog-body', novalidate: true, onsubmit: async (e) => {
    e.preventDefault();
    message.replaceChildren();
    let bad = null;
    const check = (input, errEl, ok, msg) => { errEl.hidden = ok; errEl.textContent = ok ? '' : msg; input.setAttribute('aria-invalid', String(!ok)); if (!ok && !bad) bad = input; };
    check(nom, errNom, nom.value.trim().length >= 2, 'Indiquez votre nom complet.');
    check(email, errMail, /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.value.trim()), 'Saisissez une adresse e-mail valide.');
    if (bad) { bad.focus(); return; }
    spin(submit, true, 'Paiement en cours…');
    try {
      const r = await api('/api/reservations', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({
        chambre_id: room.chambre_id, arrivee: q.du, depart: q.au, voyageurs: parseInt(vy.value, 10), nom: nom.value.trim(), email: email.value.trim(),
        mode_paiement: f.querySelector('input[name=mode]:checked').value, simuler_echec_paiement: echec.checked }) });
      confirmation(r, email.value.trim());
    } catch (err) {
      spin(submit, false);
      message.replaceChildren(el('div', { class: 'alert' }, err.message, err.code === 'chambre_indisponible' && el('div', { style: 'margin-top:10px' }, el('button', { class: 'btn secondary small', type: 'button', onclick: () => { dlg.close(); render(); } }, 'Actualiser les chambres libres'))));
    }
  } },
    el('div', { class: 'summary' },
      el('div', {}, el('strong', {}, h.nom), el('span', { class: 'muted' }, h.ville)),
      el('div', {}, el('span', {}, `Chambre ${room.numero}`), el('span', {}, `${fmtDate(q.du)} → ${fmtDate(q.au)}`)),
      el('div', {}, el('span', { class: 'muted' }, `${mad(room.prix_nuit)} × ${plural(nuits, 'nuit', 'nuits')}`), el('span', { class: 'num' }, mad(room.total))),
      el('div', { class: 'total' }, el('span', {}, 'Total'), el('span', { class: 'num' }, mad(room.total)))),
    field('Nom complet', nom), errNom, field('E-mail', email, 'Il vous servira à retrouver ou annuler la réservation.'), errMail,
    field('Voyageurs', vy, `Maximum ${room.capacite} dans cette chambre`),
    el('div', { class: 'field', role: 'radiogroup', 'aria-label': 'Mode de paiement' }, el('span', { class: 'label' }, 'Mode de paiement'),
      el('div', { class: 'radio-row' }, [['CARTE', 'Carte bancaire'], ['VIREMENT', 'Virement'], ['ESPECES', 'Espèces à l’arrivée']].map(([v, l], i) => el('label', {}, el('input', { type: 'radio', name: 'mode', value: v, checked: i === 0 }), l)))),
    state.demo && el('label', { class: 'check muted small' }, echec, 'Démo : simuler un refus de paiement (rien n’est enregistré)'),
    message, submit);
  openDialog('Confirmer votre réservation', f);
  nom.focus();
}
function confirmation(r, email) {
  const body = el('div', { class: 'dialog-body' },
    el('div', { class: 'alert ok' }, 'Réservation confirmée et payée.'),
    el('div', {}, el('p', { class: 'muted small' }, 'Votre code de réservation'), el('p', { class: 'code' }, r.code)),
    el('div', { class: 'summary' }, el('div', {}, el('strong', {}, r.hotel.nom), el('span', { class: 'muted' }, r.hotel.ville || '')),
      el('div', {}, el('span', {}, `${r.chambre.categorie} ${r.chambre.numero}`), el('span', {}, `${fmtDate(r.arrivee)} → ${fmtDate(r.depart)}`)),
      el('div', { class: 'total' }, el('span', {}, `${plural(r.nuits, 'nuit', 'nuits')} · payé`), el('span', { class: 'num' }, mad(r.montant_total)))),
    el('p', { class: 'muted small' }, 'Conservez ce code : il est demandé, avec votre e-mail, pour consulter ou annuler la réservation.'),
    el('div', { style: 'display:flex;gap:10px;flex-wrap:wrap' }, el('a', { class: 'btn', href: '/reservation?' + qs({ code: r.code, email }), 'data-link': true, onclick: () => dlg.close() }, 'Voir ma réservation'), el('button', { class: 'btn secondary', type: 'button', onclick: () => { dlg.close(); render(); } }, 'Fermer')));
  openDialog('Réservation confirmée', body);
}

async function viewReservation(q) {
  await loadRefs();
  setTitle('Ma réservation');
  const code = el('input', { type: 'text', name: 'code', value: q.code || '', autocomplete: 'off', spellcheck: 'false', placeholder: 'RSV-XXXXXXXX', style: 'text-transform:uppercase' });
  const email = el('input', { type: 'email', name: 'email', value: q.email || '', autocomplete: 'email', spellcheck: 'false', inputmode: 'email', placeholder: 'vous@exemple.com' });
  const result = el('div', { 'aria-live': 'polite' });
  const btn = el('button', { class: 'btn', type: 'submit', 'data-label': 'Retrouver' }, 'Retrouver');
  async function load(push) {
    if (!code.value.trim() || !email.value.trim()) { result.replaceChildren(el('div', { class: 'alert' }, 'Saisissez le code et l’e-mail de la réservation.')); return; }
    if (push) history.replaceState(null, '', '/reservation?' + qs({ code: code.value.trim(), email: email.value.trim() }));
    spin(btn, true, 'Recherche…');
    try { result.replaceChildren(reservationCard(await api(`/api/reservations/${encodeURIComponent(code.value.trim())}?` + qs({ email: email.value.trim() })), email.value.trim(), () => load(false))); }
    catch (e) { result.replaceChildren(el('div', { class: 'alert', role: 'alert' }, e.message)); }
    spin(btn, false);
  }
  const demo = state.demo && el('div', { class: 'chips', style: 'margin-top:14px' }, el('span', { class: 'muted small', style: 'align-self:center' }, 'Démo :'),
    state.demo.future && el('button', { class: 'chip', type: 'button', onclick: () => { code.value = state.demo.future.code; email.value = state.demo.future.email; load(true); } }, 'Séjour à venir'),
    state.demo.passee && el('button', { class: 'chip', type: 'button', onclick: () => { code.value = state.demo.passee.code; email.value = state.demo.passee.email; load(true); } }, 'Séjour terminé'));
  const page = el('div', { class: 'wrap page' }, el('h1', {}, 'Ma réservation'), el('p', { class: 'muted', style: 'margin-top:8px' }, 'Consultez, annulez ou évaluez un séjour avec son code et l’e-mail utilisé.'),
    el('form', { class: 'panel', style: 'margin-top:22px', novalidate: true, onsubmit: (e) => { e.preventDefault(); load(true); } }, el('div', { class: 'form-grid', style: 'margin-top:0' }, field('Code de réservation', code), field('E-mail', email), btn), demo),
    el('div', { style: 'margin-top:22px;max-width:720px' }, result));
  if (q.code && q.email) load(false);
  return page;
}
function reservationCard(r, email, refresh) {
  const annulee = r.statut === 'ANNULEE';
  const actions = el('div', { style: 'display:flex;gap:10px;flex-wrap:wrap;margin-top:6px' },
    r.annulable && el('button', { class: 'btn danger', type: 'button', onclick: () => confirmCancel(r, email, refresh) }, 'Annuler la réservation'),
    r.avis_possible && el('button', { class: 'btn', type: 'button', onclick: () => reviewDialog(r, email, refresh) }, 'Laisser un avis'),
    el('a', { class: 'btn secondary', href: `/hotel/${r.hotel.id}`, 'data-link': true }, 'Voir l’établissement'));
  return el('article', { class: 'panel', style: 'display:grid;gap:14px' },
    r.hotel.photo && el('img', { src: r.hotel.photo, alt: '', width: 800, height: 600, style: 'border-radius:14px;aspect-ratio:16/7;object-fit:cover;width:100%' }),
    el('div', { style: 'display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;align-items:start' }, el('div', {}, el('h2', {}, r.hotel.nom), el('p', { class: 'muted' }, r.hotel.ville)), el('span', { class: 'chip', style: `cursor:default;${annulee ? 'color:#b3261e;border-color:#e3b3af' : 'color:var(--ok);border-color:#bfe3cf'}` }, annulee ? 'Annulée' : 'Confirmée')),
    el('div', { class: 'summary' }, el('div', {}, el('span', { class: 'muted' }, 'Code'), el('strong', { class: 'num' }, r.code)),
      el('div', {}, el('span', { class: 'muted' }, 'Séjour'), el('span', {}, `${fmtDate(r.arrivee, { day: 'numeric', month: 'long', year: 'numeric' })} → ${fmtDate(r.depart, { day: 'numeric', month: 'long', year: 'numeric' })}`)),
      el('div', {}, el('span', { class: 'muted' }, 'Chambre'), el('span', {}, `${r.chambre.categorie} ${r.chambre.numero} · ${plural(r.voyageurs, 'voyageur', 'voyageurs')}`)),
      el('div', {}, el('span', { class: 'muted' }, 'Paiement'), el('span', {}, `${{ CARTE: 'Carte', VIREMENT: 'Virement', ESPECES: 'Espèces' }[r.paiement.mode] || ''} · ${r.paiement.statut === 'REMBOURSE' ? 'remboursé' : 'payé'}`)),
      el('div', { class: 'total' }, el('span', {}, plural(r.nuits, 'nuit', 'nuits')), el('span', { class: 'num' }, mad(r.montant_total)))),
    actions);
}
function confirmCancel(r, email, refresh) {
  const b = el('button', { class: 'btn danger', type: 'button', 'data-label': 'Oui, annuler' }, 'Oui, annuler');
  b.onclick = async () => {
    spin(b, true, 'Annulation…');
    try { await api(`/api/reservations/${r.code}/annulation`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email }) }); dlg.close(); toast('Réservation annulée. Le paiement est remboursé.'); refresh(); }
    catch (e) { spin(b, false); toast(e.message, true); }
  };
  openDialog('Annuler cette réservation ?', el('div', { class: 'dialog-body' }, el('p', {}, `Les dates du ${fmtDate(r.arrivee)} au ${fmtDate(r.depart)} seront libérées et ${mad(r.montant_total)} vous seront remboursés. Cette action est définitive.`),
    el('div', { style: 'display:flex;gap:10px;flex-wrap:wrap' }, b, el('button', { class: 'btn secondary', type: 'button', onclick: () => dlg.close() }, 'Conserver la réservation'))));
}
function reviewDialog(r, email, refresh) {
  let note = 5;
  const sel = (label) => el('select', {}, [5, 4, 3, 2, 1].map((n) => el('option', { value: n }, `${n} sur 5`)));
  const crit = Object.fromEntries(Object.keys(CRITERES).map((k) => [k, sel()]));
  const titre = el('input', { type: 'text', maxlength: 80, minlength: 3, placeholder: 'Résumez votre séjour' });
  const txt = el('textarea', { maxlength: 2000, minlength: 10, placeholder: 'Ce que vous avez aimé, ce qui pourrait être amélioré…' });
  const type = el('select', {}, Object.entries(VOYAGEURS).map(([v, l]) => el('option', { value: v }, l)));
  const msg = el('div', { role: 'alert' });
  const btn = el('button', { class: 'btn', type: 'submit', 'data-label': 'Publier l’avis' }, 'Publier l’avis');
  const f = el('form', { class: 'dialog-body', novalidate: true, onsubmit: async (e) => {
    e.preventDefault(); msg.replaceChildren();
    if (titre.value.trim().length < 3 || txt.value.trim().length < 10) { msg.replaceChildren(el('div', { class: 'alert' }, 'Ajoutez un titre (3 caractères minimum) et un commentaire (10 caractères minimum).')); (titre.value.trim().length < 3 ? titre : txt).focus(); return; }
    spin(btn, true, 'Publication…');
    try {
      await api(`/api/hotels/${r.hotel.id}/avis`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ code_reservation: r.code, email, note_globale: note, titre: titre.value.trim(), commentaire: txt.value.trim(), type_voyageur: type.value, criteres: Object.fromEntries(Object.entries(crit).map(([k, s]) => [k, parseInt(s.value, 10)])) }) });
      dlg.close(); toast('Merci, votre avis est publié.'); refresh();
    } catch (err) { spin(btn, false); msg.replaceChildren(el('div', { class: 'alert' }, err.message)); }
  } },
    el('div', { class: 'field', role: 'radiogroup', 'aria-label': 'Note globale' }, el('span', { class: 'label' }, 'Note globale'), el('div', { class: 'radio-row' }, [5, 4, 3, 2, 1].map((n) => el('label', {}, el('input', { type: 'radio', name: 'note', value: n, checked: n === 5, onchange: () => { note = n; } }), `${n} sur 5`)))),
    el('div', { class: 'rate-inputs' }, Object.entries(CRITERES).map(([k, l]) => field(l, crit[k]))),
    field('Profil de voyage', type), field('Titre', titre), field('Commentaire', txt), msg, btn);
  openDialog(`Votre avis sur ${r.hotel.nom}`, f);
}

/* ---------- statistiques ---------- */
function monthlyChart(rows) {
  if (!rows.length) return el('p', { class: 'muted' }, 'Aucune donnée sur la période.');
  const W = 640, H = 230, pad = 28, max = Math.max(40, Math.ceil(Math.max(...rows.map((r) => r.taux)) / 10) * 10), bw = (W - pad * 2) / rows.length;
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.setAttribute('class', 'chart'); svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', 'Taux d’occupation par mois : ' + rows.map((r) => `${r.mois} ${pct(r.taux)}`).join(', '));
  const add = (tag, attrs, text) => { const n = document.createElementNS(ns, tag); for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v); if (text != null) n.textContent = text; svg.append(n); };
  for (let t = 0; t <= max; t += max / 4) { const y = H - 34 - (t / max) * (H - 60); add('line', { x1: pad, x2: W - pad, y1: y, y2: y, stroke: '#e4e4e7' }); add('text', { x: 0, y: y + 4 }, `${t}%`); }
  rows.forEach((r, i) => {
    const h = (r.taux / max) * (H - 60), x = pad + i * bw + bw * 0.2, y = H - 34 - h;
    add('rect', { x, y, width: bw * 0.6, height: Math.max(h, 1), rx: 5, fill: '#1d1d1f' });
    add('text', { x: x + bw * 0.3, y: y - 6, 'text-anchor': 'middle', class: 'val' }, dec(r.taux, 1));
    add('text', { x: x + bw * 0.3, y: H - 14, 'text-anchor': 'middle' }, fmtDate(r.mois + '-01', { month: 'short' }));
  });
  return svg;
}
async function viewStats(q) {
  await loadRefs();
  setTitle('Statistiques');
  const du = el('input', { type: 'date', value: q.du || addDays(today(), -150) });
  const au = el('input', { type: 'date', value: q.au || today() });
  const ville = el('select', {}, el('option', { value: '' }, 'Toutes les villes'), state.villes.map((v) => el('option', { value: v.ville, selected: q.ville === v.ville }, v.ville)));
  const out = el('div', {}, skeletons(3));
  const btn = el('button', { class: 'btn', type: 'submit', 'data-label': 'Calculer' }, 'Calculer');
  const run = async () => {
    const p = { du: du.value, au: au.value, ville: ville.value };
    history.replaceState(null, '', '/statistiques?' + qs(p));
    spin(btn, true, 'Calcul…');
    try {
      const [occ, mens, top, villes, coh] = await Promise.all([api('/api/stats/occupation?' + qs(p)), api('/api/stats/occupation/mensuelle?' + qs(p)),
        api('/api/avis/classement?' + qs({ ville: ville.value, limite: 8 })), api('/api/avis/villes'), api('/api/admin/coherence')]);
      out.replaceChildren(statsView(occ, mens, top, villes, coh));
    } catch (e) { out.replaceChildren(errorBox(e, run)); }
    spin(btn, false);
  };
  const page = el('div', { class: 'wrap page' }, el('h1', {}, 'Statistiques'), el('p', { class: 'muted', style: 'margin-top:8px' }, 'Taux d’occupation calculé par PostgreSQL, notes agrégées par MongoDB.'),
    el('form', { class: 'panel', style: 'margin-top:22px', onsubmit: (e) => { e.preventDefault(); run(); } }, el('div', { class: 'form-grid', style: 'margin-top:0' }, field('Du', du), field('Au (exclu)', au), field('Ville', ville), btn)), el('div', { style: 'margin-top:24px' }, out));
  run();
  return page;
}
function statsView(occ, mens, top, villes, coh) {
  const g = occ.global;
  const kpi = (v, l) => el('div', { class: 'kpi' }, el('span', { class: 'kpi-value' }, v), el('span', { class: 'muted' }, l));
  const lignes = occ.par_ville.map((v) => el('tr', {}, el('td', {}, v.ville), el('td', { class: 'num' }, v.hotels), el('td', { class: 'num' }, v.chambres), el('td', { class: 'num' }, v.nuits_occupees.toLocaleString('fr-FR')),
    el('td', { style: 'min-width:150px' }, el('div', { class: 'bar-row', style: 'grid-template-columns:1fr 56px;gap:8px' }, el('div', { class: 'bar' }, el('span', { style: `width:${Math.min(100, v.taux)}%` })), el('span', { class: 'num', style: 'text-align:right;font-weight:600' }, pct(v.taux))))));
  return el('div', {},
    el('div', { class: 'kpis' }, kpi(pct(g.taux), `Taux d’occupation, ${plural(occ.nuits, 'nuit', 'nuits')}`), kpi(g.nuits_occupees.toLocaleString('fr-FR'), 'Nuitées vendues'), kpi(g.nuits_disponibles.toLocaleString('fr-FR'), 'Nuitées disponibles'), kpi(g.hotels, 'Établissements')),
    el('div', { class: 'two-col' },
      el('section', { class: 'panel' }, el('h2', {}, 'Occupation par mois'), el('p', { class: 'muted small' }, 'Nuitées vendues ÷ (chambres × nuits du mois).'), monthlyChart(mens)),
      el('section', { class: 'panel' }, el('h2', {}, 'Meilleurs hôtels par note'), el('p', { class: 'muted small' }, 'Moyenne bayésienne : les hôtels avec peu d’avis sont ramenés vers la moyenne générale.'),
        el('div', { class: 'table-wrap' }, el('table', {}, el('thead', {}, el('tr', {}, el('th', {}, 'Établissement'), el('th', {}, 'Ville'), el('th', { class: 'num' }, 'Note'), el('th', { class: 'num' }, 'Avis'))),
          el('tbody', {}, top.map((t) => el('tr', {}, el('td', {}, el('a', { href: `/hotel/${t.id}`, 'data-link': true }, t.nom)), el('td', {}, t.ville), el('td', { class: 'num' }, dec(t.moyenne, 2)), el('td', { class: 'num' }, t.nb)))))))),
    el('section', { class: 'panel', style: 'margin-top:24px' }, el('h2', {}, 'Occupation par ville'),
      el('div', { class: 'table-wrap' }, el('table', {}, el('thead', {}, el('tr', {}, el('th', {}, 'Ville'), el('th', { class: 'num' }, 'Hôtels'), el('th', { class: 'num' }, 'Chambres'), el('th', { class: 'num' }, 'Nuitées'), el('th', {}, 'Taux')), ), el('tbody', {}, lignes)))),
    el('section', { class: 'panel', style: 'margin-top:24px' }, el('h2', {}, 'Notes moyennes par ville'),
      el('div', { class: 'table-wrap' }, el('table', {}, el('thead', {}, el('tr', {}, el('th', {}, 'Ville'), el('th', { class: 'num' }, 'Note moyenne'), el('th', { class: 'num' }, 'Avis'), el('th', { class: 'num' }, 'Hôtels'))),
        el('tbody', {}, villes.map((v) => el('tr', {}, el('td', {}, v.ville), el('td', { class: 'num' }, dec(v.moyenne, 2)), el('td', { class: 'num' }, v.nb.toLocaleString('fr-FR')), el('td', { class: 'num' }, v.nb_hotels))))))),
    el('section', { class: 'panel', style: 'margin-top:24px' }, el('h2', {}, 'Cohérence PostgreSQL ↔ MongoDB'),
      el('p', { class: coh.coherent ? 'alert ok' : 'alert', style: 'margin-top:12px' }, coh.coherent ? 'Les deux bases sont cohérentes.' : 'Des écarts ont été détectés (voir ci-dessous).'),
      el('p', { class: 'muted small num', style: 'margin-top:10px' }, `${coh.hotels_postgres} hôtels dans PostgreSQL · ${coh.fiches_mongodb} fiches dans MongoDB · ${coh.avis.toLocaleString('fr-FR')} avis rattachés à une réservation · ${coh.notes_obsoletes.length} note(s) à recalculer`)));
}

/* ---------- démarrage ---------- */
render();
