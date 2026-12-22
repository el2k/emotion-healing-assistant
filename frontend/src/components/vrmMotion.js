// Hand targets are measured from the shoulder midpoint in arm-length units.
// X points outward on each side, Y up, Z toward the viewer.
const restL = [0.62, -0.92, 0.11]
const restR = [0.60, -0.93, 0.15]
const TAU = Math.PI * 2
const clamp = (v) => Math.max(0, Math.min(1, v))
const ease = (v) => { const p = clamp(v); return p * p * (3 - 2 * p) }
const mix = (a, b, w) => a + (b - a) * w
const blend = (a, b, w) => a.map((v, i) => mix(v, b[i], w))
const pulse = (p, start, peak, end) => p < peak
  ? ease((p - start) / (peak - start))
  : 1 - ease((p - peak) / (end - peak))

// A track only owns the joints it animates. The endpoints blend into the
// current idle pose; consecutive contact keys use soft stops at the palms.
const clips = {
  wave: { duration: 2.15, face: ['happy', 0.72], tracks: {
    right: [[.12, [.46, -.78, .24]], [.33, [.73, .30, .40]], [.48, [.92, .25, .34]],
      [.62, [.65, .36, .42]], [.75, [.89, .26, .36]], [.88, [.71, -.20, .37]]],
    palmR: [[.29, .95], [.75, .95]], curlR: [[.27, .12], [.76, .12]],
    head: [[.23, [-.04, -.03, -.04]], [.57, [-.025, .06, -.11]], [.84, [.02, 0, -.06]]],
    chest: [[.22, [-.025, -.06, .035]], [.58, [-.035, .045, .018]]],
  } },
  nod: { duration: 1.28, tracks: {
    head: [[.15, [-.055, -.025, .025]], [.38, [.24, 0, .02]], [.58, [.03, 0, .018]],
      [.76, [.11, .02, .015]]],
    chest: [[.4, [.045, 0, 0]], [.73, [.025, 0, 0]]],
  } },
  smile: { duration: 1.85, face: ['happy', .43], tracks: {
    head: [[.27, [.025, -.025, -.055]], [.50, [.08, .008, -.07]], [.75, [.022, .028, -.055]]],
    chest: [[.42, [.028, .02, .016]], [.72, [.015, 0, .011]]],
  } },
  pat: { duration: 1.85, face: ['happy', .68], tracks: {
    head: [[.21, [0, -.06, -.08]], [.47, [.14, .09, -.18]],
      [.68, [.12, .02, -.12]], [.82, [.06, .045, -.14]]],
    chest: [[.33, [.08, -.04, -.06]], [.68, [.065, .025, -.07]]],
    hips: [[.38, [-.019, -.021, .012]], [.72, [-.015, -.013, .009]]],
  } },
  peace: { duration: 2.42, face: ['happy', .53], tracks: {
    right: [[.19, [.61, -.44, .29]], [.43, [.75, .35, .42]], [.72, [.69, .38, .39]], [.87, [.60, -.22, .34]]],
    head: [[.37, [-.05, -.08, -.12]], [.65, [-.025, -.045, -.105]]],
    chest: [[.30, [-.025, -.10, .04]], [.72, [.02, -.06, .05]]],
    palmR: [[.31, .8], [.72, .88]], peaceR: [[.36, 1], [.72, 1]],
  } },
  giggle: { duration: 2.28, face: ['happy', .64], tracks: {
    right: [[.21, [.43, -.52, .43]], [.40, [.19, .11, .59]], [.65, [.22, .08, .56]], [.83, [.34, -.38, .43]]],
    left: [[.35, [.29, -.67, .43]], [.66, [.31, -.65, .36]]],
    head: [[.32, [.09, .06, .09]], [.56, [.14, .045, .10]], [.78, [.055, .015, .07]]],
    chest: [[.31, [.055, -.01, -.05]], [.76, [.015, .02, -.02]]],
    curlR: [[.29, .47], [.72, .49]], rollL: [[.37, .10], [.66, .08]],
  } },
  stretch: { duration: 3.55, face: ['relaxed', .42], tracks: {
    left: [[.18, [.54, -.51, .52]], [.44, [.89, .72, .20]], [.68, [.88, .68, .15]], [.83, [.83, -.18, .25]]],
    right: [[.22, [.56, -.38, .53]], [.49, [.85, .77, .24]], [.71, [.88, .68, .17]], [.85, [.86, -.22, .18]]],
    chest: [[.36, [-.07, .08, .025]], [.61, [-.12, -.03, .02]], [.80, [-.045, .04, .02]]],
    head: [[.40, [-.11, -.045, .09]], [.72, [-.035, -.015, .04]]],
    hips: [[.34, [.006, -.027, .013]], [.55, [.017, .017, .019]], [.76, [-.012, -.02, .012]]],
    rollL: [[.46, .21], [.66, .17]], rollR: [[.50, .22], [.68, .19]],
    curlL: [[.36, .12], [.7, .16]], curlR: [[.39, .08], [.72, .14]],
  } },
  swayStep: { duration: 3.28, face: ['happy', .48], tracks: {
    footL: [[.53, [0, 0, 0]], [.64, [.04, .030, .011]], [.73, [0, 0, .005]]],
    footR: [[.16, [0, 0, 0]], [.26, [-.056, .031, -.012]], [.36, [-.067, 0, -.01]],
      [.78, [-.067, 0, -.01]], [.86, [-.032, .032, .014]], [.96, [0, 0, 0]]],
    rollL: [[.24, .15], [.50, -.12], [.65, .23]], rollR: [[.27, .25], [.35, -.10], [.84, .21]],
    hips: [[.18, [.023, -.026, -.006]], [.43, [-.034, -.027, .015]], [.62, [-.060, -.023, .016]],
      [.79, [-.025, -.033, 0]], [.93, [.008, -.017, .01]]],
    left: [[.27, [.79, -.52, .33]], [.48, [.63, -.75, -.09]], [.68, [.79, -.42, .44]], [.87, [.65, -.69, .16]]],
    right: [[.28, [.70, -.68, -.07]], [.46, [.84, -.41, .36]], [.66, [.72, -.75, -.015]], [.83, [.64, -.66, .28]]],
    chest: [[.19, [.04, -.13, -.075]], [.44, [-.03, .16, .10]], [.66, [.065, .095, .10]], [.86, [.046, -.075, -.05]]],
    head: [[.3, [-.05, .055, .08]], [.53, [.035, -.085, -.12]], [.71, [-.06, .035, -.07]]],
    palmL: [[.48, .25], [.69, .30]], palmR: [[.26, .28], [.41, .23]],
  } },
  glance: { duration: 2.47, face: ['relaxed', .22], tracks: {
    head: [[.28, [-.015, .21, -.06]], [.53, [.055, .26, -.10]], [.74, [.026, .11, -.07]]],
    chest: [[.35, [.02, .065, .03]], [.71, [.027, .038, .022]]],
    hips: [[.44, [.016, -.018, .012]], [.75, [.01, -.014, .006]]],
  } },
  heelRock: { duration: 2.35, face: ['happy', .27], tracks: {
    hips: [[.23, [-.02, -.027, -.009]], [.48, [.014, .003, .011]], [.75, [.016, -.018, .006]]],
    rollL: [[.22, .12], [.49, .22], [.72, .04]], rollR: [[.40, .08], [.56, .14]],
    chest: [[.29, [.054, -.035, .036]], [.52, [-.06, .045, -.025]], [.75, [.03, .025, -.01]]],
    left: [[.25, [.61, -.90, -.06]], [.55, [.72, -.74, .20]], [.83, [.61, -.87, .16]]],
    right: [[.40, [.69, -.77, .22]], [.65, [.62, -.83, .31]]],
  } },
  clap: { duration: 1.72, face: ['happy', .77], tracks: {
    left: [[.22, [.32, -.28, .58]], [.36, [.035, -.26, .62]], [.47, [.24, -.28, .59]],
      [.59, [.035, -.25, .62]], [.70, [.21, -.29, .58]], [.80, [.035, -.28, .60]]],
    right: [[.20, [.34, -.28, .59]], [.36, [.035, -.26, .62]], [.47, [.25, -.28, .60]],
      [.59, [.035, -.25, .62]], [.70, [.23, -.29, .59]], [.80, [.035, -.28, .60]]],
    palmL: [[.2, .9], [.79, 1]], palmR: [[.2, .9], [.79, 1]],
    head: [[.34, [-.04, -.04, .065]], [.68, [.025, .035, .05]]],
  } },
  curious: { duration: 1.85, face: ['relaxed', .35], tracks: {
    right: [[.26, [.33, -.34, .45]], [.48, [.19, -.04, .52]], [.70, [.20, -.06, .50]]],
    head: [[.18, [-.04, .06, 0]], [.48, [.05, -.09, .18]], [.75, [.04, -.035, .14]]],
    chest: [[.42, [.075, -.04, .03]], [.76, [.045, -.025, .02]]],
  } },
  sad: { duration: 2.65, face: ['sad', .53], tracks: {
    head: [[.27, [.06, .08, -.04]], [.52, [.17, .08, -.095]], [.81, [.09, .01, -.06]]],
    chest: [[.45, [.075, .02, -.035]], [.77, [.065, -.01, -.025]]],
    right: [[.42, [.42, -.80, .32]], [.77, [.40, -.82, .30]]],
    left: [[.46, [.39, -.78, .30]], [.78, [.42, -.79, .29]]],
  } },
  anxious: { duration: 2.26, face: ['sad', .32], tracks: {
    head: [[.23, [.12, -.10, .045]], [.38, [.14, .04, -.02]], [.63, [.09, -.045, -.025]],
      [.78, [.065, .025, .02]]],
    right: [[.28, [.25, -.57, .50]], [.48, [.15, -.52, .55]], [.7, [.21, -.58, .49]]],
    left: [[.34, [.23, -.57, .48]], [.63, [.20, -.56, .49]]],
    chest: [[.32, [.06, .04, .04]], [.69, [.05, -.04, -.03]]],
  } },
  scared: { duration: 1.64, face: ['surprised', .66], tracks: {
    head: [[.17, [-.14, .035, .07]], [.45, [.08, -.075, .09]], [.72, [.05, .015, .045]]],
    chest: [[.18, [-.13, .02, .05]], [.55, [.09, -.04, .035]]],
    hips: [[.22, [-.013, -.037, -.025]], [.58, [-.015, -.017, -.014]]],
    left: [[.21, [.65, -.18, .50]], [.50, [.46, -.32, .47]]],
    right: [[.22, [.50, -.26, .55]], [.49, [.43, -.35, .48]]],
  } },
  protect: { duration: 2.3, face: ['relaxed', .30], tracks: {
    head: [[.31, [.075, -.055, .065]], [.61, [.05, .02, .04]]],
    chest: [[.27, [.065, -.06, .035]], [.65, [.075, -.015, .016]]],
    left: [[.27, [.39, -.47, .48]], [.54, [.37, -.37, .62]], [.72, [.41, -.40, .59]]],
    right: [[.37, [.38, -.44, .51]], [.57, [.43, -.39, .60]], [.76, [.41, -.42, .54]]],
    palmL: [[.40, .68], [.68, .68]], palmR: [[.43, .68], [.69, .68]],
  } },
  surprise: { duration: 1.34, face: ['surprised', .78], tracks: {
    head: [[.16, [-.155, -.04, .06]], [.43, [.055, .06, .12]], [.72, [.015, .04, .07]]],
    chest: [[.16, [-.09, .04, .05]], [.43, [.038, -.04, .018]]],
    hips: [[.20, [-.012, -.025, -.023]], [.49, [-.013, -.009, -.005]]],
    left: [[.19, [.78, -.45, .42]], [.46, [.64, -.53, .34]]],
    right: [[.22, [.64, -.39, .46]], [.49, [.58, -.54, .35]]],
  } },
  stomp: { duration: 1.4, face: ['angry', .49], tracks: {
    head: [[.25, [-.07, .03, -.06]], [.54, [.14, -.025, -.035]], [.77, [.035, 0, .02]]],
    chest: [[.24, [-.045, .08, -.045]], [.55, [.12, .035, .04]]],
    hips: [[.24, [.022, -.012, 0]], [.54, [.003, -.04, .016]], [.72, [.006, -.010, .012]]],
    footR: [[.29, [0, .057, -.015]], [.52, [0, 0, .024]], [.76, [0, 0, .024]]],
    curlL: [[.22, .62], [.67, .62]], curlR: [[.22, .70], [.67, .70]],
  } },
  jump: { duration: 1.98, face: ['happy', .86], tracks: {
    hips: [[.14, [.012, -.060, -.026]], [.25, [0, .005, 0]], [.47, [0, -.045, .018]],
      [.55, [.006, .005, 0]], [.77, [-.008, -.045, .017]], [.88, [0, -.012, 0]]],
    chest: [[.17, [.135, .045, -.03]], [.34, [-.085, -.025, .04]], [.48, [.10, .03, .02]],
      [.65, [-.045, .04, -.03]], [.79, [.095, -.025, .035]]],
    head: [[.17, [-.07, 0, .04]], [.35, [-.09, -.055, -.085]], [.49, [.09, -.025, .04]],
      [.65, [-.075, .065, .08]], [.80, [.085, .035, -.055]]],
    left: [[.16, [.57, -.77, -.10]], [.33, [.86, .05, .30]], [.47, [.68, -.62, .19]],
      [.64, [.79, -.08, .29]], [.81, [.64, -.67, .22]]],
    right: [[.15, [.58, -.76, -.12]], [.34, [.70, .19, .41]], [.48, [.61, -.65, .19]],
      [.65, [.83, -.16, .31]], [.80, [.66, -.71, .20]]],
    footR: [[.23, [0, 0, 0]], [.34, [0, .036, -.042]], [.45, [0, 0, 0]],
      [.53, [0, 0, 0]], [.64, [0, .025, -.038]], [.75, [0, 0, 0]]],
    footL: [[.23, [0, 0, 0]], [.34, [0, .023, -.025]], [.45, [0, 0, 0]],
      [.53, [0, 0, 0]], [.64, [0, .033, -.043]], [.75, [0, 0, 0]]],
  } },
  spin: { duration: 2.43, face: ['happy', .59], tracks: {
    head: [[.13, [.02, -.25, -.055]], [.27, [-.03, .39, .06]], [.52, [0, .20, .07]],
      [.74, [-.045, .22, -.06]], [.91, [.03, -.09, .07]]],
    chest: [[.15, [.045, -.18, .07]], [.32, [-.03, .10, -.075]], [.55, [0, .09, -.08]],
      [.79, [.03, -.10, .032]], [.9, [.04, .045, .055]]],
    hips: [[.15, [.016, -.033, -.01]], [.32, [.026, -.01, .007]],
      [.66, [.026, -.01, .007]], [.83, [.016, -.024, .018]]],
    left: [[.22, [.70, -.65, .17]], [.43, [1.05, -.38, .18]], [.65, [.86, -.46, .29]],
      [.84, [.64, -.68, .22]]],
    right: [[.25, [.76, -.66, .20]], [.46, [.98, -.46, .11]], [.65, [.91, -.44, .28]],
      [.83, [.63, -.67, .39]]],
    footR: [[.20, [0, 0, 0]], [.40, [.032, .035, -.042]], [.58, [.018, .026, -.025]],
      [.77, [0, 0, .025]], [.89, [0, 0, .020]]],
  } },
}

