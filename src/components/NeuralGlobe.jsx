
import { useMemo, useRef } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei";
import * as THREE from "three";

// Generate evenly distributed points on a sphere
function createNodes(count, radius) {
  const nodes = [];
  const goldenAngle = Math.PI * (3 - Math.sqrt(5));

  for (let i = 0; i < count; i++) {
    const y = 1 - (i / (count - 1)) * 2;
    const ringRadius = Math.sqrt(1 - y * y);
    const theta = goldenAngle * i;

    nodes.push(
      new THREE.Vector3(
        Math.cos(theta) * ringRadius * radius,
        y * radius,
        Math.sin(theta) * ringRadius * radius
      )
    );
  }

  return nodes;
}

// Main Neural Globe
function GlobeNetwork() {
  const globeRef = useRef();
  const elapsedRef = useRef(0);

  const { lineGeometry, nodeGeometry } = useMemo(() => {
    const points = createNodes(100, 1.18);
    const linePositions = [];

    points.forEach((point, index) => {
      const nearest = points
        .map((other, otherIndex) => ({
          index: otherIndex,
          distance: point.distanceTo(other),
        }))
        .filter((item) => item.index !== index)
        .sort((a, b) => a.distance - b.distance)
        .slice(0, 3);

      nearest.forEach((item) => {
        if (item.index > index) {
          linePositions.push(
            point.x, point.y, point.z,
            points[item.index].x,
            points[item.index].y,
            points[item.index].z
          );
        }
      });
    });

    const lines = new THREE.BufferGeometry();

    lines.setAttribute(
      "position",
      new THREE.Float32BufferAttribute(linePositions, 3)
    );

    const nodePositions = [];

    points.forEach((point) => {
      nodePositions.push(point.x, point.y, point.z);
    });

    const nodeGeo = new THREE.BufferGeometry();

    nodeGeo.setAttribute(
      "position",
      new THREE.Float32BufferAttribute(nodePositions, 3)
    );

    return {
      lineGeometry: lines,
      nodeGeometry: nodeGeo,
    };
  }, []);

  // Smooth globe animation
  useFrame((_, delta) => {
    elapsedRef.current += delta;

    if (globeRef.current) {
      globeRef.current.rotation.y += delta * 0.12;

      globeRef.current.rotation.x =
        Math.sin(elapsedRef.current * 0.15) * 0.08;
    }
  });

  return (
    <group ref={globeRef}>

      {/* Main holographic sphere */}
      <mesh>
        <sphereGeometry args={[1.15, 48, 48]} />
        <meshBasicMaterial
          color="#087ea5"
          wireframe
          transparent
          opacity={0.16}
        />
      </mesh>

      {/* Inner glow */}
      <mesh>
        <sphereGeometry args={[1.12, 32, 32]} />
        <meshBasicMaterial
          color="#075d91"
          transparent
          opacity={0.055}
        />
      </mesh>

      {/* Neural connections */}
      <lineSegments geometry={lineGeometry}>
        <lineBasicMaterial
          color="#39dfff"
          transparent
          opacity={0.38}
        />
      </lineSegments>

      {/* Neural nodes */}
      <points geometry={nodeGeometry}>
        <pointsMaterial
          color="#9bf5ff"
          size={0.045}
          sizeAttenuation
          transparent
          opacity={0.95}
        />
      </points>

      {/* Central energy core */}
      <mesh>
        <sphereGeometry args={[0.25, 24, 24]} />
        <meshBasicMaterial
          color="#28bfff"
          transparent
          opacity={0.13}
        />
      </mesh>

      <mesh>
        <sphereGeometry args={[0.12, 24, 24]} />
        <meshBasicMaterial color="#a5f5ff" />
      </mesh>

    </group>
  );
}

// Rotating Energy Rings
function EnergyRings() {
  const ringOne = useRef();
  const ringTwo = useRef();

  useFrame((_, delta) => {
    if (ringOne.current) {
      ringOne.current.rotation.z += delta * 0.12;
    }

    if (ringTwo.current) {
      ringTwo.current.rotation.x -= delta * 0.09;
    }
  });

  return (
    <>
      <mesh ref={ringOne} rotation={[1.1, 0.2, 0]}>
        <torusGeometry args={[1.48, 0.008, 8, 120]} />

        <meshBasicMaterial
          color="#42eaff"
          transparent
          opacity={0.65}
        />
      </mesh>

      <mesh ref={ringTwo} rotation={[0.3, 1.2, 0.6]}>
        <torusGeometry args={[1.62, 0.006, 8, 120]} />

        <meshBasicMaterial
          color="#9872ff"
          transparent
          opacity={0.48}
        />
      </mesh>
    </>
  );
}

// Three.js Scene
function Scene() {
  return (
    <>
      <ambientLight intensity={0.8} />

      <GlobeNetwork />
      <EnergyRings />

      <OrbitControls
        enablePan={false}
        enableZoom={false}
        autoRotate={false}
        rotateSpeed={0.45}
      />
    </>
  );
}

// Main Component
export default function NeuralGlobe() {
  return (
    <div className="neural-globe">
      <Canvas
        camera={{ position: [0, 0, 4.2], fov: 42 }}
        dpr={[1, 1.5]}
        gl={{ alpha: true, antialias: true }}
      >
        <Scene />
      </Canvas>
    </div>
  );
}
