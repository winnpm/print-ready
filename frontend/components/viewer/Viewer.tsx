"use client";
// The 3D view: the printer's bed at its real size, the part in print position with its risks coloured, and in
// Print preview the sliced toolpath up to a chosen layer. Z is up, as in the backend.
import { OrbitControls } from "@react-three/drei";
import { Canvas, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";

import { placedPositions } from "@/lib/geometry";
import { expandFaces, faceSeverity, viewFaces, type ViewMesh } from "@/lib/mesh";
import { KIND_COLOURS, KINDS, type DecodedToolpath } from "@/lib/toolpath";
import type { Matrix3, Risk, Severity, Vec3 } from "@/lib/types";

THREE.Object3D.DEFAULT_UP.set(0, 0, 1);

export type ViewMode = "solid" | "see_through" | "preview";

const BASE = new THREE.Color("#b9c3cd");
const DIM = new THREE.Color("#dde2e7");
const SEV_COLOURS: Record<Severity, THREE.Color> = {
  critical: new THREE.Color("#e03131"),
  warning: new THREE.Color("#f59f00"),
  info: new THREE.Color("#4dabf7"),
};
const BY_RANK = [BASE, SEV_COLOURS.info, SEV_COLOURS.warning, SEV_COLOURS.critical];

export interface ViewerProps {
  mesh: ViewMesh | null;
  rotation: Matrix3;
  bed: Vec3;
  risks: Risk[];
  selectedRisk: Risk | null;
  mode: ViewMode;
  toolpath: DecodedToolpath | null;
  layer: number;
  hiddenKinds: ReadonlySet<number>;
  fitSignal: number;
  label: string;
  cutPlane?: { axis: "x" | "y" | "z"; position: number } | null;
}

export default function Viewer(props: ViewerProps) {
  return (
    <div className="viewer-canvas" role="img" aria-label={props.label}>
      <Canvas frameloop="demand" dpr={[1, 2]} camera={{ fov: 40, near: 1, far: 5000, position: [250, -350, 250] }}
              gl={{ antialias: true, preserveDrawingBuffer: false }}>
        <color attach="background" args={["#f4f6f8"]} />
        <hemisphereLight args={["#ffffff", "#c9d0d8", 1.2]} />
        <directionalLight position={[150, -200, 300]} intensity={1.5} />
        <directionalLight position={[-200, 150, 120]} intensity={0.45} />
        {/* Overhangs face down, so light the undersides too, or their colour reads as mud. */}
        <directionalLight position={[60, -80, -300]} intensity={0.9} />
        <Scene {...props} />
        <OrbitControls makeDefault enableDamping={false} />
      </Canvas>
    </div>
  );
}

function Scene({ mesh, rotation, bed, risks, selectedRisk, mode, toolpath, layer, hiddenKinds, fitSignal,
                 cutPlane }: ViewerProps) {
  const rotKey = JSON.stringify(rotation);
  const geometry = useMemo(() => {
    if (!mesh) return null;
    const placed = placedPositions(mesh.positions, mesh.indices, rotation);
    const g = new THREE.BufferGeometry();
    const pos = expandFaces(placed, mesh.indices);
    g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    g.setAttribute("color", new THREE.BufferAttribute(new Float32Array(pos.length), 3));
    g.computeVertexNormals();
    g.computeBoundingSphere();
    return g;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mesh, rotKey]);
  useEffect(() => () => geometry?.dispose(), [geometry]);

  const sphere = useMemo(() => {
    if (geometry?.boundingSphere) return geometry.boundingSphere.clone();
    return new THREE.Sphere(new THREE.Vector3(0, 0, 0), Math.hypot(bed[0], bed[1]) / 2);
  }, [geometry, bed]);

  return (
    <>
      <Bed size={bed} />
      {geometry && mesh && (
        <PartMesh geometry={geometry} faces={mesh.faces} risks={risks} selected={selectedRisk} mode={mode} />
      )}
      {mode === "preview" && toolpath && (
        <ToolpathView toolpath={toolpath} bed={bed} layer={layer} hidden={hiddenKinds} />
      )}
      {cutPlane && geometry && <CutPlaneView plane={cutPlane} geometry={geometry} />}
      <Fit sphere={sphere} signal={`${fitSignal}:${mesh?.faces ?? 0}:${rotKey}`} />
      <Focus risk={selectedRisk} geometry={geometry} faces={mesh?.faces ?? 0} />
    </>
  );
}

// ------------------------------------------------------------------- bed ---

function Bed({ size }: { size: Vec3 }) {
  const [bx, by, bz] = size;
  const { grid, box } = useMemo(() => {
    const hx = bx / 2, hy = by / 2, step = 10;
    const pts: number[] = [];
    for (let x = -hx; x <= hx + 1e-6; x += step) pts.push(x, -hy, 0, x, hy, 0);
    for (let y = -hy; y <= hy + 1e-6; y += step) pts.push(-hx, y, 0, hx, y, 0);
    const grid = new THREE.BufferGeometry();
    grid.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
    const box = new THREE.EdgesGeometry(new THREE.BoxGeometry(bx, by, bz).translate(0, 0, bz / 2));
    return { grid, box };
  }, [bx, by, bz]);
  useEffect(() => () => { grid.dispose(); box.dispose(); }, [grid, box]);
  return (
    <group>
      <mesh position={[0, 0, -0.05]}>
        <planeGeometry args={[bx, by]} />
        <meshBasicMaterial color="#e4e8ec" />
      </mesh>
      <lineSegments geometry={grid}>
        <lineBasicMaterial color="#c8cfd6" />
      </lineSegments>
      <lineSegments geometry={box}>
        <lineBasicMaterial color="#9aa5b1" transparent opacity={0.45} />
      </lineSegments>
    </group>
  );
}

// ------------------------------------------------------------------ part ---

function PartMesh({ geometry, faces, risks, selected, mode }: {
  geometry: THREE.BufferGeometry;
  faces: number;
  risks: Risk[];
  selected: Risk | null;
  mode: ViewMode;
}) {
  const invalidate = useThree((s) => s.invalidate);
  useEffect(() => {
    const attr = geometry.getAttribute("color") as THREE.BufferAttribute;
    const colours = attr.array as Float32Array;
    const put = (f: number, c: THREE.Color) => {
      for (let k = 0; k < 3; k++) {
        const o = (f * 3 + k) * 3;
        colours[o] = c.r; colours[o + 1] = c.g; colours[o + 2] = c.b;
      }
    };
    if (selected) {
      for (let f = 0; f < faces; f++) put(f, DIM);
      const c = SEV_COLOURS[selected.severity];
      for (const f of viewFaces(selected)) if (f < faces) put(f, c);
    } else {
      const ranks = faceSeverity(faces, risks);
      for (let f = 0; f < faces; f++) put(f, BY_RANK[ranks[f]]);
    }
    attr.needsUpdate = true;
    invalidate();
  }, [geometry, faces, risks, selected, invalidate]);

  const seeThrough = mode === "see_through";
  const ghost = mode === "preview";
  return (
    <mesh geometry={geometry}>
      <meshStandardMaterial
        key={mode}
        vertexColors
        roughness={0.65}
        metalness={0.05}
        transparent={seeThrough || ghost}
        opacity={ghost ? 0.08 : seeThrough ? 0.35 : 1}
        depthWrite={!(seeThrough || ghost)}
        side={seeThrough || ghost ? THREE.DoubleSide : THREE.FrontSide}
      />
    </mesh>
  );
}

// -------------------------------------------------------------- toolpath ---

const KIND_THREE = KINDS.map((k) => new THREE.Color(KIND_COLOURS[k]));

function ToolpathView({ toolpath, bed, layer, hidden }: {
  toolpath: DecodedToolpath;
  bed: Vec3;
  layer: number;
  hidden: ReadonlySet<number>;
}) {
  const invalidate = useThree((s) => s.invalidate);
  const { geometry, original } = useMemo(() => {
    const n = toolpath.kind.length;
    const seg = toolpath.segments;
    const { z, start } = toolpath.header.layers;
    const ox = bed[0] / 2, oy = bed[1] / 2; // the slicer centred the part on the bed
    const pos = new Float32Array(n * 6);
    const col = new Float32Array(n * 6);
    let L = 0;
    for (let i = 0; i < n; i++) {
      while (L + 1 < start.length && start[L + 1] <= i) L++;
      const h = z[L] ?? 0;
      const o = i * 6, s = i * 4;
      pos[o] = seg[s] - ox; pos[o + 1] = seg[s + 1] - oy; pos[o + 2] = h;
      pos[o + 3] = seg[s + 2] - ox; pos[o + 4] = seg[s + 3] - oy; pos[o + 5] = h;
      const c = KIND_THREE[toolpath.kind[i]] ?? KIND_THREE[KINDS.length - 1];
      col[o] = col[o + 3] = c.r; col[o + 1] = col[o + 4] = c.g; col[o + 2] = col[o + 5] = c.b;
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    g.setAttribute("color", new THREE.BufferAttribute(col, 3));
    g.computeBoundingSphere();
    return { geometry: g, original: pos.slice() };
  }, [toolpath, bed]);
  useEffect(() => () => geometry.dispose(), [geometry]);

  // Hidden kinds: collapse their segments to zero length, so no index rebuild is needed.
  useEffect(() => {
    const attr = geometry.getAttribute("position") as THREE.BufferAttribute;
    const pos = attr.array as Float32Array;
    pos.set(original);
    if (hidden.size) {
      const kind = toolpath.kind;
      for (let i = 0; i < kind.length; i++) {
        if (hidden.has(kind[i])) {
          const o = i * 6;
          pos[o + 3] = pos[o]; pos[o + 4] = pos[o + 1]; pos[o + 5] = pos[o + 2];
        }
      }
    }
    attr.needsUpdate = true;
    invalidate();
  }, [geometry, original, hidden, toolpath, invalidate]);

  // The slider only moves the draw range: nothing is uploaded again.
  useEffect(() => {
    const layers = toolpath.header.layers.start.length;
    const end = layers ? toolpath.layerEnd(Math.min(Math.max(layer, 0), layers - 1)) : 0;
    geometry.setDrawRange(0, end * 2);
    invalidate();
  }, [geometry, layer, toolpath, invalidate]);

  return (
    <lineSegments geometry={geometry} frustumCulled={false}>
      <lineBasicMaterial vertexColors />
    </lineSegments>
  );
}

// ------------------------------------------------------------- cut plane ---

function CutPlaneView({ plane, geometry }: { plane: { axis: "x" | "y" | "z"; position: number };
                                            geometry: THREE.BufferGeometry }) {
  const invalidate = useThree((s) => s.invalidate);
  if (!geometry.boundingBox) geometry.computeBoundingBox();
  const box = geometry.boundingBox!;
  const size = box.getSize(new THREE.Vector3()).multiplyScalar(1.25).addScalar(4);
  const centre = box.getCenter(new THREE.Vector3());
  const a = plane.axis;
  const pos: [number, number, number] = [centre.x, centre.y, centre.z];
  pos[a === "x" ? 0 : a === "y" ? 1 : 2] = plane.position;
  // A plane geometry faces +Z; turn it to face the cut axis.
  const rot: [number, number, number] = a === "x" ? [0, Math.PI / 2, 0] : a === "y" ? [Math.PI / 2, 0, 0] : [0, 0, 0];
  const dims: [number, number] = a === "x" ? [size.z, size.y] : a === "y" ? [size.x, size.z] : [size.x, size.y];
  useEffect(() => { invalidate(); }, [plane.axis, plane.position, invalidate]);
  return (
    <mesh position={pos} rotation={rot} renderOrder={2}>
      <planeGeometry args={dims} />
      <meshBasicMaterial color="#e03131" transparent opacity={0.28} side={THREE.DoubleSide} depthWrite={false} />
    </mesh>
  );
}

// ---------------------------------------------------------------- camera ---

function Fit({ sphere, signal }: { sphere: THREE.Sphere; signal: string }) {
  const camera = useThree((s) => s.camera) as THREE.PerspectiveCamera;
  const controls = useThree((s) => s.controls) as unknown as OrbitControlsImpl | null;
  const invalidate = useThree((s) => s.invalidate);
  useEffect(() => {
    if (!controls) return;
    const radius = Math.max(sphere.radius, 5);
    const dir = new THREE.Vector3(0.9, -1.3, 0.85).normalize();
    const dist = (radius / Math.sin((camera.fov * Math.PI) / 360)) * 1.15;
    camera.position.copy(sphere.center).addScaledVector(dir, dist);
    camera.near = Math.max(dist / 200, 0.1);
    camera.far = dist * 50;
    camera.updateProjectionMatrix();
    controls.target.copy(sphere.center);
    controls.update();
    invalidate();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [signal, controls]);
  return null;
}

/** The area-weighted direction the given faces point in (zero when they have no area). */
export function facesNormal(positions: ArrayLike<number>, faceIds: number[], faces: number): THREE.Vector3 {
  const sum = new THREE.Vector3();
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3();
  for (const f of faceIds) {
    if (f >= faces) continue;
    const o = f * 9;
    a.set(positions[o], positions[o + 1], positions[o + 2]);
    b.set(positions[o + 3], positions[o + 4], positions[o + 5]);
    c.set(positions[o + 6], positions[o + 7], positions[o + 8]);
    sum.add(b.sub(a).cross(c.sub(a))); // length is twice the area, so bigger faces count more
  }
  return sum;
}

/** Turn the camera to look straight at the selected risk's faces (from below, for an overhang). */
function Focus({ risk, geometry, faces }: { risk: Risk | null; geometry: THREE.BufferGeometry | null; faces: number }) {
  const camera = useThree((s) => s.camera);
  const controls = useThree((s) => s.controls) as unknown as OrbitControlsImpl | null;
  const invalidate = useThree((s) => s.invalidate);
  const last = useRef<string | null>(null);
  useEffect(() => {
    const key = risk?.id ?? null;
    if (key === last.current) return;
    last.current = key;
    if (!controls || !risk?.location) return;
    const target = new THREE.Vector3(...risk.location);
    const distance = camera.position.distanceTo(controls.target);
    const normal = geometry
      ? facesNormal((geometry.getAttribute("position") as THREE.BufferAttribute).array, viewFaces(risk), faces)
      : new THREE.Vector3();
    let dir: THREE.Vector3;
    if (normal.lengthSq() > 1e-12) {
      // Look along the faces' normal, tilted a little so the part's shape still reads.
      dir = normal.normalize().add(new THREE.Vector3(0.25, -0.35, 0)).normalize();
    } else {
      dir = camera.position.clone().sub(controls.target).normalize();
    }
    controls.target.copy(target);
    camera.position.copy(target).addScaledVector(dir, distance);
    controls.update();
    invalidate();
  }, [risk, camera, controls, invalidate, geometry, faces]);
  return null;
}
