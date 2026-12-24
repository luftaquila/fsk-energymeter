// Runtime of the housing 3D pages; bundle.cjs joins it with one product's page.js.
// The view state is kept after '#' (o variant, s spread %, t item.%_..., c camera). In an iframe it is
// also exchanged with the parent as {type: 'fsk-view', state} messages.
import * as THREE from 'three';
import {OrbitControls} from 'three/examples/jsm/controls/OrbitControls.js';
import {GLTFLoader} from 'three/examples/jsm/loaders/GLTFLoader.js';
import {RoomEnvironment} from 'three/examples/jsm/environments/RoomEnvironment.js';

const $ = id => document.getElementById(id);
// The layers of PCBA, as pcba.py names them; its other parts are components.
const BOARD_LAYERS = new Set(['Tracks', 'Pads', 'Vias', 'Substrate', 'Front_legend', 'Back_legend']);
// World directions of the fixed views; the page models keep y up.
const VIEWS = [['위', [0, 1, 1e-4]], ['앞', [0, 0, 1]], ['옆', [1, 0, 0]], ['등각', [1, 1, 1]]];

export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === 'class') node.className = value;
    else if (key in node && !key.includes('-')) node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children);
  return node;
}

// A range input fills its track up to --v (see page.html).
export function setRange(input, value) {
  input.value = value;
  const min = +input.min || 0, max = +input.max || 100;
  input.style.setProperty('--v', max > min ? (input.value - min) / (max - min) * 100 + '%' : '0%');
}

