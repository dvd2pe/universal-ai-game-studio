"""CPU VTK mesh candidates; promotion requires separate rendered quality evaluation."""
import argparse
import json
import time
from pathlib import Path
import numpy as np
import trimesh
import vtk
from vtk.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray, vtk_to_numpy


def candidates(source, output):
    start = time.perf_counter()
    output.mkdir(parents=True, exist_ok=True)
    mesh = trimesh.load(source, process=False, force="mesh")
    vertices = np.asarray(mesh.vertices)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    assert len(faces) > 100 and np.isfinite(vertices).all()
    poly = vtk.vtkPolyData()
    pts = vtk.vtkPoints()
    pts.SetData(numpy_to_vtk(vertices, deep=True))
    poly.SetPoints(pts)
    cells = vtk.vtkCellArray()
    cells.SetData(numpy_to_vtkIdTypeArray(np.arange(0, len(faces)*3+1, 3, dtype=np.int64), deep=True), numpy_to_vtkIdTypeArray(faces.ravel(), deep=True))
    poly.SetPolys(cells)
    rows = []
    for method, value in [("smooth", .03), ("smooth", .10), ("decimate", .25), ("decimate", .50)]:
        t = time.perf_counter()
        if method == "smooth":
            filt = vtk.vtkWindowedSincPolyDataFilter()
            filt.SetNumberOfIterations(15)
            filt.SetPassBand(value)
            filt.BoundarySmoothingOff()
            filt.FeatureEdgeSmoothingOff()
            filt.NonManifoldSmoothingOn()
            filt.NormalizeCoordinatesOn()
        else:
            filt = vtk.vtkQuadricDecimation()
            filt.SetTargetReduction(value)
            filt.VolumePreservationOn()
        filt.SetInputData(poly)
        filt.Update()
        result = filt.GetOutput()
        v = vtk_to_numpy(result.GetPoints().GetData()).copy()
        f = vtk_to_numpy(result.GetPolys().GetConnectivityArray()).reshape(-1, 3).copy()
        assert len(f) > 100 and np.isfinite(v).all() and f.min() >= 0 and f.max() < len(v)
        name = f"{method}-{value:.2f}"
        dest = output / (name + ".npz")
        np.savez_compressed(dest, vertices=v, faces=f)
        rows.append(dict(name=name, vertices=len(v), triangles=len(f), seconds=time.perf_counter()-t, path=dest.name))
    report = dict(vtk=vtk.vtkVersion.GetVTKVersion(), source_vertices=len(vertices), source_triangles=len(faces), candidates=rows, elapsed_s=time.perf_counter()-start, promoted=False, scope="Geometry only; original texture and material attributes are not transferred. Candidate must be rendered and validated before promotion.")
    (output / "vtk-candidates.json").write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    candidates(args.source, args.output)
