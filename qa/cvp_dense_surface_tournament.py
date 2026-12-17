"""CVP-R dense-point surface tournament. Run only on an authorized runner.

Inputs: authenticated dense.npz from the CVP dense stage (points, colors).
Outputs: candidate meshes and diagnostic receipt in a PRIVATE scratch directory.
No network, no upload, no SSIM/production promotion. Requires numpy, scipy, open3d.
"""
import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np
import open3d as o3d
from scipy.spatial import cKDTree


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def topology(mesh):
    t = np.asarray(mesh.triangles)
    v = np.asarray(mesh.vertices)
    edges = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
    _, counts = np.unique(edges, axis=0, return_counts=True)
    area2 = np.linalg.norm(np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]]), axis=1)
    return dict(vertices=len(v), triangles=len(t), boundary_edges=int((counts == 1).sum()),
                nonmanifold_edges=int((counts > 2).sum()),
                degenerate_triangles=int((area2 <= 1e-14).sum()))


def evaluate(mesh, test, scale):
    stats = topology(mesh)
    if not stats["triangles"]:
        raise ValueError("empty mesh")
    scene = o3d.t.geometry.RaycastingScene()
    scene.add_triangles(o3d.t.geometry.TriangleMesh.from_legacy(mesh))
    dist = scene.compute_distance(o3d.core.Tensor(test.astype(np.float32))).numpy()
    if not np.isfinite(dist).all():
        raise ValueError("invalid point-to-surface distance")
    stats.update(median=float(np.median(dist) / scale),
                 p95=float(np.quantile(dist, .95) / scale),
                 support_2spacing=float(np.mean(dist <= 2 * scale)))
    return stats


def main():
    p = argparse.ArgumentParser()
    p.add_argument("input", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--expected-sha256", required=True)
    a = p.parse_args()
    digest = sha(a.input)
    if digest != a.expected_sha256.lower():
        raise SystemExit("checkpoint hash mismatch")
    with np.load(a.input, allow_pickle=False) as d:
        xyz = np.asarray(d["points"], dtype=np.float64)
        rgb = np.asarray(d["colors"], dtype=np.float64)
    if xyz.ndim != 2 or xyz.shape[1] != 3 or xyz.shape != rgb.shape or len(xyz) < 1000:
        raise SystemExit("invalid dense checkpoint")
    if not np.isfinite(xyz).all() or not np.isfinite(rgb).all():
        raise SystemExit("nonfinite checkpoint")
    if rgb.min() < 0 or rgb.max() > 255:
        raise SystemExit("invalid RGB range")
    if rgb.max() > 1:
        rgb /= 255
    rng = np.random.default_rng(20261217)
    order = rng.permutation(len(xyz))
    n = len(xyz) // 5
    test, train = xyz[order[:n]], xyz[order[n:]]
    train_rgb = rgb[order[n:]]
    spacing = float(np.median(cKDTree(train).query(train, k=5)[0][:, -1]))
    if not np.isfinite(spacing) or spacing <= 0:
        raise SystemExit("invalid point spacing")
    cloud = o3d.geometry.PointCloud(o3d.utility.Vector3dVector(train))
    cloud.colors = o3d.utility.Vector3dVector(train_rgb)
    cloud.estimate_normals(o3d.geometry.KDTreeSearchParamHybrid(radius=3*spacing, max_nn=40))
    cloud.orient_normals_consistent_tangent_plane(20)
    a.output.mkdir(parents=True, exist_ok=False)
    rows = []
    for mode, value in [("poisson", 7), ("poisson", 8), ("ball", 1.5), ("ball", 2.5)]:
        start = time.monotonic()
        row = dict(mode=mode, parameter=value)
        try:
            if mode == "poisson":
                mesh, density = o3d.geometry.TriangleMesh.create_from_point_cloud_poisson(
                    cloud, depth=value, n_threads=4)
                density = np.asarray(density)
                mesh.remove_vertices_by_mask(density < np.quantile(density, .05))
                mesh = mesh.crop(cloud.get_axis_aligned_bounding_box())
            else:
                radii = o3d.utility.DoubleVector([spacing*value, spacing*value*2])
                mesh = o3d.geometry.TriangleMesh.create_from_point_cloud_ball_pivoting(cloud, radii)
            mesh.remove_duplicated_vertices()
            mesh.remove_duplicated_triangles()
            mesh.remove_degenerate_triangles()
            mesh.remove_unreferenced_vertices()
            row.update(evaluate(mesh, test, spacing))
            row["eligible"] = bool(row["nonmanifold_edges"] == 0 and row["degenerate_triangles"] == 0)
            filename = a.output / f"{mode}-{value}.ply"
            if not o3d.io.write_triangle_mesh(str(filename), mesh):
                raise ValueError("mesh export failed")
            row["mesh_sha256"] = sha(filename)
        except Exception as exc:
            row.update(eligible=False, error=type(exc).__name__)
        row["seconds"] = time.monotonic() - start
        rows.append(row)
    eligible = [r for r in rows if r["eligible"]]
    best = min(eligible, key=lambda r: (r["p95"], -r["support_2spacing"])) if eligible else None
    receipt = dict(input_sha256=digest, points=len(xyz), test_points=len(test),
                   scope="random point holdout, NOT independent camera holdout or metric scale",
                   variants=rows, best=best, production_green=False,
                   next_action="INDEPENDENT_CAMERA_RENDER_AND_NATIVE_PHYSICS" if best else "SURFACE_DIAGNOSIS")
    (a.output / "receipt.json").write_text(json.dumps(receipt, indent=2))
    print(json.dumps(receipt))
    return 0 if best else 2


if __name__ == "__main__":
    raise SystemExit(main())
