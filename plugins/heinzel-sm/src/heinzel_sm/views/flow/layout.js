// Where everything stands: plain maths from a flow and a width to positions in px. The river's width at a station
// follows the time work spends there (square root, so three hours beside nine minutes still leave both readable).
import {matches, ORDER, time} from "./model.js";

export const FULL = 12; // from here on a station shows a stack with a count
const clamp = (low, value, high) => Math.max(low, Math.min(high, value));
const smooth = (from, to, value) => {
  const x = clamp(0, (value - from) / (to - from), 1);
  return x * x * (3 - 2 * x);
};

/** Shares of the length and the river's width per station; an unknown time gets the narrowest and says so. */
export function stretches(stations, length, {least, narrow, wide, train, calm}) {
  const known = stations.map((station) => (station.id === "released" ? null : station.median_minutes));
  const most = Math.max(1, ...known.filter((value) => value));
  const share = known.map((value) => (value ? Math.sqrt(value / most) : 0));
  const floor = stations.map((station) => (station.id === "candidate" || station.id === "released" ? Math.max(train, least) : least));
  const spare = Math.max(0, length - floor.reduce((a, b) => a + b, 0));
  const weight = share.map((value) => 0.5 + value);
  const total = weight.reduce((a, b) => a + b, 0) || 1;
  let start = 0;
  return stations.map((station, index) => {
    const size = floor[index] + (spare * weight[index]) / total;
    // Nothing there: the river runs calm and thin. A station with work is as wide as the time work spends in it.
    const column = {id: station.id, start, size, middle: start + size / 2, unknown: known[index] === null || known[index] === undefined,
      wide: station.count ? narrow + (wide - narrow) * share[index] : calm};
    start += size;
    return column;
  });
}

/** The river's width at one point: a basin per station, a narrow channel between two. */
export function widthAt(columns, place, channel) {
  const column = columns.find((entry) => place <= entry.start + entry.size) || columns[columns.length - 1];
  const off = Math.abs(place - column.middle) / (column.size / 2);
  return channel + (column.wide - channel) * (1 - smooth(0.36, 1.02, off));
}

const n = (value) => Math.round(value * 10) / 10;
/** The outline of the river and its stream lines as SVG paths; `down` turns the line for a phone. */
export function river(columns, {channel, centre, down = false, step = 6, from = 0, to = null}) {
  const end = to ?? columns[columns.length - 1].start + columns[columns.length - 1].size;
  const places = [];
  for (let place = from; place < end; place += step) places.push(place);
  places.push(end);
  const point = (along, across) => (down ? `${n(across)} ${n(along)}` : `${n(along)} ${n(across)}`);
  const line = (part) => places.map((place) => point(place, centre + (part * widthAt(columns, place, channel)) / 2));
  const upper = line(-1), lower = line(1).reverse();
  return {
    outline: `M${upper.join("L")}L${lower.join("L")}Z`,
    streams: [-0.72, -0.36, 0, 0.36, 0.72].map((part) => `M${line(part).join("L")}`),
  };
}

/** What stands in front when there is not room for all: hits of a search, then stuck, his own, then the longest here. */
export function byInterest(items, isHit) {
  const rank = (item) => (isHit(item) ? 0 : 4) + (item.stuck ? 0 : item.asked_by === "owner" ? 1 : 2);
  return [...items].sort((a, b) => rank(a) - rank(b) || time(a.since) - time(b.since) || (a.key < b.key ? -1 : 1));
}

/** Rows and columns for `count` dots in a basin, the one that waits longest at the front (downstream). */
export function pack(count, {along, across, pitch}) {
  const rows = clamp(1, Math.min(Math.floor(across / pitch), Math.ceil(Math.sqrt(count * 0.75))), 6);
  const most = Math.max(1, Math.floor(along / pitch));
  const height = clamp(rows, Math.ceil(count / most), Math.max(1, Math.floor(across / pitch)));
  const columns = Math.ceil(count / height);
  return Array.from({length: count}, (_, index) => {
    const column = Math.floor(index / height), inColumn = Math.min(height, count - column * height);
    return {along: ((columns - 1) / 2 - column) * pitch, across: ((index % height) - (inColumn - 1) / 2) * pitch};
  });
}
export const room = ({along, across, pitch}) => Math.max(1, Math.floor(along / pitch)) * Math.max(1, Math.floor(across / pitch));

