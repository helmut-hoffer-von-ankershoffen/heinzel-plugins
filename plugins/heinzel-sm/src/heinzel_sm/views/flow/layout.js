// Where everything stands: plain maths from the flow of six or seven steps (steps.js) and a width to positions in px. The river
// is as wide as what stands in it, and what is drawn adds up to the number of its step.
import {time} from "./model.js";
import {KEYS, nameOf} from "./steps.js";

export const FULL = 18; // from here on a step shows a stack with a count
const CROWD = 24; // from so many changes on a step does not get longer
const clamp = (low, value, high) => Math.max(low, Math.min(high, value));
const smooth = (from, to, value) => {
  const x = clamp(0, (value - from) / (to - from), 1);
  return x * x * (3 - 2 * x);
};
const HOLDS = {mine: (item) => item.asked_by === "owner", bugs: (item) => item.kind === "bug", stuck: (item) => Boolean(item.stuck)};
/** Whether a change passes the filter and has every word of the search, in what a person or its builder calls it, its number, branch or version. */
export const matches = (item, {filter = "all", search = ""} = {}) => (!HOLDS[filter] || HOLDS[filter](item))
  && search.toLowerCase().split(/\s+/).filter(Boolean).every((word) => [nameOf(item), item.title, item.pr ? `#${item.pr}` : "", item.bead, item.branch, item.version].join(" ").toLowerCase().includes(word));