const vectorTracks = ['left', 'right', 'head', 'chest', 'hips', 'footL', 'footR']
const scalarTracks = ['palmL', 'palmR', 'palmIn', 'palmTilt', 'palmRoll', 'curlL', 'curlR', 'peaceR',
  'rollL', 'rollR', 'lift', 'pivot', 'mouth']

function sample(keys, p, rest) {
  let previous = [0, rest]
  for (const next of keys) {
    if (p <= next[0]) {
      const weight = ease((p - previous[0]) / (next[0] - previous[0]))
      return Array.isArray(rest) ? blend(previous[1], next[1], weight) : mix(previous[1], next[1], weight)
    }
    previous = next
  }
  const weight = ease((p - previous[0]) / (1 - previous[0]))
  return Array.isArray(rest) ? blend(previous[1], rest, weight) : mix(previous[1], rest, weight)
}

function flight(p, takeoff, landing, height) {
  if (p <= takeoff || p >= landing) return 0
  const q = (p - takeoff) / (landing - takeoff)
  return 4 * q * (1 - q) * height
}

function sampleClip(name, p, base) {
  const { face, tracks } = clips[name]
  const pose = { ...base }
  for (const [key, keys] of Object.entries(tracks)) pose[key] = sample(keys, p, base[key])
  const expression = ease(p / .20) * ease((1 - p) / .24)
  if (face) pose.face = { [face[0]]: face[1] * expression }
  const palm = Math.max(pose.palmL, pose.palmR)
  if (name === 'clap') pose.palmIn = palm
  if (name === 'protect') pose.palmTilt = palm
  if (name === 'wave') {
    const wave = Math.sin((p - .34) * 22) * ease((p - .31) / .12) * ease((.79 - p) / .12)
    pose.right[0] += wave * .06
    pose.palmRoll = wave * .26
  } else if (name === 'jump') {
    pose.lift = flight(p, .23, .45, .105) + flight(p, .53, .75, .074)
    pose.rollL = .43 * pulse(p, .15, .28, .48) + .33 * pulse(p, .48, .58, .78)
    pose.rollR = .39 * pulse(p, .15, .32, .48) + .36 * pulse(p, .48, .63, .79)
  } else if (name === 'spin') {
    // Keep the planted left ankle at the pivot through the revolution.
    pose.yaw = (ease((p - .18) / .61) * TAU
      - .16 * pulse(p, 0, .14, .29)
      + .11 * pulse(p, .70, .81, 1)) % TAU
    pose.pivot = ease((p - .07) / .14) * ease((.97 - p) / .17)
    pose.rollL = pose.pivot * .20
    pose.rollR = .23 * pulse(p, .19, .44, .79)
  } else if (name === 'giggle') {
    pose.chest[0] += Math.sin(p * Math.PI * 9) * .017 * pulse(p, .25, .49, .79)
    pose.mouth = .28 * pulse(p, .27, .51, .82)
  }
  if (name === 'surprise' || name === 'scared') pose.mouth = pulse(p, 0, .2, .61) * .36
  return pose
}

