// The controller page. Roots: PCBA, TRAY, LID and the housing.hardware() parts.

// Offset (mm, housing axes) of each root in the exploded view: the lid with its parts above, the tray below.
const EXPLODE = {TRAY: [0, 0, -80], HOLDER: [0, 0, -40], HOLDER_SCREW: [0, 0, -30], CELL: [0, 0, -18],
  TOGGLE: [18, 0, -26], TOGGLE_NUT: [-24, 0, -80], PCBA: [0, 0, 0], COAX: [0, 0, 0], COAX_PLUG: [0, 0, 0],
  WIRES: [0, 0, 0], PCB_SCREWS: [0, 0, 14], BUTTON_BODY: [0, 0, 46], SMA_BODY: [0, 0, 52], ROD_D3: [0, 0, 52],
  ROD_D4: [0, 0, 52], LID: [0, 0, 92], SMA_WASHER: [0, 0, 100], SMA_NUT: [0, 0, 106], BUTTON_COLLAR: [0, 0, 102],
  LID_SCREWS: [0, 0, 114], BUTTON_HEAD: [0, 0, 112], WHIP: [0, 0, 116]};
const ITEM = {TRAY: 'tray', LID: 'lid', ROD_D3: 'rods', ROD_D4: 'rods', PCB_SCREWS: 'fasteners',
  LID_SCREWS: 'fasteners', HOLDER_SCREW: 'fasteners', TOGGLE_NUT: 'toggle', TOGGLE: 'toggle',
  BUTTON_BODY: 'button', BUTTON_COLLAR: 'button', BUTTON_HEAD: 'button', HOLDER: 'cell', CELL: 'cell',
  SMA_BODY: 'antenna', SMA_WASHER: 'antenna', SMA_NUT: 'antenna', WHIP: 'antenna', COAX: 'antenna',
  COAX_PLUG: 'antenna', WIRES: 'wires'};

export default {
  title: 'FSK 에너지미터 컨트롤러',
  accent: '#b3262e',
  groups: [
    {id: 'housing', label: '하우징', items: [
      {id: 'tray', label: '본체'}, {id: 'lid', label: '덮개'}, {id: 'fasteners', label: '체결 부품'}]},
    {id: 'internal', label: '내부 부품', items: [
      {id: 'pcb', label: 'PCB 기판'}, {id: 'components', label: '실장 부품 · 커넥터'}, {id: 'button', label: '비상정지 버튼'},
      {id: 'toggle', label: '전원 토글 스위치'}, {id: 'cell', label: '18650 · 홀더'}, {id: 'antenna', label: 'LoRa 안테나'},
      {id: 'wires', label: '전선'}, {id: 'rods', label: 'LED 아크릴 봉'}]},
  ],
  // The whip runs out of the picture.
  frame: {direction: [230, 210, 330], target: [0, 12, 0], height: 168, width: 166},
  explode: EXPLODE,
  setup() {
    return {
      item: root => ITEM[root.name],
      frame({spread}) {
        if (spread > 0) return {direction: [260, 120, 330], target: [0, 12 + 14 * spread, 0], height: 168 + 190 * spread, width: 166 + 90 * spread};
      },
    };
  },
};
