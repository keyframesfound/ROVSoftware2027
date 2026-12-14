# Task 2.4 — Autonomous Docking (Alvin)

**Status:** not started — no code yet.
**Owner:** Alvin

## The task

"Catch the Pass: Cargo Payload Docking" — maneuver a cargo payload into the
docking bay and insert its pipe into the docking port.

- Cargo payload: 5-gallon bucket at the surface, side of the pool, with a
  2-inch PVC pipe inside it. An AprilTag is printed/laminated on the end of
  the 2-inch pipe. Carry the payload by its #386 U-bolt only.
- Docking bay: port made from 4-inch PVC pipe on a base, with a camera inside
  the 4-inch pipe facing up — the surface monitor shows the payload approach.
- Autonomous (20 pts, Ranger): pilot goes hands-free and a program drives the
  ROV to insert the payload. ROV starts at the surface; pilot may position it
  and press one button/switch to start, then must not touch the controls.
  Manual insertion scores 10 pts.

## Plan

1. Detect the AprilTag / docking port camera view (port camera looks up).
2. Station-keep and servo the payload pipe over the port.
3. Slow insertion, confirm seated, pilot releases manually.

Code will land in this folder as it is developed.
