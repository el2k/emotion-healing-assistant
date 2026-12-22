import { Euler, Matrix4, Quaternion, Vector3 } from 'three'

const UP = new Vector3(0, 1, 0)
const RIGHT = new Vector3(1, 0, 0)
const SIDES = ['left', 'right']
const FINGERS = ['Index', 'Middle', 'Ring', 'Little']
const SEGMENTS = ['Proximal', 'Intermediate', 'Distal']
const CURL = [.54, .73, .42]

// Aim in world space, then write the equivalent rotation in the normalized
// bone's local frame. The next bone stays a child of the one we just moved.
export function createVrmRig(vrm, modelHeight) {
  const root = vrm.scene
  const bone = (name) => vrm.humanoid.getNormalizedBoneNode(name)
  const hips = bone('hips')
  const hipRest = hips.position.clone()
  const skinAxis = vrm.meta.metaVersion === '0' ? -1 : 1
  const spine = bone('spine')
  const chest = bone('chest')
  const upperChest = bone('upperChest')
  const neck = bone('neck')
  const head = bone('head')
  const getPosition = (node) => node.getWorldPosition(new Vector3())
  const origin = getPosition(root)
  const stage = new Quaternion()
  const euler = new Euler(0, 0, 0, 'YXZ')
  const worldQ = new Quaternion(), parentQ = new Quaternion(), deltaQ = new Quaternion()
  const frame = new Matrix4()
  const center = new Vector3()
  const forward = new Vector3(), across = new Vector3(), normal = new Vector3()
  const current = new Vector3(), wanted = new Vector3()
  const shoulder = new Vector3(), joint = new Vector3(), endpoint = new Vector3()
  const line = new Vector3(), bend = new Vector3(), goal = new Vector3(), pole = new Vector3()
  const ankle = new Vector3(), transformed = new Vector3()
  const footRotation = new Quaternion()
  const toeRotation = new Quaternion()
  const localFrame = new Quaternion()
  const fingerTwist = new Quaternion()
  const fingerSpread = new Quaternion()

  function limb(upper, lower, tip) {
    const a = bone(upper), b = bone(lower), c = bone(tip)
    if (!a || !b || !c) return null
    const end = getPosition(c)
    return {
      a, b, c,
      first: getPosition(a).distanceTo(getPosition(b)),
      second: getPosition(b).distanceTo(end),
      anchor: end.sub(origin),
      worldRest: c.getWorldQuaternion(new Quaternion()),
    }
  }

  function basis(direction, palmNormal) {
    across.crossVectors(direction, palmNormal).normalize()
    normal.crossVectors(across, direction).normalize()
    return frame.makeBasis(across, direction, normal)
  }

  const arms = {}, legs = {}
  for (const side of SIDES) {
    const arm = arms[side] = limb(`${side}UpperArm`, `${side}LowerArm`, `${side}Hand`)
    const leg = legs[side] = limb(`${side}UpperLeg`, `${side}LowerLeg`, `${side}Foot`)
    if (leg) {
      leg.toes = bone(`${side}Toes`)
      leg.toePivot = leg.toes ? getPosition(leg.toes).sub(getPosition(leg.c)) : new Vector3(0, -modelHeight * .04, modelHeight * .067)
      leg.heelPivot = new Vector3(0, leg.toePivot.y, -leg.toePivot.z * .35)
      if (leg.toes) leg.toeRest = leg.toes.getWorldQuaternion(new Quaternion())
    }
    if (!arm) continue
    arm.shoulder = bone(`${side}Shoulder`)
    arm.fingers = []
    const middle = bone(`${side}MiddleProximal`)
    const index = bone(`${side}IndexProximal`)
    const little = bone(`${side}LittleProximal`)
    const palm = new Vector3(0, -1, 0)
    if (middle && index && little) {
      const hand = getPosition(arm.c)
      const along = getPosition(middle).sub(hand).normalize()
      const width = getPosition(index).sub(getPosition(little)).normalize()
      palm.crossVectors(along, width).normalize()
      if (Math.abs(palm.y) > .35 ? palm.y > 0 : palm.z < 0) palm.negate()
      if (palm.lengthSq() > .5) {
        arm.palmToHand = new Quaternion().setFromRotationMatrix(basis(along, palm))
          .invert().multiply(arm.worldRest)
      }
    }
    for (const finger of ['Thumb', ...FINGERS]) {
      const segments = finger === 'Thumb' ? ['Metacarpal', 'Proximal', 'Distal'] : SEGMENTS
      const nodes = segments.map((segment) => bone(`${side}${finger}${segment}`))
      nodes.forEach((node, i) => {
        if (!node) return
        const near = nodes[i + 1] || nodes[i - 1] || arm.c
        const axis = getPosition(near).sub(getPosition(node))
        if (!nodes[i + 1]) axis.negate()
        axis.cross(palm)
        if (axis.lengthSq() < 1e-8) return
        const inverse = node.getWorldQuaternion(new Quaternion()).invert()
        axis.normalize().applyQuaternion(inverse)
        const fan = i === 0 && finger !== 'Thumb' ? palm.clone().applyQuaternion(inverse) : null
        const index = FINGERS.indexOf(finger)
        arm.fingers.push({ node, axis, fan, index, amount: CURL[i] * (.87 + index * .105) })
      })
    }
    arm.handPose = { curl: .28, spread: 0, peace: 0 }
  }
  const armLength = (arms.left.first + arms.left.second + arms.right.first + arms.right.second) / 2

  function setRotation(node, x, y, z) {
    if (node) node.quaternion.setFromEuler(euler.set(x * skinAxis, y, z * skinAxis))
  }

  function aim(node, child, target, position) {
    node.getWorldPosition(position)
    child.getWorldPosition(current).sub(position).normalize()
    wanted.copy(target).sub(position).normalize()
    deltaQ.setFromUnitVectors(current, wanted)
    node.getWorldQuaternion(worldQ).premultiply(deltaQ)
    node.parent.getWorldQuaternion(parentQ).invert()
    node.quaternion.copy(parentQ.multiply(worldQ))
  }

  function solve(chain, target, direction) {
    chain.a.quaternion.identity()
    chain.b.quaternion.identity()
    chain.c.quaternion.identity()
    chain.a.getWorldPosition(shoulder)
    line.copy(target).sub(shoulder)
    const distance = Math.min(chain.first + chain.second - .0001,
      Math.max(Math.abs(chain.first - chain.second) + .0001, line.length()))
    line.normalize()
    bend.copy(direction).addScaledVector(line, -line.dot(direction)).normalize()
    const along = (chain.first ** 2 - chain.second ** 2 + distance ** 2) / (2 * distance)
    const height = Math.sqrt(Math.max(0, chain.first ** 2 - along ** 2))
    joint.copy(shoulder).addScaledVector(line, along).addScaledVector(bend, height)
    endpoint.copy(shoulder).addScaledVector(line, distance)
    aim(chain.a, chain.b, joint, shoulder)
    aim(chain.b, chain.c, endpoint, shoulder)
  }

  function orientHand(arm, side, pose) {
    const left = side === 'left'
    const weight = left ? pose.palmL : pose.palmR
    if (arm.palmToHand && weight > 0) {
      const sign = left ? 1 : -1
      forward.set((pose.palmRoll + pose.palmTilt * .19) * sign, 1, .10 + pose.palmTilt * .22).normalize()
      normal.set(-sign * pose.palmIn, -.09, 1 - pose.palmIn * .95)
      worldQ.setFromRotationMatrix(basis(forward, normal))
        .premultiply(stage).multiply(arm.palmToHand)
      arm.c.parent.getWorldQuaternion(parentQ).invert()
      arm.c.quaternion.slerp(parentQ.multiply(worldQ), weight)
    }
  }

  return {
    fingers: { left: arms.left?.fingers.length ?? 0, right: arms.right?.fingers.length ?? 0 },
    finishHands(pose, dt) {
      const ease = 1 - Math.exp(-14 * dt)
      for (const side of SIDES) {
        const arm = arms[side]
        const left = side === 'left'
        const open = left ? pose.palmL : pose.palmR
        const peace = left ? 0 : pose.peaceR
        const hand = arm.handPose
        hand.curl += ((left ? pose.curlL : pose.curlR) - hand.curl) * ease
        hand.spread += (open * .21 - hand.spread) * ease
        hand.peace += (peace - hand.peace) * ease
        // The outer fingers close first. The V pose opens the two inner
        // fingers and lets the relaxed ring/pinky close toward the palm.
        for (const f of arm.fingers) {
          const sign = left ? 1 : -1
          const target = f.index < 0 ? .52 : f.index < 2 ? .06 : .98
          const curl = hand.curl + (target - hand.curl) * hand.peace
          f.node.quaternion.setFromAxisAngle(f.axis, curl * f.amount)
          if (f.fan) {
            const angle = hand.spread * (f.index - 1.35) + (f.index < 2 ? hand.peace * (f.index ? .12 : -.14) : 0)
            f.node.quaternion.premultiply(fingerSpread.setFromAxisAngle(f.fan, angle * sign))
          }
        }
        // A slight local wrist roll keeps the palm from looking rigid on
        // cloth-covered limbs. It is applied after the recorded arm layer.
        if (open > 0 && pose.palmRoll) {
          arm.c.getWorldQuaternion(localFrame).invert()
          transformed.set(0, 0, 1).applyQuaternion(stage).applyQuaternion(localFrame)
          arm.c.quaternion.multiply(fingerTwist.setFromAxisAngle(transformed, pose.palmRoll * open * (left ? 1 : -1) * .44))
        }
      }
    },
    apply(pose, userYaw, facingYaw) {
      const yaw = userYaw + pose.yaw
      stage.setFromAxisAngle(UP, yaw)
      root.rotation.y = facingYaw + yaw
      root.position.copy(origin)
      root.position.y += pose.lift * modelHeight
      const pivot = legs.left?.anchor
      if (pivot && pose.pivot) {
        transformed.set(pivot.x, 0, pivot.z).applyAxisAngle(UP, pose.yaw)
        transformed.multiplyScalar(-pose.pivot).addScaledVector(pivot, pose.pivot)
        transformed.y = 0
        root.position.add(transformed.applyAxisAngle(UP, userYaw))
      }

      hips.position.copy(hipRest)
      hips.getWorldPosition(transformed)
      goal.fromArray(pose.hips).multiplyScalar(modelHeight).applyQuaternion(stage).add(transformed)
      hips.position.copy(hips.parent.worldToLocal(goal))
      const [cx, cy, cz] = pose.chest
      setRotation(hips, cx * -.12, cy * .24, cz * -.30)
      setRotation(spine, cx * (chest ? .56 : 1), cy * (chest ? .42 : 1), cz * (chest ? .60 : 1))
      setRotation(chest, cx * .44, cy * .58, cz * .40)
      setRotation(upperChest, 0, 0, 0)
      const [hx, hy, hz] = pose.head
      setRotation(neck, hx * .26, hy * .22, hz * .32)
      setRotation(head, hx * .74, hy * .78, hz * .68)

      for (const side of SIDES) {
        const arm = arms[side]
        if (!arm) continue
        const hand = pose[side]
        const shrug = Math.max(0, (hand[1] + .39) * .11)
        setRotation(arm.shoulder, 0, hand[2] * (side === 'left' ? -.06 : .06),
          shrug * (side === 'left' ? 1 : -1))
      }
      arms.left.a.getWorldPosition(center).add(arms.right.a.getWorldPosition(transformed)).multiplyScalar(.5)
      for (const side of SIDES) {
        const sign = side === 'left' ? 1 : -1
        const arm = arms[side]
        const [x, y, z] = pose[side]
        goal.set(x * sign, y, z).multiplyScalar(armLength).applyQuaternion(stage).add(center)
        pole.set(sign * .73, -.69, -.35).applyQuaternion(stage)
        solve(arm, goal, pole)
        orientHand(arm, side, pose)

        const leg = legs[side]
        if (!leg) continue
        const foot = sign === 1 ? pose.footL : pose.footR
        const pitch = sign === 1 ? pose.rollL : pose.rollR
        const contact = pitch >= 0 ? leg.toePivot : leg.heelPivot
        footRotation.setFromAxisAngle(RIGHT, pitch)
        // Rotate about the toe or heel contact, then solve both leg segments
        // up to the resulting ankle. This keeps the shoe from sinking on bends.
        transformed.copy(contact).applyQuaternion(footRotation).negate().add(contact)
        ankle.fromArray(foot).multiplyScalar(modelHeight).add(leg.anchor).add(transformed)
          .applyQuaternion(stage).add(root.position)
        pole.set(sign * .15, 0, 1).applyQuaternion(stage)
        solve(leg, ankle, pole)
        toeRotation.setFromAxisAngle(RIGHT, pitch * .28)
        leg.c.parent.getWorldQuaternion(parentQ).invert()
        leg.c.quaternion.copy(parentQ.multiply(stage).multiply(footRotation).multiply(leg.worldRest))
        if (leg.toes) {
          leg.toes.parent.getWorldQuaternion(parentQ).invert()
          leg.toes.quaternion.copy(parentQ.multiply(stage).multiply(toeRotation).multiply(leg.toeRest))
        }
      }
    },
  }
}