/** The dots of one station: all of them, or the most interesting and a stack that counts the rest. */
export function settle(items, area, isHit) {
  const most = Math.min(FULL, room(area));
  if (items.length <= most) {
    const queue = [...items].sort((a, b) => time(a.since) - time(b.since) || (a.key < b.key ? -1 : 1));
    return {dots: pack(queue.length, area).map((spot, index) => ({item: queue[index], ...spot})), stack: null};
  }
  const front = byInterest(items, isHit).slice(0, most - 1);
  front.sort((a, b) => time(a.since) - time(b.since));
  const spots = pack(most, area), last = spots[most - 1];
  const shown = new Set(front.map((item) => item.key));
  return {dots: front.map((item, index) => ({item, ...spots[index]})),
    stack: {...last, items: items.filter((item) => !shown.has(item.key))}};
}

const newestFirst = (a, b) => time(b.began || b.at) - time(a.began || a.at);
/** Which candidates stand where: under way at their station, passed at the end of the line, the last refused aside. */
export function trains(flow, most = 4) {
  const sorted = [...flow.candidates].sort(newestFirst);
  const passed = sorted.filter((train) => train.state === "accepted");
  const refused = sorted.filter((train) => train.state === "rejected");
  const aside = refused[0] && (!passed[0] || time(refused[0].at) > time(passed[0].at)) ? [refused[0]] : [];
  return {under: sorted.filter((train) => train.state !== "accepted" && train.state !== "rejected").slice(0, 2), aside,
    passed: passed.slice(0, most), earlier: passed.slice(most)};
}

const riders = (flow, train) => flow.items.filter((item) => item.version === train.version && (train.holds || []).includes(item.key));
/** The trains and who sits in them; `line` holds the size of a train under way and of one that has passed. */
function aboard(flow, line, dots, wagons, held) {
  return (train, x, y, size, column, more = {}) => {
    const all = train.holds || [], inside = riders(flow, train);
    const total = train.state === "rejected" ? 0 : Math.max(inside.length, all.length);
    const shown = inside.slice(0, total > size.seats ? size.seats - 1 : size.seats);
    wagons.push({train, x, y, column, ...size, ...more, total, more: Math.max(0, total - shown.length)});
    for (const item of inside) held.add(item.key);
    shown.forEach((item, index) => dots.push({item, x: x + size.first + index * size.pitch, y: y + size.window, scale: size.scale, aboard: train.version}));
  };
}
/** A train of width `w`: name on top, then the windows; as many seats as fit. */
function carriage(w, h, scale, pitch) {
  const seats = Math.max(2, Math.floor((w - 16) / pitch));
  return {w, h, scale, pitch, seats, first: -((seats - 1) * pitch) / 2 - 3, window: h * 0.19};
}

const isHitOf = ({filter = "all", search = ""}) => (item) => Boolean((filter !== "all" || search) && matches(item, filter, search));

