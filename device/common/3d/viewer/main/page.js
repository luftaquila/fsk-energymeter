// The main housing page. Roots: PCBA, SHUNT, TERMINALS, TRAY, PANEL, COVER and the housing.hardware() sets.

// Offset (mm, housing axes) of each root in the exploded view.
const EXPLODE = {TRAY: [0, 0, -46], M3_base_insert: [0, 0, -46], M3_joint_insert: [0, 0, -46],
  M3_service_insert: [0, 0, -46], M3_outer_insert: [0, 0, -46], PCBA: [0, 0, -28], M25_pcb: [0, 0, -15],
  SHUNT: [0, 0, -3], M10_NL10_pair: [0, 0, -3], M10_nut: [0, 0, -3], PANEL: [0, 0, 14],
  COVER: [0, 0, 14], M4_insert: [0, 0, 14], M3_tab_insert: [0, 0, 14], M3_panel: [0, 0, 24], M3_lid: [0, 0, 24],
  M3_rear: [0, 0, 24], M3_right: [0, 0, 24], M3_outer: [0, 0, 27], TERMINALS: [0, 0, 41], M4_F1: [0, 0, 54]};
// Transparency item of each root; the fastener sets, named after their thread, are all one item.
const ITEM = {SHUNT: 'shunt', TERMINALS: 'terminals', TRAY: 'tray', PANEL: 'panel'};

export default {
  title: 'FSK 에너지미터 본체',
  accent: '#e46432',
  groups: [
    {id: 'housing', label: '하우징', items: [
      {id: 'cover', label: '덮개'}, {id: 'panel', label: '단자판'}, {id: 'tray', label: '트레이'},
      {id: 'fasteners', label: '체결 부품'}]},
    {id: 'internal', label: '내부 부품', items: [
      {id: 'pcb', label: 'PCB 기판'}, {id: 'components', label: '실장 부품 · 커넥터'}, {id: 'shunt', label: '션트'},
      {id: 'terminals', label: 'INV · BAT 단자'}, {id: 'rods', label: 'LED 아크릴 봉'}]},
  ],
  frame: {direction: [190, 158, 260], target: [0, 11, 0], height: 210, width: 163},
  explode: EXPLODE,
  setup() {
    return {
      item(root, part) {
        if (root.name === 'PCBA') return part.name.startsWith('PCB_') ? 'pcb' : 'components';
        if (root.name === 'COVER') return part.name.startsWith('PMMA_') ? 'rods' : 'cover';
        return /^M\d/.test(root.name) ? 'fasteners' : ITEM[root.name];
      },
    };
  },
};