function idle(t, pointer, talking, secondary) {
  const shift = Math.sin(t * .53) * .65 + Math.sin(t * .24 + .6) * .35
  const breath = Math.sin(t * 1.43)
  const look = secondary * Math.sin(t * .78 + .8)
  const emphasis = talking?.beat ?? 0
  return {
    head: [pointer.y * .14 + .012 * breath + look * .047 - emphasis * .04,
      pointer.x * .28 + look * .095, .028 - shift * .025 + look * .035],
    chest: [.01 + breath * .023 + emphasis * .025, -shift * .045, -shift * .037],
    hips: [shift * .019, -.013 + breath * .002, 0],
    left: [restL[0] - shift * .016, restL[1] + breath * .012, restL[2] + shift * .05],
    right: [restR[0] + shift * .025 + emphasis * .09, restR[1] + emphasis * .14,
      restR[2] - shift * .04 + emphasis * .17],
    footL: [0, 0, 0], footR: [0, 0, 0], yaw: 0, lift: 0, pivot: 0,
    rollL: 0, rollR: 0, peaceR: 0,
    palmL: 0, palmR: 0, palmIn: 0, palmTilt: 0, palmRoll: 0,
    curlL: .28, curlR: .30 - emphasis * .12, mouth: 0, face: { happy: .07 },
  }
}

