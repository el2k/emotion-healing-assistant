import { MathUtils, Quaternion } from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { VRMAnimationLoaderPlugin, createVRMAnimationHumanoidTracks } from '@pixiv/three-vrm-animation'

const files = ['idle', 'talk', 'wave']
const body = ['spine', 'chest', 'upperChest']
const head = ['neck', 'head']
const arms = ['left', 'right'].flatMap(side =>
  ['Shoulder', 'UpperArm', 'LowerArm', 'Hand'].map(part => side + part))
const envelope = (progress, rise, fall) =>
  MathUtils.smoothstep(progress, 0, rise) * (1 - MathUtils.smoothstep(progress, fall, 1))

function bindClip(animation, vrm, nodes) {
  // Only bind skeletal rotation. The live gaze, facial rig and foot solver own
  // their own channels, so there is no need to create a look-at track/proxy.
  const { rotation } = createVRMAnimationHumanoidTracks(animation, vrm.humanoid, vrm.meta.metaVersion)
  return {
    duration: animation.duration,
    tracks: nodes.flatMap(({ name, node }) => {
      const track = rotation.get(name)
      return track ? [{ name, node, sample: track.createInterpolant() }] : []
    }),
  }
}

export function createAvatarPerformance(vrm, signal) {
  const nodes = [...body, ...head, ...arms].flatMap(name => {
    const node = vrm.humanoid.getNormalizedBoneNode(name)
    return node ? [{ name, node }] : []
  })
  const clips = {}
  const loader = new GLTFLoader()
  loader.register(parser => new VRMAnimationLoaderPlugin(parser))
  const sample = new Quaternion()
  let availability = 0
  let conversation = 0
  let speechAge = 0
  let actionMix = 0
  let waveMix = 0
  let waveProgress = 0

  // Small motion-only assets load independently; the avatar can perform its
  // local poses immediately while the recorded layers are coming in.
  for (const name of files) {
    const url = `${import.meta.env.BASE_URL}motions/${name}.vrma`
    void (async () => {
      try {
        const response = await fetch(url, { signal })
        if (!response.ok) throw new Error('Motion file unavailable')
        const gltf = await loader.parseAsync(await response.arrayBuffer(), '')
        if (signal.aborted) return
        const animation = gltf.userData.vrmAnimations?.[0]
        if (!animation) throw new Error('Invalid VRM animation')
        clips[name] = bindClip(animation, vrm, nodes)
      } catch (error) {
        if (!signal.aborted) console.warn(`[VRM] Could not load ${name} motion`, error)
      }
    })()
  }

  function apply(clip, time, weight, mask) {
    if (!clip || weight < .001) return
    for (const { name, node, sample: track } of clip.tracks) {
      const influence = weight * mask(name)
      if (influence <= .001) continue
      node.quaternion.slerp(sample.fromArray(track.evaluate(time)).normalize(), influence)
    }
  }

  const idleMask = name => arms.includes(name) ? 1 : body.includes(name) ? .52 : 0
  const talkMask = name => head.includes(name) ? .32 : body.includes(name) ? .83 : 1
  const waveMask = name => head.includes(name) ? .22 : body.includes(name) ? .68 : 1

  return {
    get loaded() { return Object.keys(clips).filter(name => clips[name].tracks.length) },
    has(name) { return Boolean(clips[name]?.tracks.length) },
    update(time, dt, { action, progress, speaking, speechEnergy, reduced }) {
      const captureGain = reduced ? .24 : 1
      availability = MathUtils.damp(availability, clips.idle ? 1 : 0, 7, dt)
      actionMix = MathUtils.damp(actionMix, action ? envelope(progress, .27, .73) : 0, 12, dt)
      const quietReaction = !action || action === 'nod' || action === 'smile' || action === 'sad'
      const target = speaking && quietReaction ? .64 + speechEnergy * .24 : 0
      conversation = MathUtils.damp(conversation, target, target > conversation ? 4.8 : 6, dt)
      if (speaking) speechAge += dt
      else if (conversation < .02) speechAge = 0

      if (clips.idle) {
        const cadence = time * .68 + Math.sin(time * .29) * .25
        apply(clips.idle, cadence % clips.idle.duration, .78 * availability * (1 - actionMix) * captureGain, idleMask)
      }
      if (clips.talk) {
        // The recording isn't cyclic. Fade the gesture across the wrap so its
        // ending pose never cuts into the beginning during a long reply.
        const length = clips.talk.duration
        const cursor = (speechAge * .81 + length * .11) % length
        const seam = envelope(cursor / length, .09, .91)
        apply(clips.talk, cursor, conversation * seam * captureGain, talkMask)
      }
      if (action === 'wave' && (progress > .12 || waveMix < .02)) waveProgress = progress
      waveMix = MathUtils.damp(waveMix,
        action === 'wave' && clips.wave ? envelope(progress, .20, .81) : 0, 13, dt)
      if (clips.wave) apply(clips.wave, waveProgress * clips.wave.duration, waveMix * .92 * captureGain, waveMask)
    },
  }
}