export function start(product) {
  const variants = product.variants?.items ?? [];
  const items = product.groups.flatMap(g => g.items);
  const itemLabel = Object.fromEntries(items.map(i => [i.id, i.label]));
  const state = {
    variant: variants[0]?.id, spread: 0,
    alpha: Object.fromEntries(items.map(i => [i.id, 0])),
  };
  let apply = () => syncPanel();
  const inFrame = window.parent !== window;

  // View buttons and side panel.
  const variantButtons = variants.map(v => el('button', {type: 'button', 'data-option': v.id}, v.label));
  const viewButtons = VIEWS.map(([name]) => el('button', {type: 'button', title: name + ' 시점'}, name));
  const fitButton = el('button', {type: 'button', title: '이 보기의 처음 시점 (F)'}, '맞춤');
  $('views').append(...viewButtons, el('hr'), fitButton);
  $('hint').textContent = matchMedia('(pointer: coarse)').matches
    ? '한 손가락 회전 · 두 손가락 확대·이동'
    : '드래그 회전 · 휠 확대 · 오른쪽 드래그 이동 · 단축키 F R';

  const panel = $('panel');
  const spread = el('input', {type: 'range', id: 'spread', min: 0, max: 100, step: 1});
  const spreadOut = el('output', {htmlFor: 'spread'});
  panel.append(el('div', {class: 'spread'}, el('div', {class: 'ghead'}, el('label', {htmlFor: 'spread'}, '분해 간격'), spreadOut), spread));
  const cards = product.groups.map(group => {
    const master = el('input', {type: 'range', id: 'g-' + group.id, min: 0, max: 100, step: 1});
    const out = el('output', {htmlFor: master.id});
    const more = el('button', {type: 'button', class: 'more', 'aria-expanded': 'false', 'aria-controls': 'items-' + group.id}, '부품별');
    const summary = el('p', {class: 'summary'});
    const rows = group.items.map(item => {
      const input = el('input', {type: 'range', id: 't-' + item.id, min: 0, max: 100, step: 1});
      const value = el('output', {htmlFor: input.id});
      input.oninput = () => { state.alpha[item.id] = +input.value; apply(); };
      return {item, input, value, row: el('div', {class: 'item'}, el('label', {htmlFor: input.id}, item.label), input, value)};
    });
    const list = el('div', {class: 'items', id: 'items-' + group.id, hidden: true}, ...rows.map(r => r.row));
    master.oninput = () => { for (const r of rows) state.alpha[r.item.id] = +master.value; apply(); };
    more.onclick = () => { list.hidden = !list.hidden; more.setAttribute('aria-expanded', !list.hidden); syncPanel(); };
    panel.append(el('section', {class: 'group'},
      el('div', {class: 'ghead'}, el('label', {htmlFor: master.id}, group.label, el('small', {}, '투명도')), out, more),
      master, summary, list));
    return {master, out, summary, list, rows};
  });
  const reset = el('button', {type: 'button', class: 'plain', title: '처음 보기로 (R)'}, '초기화');
  if (variants.length) panel.append(el('div', {id: 'variants', role: 'group', 'aria-label': product.variants.label}, ...variantButtons));
  panel.append(el('div', {class: 'row actions'}, reset));

  function syncPanel() {
    variantButtons.forEach(b => b.setAttribute('aria-pressed', b.dataset.option === state.variant));
    setRange(spread, Math.round(state.spread * 100));
    spreadOut.textContent = spread.value + '%';
    for (const card of cards) {
      const values = card.rows.map(r => state.alpha[r.item.id]);
      const same = values.every(v => v === values[0]);
      setRange(card.master, same ? values[0] : Math.round(values.reduce((a, b) => a + b, 0) / values.length));
      card.master.classList.toggle('mixed', !same);
      card.out.textContent = same ? values[0] + '%' : '개별';
      for (const r of card.rows) {
        setRange(r.input, state.alpha[r.item.id]);
        r.value.textContent = state.alpha[r.item.id] + '%';
      }
      card.summary.textContent = same || !card.list.hidden ? '' : card.rows.filter(r => state.alpha[r.item.id] > 0)
        .map(r => `${r.item.label} ${state.alpha[r.item.id]}%`).join(' · ');
      card.summary.hidden = !card.summary.textContent;
    }
  }

  function decode(hash) {
    if (!hash) return {};
    return Object.fromEntries(hash.split('&').map(pair => {
      const at = pair.indexOf('=');
      return at < 0 ? [pair, ''] : [pair.slice(0, at), decodeURIComponent(pair.slice(at + 1))];
    }));
  }
  const first = decode(location.hash.slice(1));
  if (variants.some(v => v.id === first.o)) state.variant = first.o;
  syncPanel();

  async function load() {
    const box = $('view');
    const renderer = new THREE.WebGLRenderer({antialias: true, alpha: true});
    renderer.setPixelRatio(Math.min(2, window.devicePixelRatio));
    const scene = new THREE.Scene(), camera = new THREE.OrthographicCamera(-105, 105, 85, -85, .1, 1800);
    box.appendChild(renderer.domElement);
    const ctrl = new OrbitControls(camera, renderer.domElement);
    ctrl.minZoom = .4; ctrl.maxZoom = 18; ctrl.zoomToCursor = true;
    const pmrem = new THREE.PMREMGenerator(renderer);
    const room = new RoomEnvironment();
    scene.environment = pmrem.fromScene(room, .035).texture;
    room.dispose(); pmrem.dispose();
    scene.environmentIntensity = .66;
    const key = new THREE.DirectionalLight(0xfffdf5, 1.03); key.position.set(-50, 160, 105); scene.add(key);
    const fill = new THREE.DirectionalLight(0xe4efff, .52); fill.position.set(200, 70, -85); scene.add(fill);
    const bin = Uint8Array.from(atob($('gltf').textContent), c => c.charCodeAt(0));
    const buf = await new Response(new Blob([bin]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
    const model = (await new GLTFLoader().parseAsync(buf, '')).scene;
    scene.add(model);
    // page = axes · housing + offset, from the scene extras of glb.Writer.
    const axes = new THREE.Matrix3().set(...(model.userData.axes ?? [[1, 0, 0], [0, 1, 0], [0, 0, 1]]).flat());

    const hooks = product.setup({model}) ?? {};
    const roots = [...model.children];
    // Each root moves by its exploded offset, in housing axes, times the spread.
    const exploded = new Map(roots.map(root => {
      if (!product.explode[root.name]) throw new Error('No exploded offset for ' + root.name);
      return [root, new THREE.Vector3(...product.explode[root.name]).applyMatrix3(axes)];
    }));

    // Each mesh takes its part's item. Materials are copied per item so items stay independent.
    const entries = [], copies = new Map();
    for (const root of roots) {
      const several = root.children.length > 1;
      root.traverse(mesh => {
        if (!mesh.isMesh) return;
        let part = root;
        if (mesh !== root && several) for (part = mesh; part.parent !== root;) part = part.parent;
        const item = root.name !== 'PCBA' ? hooks.item(root, part, mesh) : BOARD_LAYERS.has(part.name) ? 'pcb' : 'components';
        if (!itemLabel[item]) throw new Error(`No transparency item for ${root.name}/${part.name}`);
        const copyKey = item + ':' + mesh.material.uuid;
        if (!copies.has(copyKey)) copies.set(copyKey, mesh.material.clone());
        mesh.material = copies.get(copyKey);
        entries.push({mesh, item, side: mesh.material.side});
      });
    }

    const draw = () => renderer.render(scene, camera);
    let framing = product.frame;
    // The projection follows the frame; changing the parts shown does not reframe it.
    const fit = () => {
      const w = box.clientWidth, h = box.clientHeight;
      if (!w || !h) return;
      const ar = w / h, half = Math.max(framing.height, framing.width / ar) / 2;
      Object.assign(camera, {left: -half * ar, right: half * ar, top: half, bottom: -half});
      camera.updateProjectionMatrix();
      if (renderer.domElement.clientWidth !== w || renderer.domElement.clientHeight !== h) renderer.setSize(w, h);
      draw();
    };
    const setCamera = frame => {
      framing = frame;
      ctrl.target.set(...frame.target);
      camera.position.copy(ctrl.target).add(new THREE.Vector3(...frame.direction));
      camera.zoom = 1;
      ctrl.update();
      fit();
    };
    const shown = obj => { for (; obj; obj = obj.parent) if (!obj.visible) return false; return true; };
    function visibleBox() {
      model.updateMatrixWorld(true);
      const all = new THREE.Box3(), one = new THREE.Box3();
      for (const e of entries) {
        if (!shown(e.mesh)) continue;
        if (!e.mesh.geometry.boundingBox) e.mesh.geometry.computeBoundingBox();
        all.union(one.copy(e.mesh.geometry.boundingBox).applyMatrix4(e.mesh.matrixWorld));
      }
      return all;
    }
    function fitVisible(direction) {
      const all = visibleBox();
      if (all.isEmpty()) return;
      const center = all.getCenter(new THREE.Vector3()), reach = Math.max(400, all.getSize(new THREE.Vector3()).length());
      const d = new THREE.Vector3(...direction).normalize();
      const look = new THREE.Matrix4().lookAt(d, new THREE.Vector3(), camera.up);
      const right = new THREE.Vector3().setFromMatrixColumn(look, 0), up = new THREE.Vector3().setFromMatrixColumn(look, 1);
      let w = 0, h = 0;
      for (const x of [all.min.x, all.max.x]) for (const y of [all.min.y, all.max.y]) for (const z of [all.min.z, all.max.z]) {
        const v = new THREE.Vector3(x, y, z).sub(center);
        w = Math.max(w, Math.abs(v.dot(right)));
        h = Math.max(h, Math.abs(v.dot(up)));
      }
      setCamera({direction: d.multiplyScalar(reach).toArray(), target: center.toArray(), width: w * 2.16, height: h * 2.16});
    }
    // The product's camera, which it may widen for the exploded parts.
    const fitNow = () => setCamera(hooks.frame?.(view()) ?? product.frame);

    const view = () => ({variant: state.variant, spread: state.spread});
    apply = () => {
      for (const root of roots) root.position.copy(exploded.get(root)).multiplyScalar(state.spread);
      const {hidden = new Set()} = hooks.layout?.(view()) ?? {};
      for (const e of entries) {
        const a = state.alpha[e.item];
        const m = e.mesh.material, see = a > 0, side = see ? THREE.FrontSide : e.side;
        if (m.transparent !== see || m.side !== side) m.needsUpdate = true;
        Object.assign(m, {transparent: see, opacity: 1 - a / 100, depthWrite: !see, side});
        e.mesh.visible = a < 100;
      }
      for (const root of roots) {
        if (hidden.has(root)) root.visible = false;
        else if (!root.isMesh) root.visible = true;
      }
      syncPanel();
      draw();
      schedule();
    };

    function encode() {
      const out = [];
      if (variants.length) out.push(['o', state.variant]);
      const s = Math.round(state.spread * 100);
      if (s) out.push(['s', s]);
      const t = items.filter(i => state.alpha[i.id]).map(i => i.id + '.' + state.alpha[i.id]).join('_');
      if (t) out.push(['t', t]);
      const c = [...ctrl.target.toArray(), ...camera.position.clone().sub(ctrl.target).toArray()].map(v => +v.toFixed(2));
      out.push(['c', [...c, +camera.zoom.toFixed(3), +framing.width.toFixed(1), +framing.height.toFixed(1)].join('_')]);
      return out.map(([k, v]) => k + '=' + encodeURIComponent(v)).join('&');
    }
    function restore(s, initial) {
      if (variants.some(v => v.id === s.o)) state.variant = s.o;
      state.spread = s.s != null && s.s !== '' && isFinite(s.s) ? Math.min(100, Math.max(0, +s.s)) / 100 : 0;
      for (const id in state.alpha) state.alpha[id] = 0;
      for (const pair of (s.t ?? '').split('_')) {
        const [id, v] = pair.split('.');
        if (id in state.alpha && v && isFinite(v)) state.alpha[id] = Math.min(100, Math.max(0, Math.round(+v)));
      }
      const c = (s.c ?? '').split('_').map(Number);
      if (c.length === 9 && c.every(Number.isFinite)) {
        framing = {width: c[7], height: c[8]};
        ctrl.target.set(c[0], c[1], c[2]);
        camera.position.set(c[0] + c[3], c[1] + c[4], c[2] + c[5]);
        camera.zoom = c[6];
        ctrl.update();
        fit();
      } else if (initial) setCamera(product.frame);
      apply();
    }
    let ready = false, timer = 0, posted = '';
    function schedule() {
      if (!ready) return;
      const hash = encode();
      if (inFrame && hash !== posted) {
        posted = hash;
        window.parent.postMessage({type: 'fsk-view', state: hash}, '*');
      }
      clearTimeout(timer);
      timer = setTimeout(() => { if (location.hash.slice(1) !== hash) history.replaceState(null, '', '#' + hash); }, 150);
    }

    function resetAll() {
      for (const id in state.alpha) state.alpha[id] = 0;
      state.spread = 0;
      setCamera(product.frame);
      apply();
    }
    for (const b of variantButtons) b.onclick = () => { state.variant = b.dataset.option; apply(); };
    viewButtons.forEach((b, i) => { b.onclick = () => fitVisible(VIEWS[i][1]); });
    fitButton.onclick = fitNow;
    spread.oninput = () => { state.spread = +spread.value / 100; apply(); };
    reset.onclick = resetAll;
    window.addEventListener('keydown', e => {
      if (e.ctrlKey || e.metaKey || e.altKey || e.target.type === 'text') return;
      if (e.code === 'KeyF') fitNow();
      else if (e.code === 'KeyR') resetAll();
      else return;
      e.preventDefault();
    });
    ctrl.addEventListener('change', () => { draw(); schedule(); });
    new ResizeObserver(fit).observe(box);
    window.addEventListener('hashchange', () => {
      const hash = location.hash.slice(1);
      if (hash !== encode()) restore(decode(hash), false);
    });
    if (inFrame) window.addEventListener('message', e => {
      if (e.source !== window.parent || e.data?.type !== 'fsk-view' || typeof e.data.state !== 'string') return;
      if (e.data.state === encode()) return;
      posted = e.data.state;
      restore(decode(e.data.state), false);
    });
    restore(first, true);
    ready = true;
    $('status').remove();
  }

  load().catch(error => {
    console.error(error);
    for (const node of document.querySelectorAll('#variants button, #views button, aside input, aside button')) node.disabled = true;
    $('status').textContent = '모델을 열지 못했습니다. WebGL 2를 지원하는 브라우저에서 다시 시도해 주세요.';
  });
}