/** How long each step is drawn: longer where many changes are; those with test versions have room for a train. */
export function stretches(stations, length, {least, train, isEndOnTrains = false}) {
  const share = stations.map((station) => Math.sqrt(Math.min(station.count || 0, CROWD) / CROWD));
  const floor = stations.map((station) => (station.id === "main" || station.id === "candidate" || (station.id === "released" && isEndOnTrains) ? Math.max(train, least) : least));
  const spare = Math.max(0, length - floor.reduce((a, b) => a + b, 0));
  const weight = share.map((value) => 0.5 + value), total = weight.reduce((a, b) => a + b, 0) || 1;
  let start = 0;
  return stations.map((station, index) => {
    const size = floor[index] + (spare * weight[index]) / total, column = {id: station.id, start, size, middle: start + size / 2, wide: 0};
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
  const rows = clamp(1, Math.min(Math.floor(across / pitch), Math.ceil(Math.sqrt(count * 1.4))), 8);
  const most = Math.max(1, Math.floor(along / pitch));
  const height = clamp(rows, Math.ceil(count / most), Math.max(1, Math.floor(across / pitch)));
  const columns = Math.ceil(count / height);
  return Array.from({length: count}, (_, index) => {
    const column = Math.floor(index / height), inColumn = Math.min(height, count - column * height);
    return {along: ((columns - 1) / 2 - column) * pitch, across: ((index % height) - (inColumn - 1) / 2) * pitch};
  });
}
export const room = ({along, across, pitch}) => Math.max(1, Math.floor(along / pitch)) * Math.max(1, Math.floor(across / pitch));

/** The dots of one station: all of them, or the most interesting and a stack that counts the rest. Dots and stack
 *  together are `count`, the number over the station: it also knows the changes this page has no name for. */
export function settle(items, area, isHit, count = items.length) {
  const most = Math.min(FULL, room(area)), all = Math.max(items.length, count || 0);
  if (items.length <= most && all === items.length) {
    const queue = [...items].sort((a, b) => time(a.since) - time(b.since) || (a.key < b.key ? -1 : 1));
    return {dots: pack(queue.length, area).map((spot, index) => ({item: queue[index], ...spot})), stack: null};
  }
  const front = byInterest(items, isHit).slice(0, most - 1);
  front.sort((a, b) => time(a.since) - time(b.since));
  const spots = pack(front.length + 1, area), last = spots[front.length];
  const shown = new Set(front.map((item) => item.key));
  return {dots: front.map((item, index) => ({item, ...spots[index]})),
    stack: {...last, count: all - front.length, items: items.filter((item) => !shown.has(item.key))}};
}

const newestFirst = (a, b) => time(b.published || b.at) - time(a.published || a.at);
const DECIDED = new Set(["accepted", "rejected"]);
/** Who sits in a train. A failed one is empty: what it held waits for the next one. */
const riders = (flow, train) => { const holds = new Set(train.state === "rejected" ? [] : train.holds || []); return flow.items.filter((item) => item.version === train.version && holds.has(item.key)); };
/** The test versions by the step they stand at: the one that is made or tested where its changes wait, then those that
 *  passed, the newest first; one whose changes are out for everybody stands at the end. One that failed is there only while
 *  no later one passed, beside the next: what it held goes into that. From then on it is a red mark in the bar of the day. */
export function trains(flow) {
  const sorted = [...flow.candidates].sort(newestFirst), isOut = (train) => riders(flow, train).some((item) => item.station === "released");
  const decided = sorted.filter((train) => DECIDED.has(train.state)), done = decided.filter((train) => train.state === "accepted"), failed = decided.slice(0, 1).filter((train) => train.state === "rejected");
  return {main: [...sorted.filter((train) => !DECIDED.has(train.state)), ...failed].slice(0, 2), candidate: done.filter((train) => !isOut(train)), released: done.filter(isOut).slice(0, 2)};
}
/** A train of width `w`: its name on top, then its changes; as many seats as fit. */
function carriage(w, h, scale, pitch) {
  const seats = Math.max(2, Math.floor((w - 16) / pitch));
  return {w, h, scale, pitch, seats, first: -((seats - 1) * pitch) / 2 - 3, window: h * 0.19};
}
const isHitOf = ({filter = "all", search = ""}) => (item) => Boolean(filter !== "all" || search) && matches(item, {filter, search});

/** What stands at one step, from top to bottom: its trains, then its changes, then how many more there are. Heights only. */
function stand(flow, station, {found, big, small, below, most, area, isHit}) {
  const id = station.id, isNext = id === "main", size = isNext ? big : small, step = size.h + (isNext ? below : 12), all = found[id] || [];
  const here = all.slice(0, isNext ? 2 : Math.max(1, Math.floor((most - 26) / step)));
  const held = new Set(here.flatMap((train) => riders(flow, train)).map((item) => item.key)), own = flow.items.filter((item) => item.station === id && !held.has(item.key));
  const rest = Math.max(0, (station.count || 0) - flow.items.filter((item) => item.station === id && held.has(item.key)).length), trainsHigh = here.length * step;
  if (id === "candidate" && here.length) return {here, size, step, trainsHigh, more: rest, items: own, high: trainsHigh + (rest ? 26 : 0), dots: [], stack: null};
  const {dots, stack} = settle(own, area.isDown ? area : {...area, across: Math.max(area.pitch, most - trainsHigh - 8)}, isHit, rest), spots = [...dots, ...(stack ? [stack] : [])].map((spot) => (area.isDown ? spot.along : spot.across));
  const marks = spots.length ? Math.max(...spots) - Math.min(...spots) + area.pitch : 0, after = isNext && here.length && rest ? rest : 0; // they came too late for the train that stands there
  return {here, size, step, trainsHigh, more: 0, items: own, high: trainsHigh + marks + (after ? 18 : 0), marks, dots, stack, after};
}
/** The trains of a step and who sits in them. */
function board(flow, {here, size, step}, {x, y, column, isBig}, dots, wagons) {
  here.forEach((train, index) => {
    const inside = riders(flow, train), total = train.state === "rejected" ? 0 : Math.max(inside.length, (train.holds || []).length), shown = inside.slice(0, total > size.seats ? size.seats - 1 : size.seats), level = y + index * step + size.h / 2;
    wagons.push({train, x, y: level, column, ...size, isBig, total, more: Math.max(0, total - shown.length)});
    shown.forEach((item, seat) => dots.push({item, x: x + size.first + seat * size.pitch, y: level + size.window, scale: size.scale, aboard: train.version}));
  });
}

/** Who works under a step, by what they are: [["AI agent", 6], ["test machine", 2]]; each name takes a line. */
export function namesOf(workers) {
  const names = new Map();
  for (const worker of workers) { const name = {vm: "test machine", hosted: "test machine", agent: "AI agent"}[worker.kind] || worker.title; names.set(name, (names.get(name) || 0) + 1); }
  return [...names];
}
const NAME = 15; // from one of these lines to the next

/** The whole picture for a wide window: the line runs from left to right and fills the height it is given. */
export function wide(flow, {width, height}, options = {}) {
  // Marks grow with the picture; a narrow but high one (a tablet, a panel beside it) stacks them higher, not smaller.
  const k = clamp(1.15, Math.min(Math.sqrt((width / 1030) * (height / 560)), width / 760, height / 560) * 1.55, 1.95);
  const pitch = 22 * k, channel = 15 * k, head = width < 900 ? 156 : 138, names = Math.max(1, ...[...working(flow).values()].map((here) => namesOf(here).length)), foot = Math.max(58 + 30 * k, 26 + 50 * k) + NAME * (names - 1), most = Math.max(170, height - head - foot - 8), centre = head + most / 2, train = clamp(112, width / 6.4, 200);
  const found = trains(flow), columns = stretches(flow.stations, width, {least: Math.min(104, width / 9.6), train, isEndOnTrains: found.released.length > 0}), dots = [], stacks = [], wagons = [], waits = [];
  const room = Math.min(...["main", "candidate", ...(found.released.length ? ["released"] : [])].map((id) => columns[KEYS.indexOf(id)].size)) - 8;
  const big = carriage(Math.min(room, 200), 48 * k, 0.86 * k, 18.5 * k), small = carriage(Math.min(room, 190), 34 * k, 0.6 * k, 13 * k), below = big.w < 170 ? 44 : 30;
  columns.forEach((column, index) => {
    const seen = stand(flow, flow.stations[index], {found, big, small, below, most, area: {along: column.size * 0.86, pitch}, isHit: isHitOf(options)}), top = centre - seen.high / 2;
    column.wide = seen.high ? Math.min(most, seen.high + pitch * 0.9) : channel;
    board(flow, seen, {x: column.middle, y: top, column: index, isBig: column.id === "main"}, dots, wagons);
    const middle = top + seen.trainsHigh + (seen.marks || 0) / 2;
    for (const spot of seen.dots) dots.push({item: spot.item, x: column.middle + spot.along, y: middle + spot.across, scale: k, aboard: null});
    if (seen.stack) stacks.push({id: column.id, x: column.middle + seen.stack.along, y: middle + seen.stack.across, count: seen.stack.count, items: seen.stack.items});
    if (seen.after) waits.push({x: column.middle, y: top + seen.trainsHigh + seen.marks + 10, count: seen.after});
    if (seen.more) stacks.push({id: column.id, x: column.middle, y: top + seen.trainsHigh + 9, count: seen.more, isPlain: true, items: seen.items});
  });
  const heads = columns.map((column) => ({id: column.id, x: column.start + 2, y: 0, w: column.size - 4, h: head + most}));
  return {isDown: false, width, height: Math.max(height, head + most + foot + 8), k, centre, channel, head, room: most, columns, heads, dots, stacks, wagons, waits, river: river(columns, {channel, centre}),
    necks: columns.map((column) => ({x: column.start, y: centre})), ...crew(flow, columns, dots, stacks, {y: head + most + 16 + 13 * k, gap: 21 * k, k})};
}

/** The same for a narrow one: the line runs down, words and workers stand beside it, every target is 44 px or more. `lines`: how many lines of words stand under each number. */
export function tall(flow, {width}, options = {}, lines = {}) {
  const said = (id) => Math.max(112, 66 + 17 * (lines[id] || 0));
  const cell = 46, k = 1.4, channel = 24, across = Math.min(200, width * 0.54), centre = across / 2 + 2, words = across + 14;
  const big = carriage(across - 8, 66, 1.05, 26), small = carriage(across - 8, 50, 0.8, 22), found = trains(flow), people = working(flow), dots = [], stacks = [], wagons = [], waits = [];
  let top = 0;
  const columns = flow.stations.map((station, index) => {
    const seen = stand(flow, station, {found, big, small, below: 30, most: station.id === "candidate" ? 220 : 6 * cell, area: {along: 4 * cell, across, pitch: cell, isDown: true}, isHit: isHitOf(options)});
    const spots = [...seen.dots, ...(seen.stack ? [seen.stack] : [])], size = Math.max(said(station.id) + (people.get(station.id) ? 46 : 0), seen.high + 34), reach = seen.here.length ? across : spots.length ? Math.max(...spots.map((spot) => Math.abs(spot.across))) * 2 + cell : channel;
    const row = {id: station.id, start: top, size, middle: top + size / 2, wide: Math.min(across, reach + 8)};
    let y = top + 17;
    board(flow, seen, {x: centre, y, column: index, isBig: station.id === "main"}, dots, wagons);
    y += seen.trainsHigh;
    const middle = seen.here.length ? y + (seen.marks || 0) / 2 : row.middle, at = (spot) => ({x: centre + spot.across, y: middle + spot.along});
    for (const spot of seen.dots) dots.push({item: spot.item, ...at(spot), scale: k, aboard: null});
    if (seen.stack) stacks.push({id: station.id, ...at(seen.stack), count: seen.stack.count, items: seen.stack.items});
    if (seen.after) waits.push({x: centre, y: y + seen.marks + 8, count: seen.after});
    if (seen.more) stacks.push({id: station.id, x: centre, y: y + 9, count: seen.more, isPlain: true, items: seen.items});
    top += size;
    return row;
  });
  const heads = columns.map((row) => ({id: row.id, x: 0, y: row.start, w: width, h: row.size, words}));
  const down = columns.map((row) => ({id: row.id, middle: words + 22, size: width - words, y: row.start + said(row.id) + 18}));
  return {isDown: true, width, height: top + 4, k, centre, channel, head: 0, columns, heads, dots, stacks, wagons, waits, river: river(columns, {channel, centre, down: true}),
    necks: columns.map((row) => ({x: centre, y: row.start})), ...crew(flow, down, dots, stacks, {gap: 44, k, isBeside: true})};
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
    groups.push({id: column.id, x: column.middle, y: last.y + 13 * k + 12, names: namesOf(here).map(([name, many], index) => [name, many, index * NAME]), workers: here, more: here.length - shown.length, moreAt: last, isBeside});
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