/** The whole picture for a wide window: the line runs from left to right and fills the height it is given. */
export function wide(flow, {width, height}, options = {}) {
  const isHit = isHitOf(options);
  // Marks grow with the picture; a narrow but high one (a tablet, a panel beside it) stacks them higher, not smaller.
  const k = clamp(1.15, Math.min(Math.sqrt((width / 1030) * (height / 560)), width / 760, height / 560) * 1.55, 1.95);
  const pitch = 22 * k, channel = 17 * k;
  const head = width < 880 ? 116 : 136, // a wide one says its comparison in full
    foot = 74 + 34 * k, room = Math.max(170, height - head - foot - 8);
  const centre = head + room / 2, train = clamp(112, width / 6.6, 190);
  const columns = stretches(flow.stations, width, {least: Math.min(104, width / 9.6), narrow: Math.min(room, 3 * pitch + 10), wide: room, train, calm: channel * 1.5});
  const dots = [], stacks = [], wagons = [], held = new Set(), line = trains(flow, Math.max(1, Math.floor(room / (36 * k + 8))));
  const seat = aboard(flow, line, dots, wagons, held);
  const by = (id) => columns[ORDER.indexOf(id)];
  const here = by("candidate"), end = by("released");
  const big = carriage(Math.min(here.size - 8, 190), 48 * k, 0.86 * k, 18.5 * k), small = carriage(Math.min(end.size - 10, 180), 34 * k, 0.6 * k, 13 * k);
  const standing = [...line.under, ...line.aside], isTight = big.w < 150, gap = big.h + (isTight ? 44 : 30); // its words below take two lines then
  standing.forEach((one, index) => seat(one, here.middle, centre + (index - (standing.length - 1) / 2) * gap, big, 6, {isBig: true, isTight, isAside: one.state === "rejected"}));
  const step = small.h + 10;
  line.passed.forEach((one, index) => seat(one, end.middle, centre + (index - (line.passed.length - 1) / 2) * step, small, 7));
  for (const column of columns) {
    const free = flow.items.filter((item) => item.station === column.id && !held.has(item.key));
    if (column.id === "released") {
      const rest = flow.items.filter((item) => item.station === "released" && !held.has(item.key));
      if (rest.length) stacks.push({id: column.id, x: end.middle, y: centre + (line.passed.length * step) / 2 + 12, count: rest.length, isPlain: true, items: rest});
      continue;
    }
    const isBusy = column.id === "candidate" && standing.length;
    const {dots: spots, stack} = settle(free, {along: column.size * 0.84, across: Math.max(column.wide, 2 * pitch) - 8, pitch}, isHit);
    const low = isBusy ? (standing.length * gap) / 2 + pitch / 2 : 0;
    for (const spot of spots) dots.push({item: spot.item, x: column.middle + spot.along, y: centre + spot.across + low, scale: k, aboard: null});
    if (stack) stacks.push({id: column.id, x: column.middle + stack.along, y: centre + stack.across + low, count: stack.items.length, items: stack.items});
  }
  const heads = columns.map((column) => ({id: column.id, x: column.start + 2, y: 0, w: column.size - 4, h: head + room}));
  return {isDown: false, width, height, k, centre, channel, head, room, columns, heads, dots, stacks, wagons, river: river(columns, {channel, centre}),
    necks: columns.map((column) => ({x: column.start, y: centre})), ...crew(flow, columns, dots, stacks, {y: head + room + 22 + 13 * k, gap: 21 * k, k})};
}

/** The same for a narrow one: the line runs down, words and workers stand beside it, every target is 44 px or more. */
export function tall(flow, {width}, options = {}) {
  const isHit = isHitOf(options), cell = 46, k = 1.4, channel = 26;
  const most = Math.min(200, width * 0.56), centre = most / 2 + 2, words = most + 14;
  const line = trains(flow, 3), dots = [], stacks = [], wagons = [], held = new Set();
  const seat = aboard(flow, line, dots, wagons, held);
  const big = carriage(most - 8, 66, 1.05, 26), small = carriage(most - 8, 50, 0.8, 22);
  const standing = [...line.under, ...line.aside];
  const known = stretches(flow.stations, 800, {least: 100, narrow: 2 * cell + 4, wide: most, train: 100, calm: 40});
  // Only what sits in a train that is drawn leaves its station; an earlier train's changes stay in sight there.
  const seated = new Set([...standing, ...line.passed].flatMap((train) => riders(flow, train)).map((item) => item.key));
  const people = working(flow);
  let top = 0;
  const columns = known.map((column) => {
    const free = flow.items.filter((item) => item.station === column.id && !seated.has(item.key));
    const area = {along: 3 * cell, across: column.wide, pitch: cell};
    const settled = column.id === "released" ? {dots: [], stack: null} : settle(free, area, isHit);
    const count = settled.dots.length + (settled.stack ? 1 : 0), across = Math.max(1, Math.floor(column.wide / cell));
    const wagonsHigh = column.id === "candidate" ? standing.length * (big.h + 34) : column.id === "released" ? line.passed.length * (small.h + 12) + 44 : 0;
    const size = Math.max(112 + (people.get(column.id) ? 46 : 0), Math.ceil(count / across) * cell + 34 + wagonsHigh);
    const row = {...column, start: top, size, middle: top + size / 2, settled, wagonsHigh, wide: column.id === "candidate" && standing.length ? most : column.wide};
    top += size;
    return row;
  });
  for (const row of columns) {
    let y = row.start + 17;
    if (row.id === "candidate") for (const one of standing) { seat(one, centre, y + big.h / 2, big, 6, {isBig: true, isAside: one.state === "rejected"}); y += big.h + 34; }
    if (row.id === "released") {
      for (const one of line.passed) { seat(one, centre, y + small.h / 2, small, 7); y += small.h + 12; }
      const rest = flow.items.filter((item) => item.station === "released" && !held.has(item.key));
      if (rest.length) stacks.push({id: row.id, x: centre, y: y + 14, count: rest.length, isPlain: true, items: rest});
      continue;
    }
    const middle = row.middle + row.wagonsHigh / 2;
    for (const spot of row.settled.dots) dots.push({item: spot.item, x: centre + spot.across, y: middle + spot.along, scale: k, aboard: null});
    if (row.settled.stack) stacks.push({id: row.id, x: centre + row.settled.stack.across, y: middle + row.settled.stack.along, count: row.settled.stack.items.length, items: row.settled.stack.items});
  }
  const heads = columns.map((row) => ({id: row.id, x: 0, y: row.start, w: width, h: row.size, words}));
  const down = columns.map((row) => ({id: row.id, middle: words + 22, size: width - words, y: row.start + 112 + 18}));
  const crewed = crew(flow, down, dots, stacks, {gap: 44, k, isBeside: true});
  return {isDown: true, width, height: top + 4, k, centre, channel, head: 0, columns, heads, dots, stacks, wagons, river: river(columns, {channel, centre, down: true}),
    necks: columns.map((row) => ({x: centre, y: row.start})), ...crewed};
}

