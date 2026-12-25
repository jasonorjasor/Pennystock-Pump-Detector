// When things happen, in seconds. The picture and the sound both read this. 120 beats a minute: one beat is 0.5.
export const CUES = {
  length: 49,
  hype: { says: [0, 1, 2, 3, 4, 4.5, 5], button: 5, reach: 5.5, freeze: 6.5 },
  sign: { land: 7, zoom: 8, leave: 9.5 },
  you: { note: 10, rewind: 11, back: 12, quiet: 12.75, climb: 15, orHere: 15.5, top: 16.5, ring: 17, buy: 18, slide: 18.5, bottom: 21, lower: 22 },
  trap: { button: 23, press: 23.75, buys: [24, 25, 26, 26.5, 27], odds: 27.75, walk: 30 },
  check: { title: 30.5, page: 31.5, keys: [32, 32.25, 32.5, 32.75, 33], press: 33.5, result: 33.75, under: 34.75, scroll: 36, ring: 37, proof: 38.25 },
  reply: { start: 41, keys: 41.5, send: 43, seen: 43.5, dots: 44, gone: 45, left: 45.5 },
  end: { start: 46.5, name: 47, link: 47.5 },
}
CUES.length = 51
