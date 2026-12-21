// The wireless module page. Mount parts are prefixed with their mount's key, A or B.

// Camera of the assembled module; frame() below widens it as the parts spread out sideways.
const FRAME = {direction: [-165, 36, 365], height: 332, width: 165, target: [0, 84, -4]};
const BOARD_LAYERS = new Set(['Tracks', 'Pads', 'Vias', 'Substrate', 'Front_legend', 'Back_legend']);
// Transparency item of each root; the board's are in item() below and the mount parts' in MOUNT.
const ITEM = {LID: 'cover', TRAY: 'tray', SEAL: 'seal'};
// The GPS patch and the LoRa whip with their SMA, cables and plugs.
for (const name of ['GNSS_BASE', 'GNSS_LNA', 'GNSS_FACE', 'GNSS_CERAMIC', 'GNSS_PLUG', 'GNSS_lead', 'RF_coax', 'RF_PLUG',
  'WHIP', 'SMA_BODY', 'SMA_BOOT', 'SMA_COUPLER']) ITEM[name] = 'antennas';
for (const name of ['LID_SCREWS', 'PCB_SCREWS', 'LID_INSERTS', 'PCB_INSERTS', 'M12_NUT', 'SMA_NUT', 'SMA_WASHER',
  'M3_INSERTS', 'M3_SLEEVES', 'M3_WASHERS', 'M3_SCREWS']) ITEM[name] = 'fasteners';
// Offset (mm, housing axes) of each root in the exploded view.
const EXPLODE = {TRAY: [0, 0, 0], LID_INSERTS: [0, 0, 0], PCB_INSERTS: [0, 0, 0], PCBA: [0, 0, 32], M12_NUT: [0, -16, 32],
  PCB_SCREWS: [0, 0, 44], SMA_BODY: [0, 0, 54], SMA_BOOT: [0, 0, 54], RF_coax: [0, 0, 54], RF_PLUG: [0, 0, 54],
  SMA_WASHER: [0, 11, 54], SMA_NUT: [0, 16, 54], SMA_COUPLER: [0, 23, 54], WHIP: [0, 23, 54], GNSS_BASE: [0, 0, 73],
  GNSS_CERAMIC: [0, 0, 73], GNSS_FACE: [0, 0, 73], GNSS_LNA: [0, 0, 73], GNSS_PLUG: [0, 0, 73], GNSS_lead: [0, 0, 73],
  SEAL: [0, 0, 83], LID: [0, 0, 104], LID_SCREWS: [0, 0, 124],
  M3_INSERTS: [0, 0, 0], M3_SLEEVES: [0, 0, -24], M3_WASHERS: [0, 0, -39], M3_SCREWS: [0, 0, -55]};
// Mount part: [item, x offset, z offset from the hoop height].
const MOUNT = {ADAPTER: ['adapter', 0, () => -24], RECEIVER: ['vehicle', 0, z => z],
  CLAMP_LOWER: ['vehicle', 0, z => z - 19], CLAMP_UPPER: ['vehicle', 0, z => z - 19], CLAMP_INSERTS: ['fasteners', 0, z => z],
  CLAMP_SCREWS: ['fasteners', 0, z => z - 43], WASHERS: ['fasteners', 0, z => z - 28], HOOP: ['hoop', 0, z => z],
  EPDM: ['vehicle', 0, z => z], CAP_EPDM: ['vehicle', 0, z => z - 19], M5_PIVOT: ['fasteners', 37, () => -42],
  M5_NUT: ['fasteners', -29, () => -42], M5_LEFT: ['fasteners', -13, () => -42], M5_RIGHT: ['fasteners', 13, () => -42]};
for (const [code, hoop] of [['A', -24], ['B', -61]]) {
  for (const [key, [item, x, z]] of Object.entries(MOUNT)) {
    ITEM[code + '_' + key] = item;
    EXPLODE[code + '_' + key] = [x, 0, z(hoop)];
  }
}
const mountOf = name => /^([AB])_/.exec(name)?.[1];

export default {
  title: 'FSK 에너지미터 무선 모듈',
  accent: '#0a766c',
  variants: {label: '마운트', items: [{id: 'A', label: '마운트 A'}, {id: 'B', label: '마운트 B'}]},
  groups: [
    {id: 'housing', label: '하우징', items: [
      {id: 'cover', label: '덮개'}, {id: 'tray', label: '본체'}, {id: 'seal', label: '실리콘 실링'},
      {id: 'adapter', label: '교체형 어댑터'}, {id: 'vehicle', label: '차량 측'}, {id: 'hoop', label: '롤후프'},
      {id: 'fasteners', label: '체결 부품'}]},
    {id: 'internal', label: '내부 부품', items: [{id: 'pcb', label: 'PCB 기판'}, {id: 'components', label: '실장 부품 · 커넥터'},
      {id: 'antennas', label: '안테나'}]},
  ],
  frame: FRAME,
  explode: EXPLODE,
  setup({model}) {
    const pcba = model.getObjectByName('PCBA');
    return {
      item(root, part) {
        if (root === pcba) return BOARD_LAYERS.has(part.name) ? 'pcb' : 'components';
        return ITEM[root.name];
      },
      // Only the chosen mount shows.
      layout({variant}) {
        return {hidden: new Set(model.children.filter(root => (mountOf(root.name) ?? variant) !== variant))};
      },
      frame({spread}) {
        if (spread > 0) return {...FRAME, width: FRAME.width + 180 * spread, height: FRAME.height + 38 * spread};
      },
    };
  },
};