const angleDelta = (from, to) => Math.atan2(Math.sin(to - from), Math.cos(to - from))

function transition(from, to, weight) {
  const pose = { ...to }
  for (const key of vectorTracks) pose[key] = blend(from[key], to[key], weight)
  for (const key of scalarTracks) pose[key] = mix(from[key], to[key], weight)
  pose.yaw = from.yaw + angleDelta(from.yaw, to.yaw) * weight
  pose.face = {}
  for (const key of new Set([...Object.keys(from.face), ...Object.keys(to.face)])) {
    pose.face[key] = mix(from.face[key] || 0, to.face[key] || 0, weight)
  }
  return pose
}

export function createMotion(random = Math.random) {
  const ambient = ['glance', 'heelRock', 'giggle', 'glance', 'stretch']
  let active = null
  let previousPose = null
  let outgoing = null
  let idleFrom = 4
  let elapsed = 0
  let ambientIndex = -1
  let nextAmbient = 7 + random() * 4

  function start(name, spontaneous = false) {
    if (!Object.hasOwn(clips, name) || active?.name === name && !active.spontaneous) return
    outgoing = active && previousPose ? previousPose : null
    active = { name, start: elapsed, spontaneous }
  }

  return {
    play: start,
    get action() { return active?.name ?? null },
    get progress() {
      return active ? clamp((elapsed - active.start) / clips[active.name].duration) : 0
    },
    update(dt, pointer, speech, reduced, { auto = true, engaged = false } = {}) {
      elapsed += dt
      if (!auto || reduced || engaged || active && !active.spontaneous) {
        nextAmbient = elapsed + 6
      } else if (!active && elapsed >= nextAmbient) {
        ambientIndex = (ambientIndex + 1 + Math.floor(random() * (ambient.length - 1))) % ambient.length
        start(ambient[ambientIndex], true)
        nextAmbient = elapsed + clips[ambient[ambientIndex]].duration + 8 + random() * 6
      }
      if (active?.spontaneous && (engaged || !auto || reduced)) {
        const duration = clips[active.name].duration
        if (elapsed - active.start < duration * .82) {
          outgoing = previousPose
          active.start = elapsed - duration * .82
          active.release = elapsed
        }
      }
      const secondary = active ? 0 : pulse(elapsed, idleFrom, idleFrom + .9, idleFrom + 2)
      if (idleFrom + 2 < elapsed) idleFrom = elapsed + 4 + Math.random() * 4
      const base = idle(elapsed, pointer, speech, secondary)
      let pose = base
      if (active) {
        const age = elapsed - active.start
        const progress = clamp(age / clips[active.name].duration)
        if (progress >= 1) {
          active = outgoing = null
          idleFrom = elapsed + 3
        } else {
          const actionBase = idle(elapsed, pointer, null, 0)
          pose = sampleClip(active.name, progress, actionBase)
          // Preserve breathing but fade speaking and pointer-led motion around a clip.
          const weight = ease(progress / .10) * ease((1 - progress) / .12)
          // The revolved angle already has its own easing through anticipation,
          // pivot and overshoot. Keep that curve when blending secondary motion.
          const { yaw, pivot } = pose
          pose = transition(base, pose, weight)
          pose.yaw = yaw
          pose.pivot = pivot
          if (outgoing) {
            const turnTime = Math.max(.27, Math.abs(angleDelta(0, outgoing.yaw)) / 4)
            const blendAge = active.release == null ? age : elapsed - active.release
            const turnWeight = ease(blendAge / turnTime)
            pose = transition(outgoing, pose, ease(blendAge / .27))
            pose.yaw = outgoing.yaw + angleDelta(outgoing.yaw, yaw) * turnWeight
            pose.pivot = mix(outgoing.pivot, pivot, turnWeight)
            if (blendAge >= turnTime) outgoing = null
          }
        }
      }
      if (reduced) {
        pose = transition(base, pose, .44)
        pose.yaw = pose.lift = pose.pivot = 0
      }
      previousPose = pose
      return pose
    },
  }
}