function working(flow) {
  const where = new Map(flow.items.map((item) => [item.key, item.station])), found = new Map();
  for (const worker of flow.workers) {
    const station = worker.state === "busy" && worker.kind !== "machine" && worker.kind !== "loop" ? where.get(worker.doing) : null;
    if (station) found.set(station, [...(found.get(station) || []), worker]);
  }
  return found;
}
/** Workers stand at the station of the change they work on, each with a line to it. */
export function crew(flow, columns, dots, stacks, {y, gap, k, isBeside = false}) {
  const at = working(flow), crewed = [], threads = [], groups = [];
  for (const column of columns) {
    const here = at.get(column.id) || [];
    if (!here.length) continue;
    const row = column.y ?? y, inRow = Math.max(1, Math.floor((column.size - 4) / gap)), most = isBeside ? inRow : inRow * 2 - 1;
    const shown = here.length > most ? here.slice(0, most - 1) : here, count = shown.length + (here.length > most ? 1 : 0);
    const lines = isBeside || count <= inRow ? [count] : [Math.ceil(count / 2), Math.floor(count / 2)];
    const spot = (index) => {
      const second = index >= lines[0], inLine = second ? index - lines[0] : index, size = lines[second ? 1 : 0];
      return {x: isBeside ? column.middle + inLine * gap : column.middle + (inLine - (size - 1) / 2) * gap, y: row + (second ? 24 * k : 0)};
    };
    shown.forEach((worker, index) => {
      const {x, y: level} = spot(index), dot = dots.find((entry) => entry.item.key === worker.doing);
      const goal = dot || stacks.find((entry) => entry.items.some((item) => item.key === worker.doing));
      crewed.push({worker, x, y: level, station: column.id});
      if (!goal) return;
      const end = {x: goal.x + (isBeside ? 12 * k : 0), y: goal.y + (isBeside ? 0 : 11 * k)}, from = level - 13 * k;
      const edge = column.middle - 11 * k; // beside the line all start at the left of the group, below the words
      threads.push({worker: worker.key, item: worker.doing, d: isBeside ? `M${n(edge)} ${n(level)}C${n(edge - 30)} ${n(level)} ${n(end.x + 36)} ${n(end.y)} ${n(end.x)} ${n(end.y)}`
        : `M${n(x)} ${n(from)}C${n(x)} ${n(from - 40)} ${n(end.x)} ${n(end.y + 46)} ${n(end.x)} ${n(end.y)}`});
    });
    const last = spot(count - 1);
    groups.push({id: column.id, x: column.middle, y: last.y + 13 * k + 12, workers: here, more: here.length - shown.length, moreAt: last, isBeside});
  }
  return {crewed, threads, groups};
}

/** VM slots per host: how many are offered, how many a VM uses now; `places` null means nobody said, or not where. */
export function hosts(flow) {
  return flow.workers.filter((worker) => worker.kind === "machine").map((machine) => {
    const vms = flow.workers.filter((worker) => worker.kind === "vm" && machine.place && worker.place === machine.place);
    const busy = vms.filter((worker) => worker.state === "busy");
    return {machine, busy, places: machine.place && Number.isInteger(machine.places) ? Math.max(machine.places, busy.length) : null};
  });
}
