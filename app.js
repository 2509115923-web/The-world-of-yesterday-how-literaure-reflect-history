'use strict';
const $ = (selector) => document.querySelector(selector);
const escapeHTML = (value) => String(value).replace(/[&<>"']/g, (char) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const paragraphs = (items) => items.map((text) => `<p>${escapeHTML(text)}</p>`).join('');
let map;
let flatAssets = false;

function imageURL(stop) {
  return new URL(flatAssets ? stop.image.src.split('/').pop() : stop.image.src, document.baseURI).href;
}

async function detectAssetLayout(stop) {
  if (!['http:', 'https:'].includes(window.location.protocol)) return;
  try {
    const original = await fetch(imageURL(stop), {method: 'HEAD'});
    if (original.ok) return;
    const flat = await fetch(new URL(stop.image.src.split('/').pop(), document.baseURI), {method: 'HEAD'});
    if (!flat.ok) return;
    flatAssets = true;
    document.querySelectorAll('#analysis img[src^="词频分析板块/"]').forEach((image) => {
      image.setAttribute('src', image.getAttribute('src').split('/').pop());
    });
    document.querySelectorAll('#analysis a[href^="词频分析板块/"], #resources a[href^="词频分析板块/"]').forEach((link) => {
      link.setAttribute('href', link.getAttribute('href').split('/').pop());
    });
  } catch (error) { /* Keep the original paths when layout detection is unavailable. */ }
}

function imageCredit(image) {
  return `<a href="${escapeHTML(image.sourceUrl)}" target="_blank" rel="noopener">${escapeHTML(image.author === 'Karl Gruber' ? 'Wikimedia Commons/Karl Gruber' : `${image.author} / Wikimedia Commons`)} ↗</a> · <a href="${escapeHTML(image.licenseUrl)}" target="_blank" rel="noopener">${escapeHTML(image.license)}</a> · ${escapeHTML(image.date)}`;
}

function imageCaption(image) {
  return `${escapeHTML(image.caption)} Display cropped to fit; downloaded thumbnail file unmodified.`;
}

function renderTimeline(items) {
  const tabs = $('#timeline-tabs');
  tabs.innerHTML = items.map((item, i) => `<button id="chapter-${i}" role="tab" aria-controls="timeline-card" aria-selected="${i === 0}" tabindex="${i === 0 ? 0 : -1}" data-index="${i}" class="${i === 0 ? 'active' : ''}">${String(i + 1).padStart(2, '0')} <span>${escapeHTML(item.year)}</span></button>`).join('');
  function select(index) {
    const item = items[index];
    tabs.querySelectorAll('button').forEach((button, i) => {
      button.classList.toggle('active', i === index);
      button.setAttribute('aria-selected', String(i === index));
      button.tabIndex = i === index ? 0 : -1;
    });
    $('#timeline-card').setAttribute('aria-labelledby', `chapter-${index}`);
    $('#timeline-card').innerHTML = `<div class="timeline-year">${escapeHTML(item.year)}</div><h3 class="timeline-chapter">${escapeHTML(item.chapter)}</h3><div class="timeline-columns"><div><span class="label">ZWEIG / A LIFE</span><p>${escapeHTML(item.life)}</p></div><div><span class="label">EUROPE / A CONTEXT</span><p>${escapeHTML(item.history)}</p></div></div>`;
  }
  tabs.addEventListener('click', (event) => {
    const button = event.target.closest('button');
    if (button) select(Number(button.dataset.index));
  });
  tabs.addEventListener('keydown', (event) => {
    if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
    event.preventDefault();
    const current = Number(tabs.querySelector('[aria-selected="true"]').dataset.index);
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? items.length - 1 : (current + (event.key === 'ArrowRight' ? 1 : -1) + items.length) % items.length;
    select(next);
    tabs.children[next].focus();
  });
  select(0);
}

function renderStops(stops) {
  $('#route-list').innerHTML = stops.map((stop, i) => `<article class="stop-card" id="stop-${stop.id}"><img src="${escapeHTML(imageURL(stop))}" alt="${escapeHTML(stop.image.caption)}" loading="lazy"><p class="figure-caption">${imageCaption(stop.image)}<br>${imageCredit(stop.image)}</p><div class="stop-head"><span class="stop-index">${String(i + 1).padStart(2, '0')}</span><span class="cluster-pill g${stop.cluster}">CLUSTER ${stop.cluster}</span></div><h3>${escapeHTML(stop.name)}</h3><p class="stop-meta">${escapeHTML(stop.label)} · ${stop.mentions} mentions of “${escapeHTML(stop.term)}”</p><blockquote class="stop-copy">${escapeHTML(stop.quote)}</blockquote><p class="anchor-note"><cite>${escapeHTML(stop.quoteSource)}</cite></p><p class="anchor-note">${escapeHTML(stop.anchor)}</p><a href="https://www.openstreetmap.org/?mlat=${stop.lat}&mlon=${stop.lon}#map=17/${stop.lat}/${stop.lon}" target="_blank" rel="noopener">Locate on OpenStreetMap ↗</a></article>`).join('');
  $('#route-list').querySelectorAll('img').forEach((image) => image.addEventListener('error', () => {
    image.hidden = true;
    const note = document.createElement('p');
    note.className = 'figure-caption';
    note.textContent = 'Location photograph unavailable. The written stop and map location remain accessible.';
    image.after(note);
  }));
}

function mapTileError() {
  const storymap = $('#storymap');
  if (storymap.parentElement.querySelector('.map-tile-notice')) return;
  storymap.insertAdjacentHTML('afterend', '<p class="notice map-tile-notice">Some map tiles could not load. The six written stops remain available below.</p>');
}

function renderMap(stops) {
  if (map) return;
  const data = {
    width: 1000, height: 650, calculate_zoom: false,
    storymap: {
      language: 'en', map_type: 'https://services.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}', attribution: 'Tiles © Esri · Sources: Esri, HERE, Garmin, <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap contributors</a>, and other providers · <a href="https://services.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer" target="_blank" rel="noopener">Full credits</a>', map_as_image: false,
      slides: [
        {type: 'overview', text: {headline: 'Vienna, between memory and the present', text: '<p>Six places from two theme-and-emotion profile clusters. Follow the arrows to compare three cluster 0 spaces with three cluster 1 spaces. Representative anchors are marked explicitly.</p>'}},
        ...stops.map((stop) => ({
          location: {lat: stop.lat, lon: stop.lon, zoom: 15},
          text: {headline: stop.name, text: `<p><strong>Cluster ${stop.cluster} · ${escapeHTML(stop.term)}</strong></p><p>${escapeHTML(stop.mapText)}</p><p><small>${escapeHTML(stop.anchor)}</small></p>`},
          media: {url: imageURL(stop), caption: `${imageCaption(stop.image)} <a href="${escapeHTML(stop.image.sourceUrl)}" target="_blank" rel="noopener">${escapeHTML(stop.image.title)}</a>`, credit: imageCredit(stop.image)}
        }))
      ]
    }
  };
  if (window.KLStoryMap) {
    try {
      $('#storymap').innerHTML = '';
      map = new KLStoryMap.StoryMap('storymap', data, {calculate_zoom: false});
      const mapView = map._map;
      [mapView && mapView._tile_layer, mapView && mapView._tile_layer_mini].forEach((tileLayer) => {
        if (tileLayer && typeof tileLayer.on === 'function') tileLayer.on('tileerror', mapTileError);
      });
      window.addEventListener('resize', () => map.updateDisplay());
    } catch (error) { mapError(); }
  } else { mapError(); }
}
function loadMap(stops) {
  if (map) return;
  if (window.KLStoryMap) {
    renderMap(stops);
    return;
  }
  const script = document.createElement('script');
  script.src = 'https://cdn.knightlab.com/libs/storymapjs/latest/js/storymap-min.js';
  script.async = true;
  const timeout = setTimeout(mapError, 12000);
  script.onload = () => {
    clearTimeout(timeout);
    renderMap(stops);
  };
  script.onerror = () => {
    clearTimeout(timeout);
    mapError();
  };
  document.head.appendChild(script);
}

function mapError() {
  if (map) return;
  $('#storymap').innerHTML = '<div class="notice"><h3>The interactive map is unavailable.</h3><p>StoryMapJS and map tiles require an internet connection. Read the original passages at all six illustrated stops below or open their OpenStreetMap links.</p></div>';
}

function youtubeID(value) {
  if (!value) return null;
  const raw = String(value).trim();
  if (/^[A-Za-z0-9_-]{11}$/.test(raw)) return raw;
  try {
    const url = new URL(raw);
    const host = url.hostname.replace(/^www\./, '');
    if (host === 'youtu.be') return youtubeID(url.pathname.slice(1));
    if (['youtube.com', 'm.youtube.com', 'youtube-nocookie.com'].includes(host)) return youtubeID(url.searchParams.get('v') || url.pathname.match(/^\/(?:embed|shorts)\/([^/]+)/)?.[1] || '');
  } catch (error) { return null; }
  return null;
}
function renderVideos(videos) {
  $('#video-list').innerHTML = videos.map((video, i) => {
    const id = youtubeID(video.youtubeId);
    const params = new URLSearchParams();
    if (video.youtubeSi) params.set('si', video.youtubeSi);
    if (Number.isSafeInteger(video.startSeconds) && video.startSeconds >= 0) params.set('start', video.startSeconds);
    const src = `https://www.youtube.com/embed/${id}${params.size ? `?${params}` : ''}`;
    return `<article class="video-card" id="${escapeHTML(video.id)}"><div class="video-header"><span class="eyebrow">${escapeHTML(video.subtitle)}</span><h3>${escapeHTML(video.title)}</h3></div><div class="video-frame">${id ? `<iframe src="${escapeHTML(src)}" width="560" height="315" frameborder="0" title="YouTube video player" loading="lazy" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe>` : `<div class="video-empty"><span class="play-mark" aria-hidden="true">▷</span><p>FIELD FILM / ${String(i + 1).padStart(2,'0')}</p><strong>${escapeHTML(video.title)}</strong><p>Filming & publication forthcoming</p></div>`}</div><div class="prose" data-essay><p>${escapeHTML(video.text)}</p></div></article>`;
  }).join('');
}

async function init() {
  try {
    let content;
    if (['http:', 'https:'].includes(window.location.protocol)) {
      try {
        const response = await fetch('content.json', {cache: 'no-cache'});
        if (!response.ok) throw new Error('Content unavailable');
        content = await response.json();
      } catch (error) {
        content = JSON.parse($('#essay-content').textContent);
      }
    } else {
      content = JSON.parse($('#essay-content').textContent);
    }
    document.querySelectorAll('[data-copy]').forEach((element) => {
      const copy = content[element.dataset.copy];
      const start = Number(element.dataset.copyStart || 0);
      const end = element.dataset.copyEnd === undefined ? undefined : Number(element.dataset.copyEnd);
      element.innerHTML = paragraphs(copy.slice(start, end));
      element.setAttribute('data-essay', '');
    });
    await detectAssetLayout(content.stops[0]);
    renderTimeline(content.timeline);
    renderStops(content.stops);
    renderVideos(content.videos);
    $('#sources-list').innerHTML = content.sources.map((source) => `<li>${source.url ? `<a href="${escapeHTML(source.url)}" target="_blank" rel="noopener">${escapeHTML(source.title)} ↗</a>` : escapeHTML(source.title)}<p>${escapeHTML(source.description)}</p></li>`).join('');
    loadMap(content.stops);
  } catch (error) {
    $('#opening').insertAdjacentHTML('beforeend', '<p class="notice">The essay could not load from content.json or the embedded offline copy. Please reload the page or restore the original index.html and content.json files. The essay supports both local opening and HTTP hosting; only the interactive map requires an internet connection.</p>');
    console.error(error);
  }
}
$('.menu-toggle').addEventListener('click', () => {
  const open = $('.menu-toggle').getAttribute('aria-expanded') !== 'true';
  $('.menu-toggle').setAttribute('aria-expanded', String(open));
  $('.nav-links').classList.toggle('is-open', open);
});
document.querySelectorAll('.nav-links a').forEach((link) => link.addEventListener('click', () => {
  $('.nav-links').classList.remove('is-open');
  $('.menu-toggle').setAttribute('aria-expanded', 'false');
}));
if ('IntersectionObserver' in window) {
  const observer = new IntersectionObserver((entries) => entries.forEach((entry) => {
    if (!entry.isIntersecting) return;
    document.querySelectorAll('.contents a').forEach((link) => link.classList.toggle('active', link.hash === `#${entry.target.id}`));
  }), {rootMargin: '-10% 0px -65% 0px'});
  document.querySelectorAll('main .section[id]').forEach((section) => observer.observe(section));
}
init();