export function createSpeechMotion(text, duration) {
  const chars = Array.from(text.replace(/\s/g, ''))
  const punctuation = /^[，。！？、…；：,.!?]$/u
  const onsets = [0]
  for (const char of chars) onsets.push(onsets.at(-1) + (punctuation.test(char) ? 2.6 : 1))
  const pace = Math.max(.075, duration / (onsets.at(-1) || 1))
  let boundary = null
  return {
    mark(time, index) {
      boundary = { time, index: Array.from(text.slice(0, index).replace(/\s/g, '')).length }
    },
    sample(time, start) {
      const initial = Math.min(boundary?.index ?? 0, chars.length)
      const position = onsets[initial] + Math.max(0, time - (boundary?.time ?? start)) / pace
      let lo = initial, hi = chars.length
      while (lo < hi) {
        const mid = Math.ceil((lo + hi) / 2)
        if (onsets[mid] <= position) lo = mid
        else hi = mid - 1
      }
      const index = lo
      const char = chars[index] || ''
      const phase = clamp(position - onsets[index])
      const silent = !char || punctuation.test(char)
      const accented = index === 0 || punctuation.test(chars[index - 1])
      const amount = silent ? 0 : Math.sin(Math.PI * phase) * (accented ? .43 : .31)
      const round = /^[oOuUwW哇喔哦呜我不都多过]$/u.test(char)
      const narrow = /^[eEiIyY一你细听的地]$/u.test(char)
      const phrase = (time - start) % 1.46
      return {
        aa: amount * (round || narrow ? .27 : .82),
        oh: amount * (round ? .73 : .12),
        ee: amount * (narrow ? .58 : .08),
        energy: silent ? 0 : .48 + (accented ? .36 : 0),
        beat: silent ? 0 : pulse(phrase, .16, .48, .82),
      }
    },
  }
}
