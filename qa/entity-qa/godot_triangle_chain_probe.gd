extends SceneTree

func _initialize() -> void:
    call_deferred("_start")

func _start() -> void:
    var data = JSON.parse_string(FileAccess.get_file_as_string("res://mesh.json"))
    if not data is Dictionary or not data.has("vertices") or not data.has("faces"):
        quit(2)
        return
    var vertices := PackedVector3Array()
    for p in data["vertices"]:
        vertices.append(Vector3(float(p[0]), -float(p[1]), -float(p[2])))
    var indices := PackedInt32Array()
    for face in data["faces"]:
        for index in face:
            indices.append(int(index))
    if vertices.size() < 100 or indices.size() < 300:
        quit(3)
        return
    var arrays: Array = []
    arrays.resize(Mesh.ARRAY_MAX)
    arrays[Mesh.ARRAY_VERTEX] = vertices
    arrays[Mesh.ARRAY_INDEX] = indices
    var mesh := ArrayMesh.new()
    mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
    var instance := MeshInstance3D.new()
    instance.mesh = mesh
    var mat := StandardMaterial3D.new()
    mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
    mat.cull_mode = BaseMaterial3D.CULL_DISABLED
    mat.albedo_color = Color(0.2,0.75,0.9)
    instance.material_override = mat
    root.add_child(instance)
    var camera := Camera3D.new()
    root.add_child(camera)
    camera.fov = rad_to_deg(2.0 * atan(120.0 / 240.0))
    camera.current = true
    for i in range(10):
        await process_frame
    await RenderingServer.frame_post_draw
    var im := root.get_texture().get_image()
    if im == null or im.is_empty():
        quit(4)
        return
    var n: int = 0
    for y in range(im.get_height()):
        for x in range(im.get_width()):
            var c := im.get_pixel(x,y)
            if c.g > 0.2 and c.b > 0.25:
                n += 1
    im.save_png("res://native-mesh.png")
    print("GODOT_TRIANGLE_CHAIN_VISIBLE_PIXELS=", n, " VERTICES=", vertices.size(), " TRIANGLES=", indices.size()/3)
    quit(0 if n > 1000 else 5)
